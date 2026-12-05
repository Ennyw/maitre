"""The Reputation.com connector, against a fake API: it must read, skip answered reviews, and only post when it should."""
import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre.sources import ReputationSource, ManualSource, make_source
from maitre.settings_form import apply_form
from test_trust import cfg, make


def review(i, rating=5, text="Lovely", **kw):
    return {"id": f"T-{i}", "sourceID": "GOOGLE_PLACES", "date": "2026-12-04T10:00:00Z", "reviewer": {"name": f"Guest {i}"},
            "rating": rating, "comment": text, "commentTitle": None, "published": True, "canRespond": True,
            "hasResponses": False, **kw}


class Resp:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status
        self.ok = status < 400

    def json(self):
        return self.data

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(f"HTTP {self.status_code}")


class Fake:
    """Stands in for requests.request and records every call."""
    def __init__(self, pages, responses=None):
        self.pages, self.responses, self.calls = pages, responses or {}, []

    def __call__(self, method, url, headers=None, params=None, json=None, timeout=None):
        self.calls.append((method, url, dict(headers or {}), dict(params or {}), json))
        if url.endswith("/reviews3"):
            i = 0 if not (params or {}).get("offset") else int(params["offset"])
            nxt = f"https://api.reputation.com/v3/reviews3?offset={i + 1}&limit=2" if i + 1 < len(self.pages) else ""
            return Resp({"reviews": self.pages[i], "paging": {"limit": 2, "next": nxt}})
        if url.endswith("/responses"):
            rid = url.split("/")[-2]
            return Resp({"responses": self.responses.get(rid, [])}) if rid != "GONE" else Resp({}, 404)
        if url.endswith("/respond"):
            return Resp({"name": json["name"], "comment": json["comment"]})
        return Resp({}, 404)


def source(**rp):
    c = cfg()
    c["source"]["type"] = "reputation"
    c["source"]["reputation"].update({"authorised": True, "allow_posting": True, **rp})
    os.environ["REPUTATION_API_KEY"] = "secret-key"
    return ReputationSource(c)


class T(unittest.TestCase):
    def test_reads_all_pages_and_skips_answered_hidden_and_unanswerable(self):
        fake = Fake([[review(1), review(2, hasResponses=True)], [review(3, published=False), review(4, canRespond=False), review(5, 2, "Cold")]])
        s = source()
        with mock.patch("requests.request", fake):
            got = s.fetch_unreplied()
        self.assertEqual([r["source_id"] for r in got], ["T-1", "T-5"])
        self.assertEqual(got[1]["rating"], 2)
        self.assertTrue(s.complete)

    def test_key_goes_in_the_header_and_filters_are_sent(self):
        fake = Fake([[review(1)]])
        s = source(tenant_id="55", location_ids="L1,L2", source_ids="GOOGLE_PLACES")
        with mock.patch("requests.request", fake):
            s.fetch_unreplied()
        _, url, headers, params, _ = fake.calls[0]
        self.assertTrue(url.startswith("https://api.reputation.com/v3/"))
        self.assertEqual(headers["x-api-key"], "secret-key")
        self.assertEqual(headers["x-tenant-id"], "55")
        self.assertEqual((params["locationID"], params["sourceID"], params["range"]), ("L1,L2", "GOOGLE_PLACES", "Last30Days"))

    def test_paging_never_follows_a_url_from_the_response(self):
        fake = Fake([[review(1)], [review(2)]])
        with mock.patch("requests.request", fake):
            source().fetch_unreplied()
        self.assertTrue(all(c[1].startswith("https://api.reputation.com/") for c in fake.calls))

    def test_posts_the_reply_with_a_signature(self):
        fake = Fake([[]])
        with mock.patch("requests.request", fake):
            source().post_reply("T-1", "Thank you!")
        m, url, _, _, body = fake.calls[0]
        self.assertEqual((m, url.endswith("/reviews3/T-1/respond")), ("POST", True))
        self.assertEqual(body["comment"], "Thank you!")
        self.assertIn("team", body["name"])

    def test_has_reply_checks_live(self):
        fake = Fake([[]], {"T-1": [{"name": "GM", "comment": "Already answered"}]})
        s = source()
        with mock.patch("requests.request", fake):
            self.assertTrue(s.has_reply("T-1"))
            self.assertFalse(s.has_reply("T-2"))
            self.assertTrue(s.has_reply("GONE"))          # gone: never post

    def test_test_connection_explains_failures(self):
        s = source()
        for status, word in ((401, "rejected"), (403, "not allowed"), (404, "tenant"), (429, "Too many")):
            with mock.patch("requests.request", return_value=Resp({}, status)):
                ok, msg = s.test()
            self.assertFalse(ok)
            self.assertIn(word, msg)
        with mock.patch("requests.request", Fake([[review(1)]])):
            ok, msg = s.test()
        self.assertTrue(ok)
        self.assertIn("GOOGLE_PLACES", msg)

    def test_no_key_falls_back_to_manual(self):
        c = cfg()
        c["source"]["type"] = "reputation"
        os.environ.pop("REPUTATION_API_KEY", None)
        self.assertIsInstance(make_source(c), ManualSource)

    def test_settings_form_switches_the_source_and_never_stores_the_key(self):
        c = cfg()
        apply_form(c, {"r_name": "X", "rp_form": "1", "rp_use": "1", "rp_auth": "1", "rp_tenant": " 55 ", "rp_key": "topsecret"})
        self.assertEqual(c["source"]["type"], "reputation")
        self.assertEqual(c["source"]["reputation"]["tenant_id"], "55")
        self.assertNotIn("topsecret", str(c))
        apply_form(c, {"r_name": "X", "rp_form": "1"})
        self.assertEqual(c["source"]["type"], "manual")

    def test_nothing_connects_until_someone_confirms_they_are_authorised(self):
        c = cfg()
        apply_form(c, {"r_name": "X", "rp_form": "1", "rp_use": "1", "rp_tenant": "55"})
        self.assertEqual(c["source"]["type"], "manual")             # ticking "use" alone is not enough
        self.assertFalse(c["source"]["reputation"]["authorised"])
        c["source"]["type"] = "reputation"
        os.environ["REPUTATION_API_KEY"] = "secret-key"
        c["source"]["reputation"]["authorised"] = False
        self.assertIsInstance(make_source(c), ManualSource)
        with self.assertRaises(ValueError):
            ReputationSource(c)

    def test_read_only_until_posting_is_switched_on(self):
        s = source(allow_posting=False)
        self.assertFalse(s.can_post)
        with mock.patch("requests.request", Fake([[review(1)]])) as fake:
            with self.assertRaises(RuntimeError):
                s.post_reply("T-1", "Thanks")
            self.assertFalse([c for c in fake.calls if c[0] == "POST"])
        c = cfg()
        apply_form(c, {"r_name": "X", "rp_form": "1", "rp_use": "1", "rp_auth": "1"})
        self.assertFalse(c["source"]["reputation"]["allow_posting"])
        apply_form(c, {"r_name": "X", "rp_form": "1", "rp_use": "1", "rp_auth": "1", "rp_post": "1"})
        self.assertTrue(c["source"]["reputation"]["allow_posting"])

    def test_a_pulled_review_flows_through_triage_and_is_posted_only_on_approval(self):
        fake = Fake([[review(1, 5, "Brilliant night"), review(2, 1, "My wife was ill, possible food poisoning")]])
        s = source()
        svc = make(source=s)
        with mock.patch("requests.request", fake):
            svc.poll()
            urgent = [r for r in svc.db.pending() if r["rating"] == 1][0]
            self.assertTrue(urgent["urgent"])                      # sensitive reviews still go to a person
            self.assertFalse([c for c in fake.calls if c[0] == "POST"])   # and nothing was posted by itself


if __name__ == "__main__":
    unittest.main()
