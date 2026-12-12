import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id TEXT UNIQUE NOT NULL,
  reviewer TEXT,
  rating INTEGER,
  text TEXT,
  created_at TEXT,
  status TEXT NOT NULL,          -- needs_human | auto_scheduled | posted | dry_run_posted | skipped | error
  reasons TEXT DEFAULT '[]',     -- why a human is needed
  analysis TEXT DEFAULT '{}',
  draft TEXT,
  final_reply TEXT,
  scheduled_at TEXT,
  posted_at TEXT,
  posted_by TEXT,                -- auto | human
  error TEXT,
  first_seen TEXT
);
CREATE TABLE IF NOT EXISTS examples (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT,                     -- past (a reply the team wrote) | edit (a draft the team corrected)
  review_text TEXT, reply TEXT, draft TEXT, created TEXT
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT, review_id INTEGER, event TEXT, detail TEXT
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        with self._c() as c:
            c.execute("PRAGMA journal_mode=WAL")     # readers never wait for the writer; survives crashes better
            c.executescript(SCHEMA)
            self._migrate(c)

    SCHEMA_VERSION = 2

    def _migrate(self, c):
        """Brings an older database up to date, one numbered step at a time (PRAGMA user_version)."""
        v = c.execute("PRAGMA user_version").fetchone()[0]
        if v < 1:      # columns added before versions were tracked
            have = {r["name"] for r in c.execute("PRAGMA table_info(reviews)")}
            for col, typ in (("urgent", "INTEGER DEFAULT 0"), ("alerted_at", "TEXT"), ("reminded_at", "TEXT"),
                             ("claimed_by", "TEXT"), ("human_reply", "TEXT"), ("would_auto", "INTEGER"),
                             ("shadow_verdict", "TEXT"), ("platform", "TEXT")):
                if col not in have:
                    c.execute(f"ALTER TABLE reviews ADD COLUMN {col} {typ}")
        if v < 2:      # the inbox, scheduler and daily cap filter on these
            c.execute("CREATE INDEX IF NOT EXISTS reviews_status ON reviews(status, created_at)")
            c.execute("CREATE INDEX IF NOT EXISTS reviews_posted ON reviews(posted_by, posted_at)")
            c.execute("CREATE INDEX IF NOT EXISTS audit_review ON audit(review_id)")
        if v > self.SCHEMA_VERSION:
            raise RuntimeError(f"This database was made by a newer version of Maitre (schema {v}). Update Maitre.")
        c.execute(f"PRAGMA user_version={self.SCHEMA_VERSION}")

    @contextmanager
    def _c(self):
        """One connection per call: commits on success, rolls back on error, and always closes
        (sqlite3's own context manager commits but leaves the connection and file handle open)."""
        c = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def exists(self, source_id):
        with self.lock, self._c() as c:
            return c.execute("SELECT 1 FROM reviews WHERE source_id=?", (source_id,)).fetchone() is not None

    def by_source(self, source_id):
        with self.lock, self._c() as c:
            r = c.execute("SELECT * FROM reviews WHERE source_id=?", (source_id,)).fetchone()
        return self._row(r) if r else None

    def insert(self, **f):
        f.setdefault("first_seen", now())
        for k in ("reasons", "analysis"):
            if k in f and not isinstance(f[k], str):
                f[k] = json.dumps(f[k])
        cols = ",".join(f)
        q = ",".join("?" * len(f))
        with self.lock, self._c() as c:
            cur = c.execute(f"INSERT INTO reviews ({cols}) VALUES ({q})", list(f.values()))
            return cur.lastrowid

    def update(self, rid, **f):
        for k in ("reasons", "analysis"):
            if k in f and not isinstance(f[k], str):
                f[k] = json.dumps(f[k])
        sets = ",".join(f"{k}=?" for k in f)
        with self.lock, self._c() as c:
            c.execute(f"UPDATE reviews SET {sets} WHERE id=?", [*f.values(), rid])

    def get(self, rid):
        with self.lock, self._c() as c:
            r = c.execute("SELECT * FROM reviews WHERE id=?", (rid,)).fetchone()
        return self._row(r) if r else None

    def list(self, statuses=None, limit=200):
        with self.lock, self._c() as c:
            if statuses:
                q = ",".join("?" * len(statuses))
                rows = c.execute(
                    f"SELECT * FROM reviews WHERE status IN ({q}) ORDER BY created_at DESC, id DESC LIMIT ?",
                    [*statuses, limit]).fetchall()
            else:
                rows = c.execute("SELECT * FROM reviews ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)).fetchall()
        return [self._row(r) for r in rows]

    def pending(self):
        """Reviews still waiting on us: queued for a person, errored, or scheduled to auto-post."""
        with self.lock, self._c() as c:
            rows = c.execute("SELECT * FROM reviews WHERE status IN ('needs_human','error','auto_scheduled')").fetchall()
        return [self._row(r) for r in rows]

    def due(self):
        with self.lock, self._c() as c:
            rows = c.execute(
                "SELECT * FROM reviews WHERE status='auto_scheduled' AND scheduled_at<=?", (now(),)).fetchall()
        return [self._row(r) for r in rows]

    def reviewer_names(self, n=3000):
        """Display names of recent reviewers (to keep earlier guests' names out of what the AI sees)."""
        with self.lock, self._c() as c:
            rows = c.execute("SELECT DISTINCT reviewer FROM reviews WHERE reviewer IS NOT NULL ORDER BY id DESC LIMIT ?",
                             (n,)).fetchall()
        return [r["reviewer"] for r in rows]

    def recent_replies(self, n=6):
        with self.lock, self._c() as c:
            rows = c.execute(
                "SELECT final_reply FROM reviews WHERE final_reply IS NOT NULL ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return [r["final_reply"] for r in rows]

    def add_example(self, kind, reply, review_text="", draft=""):
        with self.lock, self._c() as c:
            c.execute("INSERT INTO examples (kind, review_text, reply, draft, created) VALUES (?,?,?,?,?)",
                      (kind, review_text, reply, draft, now()))

    def examples(self, kind, n):
        with self.lock, self._c() as c:
            rows = c.execute("SELECT * FROM examples WHERE kind=? ORDER BY id DESC LIMIT ?", (kind, n)).fetchall()
        return [dict(r) for r in rows]

    def count_examples(self, kind=None):
        with self.lock, self._c() as c:
            q, a = ("SELECT COUNT(*) FROM examples WHERE kind=?", (kind,)) if kind else ("SELECT COUNT(*) FROM examples", ())
            return c.execute(q, a).fetchone()[0]

    def auto_posted_since(self, iso):
        with self.lock, self._c() as c:
            return c.execute("SELECT COUNT(*) FROM reviews WHERE posted_by='auto' AND posted_at>=?", (iso,)).fetchone()[0]

    def unattended_urgent(self, before_iso):
        with self.lock, self._c() as c:
            rows = c.execute(
                "SELECT * FROM reviews WHERE status IN ('needs_human','error') AND urgent=1 AND claimed_by IS NULL "
                "AND reminded_at IS NULL AND alerted_at IS NOT NULL AND alerted_at<=?", (before_iso,)).fetchall()
        return [self._row(r) for r in rows]

    def counts(self):
        with self.lock, self._c() as c:
            rows = c.execute("SELECT status, COUNT(*) n FROM reviews GROUP BY status").fetchall()
        return {r["status"]: r["n"] for r in rows}

    def log(self, rid, event, detail=""):
        with self.lock, self._c() as c:
            c.execute("INSERT INTO audit (ts, review_id, event, detail) VALUES (?,?,?,?)", (now(), rid, event, detail))

    @staticmethod
    def _row(r):
        d = dict(r)
        d["reasons"] = json.loads(d.get("reasons") or "[]")
        d["analysis"] = json.loads(d.get("analysis") or "{}")
        return d
