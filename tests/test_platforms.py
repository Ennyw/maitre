"""Reviews know which site they came from (TripAdvisor, Google, ...) and say so to the AI and on the card."""
import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import importer, platforms
from maitre.generator import build_user
from test_reputation import Fake, review, source


class T(unittest.TestCase):
    def test_names_are_tidied(self):
        for raw, want in (("TRIPADVISOR", "TripAdvisor"), ("Trip Advisor", "TripAdvisor"), ("tripadvisor.co.uk", "TripAdvisor"),
                          ("GOOGLE_PLACES", "Google"), ("facebook", "Facebook"), ("OPENTABLE", "OpenTable"),
                          ("", ""), (None, ""), ("SOME_NEW_SITE", "Some New Site")):
            self.assertEqual(platforms.clean(raw), want, raw)

    def test_csv_site_column_is_kept(self):
        raw = b"Site,Reviewer,Rating,Review,Date\nTripAdvisor,Ann,5,Lovely,2026-12-01\nGoogle,Bob,4,Nice,2026-12-02\n"
        headers, rows = importer.read_table(raw)
        got = importer.normalise(rows, importer.map_columns(headers))
        self.assertEqual({r["reviewer"]: r["platform"] for r in got}, {"Ann": "TripAdvisor", "Bob": "Google"})

    def test_csv_without_a_site_column_has_no_platform(self):
        raw = b"Reviewer,Rating,Review,Date\nAnn,5,Lovely,2026-12-01\n"
        headers, rows = importer.read_table(raw)
        self.assertEqual(importer.normalise(rows, importer.map_columns(headers))[0]["platform"], "")

    def test_reputation_reviews_carry_their_site(self):
        fake = Fake([[review(1, sourceID="TRIPADVISOR"), review(2)]])
        with mock.patch("requests.request", fake):
            got = source(source_ids="").fetch_unreplied()
        self.assertEqual([r["platform"] for r in got], ["TripAdvisor", "Google"])

    def test_the_ai_is_told_where_the_review_was_left(self):
        base = dict(reviewer="Ann Lee", rating=5, text="Lovely")
        self.assertIn("Left on: TripAdvisor", build_user({**base, "platform": "TripAdvisor"}, []))
        self.assertNotIn("Left on", build_user(base, []))


if __name__ == "__main__":
    unittest.main()
