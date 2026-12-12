"""Keeps the Windows app up to date by itself.

Every few hours the tray app asks GitHub for the latest release. If a newer one exists it waits a
while (so a faulty release can be pulled before it reaches anyone), downloads the installer, checks
it against the SHA-256 digest GitHub publishes, and runs it silently when the window is closed. The
installer closes the old copy, replaces it, and starts the new one in the tray. Settings and reviews
live in a separate data folder and are never touched.

Only the packaged Windows app updates itself. pip/pipx installs are updated with their own tools.
"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import __version__
from .timeutil import parse_ts

REPO = "Ennyw/maitre"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "Maitre-Setup.exe"
DEFAULT_DELAY_HOURS = 24

STATE = dict(current=__version__, latest=None, release=None, checked_at=None, error=None, status="")


def is_packaged():
    return bool(getattr(sys, "frozen", False)) or bool(os.environ.get("MAITRE_FORCE_UPDATE_CHECK"))


def is_store():
    """True inside the Microsoft Store (MSIX) package. The Store installs updates there, not Maitre."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        n = ctypes.c_uint32(0)
        return ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(n), None) != 15700   # 15700: no package
    except (AttributeError, OSError):
        return False


def is_portable():
    """The portable zip ships a portable.txt beside Maitre.exe. That copy updates by hand, never by installer."""
    return bool(getattr(sys, "frozen", False)) and (Path(sys.executable).parent / "portable.txt").exists()


def version_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v).split("-")[0])[:3])


def settings(cfg):
    u = cfg.get("updates", {})
    delay = os.environ.get("MAITRE_UPDATE_DELAY_HOURS")
    return dict(auto=u.get("auto", True),
                delay_hours=float(delay) if delay not in (None, "") else u.get("delay_hours", DEFAULT_DELAY_HOURS))


def latest_release():
    """The newest published release as {version, url, size, sha256, published}, or None."""
    import requests
    r = requests.get(API, headers={"Accept": "application/vnd.github+json"}, timeout=20)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    d = r.json()
    if d.get("prerelease") or d.get("draft"):
        return None
    for a in d.get("assets", []):
        if a.get("name") == ASSET:
            digest = (a.get("digest") or "").removeprefix("sha256:")
            return dict(version=d["tag_name"].lstrip("v"), url=a["browser_download_url"], size=a.get("size"),
                        sha256=digest, published=parse_ts(d.get("published_at")))
    return None


def check():
    """Looks for a newer release. Returns it, or None when up to date. Never raises."""
    STATE["checked_at"] = datetime.now(timezone.utc)
    try:
        rel = latest_release()
    except Exception as e:
        STATE["error"] = type(e).__name__
        return None
    STATE["error"] = None
    if rel and version_tuple(rel["version"]) > version_tuple(__version__):
        STATE["latest"], STATE["release"], STATE["status"] = rel["version"], rel, f"Version {rel['version']} is available"
        return rel
    STATE["release"] = None
    STATE["latest"], STATE["status"] = (rel or {}).get("version") or __version__, "Up to date"
    return None


def can_self_update():
    """The installed Windows app updates itself. The portable copy and the Store copy don't."""
    return is_packaged() and not is_store() and not is_portable()


def available():
    """The newer release found by the last check, if this copy can install it itself."""
    return STATE.get("release") if can_self_update() else None


def check_soon(max_age_minutes=60):
    """Looks again in the background if the last check is old, so the sidebar notices a new release soon."""
    import threading
    last = STATE["checked_at"]
    if not is_packaged() or is_store() or (last and datetime.now(timezone.utc) - last < timedelta(minutes=max_age_minutes)):
        return
    STATE["checked_at"] = datetime.now(timezone.utc)
    threading.Thread(target=check, daemon=True).start()


def ready(rel, cfg, now=None):
    """Whether this release is old enough to install without anyone asking."""
    now = now or datetime.now(timezone.utc)
    pub = rel.get("published")
    return bool(pub) and now - pub >= timedelta(hours=settings(cfg)["delay_hours"])


def download(rel):
    """Downloads the installer and verifies it. Returns its path; raises if it can't be trusted."""
    import requests
    if not rel.get("sha256"):
        raise ValueError("GitHub gave no checksum for this release, so it can't be verified")
    folder = Path(tempfile.gettempdir()) / "maitre-update"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"Maitre-Setup-{rel['version']}.exe"
    if not (path.exists() and _sha(path) == rel["sha256"]):
        tmp = path.with_suffix(".part")
        h = hashlib.sha256()
        with requests.get(rel["url"], stream=True, timeout=60) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
        if h.hexdigest() != rel["sha256"] or (rel.get("size") and tmp.stat().st_size != rel["size"]):
            tmp.unlink(missing_ok=True)
            raise ValueError("The downloaded update did not match its checksum and was discarded")
        tmp.replace(path)
    return path


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def install_command(path):
    log = Path(tempfile.gettempdir()) / "maitre-update" / "install.log"
    return [str(path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", f"/LOG={log}"]


def apply(path):
    """Starts the installer detached from this process (it closes us, then starts the new copy)."""
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(install_command(path), creationflags=flags, close_fds=True)


def run_once(cfg, window_open):
    """One full cycle: check, and if allowed, download and install. Returns a short status string."""
    rel = check()
    if not rel:
        return STATE["status"]
    if is_store():
        STATE["status"] = "Updates come from the Microsoft Store"
        return STATE["status"]
    if is_portable():
        STATE["status"] = (f"Version {rel['version']} is available. This is the portable copy: download "
                           "Maitre-Portable.zip from the latest release and replace this folder (your data stays put)")
        return STATE["status"]
    s = settings(cfg)
    if not s["auto"]:
        return STATE["status"] + ". Automatic updates are off."
    if not ready(rel, cfg):
        STATE["status"] = f"Version {rel['version']} is available and will install automatically soon"
        return STATE["status"]
    if window_open:
        STATE["status"] = f"Version {rel['version']} will install when you close the window"
        return STATE["status"]
    try:
        path = download(rel)
    except Exception as e:
        STATE["error"] = str(e)[:200]
        STATE["status"] = "Update could not be installed: " + STATE["error"]
        return STATE["status"]
    STATE["status"] = f"Installing version {rel['version']}"
    apply(path)
    return STATE["status"]
