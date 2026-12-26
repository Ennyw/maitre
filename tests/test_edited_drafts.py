"""Counting drafts the team changed before posting (issue #24)."""
import os, sys, unittest
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import insights
from maitre.server import create_app
from test_bulk_approve import add
from test_trust import Poster, make

DRAFT = "Thanks so much, Hannah. See you soon."


class EditedDrafts(unittest.TestCase):
    def setUp(self):
        self.src = Poster()
        self.s = make(self.src, mode="draft")
        self.today = datetime.now(timezone.utc)
        created = self.today.isoformat(timespec="seconds")
        self.same = add(self.s, "a", created_at=created)
        self.changed = add(self.s, "b", created_at=created)
        self.spaces = add(self.s, "c", created_at=created)

    def test_editing_a_draft_and_posting_it_is_counted(self):
        self.assertTrue(self.s.approve(self.same, DRAFT))
        self.assertTrue(self.s.approve(self.changed, "Thank you Hannah, the roast is our pride and joy."))
        self.assertTrue(self.s.approve(self.spaces, "Thanks so much, Hannah.\n\nSee you soon."))   # only spacing changed
        ins = insights.build(self.s.db.list(None, 100), today=self.today)
        self.assertEqual(ins["edits"], dict(posted=3, edited=1, pct=33))
        with self.s.db._c() as c:
            edited = [r["review_id"] for r in c.execute("SELECT review_id FROM audit WHERE event='edited'")]
        self.assertEqual(edited, [self.changed])
        self.assertIn("Drafts changed before posting: 1 of 3 (33%).", insights.digest_text(ins, "Test"))

    def test_replies_written_from_scratch_and_auto_posts_are_not_counted(self):
        rows = [dict(created_at=self.today.isoformat(), status="posted", posted_by="human", draft="", final_reply="Hi"),
                dict(created_at=self.today.isoformat(), status="posted", posted_by="auto", draft="A", final_reply="B")]
        self.assertEqual(insights.build(rows, today=self.today)["edits"], dict(posted=0, edited=0, pct=None))

    def test_insights_page_shows_the_share(self):
        self.s.approve(self.changed, "Thank you Hannah, see you again soon.")
        html = create_app(self.s).test_client().get("/insights").get_data(as_text=True)
        self.assertIn("Drafts your team changed", html)
        self.assertIn("1 of 1 replies", html)


if __name__ == "__main__":
    unittest.main()
