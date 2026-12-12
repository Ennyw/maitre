"""On a server (listening beyond this computer) the password reset is off, and Google sign-in keeps its https check."""
import os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import account, google_auth
from maitre.server import create_app
from maitre.service import Service
from maitre.sources import MockSource
from test_app import cfg_with
from test_account import GOOD


def app_client():
    c = cfg_with(); c["require_account"] = True
    s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())
    return create_app(s).test_client()


class T(unittest.TestCase):
    def setUp(self):
        if account.path().exists():
            account.path().unlink()
        account.create(GOOD["name"], GOOD["email"], GOOD["password"], GOOD["confirm"])

    def test_reset_works_on_this_computer(self):
        cl = app_client()
        r = cl.post("/account/reset", data={"confirm": "RESET"}, headers={"Host": "127.0.0.1:8080"})
        self.assertEqual(r.headers["Location"], "/account/create")
        self.assertFalse(account.exists())

    def test_reset_is_off_on_a_server(self):
        with mock.patch.dict(os.environ, {"MAITRE_HOST": "0.0.0.0"}):
            cl = app_client()
            r = cl.post("/account/reset", data={"confirm": "RESET"}, headers={"Host": "reviews.example.com"})
            self.assertIn("switched+off", r.headers["Location"])
            self.assertTrue(account.exists())
            page = cl.get(r.headers["Location"], headers={"Host": "reviews.example.com"}).get_data(as_text=True)
            self.assertIn("switched off on a server", page)

    def test_plain_http_sign_in_only_for_this_computer(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            google_auth._allow_http_if_local("http://127.0.0.1:8080/google/callback")
            self.assertEqual(os.environ.get("OAUTHLIB_INSECURE_TRANSPORT"), "1")
            google_auth._allow_http_if_local("https://reviews.example.com/google/callback")
            self.assertIsNone(os.environ.get("OAUTHLIB_INSECURE_TRANSPORT"))

    def test_behind_a_proxy_the_https_address_is_used(self):
        from flask import request
        with mock.patch.dict(os.environ, {"MAITRE_BEHIND_PROXY": "1", "MAITRE_HOST": "0.0.0.0"}):
            s = Service(cfg_with(), db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())
            app = create_app(s)
            app.add_url_rule("/_where", "where", lambda: request.url)
            r = app.test_client().get("/_where", headers={"Host": "internal:8080", "X-Forwarded-Proto": "https",
                                                          "X-Forwarded-Host": "reviews.example.com"})
            self.assertEqual(r.get_data(as_text=True), "https://reviews.example.com/_where")


if __name__ == "__main__":
    unittest.main()
