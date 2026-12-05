"""Saves a secret to the local .env file (never to config.json) and loads it into this process."""
import os

from .config import ROOT


def set_key(name, value):
    value = (value or "").strip().replace("\n", "").replace("\r", "")
    if not value:
        return False
    path = ROOT / ".env"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, done = [], False
    for ln in lines:
        if ln.split("=", 1)[0].strip() == name:
            out.append(f"{name}={value}")
            done = True
        else:
            out.append(ln)
    if not done:
        out.append(f"{name}={value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.environ[name] = value
    return True
