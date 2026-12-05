"""Alerts, pause and limits, voice learning, shadow check, insights and the heartbeat."""
from maitre.terms import TERMS_VERSION
import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import config, insights
from maitre.generator import build_user
from maitre.server import create_app
from maitre.service import Service
from maitre.sources import MockSource
from test_pipeline import StubAI

BASE = config.load(os.path.join(os.path.dirname(__file__), "..", "maitre", "defaults", "config.example.json"))
BASE["policy"]["quiet_hours"] = None
os.environ["RR_CONFIG"] = os.path.join(tempfile.mkdtemp(), "cfg.json")


def cfg(**pol):
    c = json.loads(json.dumps(BASE))
    c["onboarded"] = True; c["terms_accepted"] = {"version": TERMS_VERSION}; c["require_account"] = False
    c["ai"]["provider"] = "claude"
    c["policy"].update({**dict(mode="auto", dry_run=False, post_delay_minutes=[0, 0]), **pol})
    return c


class Rec:
    """Records what the generator was given."""
    def __init__(self):
        self.calls = []

    def generate(self, rv, recent, examples=None):
        self.calls.append(examples)
        return StubAI().generate(rv, recent)


def make(source=None, gen=None, **pol):
    return Service(cfg(**pol), db_path=os.path.join(tempfile.mkdtemp(), "t.db"),
                   source=source or MockSource(), generator=gen or StubAI())


class Poster(MockSource):
    can_post = True

    def __init__(self):
        super().__init__()
        self.posted = []

    def has_reply(self, sid):
        return False

    def post_reply(self, sid, text):
        self.posted.append(sid)


class Limits(unittest.TestCase):
    def due(self, s):
        s.add_manual("Hannah B", 5, "Lovely meal, thank you")
        s.db.update(s.db.list()[0]["id"], scheduled_at="2000-01-01T00:00:00+00:00")

    def test_pause_stops_auto_posting(self):
        src = Poster()
        s = make(src, paused=True)
        s.poll(); s.db.update(s.db.list()[0]["id"], status="auto_scheduled", final_reply="Thanks so much, see you soon.",
                              scheduled_at="2000-01-01T00:00:00+00:00")
        self.assertEqual(s.post_due(), 0)
        self.assertEqual(src.posted, [])
        s.cfg["policy"]["paused"] = False
        self.assertGreater(s.post_due(), 0)

    def test_quiet_hours_and_daily_cap(self):
        s = make(Poster(), quiet_hours=[0, 24])          # always quiet
        self.assertFalse(s.posting_allowed()[0])
        s.cfg["policy"]["quiet_hours"] = None
        s.cfg["policy"]["daily_post_cap"] = 1
        self.assertTrue(s.posting_allowed()[0])
        s.db.insert(source_id="x", reviewer="a", rating=5, text="t", created_at="2026-01-01T00:00:00+00:00",
                    status="posted", posted_by="auto", posted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        self.assertFalse(s.posting_allowed()[0])


class Alerts(unittest.TestCase):
    def test_urgent_review_alerts_and_reminds_once(self):
        c = cfg()
        c["notify"].update(email_enabled=False, telegram_enabled=True, telegram_chat_id="1", urgent_reminder_minutes=60)
        s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource(), generator=StubAI())
        with mock.patch("requests.post") as post:
            post.return_value.raise_for_status = lambda: None
            rid = s.add_manual("Sam", 5, "Lovely but my daughter was sick after the starter")
            r = s.db.get(rid)
            self.assertEqual(r["urgent"], 1)
            self.assertIsNotNone(r["alerted_at"])
            self.assertIn("URGENT", post.call_args.kwargs["json"]["text"])
            n = post.call_count
            s.remind_unattended()                               # not yet old enough
            self.assertEqual(post.call_count, n)
            s.db.update(rid, alerted_at="2000-01-01T00:00:00+00:00")
            s.remind_unattended(); s.remind_unattended()        # only once
            self.assertEqual(post.call_count, n + 1)
            self.assertIn("still waiting", post.call_args.kwargs["json"]["text"])

    def test_claimed_review_is_not_reminded(self):
        c = cfg()
        c["notify"].update(telegram_enabled=True, telegram_chat_id="1")
        s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource(), generator=StubAI())
        with mock.patch("requests.post") as post:
            post.return_value.raise_for_status = lambda: None
            rid = s.add_manual("Sam", 1, "Someone was sick, I will call a lawyer")
            s.claim(rid, "Dean")
            s.db.update(rid, alerted_at="2000-01-01T00:00:00+00:00")
            n = post.call_count
            s.remind_unattended()
            self.assertEqual(post.call_count, n)

    def test_alert_failure_never_breaks_processing(self):
        c = cfg()
        c["notify"].update(telegram_enabled=True, telegram_chat_id="1")
        s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource(), generator=StubAI())
        with mock.patch("requests.post", side_effect=RuntimeError("down")):
            rid = s.add_manual("Sam", 1, "Terrible, food poisoning")
        self.assertEqual(s.db.get(rid)["status"], "needs_human")

    def test_repeated_check_failures_alert_once(self):
        class Broken(MockSource):
            def fetch_unreplied(self):
                raise RuntimeError("connection refused")
        c = cfg()
        c["notify"].update(telegram_enabled=True, telegram_chat_id="1")
        s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=Broken(), generator=StubAI())
        with mock.patch("requests.post") as post:
            post.return_value.raise_for_status = lambda: None
            for _ in range(5):
                with self.assertRaises(RuntimeError):
                    s.poll()
            self.assertEqual(post.call_count, 1)

    def test_offline_gap_is_reported_on_startup(self):
        c = cfg()
        c["notify"].update(telegram_enabled=True, telegram_chat_id="1", offline_alert_hours=6)
        s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource(), generator=StubAI())
        s.beat_file.write_text((datetime.now(timezone.utc) - timedelta(hours=30)).isoformat(), encoding="utf-8")
        with mock.patch("requests.post") as post:
            post.return_value.raise_for_status = lambda: None
            s.startup_check()
            self.assertEqual(post.call_count, 1)
            s.startup_check()                                   # just beat, so no second alert
            self.assertEqual(post.call_count, 1)


class Voice(unittest.TestCase):
    def test_pasted_replies_reach_the_prompt(self):
        rec = Rec()
        s = make(gen=rec)
        self.assertEqual(s.add_past_replies("Cheers Sam, the roast is our pride and joy. Come back soon.\n\nShort"), 1)
        s.add_manual("Hannah B", 5, "Great food")
        self.assertIn("roast is our pride", rec.calls[-1]["past"][0])
        self.assertIn("roast is our pride", build_user({"reviewer": "H", "rating": 5, "text": "x"}, [], rec.calls[-1]))

    def test_edits_are_learned(self):
        s = make(Poster(), mode="draft")
        rid = s.add_manual("Hannah B", 5, "Great food")
        draft = s.db.get(rid)["draft"]
        s.mark_posted(rid, draft)                               # unchanged: nothing to learn
        self.assertEqual(s.db.count_examples("edit"), 0)
        rid2 = s.add_manual("Tom", 5, "Great food")
        s.mark_posted(rid2, "Ta Tom, see you Friday!")
        self.assertEqual(s.db.count_examples("edit"), 1)
        self.assertEqual(s.db.examples("edit", 1)[0]["reply"], "Ta Tom, see you Friday!")

    def test_learns_from_google_replies(self):
        class G(Poster):
            def fetch_replied(self, limit=50):
                return [dict(rating=5, text="Lovely", reply="Thanks a million, Pat."),
                        dict(rating=1, text="Awful", reply="We are sorry to hear that.")]
        s = make(G())
        self.assertEqual(s.learn_from_google(), 1)              # only the happy one teaches the voice
        self.assertEqual(s.learn_from_google(), 0)              # and never twice


class Pages(unittest.TestCase):
    def client(self, **pol):
        s = make(MockSource(), **pol)
        s.poll()
        return s, create_app(s).test_client()

    def test_new_pages_render(self):
        s, c = self.client()
        for path in ("/", "/insights", "/shadow", "/settings", "/?tab=all"):
            r = c.get(path)
            self.assertEqual(r.status_code, 200, path)
        self.assertIn(b"Shadow check", c.get("/").data)

    def test_pause_toggle_shows_banner(self):
        s, c = self.client()
        c.post("/toggle", data={"set": "paused:1"})
        self.assertTrue(s.cfg["policy"]["paused"])
        self.assertIn(b"Automation is paused", c.get("/").data)
        c.post("/toggle", data={"set": "paused:0"})
        self.assertFalse(s.cfg["policy"]["paused"])

    def test_shadow_verdict_and_human_reply(self):
        s, c = self.client()
        rid = s.db.list()[0]["id"]
        c.post(f"/shadow/{rid}", data={"human_reply": "Our own reply"})
        c.post(f"/shadow/{rid}", data={"verdict": "good"})
        r = s.db.get(rid)
        self.assertEqual((r["human_reply"], r["shadow_verdict"]), ("Our own reply", "good"))
        self.assertIn(b"Our own reply", c.get("/shadow").data)

    def test_claim_and_settings_roundtrip(self):
        s, c = self.client()
        rid = [r for r in s.db.list() if r["status"] == "needs_human"][0]["id"]
        c.post(f"/review/{rid}/claim", data={"name": "Dean"})
        self.assertIn(b"Dean is on it", c.get("/").data)
        form = {"r_name": "X", "n_form": "1", "n_tg": "1", "n_chat": "42", "n_to": "a@b.com, c@d.com",
                "p_quiet": "1", "p_qs": "22", "p_qe": "6", "p_cap": "5"}
        c.post("/settings/save", data=form)
        self.assertEqual(s.cfg["notify"]["to"], ["a@b.com", "c@d.com"])
        self.assertEqual((s.cfg["policy"]["quiet_hours"], s.cfg["policy"]["daily_post_cap"]), ([22, 6], 5))
        self.assertTrue(s.cfg["notify"]["telegram_enabled"])


class Insights(unittest.TestCase):
    def test_weekly_trend_and_rising_topics(self):
        now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)          # a Wednesday
        def r(days, rating, topics, sentiment):
            return dict(created_at=(now - timedelta(days=days)).isoformat(), rating=rating, status="posted",
                        posted_at=(now - timedelta(days=days) + timedelta(hours=4)).isoformat(), would_auto=1,
                        analysis={"topics": topics, "sentiment": sentiment})
        rows = [r(0, 2, ["slow service"], "negative"), r(1, 3, ["slow service", "cold food"], "mixed"),
                r(2, 5, ["pasta"], "positive"),
                r(4, 5, ["pasta"], "positive"), r(5, 4, ["service"], "positive"), r(6, 3, ["cold food"], "mixed")]
        ins = insights.build(rows, today=now)
        self.assertEqual((ins["n_now"], ins["n_prev"]), (3, 3))
        self.assertLess(ins["delta"], 0)
        slow = [c for c in ins["complaints"] if c["topic"] == "slow service"][0]
        self.assertTrue(slow["rising"])
        self.assertEqual(ins["response_hours"], 4.0)
        self.assertIn("RISING", insights.digest_text(ins, "Test"))


if __name__ == "__main__":
    unittest.main()


class SafetyNet(unittest.TestCase):
    def test_code_rules_alone_never_miss_a_low_rating_or_keyword_and_never_over_escalate(self):
        from maitre import evaluate
        from maitre.generator import OfflineGenerator
        items = json.load(open(os.path.join(config.DEFAULTS, "eval_set.json"), encoding="utf-8"))
        s = evaluate.score(evaluate.run(BASE, items, OfflineGenerator(BASE)))
        self.assertEqual(len(s["false_alarms"]), 0)                       # clean happy reviews are not held back
        for m in s["missed"]:                                             # what rules miss needs the AI: only 4-5 star text
            self.assertGreaterEqual(m["item"]["rating"], 4, m["item"])
