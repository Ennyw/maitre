"""Newest-first, unreplied-only behaviour: the parts that must never go wrong."""
from maitre.terms import TERMS_VERSION
import os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import config
from maitre.service import Service
from maitre.sources import GoogleSource
from maitre.timeutil import norm_ts, parse_ts
from test_pipeline import StubAI

CFG = config.load(os.path.join(os.path.dirname(__file__), "..", "maitre", "defaults", "config.example.json"))
CFG["policy"]["quiet_hours"] = None     # tests must not depend on the time of day
NOW = datetime.now(timezone.utc)


def ago(**kw):
    return (NOW - timedelta(**kw)).isoformat(timespec="seconds").replace("+00:00", "Z")


class FakeGoogle:
    """Behaves like GoogleSource: only lists unreplied reviews, can be answered by someone else."""
    can_post = True

    def __init__(self, reviews, complete=True):
        self.reviews, self.complete, self.answered, self.posted = reviews, complete, set(), []

    def fetch_unreplied(self):
        return [r for r in self.reviews if r["source_id"] not in self.answered]

    def has_reply(self, sid):
        return sid in self.answered

    def post_reply(self, sid, text):
        self.posted.append(sid)


def rv(sid, when, rating=5, text="Lovely meal, thank you"):
    return dict(source_id=sid, reviewer="Hannah B", rating=rating, text=text, created_at=when)


def svc(source, **pol):
    cfg = {**CFG, "ai": {**CFG["ai"], "provider": "claude"},
           "policy": {**CFG["policy"], "mode": "auto", "dry_run": False, "post_delay_minutes": [0, 0], **pol}}
    return Service(cfg, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=source, generator=StubAI())


class T(unittest.TestCase):
    def test_timestamp_parsing(self):
        a = parse_ts("2026-12-05T10:00:00.123456789Z")           # Google sends nanoseconds
        self.assertEqual((a.year, a.hour, a.tzinfo), (2026, 10, timezone.utc))
        self.assertEqual(parse_ts("2026-12-05T11:00:00+01:00"), parse_ts("2026-12-05T10:00:00Z"))
        self.assertIsNone(parse_ts("not a date"))
        self.assertIsNone(parse_ts(""))
        # different spellings of the same ordering sort correctly once normalised
        xs = [norm_ts(s) for s in ("2026-12-05T10:00:00.5Z", "2026-12-05T10:00:01+00:00", "2026-12-05T09:59:59Z")]
        self.assertEqual(sorted(xs), [norm_ts("2026-12-05T09:59:59Z"), norm_ts("2026-12-05T10:00:00Z"),
                                      norm_ts("2026-12-05T10:00:01Z")])

    def test_newest_first_with_mixed_formats_and_old_ones_ignored(self):
        src = FakeGoogle([rv("old", ago(days=45)), rv("b", ago(hours=5)),
                          rv("nano", (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S.123456789Z")),
                          rv("c", ago(days=3)), rv("bad", "garbage"), rv("a", ago(minutes=10))])
        s = svc(src); s.poll()
        got = [r["source_id"] for r in s.db.list()]
        self.assertEqual(got[0], "bad")                 # unreadable date is treated as new, never as old
        self.assertEqual(got[1:], ["a", "nano", "b", "c"])
        self.assertNotIn("old", got)

    def test_backlog_is_capped_and_newest_go_first(self):
        src = FakeGoogle([rv(f"r{i}", ago(hours=i + 1)) for i in range(30)])    # r0 newest
        s = svc(src, max_per_poll=25)
        self.assertEqual(s.poll(), 25)
        done = {r["source_id"] for r in s.db.list()}
        self.assertEqual(done, {f"r{i}" for i in range(25)})                    # the 25 newest
        self.assertEqual(s.poll(), 5)                                           # rest on the next poll
        self.assertEqual(s.poll(), 0)

    def test_review_answered_on_google_leaves_the_queue(self):
        src = FakeGoogle([rv("x", ago(hours=1), rating=2, text="Cold chips"), rv("y", ago(hours=2))])
        s = svc(src); s.poll()
        s.add_manual("Pasted P", 5, "hand typed")                               # not a Google review
        self.assertEqual(s.db.counts().get("needs_human"), 1)           # the 2★ one
        src.answered.add("x")                                                  # manager replied on Google
        s.poll()
        st = {r["source_id"]: r["status"] for r in s.db.list() if not r["source_id"].startswith("manual-")}
        self.assertEqual(st["x"], "replied_on_google")
        self.assertEqual(st["y"], "auto_scheduled")
        self.assertNotIn("replied_on_google", [r["status"] for r in s.db.list() if r["source_id"].startswith("manual-")])

    def test_no_reconcile_when_fetch_was_incomplete(self):
        src = FakeGoogle([rv("x", ago(hours=1), rating=2, text="Cold chips")], complete=False)
        s = svc(src); s.poll()
        src.answered.add("x"); s.poll()
        self.assertEqual(s.db.list()[0]["status"], "needs_human")               # not trusted, left for a person

    def test_never_overwrites_a_reply_written_elsewhere(self):
        src = FakeGoogle([rv("y", ago(hours=2))])
        s = svc(src); s.poll()                                                  # scheduled for auto post
        src.answered.add("y")                                                   # manager answers before it posts
        self.assertEqual(s.post_due(), 0)
        self.assertEqual(src.posted, [])
        self.assertEqual(s.db.list()[0]["status"], "replied_on_google")
        # and a human clicking Post on a stale card is stopped too
        src2 = FakeGoogle([rv("z", ago(hours=1), rating=2, text="Slow")])
        s2 = svc(src2); s2.poll(); rid = s2.db.list()[0]["id"]
        src2.answered.add("z")
        self.assertFalse(s2.approve(rid, "Sorry about that."))
        self.assertEqual(src2.posted, [])

    def test_check_google_now_reports_what_it_found(self):
        from maitre.server import create_app, poll_summary
        src = FakeGoogle([rv("a", ago(hours=1)), rv("b", ago(hours=2), rating=2, text="Slow"), rv("old", ago(days=60))])
        s = svc(src); s.cfg["onboarded"] = True; s.cfg["terms_accepted"] = {"version": TERMS_VERSION}; s.cfg["require_account"] = False
        cl = create_app(s).test_client()
        self.assertIn(b"Not checked yet", cl.get("/").data)
        r = cl.post("/poll", follow_redirects=True)
        page = r.data.decode()
        self.assertIn("Checked Google", page)
        self.assertIn("3 unreplied reviews", page)
        self.assertIn("2 new ones drafted", page)
        self.assertIn("1 older than 30 days ignored", page)
        self.assertIn("Last checked", page)
        src.answered.add("b")
        page = cl.post("/poll", follow_redirects=True).data.decode()
        self.assertIn("1 review already answered on Google, removed from your queue", page)
        self.assertIn("Nothing new to draft", page)
        self.assertEqual(poll_summary(None), "Checked.")

    def test_check_google_now_reports_failures_plainly(self):
        from maitre.server import create_app
        src = FakeGoogle([])
        src.fetch_unreplied = mock.Mock(side_effect=Exception("401 Client Error: Unauthorized"))
        s = svc(src); s.cfg["onboarded"] = True; s.cfg["terms_accepted"] = {"version": TERMS_VERSION}; s.cfg["require_account"] = False
        cl = create_app(s).test_client()
        page = cl.post("/poll", follow_redirects=True).data.decode()
        self.assertIn("Couldn", page)
        self.assertIn("Last check failed", cl.get("/").data.decode())

    def test_google_source_pages_to_the_age_window_and_skips_replied(self):
        pages = {
            None: {"reviews": [dict(reviewId="n1", starRating="FIVE_STARS", comment="great", createTime=ago(hours=1), updateTime=ago(hours=1)),
                               dict(reviewId="r1", starRating="FOUR_STARS", createTime=ago(hours=2), updateTime=ago(hours=2),
                                    reviewReply={"comment": "thanks"})], "nextPageToken": "p2"},
            "p2": {"reviews": [dict(reviewId="n2", starRating="ONE_STAR", createTime=ago(days=2), updateTime=ago(days=2))],
                   "nextPageToken": "p3"},
            "p3": {"reviews": [dict(reviewId="old", starRating="ONE_STAR", createTime=ago(days=90), updateTime=ago(days=90))],
                   "nextPageToken": "p4"},
            "p4": {"reviews": []},
        }
        calls = []

        class Sess:
            def get(self, url, params=None, timeout=0):
                calls.append((params or {}).get("pageToken"))
                m = mock.Mock(); m.status_code = 200; m.raise_for_status = lambda: None
                m.json = lambda: pages[(params or {}).get("pageToken")]
                return m

        cfg = {**CFG, "source": {**CFG["source"], "type": "google"}}
        g = GoogleSource.__new__(GoogleSource)
        g.cfg, g.parent, g.complete = cfg, "accounts/1/locations/2", False
        g._session = lambda: Sess()
        out = g.fetch_unreplied()
        self.assertEqual([r["source_id"] for r in out], ["n1", "n2", "old"])    # replied one skipped
        self.assertNotIn("p4", calls)                                           # stopped once past the window
        self.assertTrue(g.complete)


if __name__ == "__main__":
    unittest.main(verbosity=2)
