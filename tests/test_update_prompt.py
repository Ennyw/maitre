"""The sidebar offers a new version straight away and installs it only when the button is pressed."""
import os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import updater
from maitre.server import create_app
from maitre.service import Service
from maitre.sources import MockSource
from test_app import cfg_with

REL = dict(version="9.9.9", url="https://example.invalid/x.exe", size=1, sha256="ab", published=None)


def client():
    s = Service(cfg_with(), db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())
    return create_app(s).test_client()


class T(unittest.TestCase):
    def setUp(self):
        self.p = [mock.patch.object(updater, "is_packaged", return_value=True), mock.patch.object(updater, "check_soon")]
        for p in self.p: p.start()
        updater.STATE["release"] = REL

    def tearDown(self):
        for p in self.p: p.stop()
        updater.STATE["release"] = None

    def test_the_sidebar_offers_the_new_version(self):
        page = client().get("/").get_data(as_text=True)
        self.assertIn("Version 9.9.9 is ready", page)
        self.assertIn("Update now", page)

    def test_nothing_is_shown_when_up_to_date_or_not_the_windows_app(self):
        updater.STATE["release"] = None
        self.assertNotIn("Update now", client().get("/").get_data(as_text=True))
        updater.STATE["release"] = REL
        with mock.patch.object(updater, "is_packaged", return_value=False):
            self.assertNotIn("Update now", client().get("/").get_data(as_text=True))

    def test_pressing_the_button_downloads_verifies_and_runs_the_installer(self):
        with mock.patch.object(updater, "download", return_value="C:/x.exe") as d, mock.patch.object(updater, "apply") as a:
            r = client().post("/update/install")
        d.assert_called_once_with(REL)
        a.assert_called_once_with("C:/x.exe")
        self.assertIn("Updating", r.headers["Location"])

    def test_a_failed_download_installs_nothing(self):
        with mock.patch.object(updater, "download", side_effect=ValueError("bad checksum")), mock.patch.object(updater, "apply") as a:
            r = client().post("/update/install")
        a.assert_not_called()
        self.assertIn("Couldn", r.headers["Location"])


if __name__ == "__main__":
    unittest.main()
