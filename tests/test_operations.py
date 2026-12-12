"""Logs, daily backups, database upgrades and the Diagnostics page."""
import json, logging, os, sqlite3, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import backup, logs
from maitre.db import DB
from maitre.server import create_app
from maitre.service import Service
from maitre.sources import MockSource
from test_app import cfg_with


class Logs(unittest.TestCase):
    def test_problems_are_kept_for_diagnostics_and_written_to_the_log_file(self):
        d = Path(tempfile.mkdtemp())
        logs.setup(d, console=False)
        try:
            logging.getLogger("maitre.notify").warning("Slack alert failed: %s", "HTTPError")
            logging.getLogger("maitre.service").info("routine")
            self.assertEqual(logs.recent()[0]["where"], "notify")
            self.assertNotIn("routine", [p["text"] for p in logs.recent()])
            for h in logs.log.handlers:
                h.flush()
            text = (d / "maitre.log").read_text(encoding="utf-8")
            self.assertIn("Slack alert failed", text)
            self.assertIn("routine", text)
        finally:
            logs.reset()

    def test_the_log_file_is_size_capped(self):
        d = Path(tempfile.mkdtemp())
        logs.setup(d, console=False, max_bytes=2000, backups=2)
        try:
            for i in range(400):
                logs.log.info("line %d %s", i, "x" * 40)
            files = sorted(p.name for p in d.iterdir())
            self.assertEqual(files, ["maitre.log", "maitre.log.1", "maitre.log.2"])
        finally:
            logs.reset()


class Backups(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.db = DB(str(self.root / "reviews.db"))
        self.db.insert(source_id="a", reviewer="Hannah", rating=5, text="Lovely", status="needs_human")
        (self.root / "config.json").write_text('{"x": 1}', encoding="utf-8")

    def test_a_backup_is_a_working_copy_of_the_reviews_and_settings(self):
        p = backup.make(self.db.path, self.root)
        rows = sqlite3.connect(p).execute("SELECT reviewer FROM reviews").fetchall()
        self.assertEqual(rows, [("Hannah",)])
        cfgs = list(backup.folder(self.root).glob("config-*.json"))
        self.assertEqual(json.loads(cfgs[0].read_text()), {"x": 1})
        self.assertFalse(list(backup.folder(self.root).glob("*.env")))

    def test_one_backup_a_day_and_old_ones_are_pruned(self):
        for day in range(1, 6):
            backup.make(self.db.path, self.root, keep=3, today=datetime(2026, 12, day))
        self.assertEqual([b["day"] for b in backup.listing(self.root)], ["2026-12-05", "2026-12-04", "2026-12-03"])
        self.assertEqual(len(list(backup.folder(self.root).glob("config-*.json"))), 3)
        self.assertIsNotNone(backup.daily(self.db.path, self.root))     # none today yet
        self.assertIsNone(backup.daily(self.db.path, self.root))        # already made today

    def test_a_failed_backup_never_raises(self):
        self.assertIsNone(backup.daily(str(self.root / "missing" / "nope.db"), self.root / "nowhere" / "x"))


class Upgrades(unittest.TestCase):
    def test_an_old_database_is_upgraded_in_place(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        c = sqlite3.connect(path)
        c.execute("CREATE TABLE reviews (id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT UNIQUE NOT NULL, reviewer TEXT,"
                  " rating INTEGER, text TEXT, created_at TEXT, status TEXT NOT NULL, reasons TEXT DEFAULT '[]',"
                  " analysis TEXT DEFAULT '{}', draft TEXT, final_reply TEXT, scheduled_at TEXT, posted_at TEXT,"
                  " posted_by TEXT, error TEXT, first_seen TEXT)")
        c.execute("INSERT INTO reviews (source_id, reviewer, rating, text, status) VALUES ('x', 'Old', 4, 'ok', 'posted')")
        c.commit(); c.close()
        db = DB(path)
        self.assertEqual(db.list()[0]["reviewer"], "Old")
        self.assertIn("platform", db.list()[0])
        with db._c() as c:
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], DB.SCHEMA_VERSION)
            self.assertEqual(c.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            idx = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertIn("reviews_status", idx)

    def test_a_database_from_a_newer_version_is_refused(self):
        path = os.path.join(tempfile.mkdtemp(), "new.db")
        DB(path)
        c = sqlite3.connect(path); c.execute("PRAGMA user_version=99"); c.commit(); c.close()
        with self.assertRaises(RuntimeError):
            DB(path)


class Diagnostics(unittest.TestCase):
    def test_the_page_shows_checks_and_recent_problems(self):
        s = Service(cfg_with(), db_path=os.path.join(tempfile.mkdtemp(), "t.db"), source=MockSource())
        logs._recent.append(dict(at="2026-12-12T10:00:00+00:00", level="warning", where="notify", text="Slack alert failed: HTTPError"))
        r = create_app(s).test_client().get("/diagnostics", headers={"Host": "127.0.0.1:8080"})
        self.assertEqual(r.status_code, 200)
        page = r.get_data(as_text=True)
        for words in ("Version", "Backups", "Slack alert failed", "Test mode"):
            self.assertIn(words, page)


if __name__ == "__main__":
    unittest.main()
