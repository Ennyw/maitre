"""Other websites can't drive Maitre, files are written safely, and a review is never posted twice."""
import json, os, sys, tempfile, threading, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import config
from maitre.server import create_app
from maitre.service import Service
from maitre.sources import MockSource
from test_app import cfg_with


def svc(**over):
    c = cfg_with(**over)
    return Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())


class RequestGuard(unittest.TestCase):
    def setUp(self):
        self.cl = create_app(svc()).test_client()

    def test_loopback_names_are_served(self):
        for host in ("127.0.0.1:8080", "localhost:8080", "[::1]:8080"):
            self.assertEqual(self.cl.get("/", headers={"Host": host}).status_code, 200, host)

    def test_a_rebound_domain_is_refused(self):
        # DNS rebinding: attacker.example now resolves to 127.0.0.1, but the browser still sends its name
        self.assertEqual(self.cl.get("/settings", headers={"Host": "attacker.example:8080"}).status_code, 400)
        self.assertEqual(self.cl.post("/account/reset", data={"confirm": "RESET"},
                                      headers={"Host": "attacker.example:8080"}).status_code, 400)

    def test_a_form_on_another_site_cannot_post(self):
        r = self.cl.post("/toggle", data={"set": "dry_run:0"},
                         headers={"Host": "127.0.0.1:8080", "Origin": "https://attacker.example"})
        self.assertEqual(r.status_code, 403)
        r = self.cl.post("/toggle", data={"set": "dry_run:0"},
                         headers={"Host": "127.0.0.1:8080", "Origin": "null"})
        self.assertEqual(r.status_code, 403)
        r = self.cl.post("/toggle", data={"set": "dry_run:0"},
                         headers={"Host": "127.0.0.1:8080", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)

    def test_maitres_own_pages_can_post(self):
        r = self.cl.post("/toggle", data={"set": "paused:1"},
                         headers={"Host": "127.0.0.1:8080", "Origin": "http://127.0.0.1:8080",
                                  "Sec-Fetch-Site": "same-origin"})
        self.assertEqual(r.status_code, 302)

    def test_requests_without_browser_headers_still_work(self):
        # the desktop app asks a running copy to show its window with a bare POST
        self.assertEqual(self.cl.post("/_show", headers={"Host": "127.0.0.1:8080"}).status_code, 200)

    def test_server_mode_accepts_any_name_unless_listed(self):
        with mock.patch.dict(os.environ, {"MAITRE_HOST": "0.0.0.0"}):
            cl = create_app(svc()).test_client()
            self.assertEqual(cl.get("/", headers={"Host": "reviews.example.com"}).status_code, 200)
        with mock.patch.dict(os.environ, {"MAITRE_HOST": "0.0.0.0", "MAITRE_ALLOWED_HOSTS": "reviews.example.com"}):
            cl = create_app(svc()).test_client()
            self.assertEqual(cl.get("/", headers={"Host": "reviews.example.com"}).status_code, 200)
            self.assertEqual(cl.get("/", headers={"Host": "other.example.com"}).status_code, 400)


class SafeWrites(unittest.TestCase):
    def test_write_replaces_whole_file_and_leaves_no_temp_files(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "config.json")
        config.write_private(p, "first")
        config.write_private(p, json.dumps({"a": 1}))
        self.assertEqual(json.load(open(p)), {"a": 1})
        self.assertEqual(os.listdir(d), ["config.json"])

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_secrets_are_readable_only_by_this_user(self):
        p = os.path.join(tempfile.mkdtemp(), ".env")
        config.write_private(p, "KEY=1\n")
        self.assertEqual(os.stat(p).st_mode & 0o777, 0o600)

    def test_a_failed_write_keeps_the_old_file(self):
        p = os.path.join(tempfile.mkdtemp(), "config.json")
        config.write_private(p, "good")
        with mock.patch("os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                config.write_private(p, "half")
        self.assertEqual(open(p).read(), "good")
        self.assertEqual(os.listdir(os.path.dirname(p)), ["config.json"])


class PostOnce(unittest.TestCase):
    def setUp(self):
        self.s = svc(policy={"mode": "auto", "dry_run": False, "post_delay_minutes": [0, 0]})
        self.s.cfg["ai"]["provider"] = "claude"
        self.rid = self.s.db.insert(source_id="m1", reviewer="Hannah", rating=5, text="Lovely",
                                    status="auto_scheduled", draft="Thanks Hannah.", final_reply="Thanks Hannah.",
                                    scheduled_at="2000-01-01T00:00:00+00:00")

    def test_a_held_reply_is_not_posted_by_the_loop(self):
        due = self.s.db.due()                    # the loop has already read the row...
        self.s.hold(self.rid)                    # ...when a person presses Hold
        self.assertEqual(sum(self.s._post(r, r["final_reply"], by="auto") for r in due), 0)
        self.assertNotIn("m1", self.s.source.replied)
        self.assertEqual(self.s.db.get(self.rid)["status"], "needs_human")

    def test_loop_and_person_together_post_once(self):
        calls = []
        real = self.s.source.post_reply
        gate = threading.Event()

        def slow_post(sid, text):
            calls.append(text)
            gate.wait(1)
            real(sid, text)
        self.s.source.post_reply = slow_post
        self.s.source.has_reply = lambda sid: False      # the race: neither sees the other's reply yet
        t = threading.Thread(target=self.s.post_due)
        t.start()
        threading.Timer(0.2, gate.set).start()
        self.s.approve(self.rid, "Thanks Hannah, see you soon.")
        t.join()
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
