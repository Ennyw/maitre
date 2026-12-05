"""Where Maitre keeps its files, and how settings are read and written.

ROOT is the data folder (config.json, .env, reviews.db, Google token):
  - $MAITRE_HOME when set,
  - the project folder when run from a source checkout,
  - otherwise ~/.maitre, so a pip/pipx install needs no repository at all.
The first run creates config.json from the bundled defaults.
"""
import json
import os
import shutil
from pathlib import Path

PKG = Path(__file__).resolve().parent
DEFAULTS = PKG / "defaults"


def _home():
    if os.environ.get("MAITRE_HOME"):
        return Path(os.environ["MAITRE_HOME"]).expanduser()
    checkout = PKG.parent
    if (checkout / "start.bat").exists() and (checkout / "run.py").exists():
        return checkout                      # running from a source checkout
    return Path.home() / ".maitre"


ROOT = _home()


def config_path(path=None):
    return Path(path or os.environ.get("RR_CONFIG") or ROOT / "config.json")


def _fill(cfg, defaults):
    for k, v in defaults.items():
        if k not in cfg:
            cfg[k] = v
        elif isinstance(v, dict) and isinstance(cfg[k], dict):
            _fill(cfg[k], v)


def load(path=None):
    p = config_path(path)
    if not p.exists():                       # first run: start from the bundled defaults
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DEFAULTS / "config.example.json", p)
    with open(p, encoding="utf-8-sig") as f:      # tolerate the BOM that Notepad adds
        cfg = json.load(f)
    with open(DEFAULTS / "config.example.json", encoding="utf-8-sig") as f:
        _fill(cfg, json.load(f))                  # settings added in newer versions get their defaults
    return cfg


def save(cfg, path=None):
    p = config_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
