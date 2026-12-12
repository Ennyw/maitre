"""Adding a review never waits behind a slow check of Google, and overlapping work never drafts a review twice."""
import os, sys, tempfile, threading, time, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre.generator import OfflineGenerator
from maitre.server import create_app
from maitre.service import Service
from maitre.sources import ManualSource
from test_app import cfg_with


class CountingGen(OfflineGenerator):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.calls = 0

    def generate(self, review, recent, examples=None):
        self.calls += 1
        return super().generate(review, recent, examples)


def svc():
    c = cfg_with()
    return Service(c, db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=ManualSource(), generator=CountingGen(c))


class T(unittest.TestCase):
    def test_adding_a_review_does_not_wait_for_a_running_check(self):
        s = svc()
        with s.lock:                               # a slow check of Google holds the lock
            done = threading.Event()
            threading.Thread(target=lambda: (s.add_manual("Hannah", 5, "Lovely"), done.set())).start()
            self.assertTrue(done.wait(2), "add_manual blocked behind the check")

    def test_the_same_review_is_never_drafted_twice(self):
        s = svc()
        rv = dict(source_id="g-1", reviewer="Hannah", rating=5, text="Lovely", created_at="2026-12-01T10:00:00+00:00")
        a = s._process(rv)
        b = s._process(rv)
        self.assertEqual(a, b)
        self.assertEqual(s.gen.calls, 1)
        self.assertEqual(len(s.db.list()), 1)

    def test_check_now_says_so_when_a_check_is_already_running(self):
        s = svc()
        cl = create_app(s).test_client()
        with s.lock:
            t0 = time.time()
            r = cl.post("/poll", headers={"Host": "127.0.0.1:8080"})
        self.assertLess(time.time() - t0, 2)
        self.assertIn("already+running", r.headers["Location"])


if __name__ == "__main__":
    unittest.main()
