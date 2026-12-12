"""Daily copies of the review database and settings, so a broken disk file or a bad change can be undone.

Copies go in <data folder>/backups as reviews-YYYY-MM-DD.db and config-YYYY-MM-DD.json. SQLite's own
backup API makes a consistent copy even while Maitre is writing. The newest `keep` days are kept.
Keys (.env) and the Google sign-in are never copied: they can be entered again, and copies of secrets
are a risk of their own. To restore, quit Maitre and copy a backup over reviews.db (or config.json).
"""
import logging
import os
import re
import sqlite3
from datetime import datetime, timezone

from .config import write_private

log = logging.getLogger("maitre.backup")
NAME = re.compile(r"^reviews-(\d{4}-\d{2}-\d{2})\.db$")


def folder(root):
    return root / "backups"


def listing(root):
    """Backups, newest first, as [{day, path}]."""
    d = folder(root)
    if not d.exists():
        return []
    out = [dict(day=m.group(1), path=p) for p in d.iterdir() if (m := NAME.match(p.name))]
    return sorted(out, key=lambda x: x["day"], reverse=True)


def latest(root):
    items = listing(root)
    if not items:
        return None
    p = items[0]["path"]
    return dict(day=items[0]["day"], path=p,
                at=datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"))


def make(db_path, root, keep=14, today=None):
    """Writes today's backup (replacing one made earlier today) and prunes old ones. Returns its path."""
    day = (today or datetime.now()).strftime("%Y-%m-%d")
    d = folder(root)
    d.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(d, 0o700)
    target, tmp = d / f"reviews-{day}.db", d / f".reviews-{day}.db.tmp"
    src = sqlite3.connect(db_path)
    try:
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    os.replace(tmp, target)
    cfg = root / "config.json"
    if cfg.exists():
        write_private(d / f"config-{day}.json", cfg.read_text(encoding="utf-8-sig"))
    for old in listing(root)[keep:]:
        old["path"].unlink(missing_ok=True)
        (d / f"config-{old['day']}.json").unlink(missing_ok=True)
    log.info("Backup written: %s", target.name)
    return target


def daily(db_path, root, keep=14):
    """Makes today's backup if there isn't one yet. Never raises: a failed backup is logged."""
    try:
        last = latest(root)
        if last and last["day"] == datetime.now().strftime("%Y-%m-%d"):
            return None
        return make(db_path, root, keep)
    except Exception as e:
        log.warning("Backup failed: %s", e)
        return None
