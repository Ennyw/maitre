"""Approving several clean drafts together: only reviews the safety checks passed, each re-checked on the server."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre.server import create_app
from test_trust import Poster, make


def add(s, sid, **kw):
    row = dict(source_id=sid, reviewer="Hannah B", rating=5, text="Lovely roast", created_at="2026-12-01T10:00:00+00:00",
               status="needs_human", reasons=[], draft="Thanks so much, Hannah. See you soon.", would_auto=1)
    row.update(kw)
    return s.db.insert(**row)


class Bulk(unittest.TestCase):
    def setUp(self):
        self.src = Poster()
        self.s = make(self.src, mode="draft")
        self.ok1, self.ok2 = add(self.s, "a"), add(self.s, "b")
        self.flagged = add(self.s, "c", reasons=["Mentions illness"], would_auto=0, rating=2)
        self.urgent = add(self.s, "d", urgent=1)
        self.nodraft = add(self.s, "e", draft="")

    def test_only_clean_drafts_are_offered(self):
        self.assertEqual(sorted(r["id"] for r in self.s.clean_ready()), sorted([self.ok1, self.ok2]))

    def test_sends_the_ticked_ones_and_ignores_anything_else(self):
        sent, failed = self.s.approve_clean([self.ok1, self.flagged, self.urgent, self.nodraft, 9999])
        self.assertEqual((sent, failed), (1, 0))
        self.assertEqual(self.src.posted, ["a"])
        self.assertEqual(self.s.db.get(self.flagged)["status"], "needs_human")
        self.assertEqual(self.s.db.get(self.ok1)["posted_by"], "human")

    def test_nothing_offered_without_a_connection_that_can_post(self):
        self.src.can_post = False
        self.assertEqual(self.s.clean_ready(), [])

    def test_dashboard_offers_and_sends(self):
        cl = create_app(self.s).test_client()
        html = cl.get("/?tab=needs_human").get_data(as_text=True)
        self.assertIn("2 replies are safe to send", html)
        self.assertNotIn(f'name=ids value="{self.flagged}"', html)
        r = cl.post("/review/approve-clean", data={"ids": [str(self.ok1), str(self.ok2)]})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(sorted(self.src.posted), ["a", "b"])
        self.assertNotIn("safe to send</b>", cl.get("/?tab=needs_human").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
