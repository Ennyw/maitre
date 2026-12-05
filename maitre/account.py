"""A local account: one person creates a name and password on this computer and signs in with it.
Nothing leaves the PC. The password is stored only as a salted hash, next to config.json, in account.json."""
import json
import re
import secrets
import time
from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from . import config as cfgmod

MIN_PASSWORD = 8
MAX_TRIES, WINDOW = 5, 300          # five wrong passwords in five minutes pauses sign-in
_fails = []


def path():
    return cfgmod.config_path().parent / "account.json"


def load():
    try:
        return json.loads(path().read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def exists():
    return bool((load() or {}).get("pw"))


def _save(d):
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=2), encoding="utf-8")


def _valid_password(pw, confirm):
    if len(pw or "") < MIN_PASSWORD:
        raise ValueError(f"Choose a password of at least {MIN_PASSWORD} characters.")
    if pw != confirm:
        raise ValueError("The two passwords do not match.")


def create(name, email, password, confirm):
    name = " ".join((name or "").split())[:80]
    email = (email or "").strip()[:120]
    if len(name) < 2:
        raise ValueError("Please enter your name.")
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("That email address does not look right. You can leave it blank.")
    _valid_password(password, confirm)
    d = {"name": name, "email": email, "pw": generate_password_hash(password), "secret": secrets.token_hex(32),
         "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _save(d)
    return d


def reset_lockout():
    _fails.clear()


def check(password):
    """True if the password is right. Raises ValueError while sign-in is paused after too many wrong tries."""
    now = time.time()
    _fails[:] = [t for t in _fails if now - t < WINDOW]
    if len(_fails) >= MAX_TRIES:
        raise ValueError("Too many wrong passwords. Wait a few minutes and try again.")
    d = load()
    ok = bool(d) and check_password_hash(d.get("pw", ""), password or "")
    if ok:
        _fails.clear()
    else:
        _fails.append(now)
    return ok


def change_password(old, new, confirm):
    if not check(old):
        raise ValueError("The current password is not right.")
    _valid_password(new, confirm)
    d = load()
    d["pw"] = generate_password_hash(new)
    _save(d)
