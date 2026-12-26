"""What left this PC: every outgoing call is recorded with its destination, never its content."""
import json, os, smtplib, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from maitre import egress
from tests.test_app import cfg_with


class Echo(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

    def do_GET(self):
        self.send_response(404); self.end_headers()

    def log_message(self, *a): pass


class Egress(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), Echo)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        egress.install(self.dir)

    def test_requests_calls_are_recorded_without_content(self):
        secret = "Hannah said the roast was cold SECRET-TOKEN-123"
        requests.post(self.base + "/bot123:SECRET-TOKEN-123/sendMessage?key=abc", json={"text": secret}, timeout=5)
        e = egress.recent(1)[0]
        self.assertEqual(e["host"], "127.0.0.1")
        self.assertTrue(e["local"] and e["ok"])
        self.assertGreater(e["bytes"], len(secret))
        on_disk = (self.dir / "egress.jsonl").read_text()
        for leak in ("SECRET", "Hannah", "sendMessage", "key=abc"):
            self.assertNotIn(leak, on_disk, leak)
            self.assertNotIn(leak, json.dumps(egress.recent()), leak)

    def test_claude_sdk_calls_are_recorded(self):
        """The Claude SDK's own HTTP client (httpx2 in current releases, httpx before) goes through the record."""
        import importlib
        hooked = 0
        for name in egress.HTTPX_MODULES:
            try:
                mod = importlib.import_module(name)
            except ImportError:
                continue
            hooked += 1
            with mod.Client() as c:
                c.post(self.base + "/v1/messages?key=abc", content=b"SECRET review text")
            e = egress.recent(1)[0]
            self.assertEqual((e["host"], e["method"], e["bytes"], e["ok"]), ("127.0.0.1", "POST", 18, True), name)
        self.assertGreater(hooked, 0, "neither httpx nor httpx2 is installed")
        import anthropic
        client = anthropic.Anthropic(api_key="test", base_url=self.base, max_retries=0)
        before = len(egress.recent())
        try:
            client.messages.create(model="claude-opus-5-5", max_tokens=1, messages=[{"role": "user", "content": "hi"}])
        except Exception:
            pass       # the echo server's reply isn't a real message; only the connection matters here
        self.assertGreater(len(egress.recent()), before, "a Claude SDK call left no record")

    def test_failures_are_recorded(self):
        requests.get(self.base + "/missing", timeout=5)
        self.assertFalse(egress.recent(1)[0]["ok"])
        with self.assertRaises(requests.RequestException):
            requests.get("http://127.0.0.1:1/", timeout=2)
        e = egress.recent(1)[0]   # Windows reports a timeout, Linux a refusal
        self.assertFalse(e["ok"])
        self.assertIn(e["status"], ("ConnectionError", "ConnectTimeout"))

    def test_survives_a_restart(self):
        requests.post(self.base + "/x", data=b"abc", timeout=5)
        egress.install(self.dir)          # as on the next start
        self.assertEqual(egress.recent(1)[0]["bytes"], 3)

    def test_classify(self):
        self.assertTrue(egress.classify("api.anthropic.com")[0].startswith("AI"))
        self.assertTrue(egress.classify("generativelanguage.googleapis.com")[0].startswith("AI"))
        self.assertEqual(egress.classify("api.telegram.org")[0], "Alert: Telegram")
        self.assertIn("Nothing about you", egress.classify("api.github.com")[1])
        self.assertTrue(egress.classify("192.168.1.20")[0].startswith("This PC"))
        self.assertEqual(egress.classify("evil.example")[0], "Other")
        cfg = {"notify": {"email_enabled": True, "smtp_host": "smtp.example.com"}, "ai": {"base_url": "https://llm.example.org/v1"}}
        self.assertEqual(egress.classify("smtp.example.com", cfg)[0], "Alert: email")
        self.assertEqual(egress.classify("llm.example.org", cfg)[0], "AI: your own server")

    def test_smtp_is_recorded(self):
        class Fake(smtplib.SMTP):
            def __init__(self):
                self._host = "smtp.example.com"
        sent = []
        real = smtplib.SMTP.sendmail
        try:
            smtplib.SMTP.sendmail = lambda self, *a, **k: sent.append(a)
            egress._state["installed"] = False
            egress._hook_smtp()
            Fake().sendmail("a@x", ["b@x"], "Subject: hi\n\nbody")
        finally:
            smtplib.SMTP.sendmail = real
        self.assertTrue(sent)
        e = egress.recent(1)[0]
        self.assertEqual((e["host"], e["method"]), ("smtp.example.com", "SMTP"))

    def test_trimmed_to_the_newest(self):
        old = egress.MAX_KEEP
        try:
            egress.MAX_KEEP = 5
            p = self.dir / "egress.jsonl"
            p.write_text("".join(json.dumps({"host": f"h{i}"}) + "\n" for i in range(20)))
            egress._trim(p)
            self.assertEqual([json.loads(x)["host"] for x in p.read_text().splitlines()], [f"h{i}" for i in range(15, 20)])
        finally:
            egress.MAX_KEEP = old


class Page(unittest.TestCase):
    def test_privacy_page(self):
        from maitre.server import create_app
        from maitre.service import Service
        egress.install(Path(tempfile.mkdtemp()))
        egress.record("api.anthropic.com", "POST", 1200)
        egress.record("127.0.0.1", "POST", 50)
        cl = create_app(Service(cfg_with(), db_path=os.path.join(tempfile.mkdtemp(), 't.db'))).test_client()
        html = cl.get("/privacy").get_data(as_text=True)
        self.assertIn("What left this PC", html)
        self.assertIn("AI: Claude (Anthropic)", html)
        self.assertIn("1 service on the internet", html)
        self.assertIn("/privacy", cl.get("/settings").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
