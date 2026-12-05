"""A local account: created on first use, needed to sign in, password only ever stored as a hash."""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import account
from maitre.server import create_app
from maitre.service import Service
from maitre.sources import MockSource
from test_app import cfg_with

GOOD = {"name": "Alex Smith", "email": "alex@example.com", "password": "correct horse", "confirm": "correct horse"}


def client(accepted=True):
    if account.path().exists():
        account.path().unlink()
    account.reset_lockout()
    c = cfg_with(); c["require_account"] = True
    if not accepted:
        c.pop("terms_accepted", None)
    s = Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())
    return s, create_app(s).test_client()


class T(unittest.TestCase):
    def test_first_use_sends_you_to_create_an_account(self):
        _, cl = client()
        self.assertEqual(cl.get("/").headers["Location"], "/account/create")
        self.assertEqual(cl.get("/account/create").status_code, 200)

    def test_creating_an_account_signs_you_in_and_hashes_the_password(self):
        _, cl = client()
        r = cl.post("/account/create", data=GOOD)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(cl.get("/settings").status_code, 200)
        raw = account.path().read_text()
        self.assertNotIn("correct horse", raw)
        self.assertIn("alex@example.com", raw)

    def test_bad_details_are_refused_with_a_reason(self):
        _, cl = client()
        for bad, word in (({**GOOD, "password": "short", "confirm": "short"}, "at least"),
                          ({**GOOD, "confirm": "different pass"}, "match"),
                          ({**GOOD, "name": ""}, "name"),
                          ({**GOOD, "email": "nope"}, "email")):
            r = cl.post("/account/create", data=bad)
            self.assertEqual(r.status_code, 200)
            self.assertIn(word, r.get_data(as_text=True))
        self.assertFalse(account.exists())

    def test_stay_signed_in_sets_a_lasting_cookie_and_leaving_it_unticked_does_not(self):
        def cookie(res):
            return [h for h in res.headers.getlist("Set-Cookie") if h.startswith("session=")][0]
        _, cl = client()
        self.assertIn("Expires=", cookie(cl.post("/account/create", data={**GOOD, "stay": "1"})))
        cl.post("/account/logout")
        self.assertNotIn("Expires=", cookie(cl.post("/account/login", data={"password": "correct horse"})))
        cl.post("/account/logout")
        self.assertIn("Expires=", cookie(cl.post("/account/login", data={"password": "correct horse", "stay": "1"})))

    def test_a_lasting_sign_in_survives_a_restart(self):
        s, cl = client()
        cl.post("/account/create", data={**GOOD, "stay": "1"})
        again = create_app(s).test_client()                       # a new process reads the secret back from account.json
        again.set_cookie("session", cl.get_cookie("session").value)
        self.assertEqual(again.get("/settings").status_code, 200)

    def test_you_must_sign_in_after_signing_out(self):
        _, cl = client()
        cl.post("/account/create", data=GOOD)
        cl.post("/account/logout")
        self.assertEqual(cl.get("/settings").headers["Location"], "/account/login")
        self.assertIn("not right", cl.post("/account/login", data={"password": "wrong wrong"}).get_data(as_text=True))
        self.assertEqual(cl.get("/settings").status_code, 302)
        self.assertEqual(cl.post("/account/login", data={"password": "correct horse"}).status_code, 302)
        self.assertEqual(cl.get("/settings").status_code, 200)

    def test_forgotten_password_can_be_reset_to_a_new_account(self):
        _, cl = client()
        cl.post("/account/create", data=GOOD)
        cl.post("/account/logout")
        cl.post("/account/reset", data={"confirm": "nope"})
        self.assertTrue(account.exists())
        r = cl.post("/account/reset", data={"confirm": "reset"})
        self.assertEqual(r.headers["Location"], "/account/create")
        self.assertFalse(account.exists())
        self.assertEqual(cl.get("/account/create").status_code, 200)

    def test_too_many_wrong_passwords_pauses_sign_in(self):
        _, cl = client()
        cl.post("/account/create", data=GOOD)
        cl.post("/account/logout")
        for _ in range(5):
            cl.post("/account/login", data={"password": "nope nope"})
        r = cl.post("/account/login", data={"password": "correct horse"})
        self.assertIn("Too many", r.get_data(as_text=True))
        self.assertEqual(cl.get("/settings").status_code, 302)

    def test_change_password(self):
        _, cl = client()
        cl.post("/account/create", data=GOOD)
        cl.post("/account/password", data={"old": "bad bad bad", "password": "new password1", "confirm": "new password1"})
        self.assertTrue(account.check("correct horse"))
        cl.post("/account/password", data={"old": "correct horse", "password": "new password1", "confirm": "new password1"})
        self.assertFalse(account.check("correct horse"))
        self.assertTrue(account.check("new password1"))

    def test_terms_still_come_first_and_the_account_pages_stay_reachable(self):
        _, cl = client(accepted=False)
        self.assertEqual(cl.get("/").headers["Location"], "/terms")
        _, cl = client()
        self.assertEqual(cl.get("/account/login").status_code, 302)            # no account yet: go and make one
        self.assertEqual(cl.get("/account/create").status_code, 200)

    def test_a_fresh_install_goes_terms_then_account_then_setup(self):
        s, cl = client(accepted=False)
        s.cfg["onboarded"] = False
        self.assertEqual(cl.get("/").headers["Location"], "/terms")
        cl.post("/terms/accept", data={"who": "Alex Smith", "agree": "1"})
        self.assertEqual(cl.get("/").headers["Location"], "/account/create")
        self.assertEqual(cl.get("/account/create").status_code, 200)         # no redirect loop with the setup guide
        cl.post("/account/create", data=GOOD)
        self.assertEqual(cl.get("/").headers["Location"], "/welcome/1")


if __name__ == "__main__":
    unittest.main()
