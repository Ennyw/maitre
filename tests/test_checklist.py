"""The setup checklist can be tucked away but never disappears while steps are still undone."""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre.server import create_app
from maitre.service import Service
from maitre.sources import MockSource
from test_app import cfg_with


def client():
    s = Service(cfg_with(), db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())
    return s, create_app(s).test_client()


class T(unittest.TestCase):
    def test_hiding_leaves_a_slim_reminder_with_the_next_step(self):
        s, cl = client()
        full = cl.get("/").get_data(as_text=True)
        self.assertIn("Finish setting up", full)
        cl.post("/checklist/hide")
        slim = cl.get("/").get_data(as_text=True)
        self.assertIn("setup step", slim)
        self.assertIn("Show steps", slim)
        self.assertNotIn("<ol>", slim.split("Finish setting up")[1][:400])

    def test_show_steps_brings_the_full_list_back(self):
        s, cl = client()
        cl.post("/checklist/hide")
        cl.post("/checklist/show")
        self.assertNotIn("Show steps", cl.get("/").get_data(as_text=True))
        self.assertFalse(s.cfg.get("checklist_dismissed"))

    def test_settings_opens_on_tiles_and_every_section_is_reachable(self):
        _, cl = client()
        page = cl.get("/settings").get_data(as_text=True)
        for sec in ("restaurant", "ai", "connections", "reviews", "alerts", "voice", "appearance", "safety", "limits", "reputation", "updates"):
            self.assertIn(f'data-go="{sec}"', page)
            self.assertIn(f'data-sec="{sec}"', page)

    def test_settings_can_bring_it_back(self):
        _, cl = client()
        self.assertIn("Show the setup checklist", cl.get("/settings").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
