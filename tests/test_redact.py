"""Names, emails and phone numbers stay out of what an internet AI sees, and come back in the draft."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import redact
from maitre.generator import build_system, build_user
from maitre.service import Service
from test_trust import cfg


class Spy:
    """Records exactly what would be sent to the AI and answers with placeholders, as a model would."""
    def __init__(self):
        self.sent = []

    def generate(self, rv, recent, examples=None):
        self.sent.append(json.dumps([build_user(rv, recent, examples), rv]))
        return ({"sentiment": "positive", "topics": ["[STAFF_1]"], "risk": "none", "risk_reasons": [], "needs_human": False,
                 "contains_question": False, "language": "en"},
                "So glad you enjoyed it, [GUEST]. We'll pass your thanks on to [ STAFF_1 ]. [NAME] See you soon.")


REVIEW = dict(reviewer="Hannah Marsh", rating=5,
              text="Priya looked after us brilliantly. Hannah Marsh here, call me on 07700 900123 or hannah.m@example.com. Booked for 12-01-2026.")


class Redaction(unittest.TestCase):
    def make(self, **ai):
        c = cfg(mode="draft")
        c["ai"].update({"provider": "gemini", "hide_names": ["Priya"], **ai})
        spy = Spy()
        s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), generator=spy)
        s.db.insert(source_id="old", reviewer="Oliver Grant", rating=5, text="Great", created_at="2026-11-01T00:00:00+00:00",
                    status="posted", final_reply="Thanks Oliver, lovely to see you again.")
        return s, spy

    def test_nothing_personal_reaches_the_ai(self):
        s, spy = self.make()
        analysis, reply = s._generate(dict(REVIEW))
        sent = spy.sent[0]
        for secret in ("Hannah", "Marsh", "Priya", "07700", "example.com", "Oliver"):
            self.assertNotIn(secret, sent, secret)
        self.assertIn("[GUEST]", sent)
        self.assertIn("12-01-2026", sent)                       # a date is not a phone number
        self.assertEqual(reply, "So glad you enjoyed it, Hannah. We'll pass your thanks on to Priya. See you soon.")
        self.assertEqual(analysis["topics"], ["Priya"])

    def test_the_ai_is_told_about_placeholders(self):
        c = cfg(); c["ai"]["provider"] = "gemini"
        self.assertIn("[GUEST]", build_system(c))
        c["ai"]["redact"] = False
        self.assertNotIn("[GUEST]", build_system(c))

    def test_off_switch_and_local_models_send_the_review_as_is(self):
        for ai in ({"redact": False}, {"provider": "local"}):
            s, spy = self.make(**ai)
            s._generate(dict(REVIEW))
            self.assertIn("Hannah", spy.sent[0])

    def test_restore_handles_odd_spacing_and_unknown_tokens(self):
        r = redact.Redactor(["Sam Lee"])
        rv = r.review({"reviewer": "A Google User", "text": "Sam Lee was great"})
        self.assertEqual(rv["text"], "[STAFF_1] was great")
        self.assertEqual(rv["first_name"], "")
        self.assertEqual(r.restore("Thanks [guest], [Staff_1] says hi [PHONE_9]."), "Thanks, Sam Lee says hi.")

    def test_settings_form(self):
        from maitre.settings_form import apply_form
        c = cfg()
        apply_form(c, {"ai_redact_shown": "1", "ai_hide_names": "Priya\nTom Reed\n"})
        self.assertFalse(c["ai"]["redact"])
        self.assertEqual(c["ai"]["hide_names"], ["Priya", "Tom Reed"])
        apply_form(c, {"r_name": "X"})                          # another section's save leaves them alone
        self.assertFalse(c["ai"]["redact"])


if __name__ == "__main__":
    unittest.main()
