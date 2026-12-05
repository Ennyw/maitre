import json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from maitre import config
from maitre.generator import OpenAICompatGenerator, normalize
from maitre.server import create_app
from maitre.terms import TERMS_VERSION
from maitre.service import Service

BASE = config.load(os.path.join(os.path.dirname(__file__), "..", "maitre", "defaults", "config.example.json"))
BASE["policy"]["quiet_hours"] = None
os.environ["RR_CONFIG"] = os.path.join(tempfile.mkdtemp(), "cfg.json")


def cfg_with(**over):
    c = json.loads(json.dumps(BASE))
    c["onboarded"] = True; c["terms_accepted"] = {"version": TERMS_VERSION}; c["require_account"] = False
    for k, v in over.items():
        c[k].update(v)
    return c


class FakeModel(BaseHTTPRequestHandler):
    """Pretends to be Ollama/Groq. Rejects response_format once to exercise the fallback."""
    reply = {"sentiment": "positive", "topics": ["roast"], "risk": "none", "risk_reasons": [],
             "needs_human": False, "contains_question": False, "language": "en",
             "reply": "Lovely to hear that, Hannah. Come back soon."}
    seen = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeModel.seen.append(body)
        if "response_format" in body:
            self.send_response(400); self.end_headers(); self.wfile.write(b"{}"); return
        out = json.dumps({"choices": [{"message": {"content": "Sure! " + json.dumps(self.reply)}}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

    def log_message(self, *a): pass


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeModel)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def svc(self, **over):
        c = cfg_with(**over)
        return Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"))

    def test_local_model_json_with_chatter_and_fallback(self):
        c = cfg_with(ai={"provider": "local", "model": "llama3.2", "base_url": self.url, "api_key_env": ""})
        data, reply = OpenAICompatGenerator(c).generate({"reviewer": "Hannah B", "rating": 5, "text": "Lovely roast"}, [])
        self.assertEqual(reply, "Lovely to hear that, Hannah. Come back soon.")
        self.assertEqual(data["risk"], "none")

    def test_missing_fields_default_to_cautious(self):
        d = normalize({"sentiment": "positive"})
        self.assertEqual(d["risk"], "high")

    def test_manual_mode_queues_everything_and_marks_posted(self):
        c = cfg_with(source={"type": "manual"}, policy={"mode": "auto", "post_delay_minutes": [0, 0]},
                     ai={"provider": "local", "model": "x", "base_url": self.url, "api_key_env": ""})
        s = self.svc(**{k: c[k] for k in ("source", "policy", "ai")})
        rid = s.add_manual("Hannah B", 5, "Lovely roast")
        r = s.db.get(rid)
        self.assertEqual(r["status"], "needs_human")           # nothing can be posted automatically
        self.assertTrue(s.mark_posted(rid, "Thanks Hannah!"))
        self.assertEqual(s.db.get(rid)["status"], "posted")

    def test_non_claude_never_auto_posts(self):
        c = cfg_with(policy={"mode": "auto", "post_delay_minutes": [0, 0]},
                     ai={"provider": "local", "model": "x", "base_url": self.url, "api_key_env": "", "trust_for_auto": False})
        from maitre.sources import MockSource
        s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())
        s.poll()
        self.assertFalse([r for r in s.db.list() if r["status"] == "auto_scheduled"])

    def test_settings_and_pages(self):
        s = self.svc()
        cl = create_app(s).test_client()
        for u in ("/", "/import", "/settings", "/?tab=all"):
            self.assertEqual(cl.get(u).status_code, 200, u)
        form = {"r_name": "Test Place", "ai_provider": "offline", "ai_effort": "low", "ai_model": "",
                "s_type": "manual", "p_floor": "5", "p_kw": "poison\nsick", "p_dmin": "50", "p_dmax": "10", "b_primary": "#123456"}
        r = cl.post("/settings/save", data=form)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(s.cfg["restaurant"]["name"], "Test Place")
        self.assertEqual(s.cfg["policy"]["post_delay_minutes"], [10, 50])
        self.assertEqual(s.cfg["policy"]["always_human_keywords"], ["poison", "sick"])
        self.assertEqual(s.cfg["brand"]["primary"], "#123456")
        # empty keyword list must not wipe the safety rules
        cl.post("/settings/save", data={"p_kw": ""})
        self.assertEqual(s.cfg["policy"]["always_human_keywords"], ["poison", "sick"])

    def test_first_run_redirects_to_wizard_and_saves_choices(self):
        from maitre import envfile
        envfile.ROOT = __import__("pathlib").Path(tempfile.mkdtemp())      # never touch the real .env
        c = cfg_with(); c["onboarded"] = False
        s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        cl = create_app(s).test_client()
        r = cl.get("/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/welcome", r.headers["Location"])
        for step in range(1, 7):
            self.assertEqual(cl.get(f"/welcome/{step}").status_code, 200, step)
        cl.post("/welcome/2", data={"r_name": "Wizard Grill", "r_location": "Cardiff", "r_cuisine": "grill",
                                    "r_contact": "hi@wizard.test", "tone_key": "brief", "r_spelling": "American"})
        self.assertEqual(s.cfg["restaurant"]["name"], "Wizard Grill")
        self.assertEqual(s.cfg["restaurant"]["spelling"], "American")
        cl.post("/welcome/3", data={"ai_choice": "gemini", "ai_key_gemini": "AIza_test123"})
        self.assertEqual(s.cfg["ai"]["provider"], "gemini")
        self.assertEqual(os.environ.get("GEMINI_API_KEY"), "AIza_test123")
        self.assertNotIn("AIza_test123", json.dumps(s.cfg))
        cl.post("/welcome/5", data={"extra_words": "Steve, birthday", "mode": "draft"})
        self.assertIn("steve", s.cfg["policy"]["always_human_keywords"])
        cl.get("/welcome/6")
        self.assertTrue(s.cfg["onboarded"])
        self.assertEqual(cl.get("/").status_code, 200)
        os.environ.pop("GEMINI_API_KEY", None)

    def test_google_signin_flow_and_automation_choice(self):
        from unittest import mock
        from maitre import envfile, google_auth
        tmp = __import__("pathlib").Path(tempfile.mkdtemp())
        envfile.ROOT = google_auth.ROOT = tmp
        c = cfg_with(ai={"provider": "gemini", "model": "", "base_url": "", "api_key_env": "", "trust_for_auto": False})
        c["onboarded"] = False
        s = Service(c, db_path=os.path.join(tmp, "t.db"))
        cl = create_app(s).test_client()
        # no Google credentials yet: asks for them, rejects junk
        r = cl.post("/welcome/4", data={"source": "google"})
        self.assertIn(b"Paste the file from Google", r.data)
        r = cl.post("/welcome/4", data={"source": "google", "client_json": "not json"})
        self.assertIn(b"doesn", r.data)
        good = json.dumps({"installed": {"client_id": "id", "client_secret": "sec"}})
        with mock.patch.object(google_auth, "start", return_value="http://accounts.test/auth?state=abc"):
            r = cl.post("/welcome/4", data={"source": "google", "client_json": good})
            self.assertEqual(r.status_code, 302)
            self.assertIn("/google/connect", r.headers["Location"])
            r = cl.get("/google/connect?next=wizard")
            self.assertEqual(r.headers["Location"], "http://accounts.test/auth?state=abc")
        # one listing: connected automatically, restaurant name filled in
        loc = dict(account="accounts/1", location="locations/2", title="Real Bistro", where="1 High St")
        gs = mock.patch("maitre.sources.GoogleSource", mock.MagicMock()); gs.start(); self.addCleanup(gs.stop)
        with mock.patch.object(google_auth, "finish", return_value=[loc]):
            r = cl.get("/google/callback?state=abc&code=x")
        self.assertEqual(s.cfg["source"]["google"]["location_id"], "locations/2")
        self.assertEqual(s.cfg["restaurant"]["name"], "Real Bistro")
        self.assertIn("/welcome/5", r.headers["Location"])
        self.assertTrue(s.source.can_post)
        # choosing full automation lets the free model auto-reply, live posting stays off by default
        cl.post("/welcome/5", data={"mode": "auto"})
        self.assertEqual(s.cfg["policy"]["mode"], "auto")
        self.assertTrue(s.cfg["policy"]["dry_run"])
        self.assertTrue(s.cfg["ai"]["trust_for_auto"])
        cl.post("/welcome/5", data={"mode": "auto", "live": "1"})
        self.assertFalse(s.cfg["policy"]["dry_run"])
        # several listings: user picks one
        locs = [loc, dict(account="accounts/1", location="locations/9", title="Second Site", where="")]
        with mock.patch.object(google_auth, "finish", return_value=locs):
            r = cl.get("/google/callback?state=zzz&code=x")
        self.assertIn("/google/choose", r.headers["Location"])
        self.assertIn(b"Second Site", cl.get("/google/choose?next=settings").data)
        cl.post("/google/choose", data={"i": "1", "next": "settings"})
        self.assertEqual(s.cfg["source"]["google"]["location_id"], "locations/9")
        cl.post("/google/disconnect")
        self.assertEqual(s.cfg["source"]["type"], "manual")

    def test_skip_reopen_export_and_empty_states(self):
        s = self.svc(source={"type": "manual"}, ai={"provider": "offline"})
        cl = create_app(s).test_client()
        self.assertIn(b"No reviews yet", cl.get("/").data)
        rid = s.add_manual("Hannah B", 5, "Lovely")
        cl.post(f"/review/{rid}/skip")
        self.assertEqual(s.db.get(rid)["status"], "skipped")
        cl.post(f"/review/{rid}/reopen")
        self.assertEqual(s.db.get(rid)["status"], "needs_human")
        csv = cl.get("/export.csv")
        self.assertEqual(csv.status_code, 200)
        self.assertIn(b"Hannah B", csv.data)

    def test_placeholder_contact_never_reaches_a_reply(self):
        from maitre.generator import OfflineGenerator, build_system
        for bad in ("(add the real contact here)", "", "our team at hello@example.com"):
            c = cfg_with(restaurant={"contact_for_complaints": bad})
            _, reply = OfflineGenerator(c).generate({"reviewer": "Gareth L", "rating": 2, "text": "Slow"}, [])
            self.assertNotIn("add the real", reply)
            self.assertNotIn("example.com", reply)
            self.assertIn("manager", reply)
            self.assertNotIn("example.com", build_system(c))

    def test_bulk_paste_keeps_first_line_on_top(self):
        s = self.svc(source={"type": "manual"}, ai={"provider": "offline"})
        cl = create_app(s).test_client()
        cl.post("/import/bulk", data={"bulk": "Newest N | 5 | a\nMiddle M | 4 | b\nOldest O | 5 | c"})
        self.assertEqual([r["reviewer"] for r in s.db.list()], ["Newest N", "Middle M", "Oldest O"])
        html = cl.get("/").data.decode()
        self.assertLess(html.index("Newest N"), html.index("Oldest O"))

    def test_friendly_error(self):
        from maitre.generator import friendly_error
        msg = friendly_error(Exception("Could not resolve authentication method"))
        self.assertNotIn("resolve authentication", msg)

    def test_password_protects_dashboard(self):
        os.environ["DASHBOARD_PASSWORD"] = "pw"
        try:
            cl = create_app(self.svc()).test_client()
            self.assertEqual(cl.get("/").status_code, 401)
            import base64
            h = {"Authorization": "Basic " + base64.b64encode(b"x:pw").decode()}
            self.assertEqual(cl.get("/", headers=h).status_code, 200)
        finally:
            del os.environ["DASHBOARD_PASSWORD"]


if __name__ == "__main__":
    unittest.main(verbosity=2)
