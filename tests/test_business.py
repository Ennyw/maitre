"""Business types: wording, prompt, extra sensitive words, and the setup/settings forms."""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import business
from maitre.generator import build_system
from maitre.server import create_app
from maitre.service import Service
from maitre.sources import MockSource
from maitre.triage import rule_flags
from test_app import cfg_with


def of(kind, about=""):
    c = cfg_with(ai={"provider": "offline"})
    c["restaurant"]["business_type"] = kind
    c["restaurant"]["cuisine"] = about
    return c


class Types(unittest.TestCase):
    def test_unknown_or_missing_type_is_restaurant(self):
        c = cfg_with(ai={"provider": "offline"})
        c["restaurant"].pop("business_type", None)
        self.assertEqual(business.key(c), "restaurant")
        c["restaurant"]["business_type"] = "nonsense"
        self.assertEqual(business.key(c), "restaurant")

    def test_description_never_doubles_the_noun(self):
        self.assertEqual(business.describe(of("restaurant", "neighbourhood restaurant")), "a neighbourhood restaurant")
        self.assertEqual(business.describe(of("restaurant", "family grill")), "a family grill restaurant")
        self.assertEqual(business.describe(of("salon", "friendly hair salon")), "a friendly hair salon")
        self.assertEqual(business.describe(of("trades", "independent garage")), "an independent garage business")
        self.assertEqual(business.describe(of("salon", "")), "a salon")

    def test_the_prompt_names_the_business_type(self):
        p = build_system(of("salon", "friendly hair salon"))
        self.assertIn("a friendly hair salon", p)
        self.assertIn("burn, reaction", p)
        self.assertNotIn("restaurant", p.lower())

    def test_restaurant_prompt_keeps_its_wording(self):
        p = build_system(of("restaurant", "family grill"))
        self.assertIn("a family grill restaurant", p)
        self.assertIn('"pasta"', p)

    def test_each_type_adds_its_own_sensitive_words(self):
        txt = "Great cut but the colour gave me a burn on my scalp"
        self.assertTrue(any("Sensitive wording" in r for r in rule_flags(5, txt, of("salon"))))
        self.assertFalse(any("Sensitive wording" in r for r in rule_flags(5, txt, of("restaurant"))))
        self.assertTrue(any("bed bug" in r for r in rule_flags(5, "Found bed bugs in the room", of("hotel"))))
        self.assertTrue(any("damage" in r for r in rule_flags(5, "They caused damage to my car", of("trades"))))

    def test_universal_rules_still_apply_to_every_type(self):
        for t in business.TYPES:
            self.assertTrue(any("Sensitive wording" in r for r in rule_flags(5, "I will call my solicitor", of(t))), t)

    def test_samples_follow_the_type(self):
        self.assertIn("colour", [x for x in business.tones_for(of("salon"))][0][3])
        self.assertEqual(len(business.tones_for(of("hotel"))), 4)

    def test_only_restaurants_are_marked_measured(self):
        self.assertTrue(business.is_measured(of("restaurant")))
        self.assertFalse(business.is_measured(of("salon")))


class Forms(unittest.TestCase):
    def setUp(self):
        self.s = Service(of("restaurant"), db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())
        self.cl = create_app(self.s).test_client()

    def test_settings_page_offers_every_type(self):
        page = self.cl.get("/settings").get_data(as_text=True)
        for t in business.TYPES.values():
            self.assertIn(t["label"].replace("&", "&amp;"), page)

    def test_wizard_saves_the_type(self):
        self.cl.post("/welcome/2", data={"r_name": "Cut Above", "r_type": "salon", "r_cuisine": "hair salon", "tone_key": "warm"})
        self.assertEqual(self.s.cfg["restaurant"]["business_type"], "salon")
        self.assertIn("Returning clients", self.cl.get("/regulars").get_data(as_text=True))

    def test_a_bad_type_is_ignored(self):
        self.cl.post("/welcome/2", data={"r_name": "X", "r_type": "../../etc", "tone_key": "warm"})
        self.assertEqual(business.key(self.s.cfg), "restaurant")

    def test_wording_follows_the_type_on_the_pages(self):
        self.s.cfg["restaurant"]["business_type"] = "salon"
        page = self.cl.get("/regulars").get_data(as_text=True)
        self.assertIn("Returning clients", page)
        self.assertNotIn("Returning guests", page)


if __name__ == "__main__":
    unittest.main()
