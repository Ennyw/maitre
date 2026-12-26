import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from maitre import config, poster
from maitre.server import create_app
from maitre.service import Service
from maitre.terms import TERMS_VERSION


def row(text, rating=5, i=1, **kw):
    return {"id": i, "reviewer": "Hannah Price", "rating": rating, "text": text, "status": "posted", "reasons": [],
            "created_at": "2026-12-20T19:00:00+00:00", **kw}


class Choosing(unittest.TestCase):
    def test_picks_the_line_that_stands_on_its_own(self):
        c = poster.candidates([row("Had the lamb. It fell off the bone. Our waiter Tom was brilliant!")])[0]
        self.assertEqual([x["text"] for x in c["lines"] if x["on"]], ["Our waiter Tom was brilliant!"])

    def test_every_word_is_the_guests_own(self):
        text = "Best roast in town…  Generous portions, and £12.50 well spent! Go."
        self.assertEqual(" ".join(poster.sentences(text)), " ".join(text.split()))

    def test_leaves_out_what_should_not_be_on_a_wall(self):
        for r in (row("Lovely food.", rating=2), row("Food was fine."), row("", rating=5), row("Perfect.", rating=5),
                  row("Great food but slow service."), row("Amazing pizza, do you deliver?"),
                  row("Amazing night out.", status="needs_human", reasons=["mentions an allergy"]),
                  row("Amazing night out.", urgent=1)):
            self.assertEqual(poster.candidates([r]), [], r["text"])

    def test_a_grumble_in_another_sentence_is_never_the_chosen_line(self):
        c = poster.candidates([row("Great pies and a wonderful fire. Parking was a shame, best avoided.", rating=4)])[0]
        self.assertEqual([x["on"] for x in c["lines"]], [True, False])

    def test_surnames_stay_off_the_poster(self):
        c = poster.candidates([row("A proper hidden gem.")])[0]
        self.assertEqual((c["first"], c["initial"]), ("Hannah", "H."))
        self.assertNotIn("Price", json.dumps(c))
        for n in ("Anonymous", "", None, "A Google user", "J"):
            self.assertEqual(poster.first_name(n), "")

    def test_best_first(self):
        c = poster.candidates([row("Great pies here today.", i=1), row("Best and most perfect meal ever!", i=2)])
        self.assertEqual([x["id"] for x in c], [2, 1])


class Page(unittest.TestCase):
    def setUp(self):
        c = config.load(os.path.join(os.path.dirname(__file__), "..", "maitre", "defaults", "config.example.json"))
        c.update(onboarded=True, terms_accepted={"version": TERMS_VERSION}, require_account=False)
        c["ai"]["provider"] = "offline"
        self.svc = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.web = create_app(self.svc).test_client()

    def test_empty_then_with_a_review(self):
        self.assertIn(b"No review to show off yet", self.web.get("/posters").data)
        self.svc.db.insert(source_id="x", reviewer="Hannah </script>Price", rating=5, text="Best roast in town. </script><b>Lovely</b>!",
                                created_at="2026-12-20T19:00:00+00:00", status="posted")
        page = self.web.get("/posters").get_data(as_text=True)
        self.assertIn("Best roast in town.", page)
        self.assertNotIn("</script><b>", page)          # a review can't break out of the page's script
        self.assertIn('href="/posters?id=', self.web.get("/?tab=all").get_data(as_text=True))
        self.assertIn("have a line that works", self.web.get("/posters?id=999").get_data(as_text=True).replace("&#39;", "'"))

    def test_fonts_come_from_this_pc(self):
        for n in ("bold", "menu", "chalk", "ticket"):
            r = self.web.get(f"/static-font/{n}.woff2")
            self.assertEqual((r.status_code, r.data[:4]), (200, b"wOF2"))
        self.assertEqual(self.web.get("/static-font/..%2fconfig.woff2").status_code, 404)
        self.assertNotIn("https://", self.web.get("/posters").get_data(as_text=True).split("<h2>Posters")[1])


if __name__ == "__main__":
    unittest.main()
