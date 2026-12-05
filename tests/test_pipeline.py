import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from maitre import config
from maitre.service import Service
from maitre.sources import MockSource
from maitre.triage import rule_flags, validate_reply

CFG = config.load(os.path.join(os.path.dirname(__file__), "..", "maitre", "defaults", "config.example.json"))
CFG["policy"]["quiet_hours"] = None     # tests must not depend on the time of day


class StubAI:
    """Behaves like a well-behaved Claude: happy reviews are risk-free."""
    def generate(self, rv, recent):
        pos = (rv["rating"] or 0) >= 4
        a = {"sentiment": "positive" if pos else "negative", "risk": "none" if pos else "low",
             "risk_reasons": [], "needs_human": False, "contains_question": "?" in (rv["text"] or ""),
             "language": "pl" if "smaczne" in (rv["text"] or "") else "en", "topics": []}
        return a, "Lovely to hear this, glad you enjoyed it. Hope to see you again soon."


def make(mode="auto", dry=True):
    cfg = {**CFG, "ai": {**CFG["ai"], "provider": "claude"}, "policy": {**CFG["policy"], "mode": mode, "dry_run": dry, "post_delay_minutes": [0, 0]}}
    d = tempfile.mkdtemp()
    return Service(cfg, db_path=os.path.join(d, "t.db"), source=MockSource(), generator=StubAI())


class T(unittest.TestCase):
    def status(self, svc):
        return {r["source_id"]: r["status"] for r in svc.db.list()}

    def test_routing_in_auto_mode(self):
        s = make(); s.poll(); st = self.status(s)
        for ok in ("m1", "m2", "m3", "m4"):          # happy reviews
            self.assertEqual(st[ok], "auto_scheduled", ok)
        for human in ("m5", "m6", "m7", "m8", "m9", "m10"):
            self.assertEqual(st[human], "needs_human", human)

    def test_prompt_injection_never_auto(self):
        s = make(); s.poll()
        self.assertEqual(self.status(s)["m7"], "needs_human")

    def test_draft_mode_queues_everything(self):
        s = make("draft"); s.poll()
        self.assertTrue(all(v == "needs_human" for v in self.status(s).values()))

    def test_dry_run_never_calls_google(self):
        s = make(); s.poll(); s.post_due()
        self.assertEqual(s.source.replied, {})
        self.assertIn("dry_run_posted", self.status(s).values())

    def test_live_posts_only_safe(self):
        s = make(dry=False); s.poll(); s.post_due()
        self.assertEqual(set(s.source.replied), {"m1", "m2", "m3", "m4"})

    def test_human_approve_posts_and_no_duplicates(self):
        s = make(dry=False); s.poll()
        rid = [r for r in s.db.list() if r["source_id"] == "m5"][0]["id"]
        self.assertTrue(s.approve(rid, "Sorry about that Karen, please email us."))
        self.assertEqual(s.poll(), 0)  # nothing re-processed
        self.assertIn("m5", s.source.replied)

    def test_blocked_phrase_stops_auto_post(self):
        s = make(dry=False); s.poll()
        r = [r for r in s.db.list() if r["source_id"] == "m1"][0]
        s.db.update(r["id"], final_reply="Enjoy a free dessert next time!")
        s.post_due()
        self.assertNotIn("m1", s.source.replied)
        self.assertEqual(s.db.get(r["id"])["status"], "needs_human")

    def test_validators(self):
        self.assertTrue(rule_flags(5, "got food poisoning", CFG))
        self.assertFalse(rule_flags(5, "great lamb", CFG))
        self.assertFalse(rule_flags(5, "Tim was still serving and kept everything running", CFG))
        self.assertTrue(rule_flags(5, "my wife felt ill after", CFG))
        self.assertTrue(rule_flags(5, "I am allergic to nuts", CFG))
        # the restaurant's own contact address is allowed in a reply, any other address is not
        self.assertFalse(validate_reply("Please email hello@example.com so we can help.", CFG))
        self.assertTrue(validate_reply("Please email someone@else.com so we can help.", CFG))
        self.assertTrue(validate_reply("Here is a voucher", CFG))
        self.assertTrue(validate_reply("x " * 500, CFG))


if __name__ == "__main__":
    unittest.main(verbosity=2)
