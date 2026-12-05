"""Nobody uses Maitre until they have agreed to the current terms, and the agreement is recorded."""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre.server import create_app
from maitre.terms import TERMS_VERSION
import tempfile
from maitre.service import Service
from maitre.sources import MockSource
from test_app import cfg_with


def client(**extra):
    c = cfg_with(); c.pop("terms_accepted", None); c.update(extra)
    s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())
    return s, create_app(s).test_client()

class T(unittest.TestCase):
    def test_everything_redirects_to_the_terms_first(self):
        s, cl = client()
        for path in ("/", "/settings", "/welcome/1"):
            r = cl.get(path)
            self.assertEqual((r.status_code, r.headers["Location"]), (302, "/terms"), path)
        self.assertEqual(cl.get("/terms").status_code, 200)

    def test_agreeing_needs_a_name_and_the_box(self):
        s, cl = client()
        cl.post("/terms/accept", data={"who": "A", "agree": "1"})
        cl.post("/terms/accept", data={"who": "Alex Smith"})
        self.assertFalse((s.cfg.get("terms_accepted") or {}).get("version"))

    def test_agreement_is_recorded_and_unlocks_the_app(self):
        s, cl = client()
        r = cl.post("/terms/accept", data={"who": "Alex  Smith", "agree": "1"})
        self.assertEqual(r.status_code, 302)
        got = s.cfg["terms_accepted"]
        self.assertEqual((got["version"], got["by"]), (TERMS_VERSION, "Alex Smith"))
        self.assertTrue(got["at"])
        self.assertNotEqual(cl.get("/settings").status_code, 302)

    def test_a_brand_new_install_reaches_the_terms_then_the_setup_guide(self):
        s, cl = client(onboarded=False)
        self.assertEqual(cl.get("/").headers["Location"], "/terms")
        self.assertEqual(cl.get("/terms").status_code, 200)                 # no redirect loop with the setup guide
        cl.post("/terms/accept", data={"who": "Alex Smith", "agree": "1"})
        self.assertEqual(cl.get("/").headers["Location"], "/welcome/1")

    def test_new_wording_asks_again(self):
        s, cl = client(terms_accepted={"version": "0-old", "by": "Alex", "at": "2026-01-01T00:00:00+00:00"})
        self.assertEqual(cl.get("/").headers["Location"], "/terms")


if __name__ == "__main__":
    unittest.main()
