"""Guest history: recognising returning reviewers from reviews the venue already has, with no scraping."""
import os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import guests
from maitre.server import create_app
from maitre.service import Service
from maitre.sources import MockSource
from test_app import cfg_with


def when(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")


def row(i, who, rating, days, platform="Google", **kw):
    return dict(id=i, reviewer=who, rating=rating, created_at=when(days), platform=platform, text=kw.pop("text", ""), **kw)


class Matching(unittest.TestCase):
    def test_names_are_compared_loosely(self):
        self.assertEqual(guests.key("  Sarah  M. "), guests.key("sarah m"))

    def test_anonymous_names_never_match(self):
        for n in ("", None, "Anonymous", "A Google User", "A TripAdvisor Traveller"):
            self.assertFalse(guests.usable(n), n)
        self.assertTrue(guests.usable("Sarah M"))

    def test_one_word_names_are_marked_weak(self):
        self.assertTrue(guests.weak("Sarah"))
        self.assertFalse(guests.weak("Sarah M"))

    def test_a_returning_guest_is_recognised(self):
        rows = [row(1, "Sarah M", 5, 400), row(2, "Sarah M", 4, 200), row(3, "Sarah M", 2, 1)]
        p = guests.GuestIndex(rows).profile(rows[2])
        self.assertEqual(p["count"], 2)
        self.assertEqual(p["avg"], 4.5)
        self.assertTrue(p["regular"])
        self.assertTrue(p["slipping"])          # usually happy, now two stars
        self.assertEqual([x["id"] for x in p["prev"]], [2, 1])   # newest first

    def test_a_first_review_has_no_history(self):
        rows = [row(1, "Sarah M", 5, 1)]
        self.assertEqual(guests.GuestIndex(rows).profile(rows[0])["count"], 0)

    def test_only_earlier_reviews_count(self):
        rows = [row(1, "Sarah M", 5, 100), row(2, "Sarah M", 5, 10)]
        self.assertEqual(guests.GuestIndex(rows).profile(rows[0])["count"], 0)

    def test_the_same_name_on_another_site_is_not_merged(self):
        rows = [row(1, "Sarah M", 5, 100, "TripAdvisor"), row(2, "Sarah M", 5, 10, "Google")]
        self.assertEqual(guests.GuestIndex(rows).profile(rows[1])["count"], 0)

    def test_a_review_pasted_by_hand_matches_google_history(self):
        rows = [row(1, "Sarah M", 5, 100, "Google"), row(2, "Sarah M", 4, 5, "")]
        self.assertEqual(guests.GuestIndex(rows).profile(rows[1])["count"], 1)

    def test_anonymous_reviews_get_no_profile(self):
        rows = [row(1, "Anonymous", 5, 100), row(2, "Anonymous", 5, 10)]
        self.assertIsNone(guests.GuestIndex(rows).profile(rows[1]))

    def test_regulars_flags_slipping_and_quiet_guests(self):
        rows = [row(1, "Ann B", 5, 500), row(2, "Ann B", 5, 400),                    # quiet: last review 400 days ago
                row(3, "Tom K", 5, 300), row(4, "Tom K", 5, 200), row(5, "Tom K", 2, 3),   # slipping
                row(6, "Once O", 5, 50)]                                              # one review: not a regular
        got = guests.regulars(rows)
        self.assertEqual([g["name"] for g in got], ["Tom K", "Ann B"])               # worrying first
        self.assertTrue(got[0]["slipping"]); self.assertFalse(got[0]["quiet"])
        self.assertTrue(got[1]["quiet"]); self.assertFalse(got[1]["slipping"])

    def test_regulars_say_why_they_return_and_what_went_wrong(self):
        rows = [row(1, "Tom K", 5, 300, text="Salad bar heaven, lovely staff"), row(2, "Tom K", 5, 100, text="Great chicken"),
                row(3, "Tom K", 2, 3, text="Chips were cold and we waited ages")]
        g = guests.regulars(rows)[0]
        self.assertTrue(g["slipping"])
        self.assertIn("the salad bar", g["likes"])
        self.assertEqual(g["gripes"][:2], ["cold food", "long waits"])
        self.assertIn("cold", g["said"])


class History(MockSource):
    """A listing with some earlier reviews, answered and not."""
    can_post = True

    def fetch_history(self):
        mk = lambda sid, who, days, reply="": dict(source_id=sid, reviewer=who, rating=5, text="Great", created_at=when(days),
                                                   platform="Google", reply=reply)
        return [mk("a", "Ann B", 200, "Thank you!"), mk("b", "Ann B", 100), mk("c", "Ann B", 2)]


class Backfill(unittest.TestCase):
    def svc(self):
        return Service(cfg_with(ai={"provider": "offline"}), db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=History())

    def test_history_is_stored_without_drafting_or_posting(self):
        s = self.svc()
        self.assertEqual(s.backfill_history(), 2)           # the answered one and the old unanswered one
        by = {r["source_id"]: r for r in s.db.list()}
        self.assertEqual(by["a"]["status"], "replied_on_google")
        self.assertEqual(by["a"]["human_reply"], "Thank you!")
        self.assertEqual(by["b"]["status"], "history")
        self.assertNotIn("c", by)                           # recent and unanswered: the normal check drafts it
        self.assertEqual(s.db.counts().get("needs_human", 0), 0)
        self.assertFalse(any(r["draft"] for r in by.values()))

    def test_loading_twice_adds_nothing(self):
        s = self.svc()
        s.backfill_history()
        self.assertEqual(s.backfill_history(), 0)

    def test_a_source_without_history_is_ignored(self):
        s = Service(cfg_with(ai={"provider": "offline"}), db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())
        self.assertEqual(s.backfill_history(), 0)


class Pages(unittest.TestCase):
    def setUp(self):
        self.s = Service(cfg_with(ai={"provider": "offline"}), db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=History())
        self.cl = create_app(self.s).test_client()

    def test_the_inbox_shows_history_for_a_returning_guest(self):
        self.s.backfill_history()
        self.s.add_manual("Ann B", 2, "Cold food tonight")
        page = self.cl.get("/").get_data(as_text=True)
        self.assertIn('id="inbox"', page)
        self.assertIn("Guest history", page)
        self.assertIn("Reviewed here 2 times before", page)

    def test_a_new_guest_is_told_it_is_a_first_review(self):
        self.s.add_manual("Zed Q", 5, "Lovely")
        self.assertIn("first review from this guest", self.cl.get("/").get_data(as_text=True))

    def test_regulars_page_lists_returning_guests_and_loads_history(self):
        r = self.cl.post("/history/backfill")
        self.assertEqual(r.status_code, 302)
        self.s.add_manual("Ann B", 5, "Back again")
        page = self.cl.get("/regulars").get_data(as_text=True)
        self.assertIn("Ann B", page)
        self.assertIn("Returning guests", page)

    def test_history_never_reaches_the_ai_prompt(self):
        from maitre.generator import build_user
        self.s.backfill_history()
        rv = dict(reviewer="Ann B", rating=2, text="Cold food", platform="Google")
        self.assertNotIn("Thank you!", build_user(rv, []))
        self.assertNotIn("Reviewed here", build_user(rv, []))


if __name__ == "__main__":
    unittest.main()
