"""Phone access: pair a phone with this Maitre so it can approve replies from anywhere you can reach the PC.

The PC stays the only place reviews and keys live. A phone reaches it through an address you choose, for
example a Tailscale name (https://my-pc.tail1234.ts.net) that forwards to Maitre on this computer.

- Pairing: the PC shows a one-time code (and a QR code) that works for 10 minutes and allows 5 wrong tries.
- The phone gets a random device token in a cookie. Only its SHA-256 is stored here, in phone.json,
  so a copy of this file can't be used to sign in. Each phone can be removed from Settings.
- A paired phone can only see the phone pages: the review queue, approving, editing and skipping.
"""
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import datetime, timezone

from . import config as cfgmod

CODE_TTL = 600                       # seconds a pairing code works
CODE_TRIES = 5                       # wrong attempts before the code is thrown away
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"     # no 0/O or 1/I/L to misread
COOKIE = "maitre_device"
HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def path():
    return cfgmod.config_path().parent / "phone.json"


def load():
    try:
        d = json.loads(path().read_text(encoding="utf-8-sig"))
    except Exception:
        d = {}
    d.setdefault("enabled", False)
    d.setdefault("hosts", [])
    d.setdefault("devices", [])
    d.setdefault("pairing", None)
    return d


def _save(d):
    cfgmod.write_private(path(), json.dumps(d, indent=2))


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def clean_host(text):
    """'https://My-PC.tail12.ts.net/m' -> 'my-pc.tail12.ts.net'. Raises ValueError for anything that isn't a host name."""
    h = (text or "").strip().lower()
    h = re.sub(r"^[a-z]+://", "", h).split("/")[0].split(":")[0]
    if h in ("localhost", "127.0.0.1", "::1") or not HOST_RE.match(h):
        raise ValueError("Enter the address your phone will use, such as my-pc.tail1234.ts.net")
    return h


def hosts():
    d = load()
    return set(d["hosts"]) if d["enabled"] else set()


def configure(enabled, host_text):
    d = load()
    d["enabled"] = bool(enabled)
    d["hosts"] = [clean_host(host_text)] if (host_text or "").strip() else []
    if d["enabled"] and not d["hosts"]:
        raise ValueError("Add the address your phone will use first.")
    _save(d)
    return d


def start_pairing():
    """A fresh one-time code. Any earlier code stops working."""
    d = load()
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    d["pairing"] = {"hash": _hash(code), "expires": time.time() + CODE_TTL, "tries": 0}
    _save(d)
    return code


def pairing_active():
    p = load()["pairing"]
    return bool(p) and p["expires"] > time.time()


def norm_code(code):
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


def pair(code, name):
    """Swaps a valid code for a new device token (returned once, never stored). Raises ValueError otherwise."""
    d = load()
    p = d["pairing"]
    if not p or p["expires"] < time.time():
        d["pairing"] = None
        _save(d)
        raise ValueError("That code has expired. Make a new one on the PC.")
    if not hmac.compare_digest(p["hash"], _hash(norm_code(code))):
        p["tries"] += 1
        if p["tries"] >= CODE_TRIES:
            d["pairing"] = None
        _save(d)
        raise ValueError("That code isn't right." + (" Make a new one on the PC." if d["pairing"] is None else ""))
    token = secrets.token_urlsafe(32)
    device = {"id": secrets.token_hex(6), "name": (name or "").strip()[:40] or "Phone",
              "token": _hash(token), "paired": _now(), "last_seen": _now()}
    d["devices"].append(device)
    d["pairing"] = None
    _save(d)
    return token, device


def device_for(token):
    """The paired device for this cookie value, or None. Updates last_seen at most every few minutes."""
    if not token:
        return None
    d = load()
    h = _hash(token)
    for dev in d["devices"]:
        if hmac.compare_digest(dev["token"], h):
            if dev.get("last_seen", "")[:15] != _now()[:15]:     # roughly every ten minutes
                dev["last_seen"] = _now()
                _save(d)
            return dev
    return None


def devices():
    return [{k: v for k, v in dev.items() if k != "token"} for dev in load()["devices"]]


def remove(device_id):
    d = load()
    before = len(d["devices"])
    d["devices"] = [x for x in d["devices"] if x["id"] != device_id]
    _save(d)
    return len(d["devices"]) < before
