"""Alerts can leave the reviewer's name and words out, and the Settings switch saves that choice."""
import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import notify
from maitre.settings_form import apply_form
from test_app import cfg_with

REVIEW = {"reviewer": "Tom Evans", "rating": 1, "text": "My wife was ill all night after eating here."}


def sent(detail):
    c = cfg_with(); c["notify"]["alert_detail"] = detail
    with mock.patch.object(notify, "send_alert", return_value=["slack"]) as s:
        notify.notify_human(c, REVIEW, ["Sensitive wording: ill"], urgent=True)
    return s.call_args[0][1] + "\n" + s.call_args[0][2]


class T(unittest.TestCase):
    def test_full_alerts_carry_the_review(self):
        text = sent("full")
        self.assertIn("Tom Evans", text)
        self.assertIn("ill all night", text)

    def test_summary_alerts_keep_the_review_on_this_computer(self):
        text = sent("summary")
        self.assertNotIn("Tom", text)
        self.assertNotIn("ill all night", text)
        self.assertIn("1 star review", text)
        self.assertIn("Sensitive wording: ill", text)
        self.assertIn("URGENT", text)

    def test_settings_switch(self):
        c = cfg_with()
        apply_form(c, {"n_form": "1"})
        self.assertEqual(c["notify"]["alert_detail"], "summary")
        apply_form(c, {"n_form": "1", "n_detail": "1"})
        self.assertEqual(c["notify"]["alert_detail"], "full")


if __name__ == "__main__":
    unittest.main()
