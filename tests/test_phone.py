"""Phone access: only paired phones, only the phone pages, and nothing a stolen phone.json can unlock."""
import json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import phone
from maitre.server import create_app
from maitre.service import Service
from maitre.sources import ManualSource
from test_app import cfg_with

HOST = "my-pc.tail1234.ts.net"
PH = {"base_url": f"https://{HOST}", "headers": {"X-Forwarded-Proto": "https"}}


class T(unittest.TestCase):
    def setUp(self):
        if phone.path().exists():
            phone.path().unlink()
        self.s = Service(cfg_with(), db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=ManualSource())
        self.rid = self.s.add_manual("Sam", 2, "Cold chips and a long wait.")
        self.s.db.update(self.rid, status="needs_human", draft="Sorry about the wait, Sam.", reasons=["Rating is 2"])
        self.app = create_app(self.s)
        self.pc = self.app.test_client()

    def enable(self):
        r = self.pc.post("/settings/phone", data={"enabled": "1", "host": f"https://{HOST}/"})
        self.assertEqual(r.status_code, 302)

    def paired_phone(self, name="Sam's phone"):
        self.enable()
        code = phone.start_pairing()
        cl = self.app.test_client()
        r = cl.post("/pair", data={"code": code.lower(), "name": name}, **PH)
        self.assertEqual(r.status_code, 302)
        return cl, r

    def test_the_phone_address_is_refused_until_switched_on(self):
        self.assertEqual(self.app.test_client().get("/m/", base_url=f"https://{HOST}").status_code, 400)

    def test_an_unpaired_phone_only_sees_the_pairing_page(self):
        self.enable()
        cl = self.app.test_client()
        self.assertIn("/pair", cl.get("/m/", **PH).headers["Location"])
        self.assertEqual(cl.get("/pair", **PH).status_code, 200)
        self.assertEqual(cl.get("/manifest.webmanifest", **PH).status_code, 200)
        for path in ("/", "/settings", "/settings/phone", "/export.csv", "/diagnostics"):
            self.assertEqual(cl.get(path, **PH).status_code, 404, path)

    def test_pairing_sets_a_strict_secure_cookie_and_stores_only_a_hash(self):
        cl, r = self.paired_phone()
        cookie = r.headers["Set-Cookie"]
        for part in ("HttpOnly", "Secure", "SameSite=Strict"):
            self.assertIn(part, cookie)
        token = cookie.split("=", 1)[1].split(";", 1)[0]
        self.assertNotIn(token, phone.path().read_text())
        self.assertEqual(phone.devices()[0]["name"], "Sam's phone")
        self.assertNotIn("token", phone.devices()[0])

    def test_a_paired_phone_works_the_queue(self):
        cl, _ = self.paired_phone()
        page = cl.get("/m/", **PH).get_data(as_text=True)
        self.assertIn("Cold chips", page)
        self.assertIn("Sorry about the wait", cl.get(f"/m/r/{self.rid}", **PH).get_data(as_text=True))
        r = cl.post(f"/m/r/{self.rid}/posted", data={"text": "Sorry about the wait, Sam. Edited."},
                    headers={**PH["headers"], "Origin": f"https://{HOST}"}, base_url=PH["base_url"])
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.s.db.get(self.rid)["status"], "posted")
        self.assertEqual(self.s.db.get(self.rid)["final_reply"], "Sorry about the wait, Sam. Edited.")

    def test_even_a_paired_phone_cannot_reach_the_desktop_pages(self):
        cl, _ = self.paired_phone()
        for path in ("/", "/settings", "/settings/phone"):
            self.assertEqual(cl.get(path, **PH).status_code, 404, path)
        self.assertEqual(cl.post("/settings/phone/pair", **PH).status_code, 404)

    def test_cross_site_posts_from_the_phone_address_are_blocked(self):
        cl, _ = self.paired_phone()
        r = cl.post(f"/m/r/{self.rid}/skip", headers={**PH["headers"], "Origin": "https://evil.example"},
                    base_url=PH["base_url"])
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.s.db.get(self.rid)["status"], "needs_human")

    def test_codes_work_once_and_die_after_five_wrong_tries(self):
        self.enable()
        code = phone.start_pairing()
        cl = self.app.test_client()
        for _ in range(phone.CODE_TRIES):
            self.assertIn("isn", cl.post("/pair", data={"code": "WRONG000"}, **PH).get_data(as_text=True))
        self.assertIn("/pair", cl.post("/pair", data={"code": code}, **PH).headers.get("Location", "/pair"))
        self.assertEqual(phone.devices(), [])
        code = phone.start_pairing()
        cl.post("/pair", data={"code": code}, **PH)
        self.assertEqual(len(phone.devices()), 1)
        self.assertEqual(self.app.test_client().post("/pair", data={"code": code}, **PH).status_code, 200)
        self.assertEqual(len(phone.devices()), 1)

    def test_removing_a_phone_locks_it_out(self):
        cl, _ = self.paired_phone()
        self.pc.post(f"/settings/phone/remove/{phone.devices()[0]['id']}")
        self.assertIn("/pair", cl.get("/m/", **PH).headers["Location"])

    def test_the_phone_can_unpair_itself(self):
        cl, _ = self.paired_phone()
        cl.post("/m/unpair", headers={**PH["headers"], "Origin": f"https://{HOST}"}, base_url=PH["base_url"])
        self.assertEqual(phone.devices(), [])

    def test_switching_off_closes_the_door(self):
        cl, _ = self.paired_phone()
        self.pc.post("/settings/phone", data={"host": HOST})
        self.assertEqual(cl.get("/m/", **PH).status_code, 400)

    def test_settings_page_shows_a_qr_code_for_the_pairing_link(self):
        self.enable()
        page = self.pc.post("/settings/phone/pair").get_data(as_text=True)
        self.assertIn("<svg", page)
        self.assertIn(f"https://{HOST}/pair?code=", page)

    def test_addresses_are_checked(self):
        for bad in ("localhost", "127.0.0.1", "not a host", "http://", "exa mple.com", "-bad-.example"):
            with self.assertRaises(ValueError, msg=bad):
                phone.clean_host(bad)
        self.assertEqual(phone.clean_host("HTTPS://My-PC.tail12.ts.net:443/m/"), "my-pc.tail12.ts.net")

    def test_manifest_and_service_worker(self):
        self.enable()
        cl = self.app.test_client()
        m = json.loads(cl.get("/manifest.webmanifest", **PH).data)
        self.assertEqual(m["start_url"], "/m/")
        self.assertEqual(cl.get("/phone-icon-192.png", **PH).mimetype, "image/png")
        self.assertIn("respondWith", cl.get("/sw.js", **PH).get_data(as_text=True))

    def test_the_pc_itself_can_preview_the_phone_pages(self):
        self.assertIn("Cold chips", self.pc.get("/m/").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
