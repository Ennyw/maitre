"""Reputation rate limits, region choice, recorded fixtures, and the review sites' reply rules."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import fixtures
from maitre.settings_form import apply_form
from maitre.sources import ReputationSource
from maitre.triage import decide, policy_problems, validate_reply
from test_reputation import Fake, Resp, review, source
from test_trust import cfg

FIXTURES = Path(__file__).parent / "fixtures" / "reputation"


class Limited(Resp):
    def __init__(self, retry_after=None):
        super().__init__({}, 429)
        self.headers = {"Retry-After": retry_after} if retry_after is not None else {}


class Sequence:
    """requests.request stand-in: returns the given responses in order, then repeats the last."""
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def __call__(self, method, url, **kw):
        self.calls.append((method, url))
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


class RateLimits(unittest.TestCase):
    def setUp(self):
        self.waits = []
        p = mock.patch.object(ReputationSource, "_sleep", staticmethod(self.waits.append))
        p.start()
        self.addCleanup(p.stop)

    def test_polling_waits_as_asked_and_carries_on(self):
        seq = Sequence(Limited("7"), Resp({"reviews": [review(1)], "paging": {}}))
        with mock.patch("requests.request", seq):
            got = source().fetch_unreplied()
        self.assertEqual([r["source_id"] for r in got], ["T-1"])
        self.assertEqual(self.waits, [7])

    def test_without_retry_after_it_backs_off_then_gives_up(self):
        seq = Sequence(Limited())
        with mock.patch("requests.request", seq):
            with self.assertRaises(RuntimeError):
                source().fetch_unreplied()
        self.assertEqual(self.waits, [5, 15, 45])
        self.assertEqual(len(seq.calls), 4)

    def test_a_long_retry_after_is_capped(self):
        seq = Sequence(Limited("3600"), Resp({"reviews": [], "paging": {}}))
        with mock.patch("requests.request", seq):
            source().fetch_unreplied()
        self.assertEqual(self.waits, [ReputationSource.MAX_WAIT])

    def test_retry_after_as_a_date(self):
        seq = Sequence(Limited("Wed, 21 Oct 2015 07:28:00 GMT"), Resp({"reviews": [], "paging": {}}))
        with mock.patch("requests.request", seq):
            source().fetch_unreplied()
        self.assertEqual(self.waits, [1])          # a date in the past still waits a moment, never negative

    def test_posting_retries_a_rate_limited_post_once_it_is_allowed(self):
        seq = Sequence(Limited("2"), Resp({"ok": True}))
        with mock.patch("requests.request", seq):
            source().post_reply("T-1", "Thank you")
        self.assertEqual([m for m, _ in seq.calls], ["POST", "POST"])
        self.assertEqual(self.waits, [2])

    def test_connection_test_reports_429_without_waiting(self):
        with mock.patch("requests.request", Sequence(Limited("30"))):
            ok, msg = source().test()
        self.assertFalse(ok)
        self.assertIn("429", msg)
        self.assertEqual(self.waits, [])


class Region(unittest.TestCase):
    def test_region_picks_the_address_and_an_override_wins(self):
        self.assertEqual(source().base, "https://api.reputation.com/v3")
        self.assertEqual(source(region="eu").base, "https://api-eu.reputation.com/v3")
        self.assertEqual(source(region="eu", base_url="https://custom.example/v3/").base, "https://custom.example/v3")

    def test_settings_form_saves_region_and_only_an_https_override(self):
        c = cfg()
        apply_form(c, {"r_name": "X", "rp_form": "1", "rp_region": "eu", "rp_base": "http://insecure.example"})
        self.assertEqual(c["source"]["reputation"]["region"], "eu")
        self.assertEqual(c["source"]["reputation"]["base_url"], "")
        apply_form(c, {"r_name": "X", "rp_form": "1", "rp_region": "mars", "rp_base": "https://api.example/v3/"})
        self.assertEqual(c["source"]["reputation"]["region"], "us")
        self.assertEqual(c["source"]["reputation"]["base_url"], "https://api.example/v3")


class ReplyRules(unittest.TestCase):
    def setUp(self):
        self.c = cfg()
        self.c["restaurant"]["contact_for_complaints"] = "hello@venue.com or 020 7946 0000"

    def problems(self, text, platform=""):
        return policy_problems(text, self.c, platform)

    def test_contact_details_are_held(self):
        self.assertTrue(self.problems("Call me on 07700 900123 any time"))
        self.assertTrue(self.problems("Email the chef at chef.private@gmail.com"))

    def test_the_venues_own_contact_is_fine_except_on_tripadvisor(self):
        self.assertEqual(self.problems("Please email hello@venue.com or ring 020 7946 0000"), [])
        self.assertTrue(self.problems("Please email hello@venue.com", "TRIPADVISOR"))

    def test_offers_are_held(self):
        for text in ("Your next drink is on us!", "Enjoy a free dessert next time", "Take 10% off your next visit",
                     "Here is a voucher for your trouble", "We'd love to offer a complimentary starter"):
            self.assertTrue(self.problems(text), text)

    def test_ordinary_replies_pass(self):
        for text in ("Thanks for taking a chance on us", "We have gluten free options, so feel free to ask",
                     "We opened in 2019 and seat 120 guests", "See you again soon"):
            self.assertEqual(self.problems(text), [], text)

    def test_the_rules_hold_even_with_an_empty_blocked_list(self):
        self.c["policy"]["blocked_in_reply"] = []
        self.assertTrue(validate_reply("Your next coffee is on us", self.c))

    def test_triage_sends_such_a_draft_to_a_person(self):
        rv = {"rating": 5, "text": "Wonderful evening, thank you all so much for looking after us", "platform": "Google"}
        analysis = {"risk": "none", "sentiment": "positive", "language": "en"}
        held, reasons = decide(rv, analysis, "Thank you! Your next dessert is on us.", self.c)
        self.assertTrue(held)
        self.assertTrue(any("offers" in r for r in reasons))


class Fixtures(unittest.TestCase):
    def test_scrub_removes_text_and_keeps_shape(self):
        raw = {"reviews": [{"id": "R-9", "sourceID": "GOOGLE_PLACES", "date": "2026-12-01T10:00:00Z", "rating": 2,
                            "reviewer": {"name": "JANE DOE", "email": "jane@example.com"},
                            "comment": "Ring me on 07700 900123", "published": True, "phone": "07700900123",
                            "profileUrl": "https://maps.google.com/x"}],
               "paging": {"next": "https://api.reputation.com/v3/reviews3?offset=abc123&locationID=9"}}
        out = fixtures.scrub(raw)
        flat = json.dumps(out)
        for secret in ("JANE", "jane@", "07700", "maps.google", "Ring me"):
            self.assertNotIn(secret, flat)
        rv = out["reviews"][0]
        self.assertEqual((rv["id"], rv["sourceID"], rv["date"], rv["rating"], rv["published"]),
                         ("R-9", "GOOGLE_PLACES", "2026-12-01T10:00:00Z", 2, True))
        self.assertIn("offset=abc123", out["paging"]["next"])
        self.assertNotIn("reputation.com", out["paging"]["next"])

    def test_recording_is_off_unless_asked_and_saves_only_gets(self):
        resp = Resp({"reviews": [review(1, text="Private words")], "paging": {}})
        with mock.patch.dict(os.environ, {"MAITRE_RECORD_FIXTURES": ""}):
            self.assertIsNone(fixtures.record("reputation", "GET", "/reviews3", {}, resp))
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"MAITRE_RECORD_FIXTURES": d}):
            self.assertIsNone(fixtures.record("reputation", "POST", "/reviews3/T-1/respond", {}, resp))
            with mock.patch("requests.request", Fake([[review(1, text="Private words")]])):
                source().fetch_unreplied()
            files = list(Path(d, "reputation").glob("*.json"))
            self.assertEqual(len(files), 1)
            text = files[0].read_text()
            self.assertNotIn("Private words", text)
            self.assertNotIn("secret-key", text)
            self.assertNotIn("Guest 1", text)


class Contract(unittest.TestCase):
    """Every saved /reviews3 response, recorded or hand-written, must still parse into reviews Maitre can use."""
    def test_saved_responses_parse(self):
        files = sorted(FIXTURES.glob("get_reviews3*.json"))
        self.assertTrue(files)
        for f in files:
            doc = json.loads(f.read_text(encoding="utf-8"))
            body = doc["body"]
            with self.subTest(fixture=f.name), mock.patch("requests.request", return_value=Resp(body)):
                got = source().fetch_unreplied()
                expected = [r for r in body.get("reviews", []) if not r.get("hasResponses")
                            and r.get("published") is not False and r.get("canRespond") is not False
                            and (r.get("rating") is not None or r.get("normalizedRating") is not None)]
                self.assertEqual(len(got), len(expected))
                for r in got:
                    self.assertTrue(r["source_id"])
                    self.assertIn(r["rating"], range(0, 6))
                    self.assertIsInstance(r["text"], str)
                    self.assertTrue(r["platform"])


if __name__ == "__main__":
    unittest.main()
