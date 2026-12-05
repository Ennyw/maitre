import json, os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(path=None):
    p = Path(path or os.environ.get("RR_CONFIG", ROOT / "config.json"))
    with open(p, encoding="utf-8-sig") as f:      # tolerate the BOM that Notepad adds
        return json.load(f)


def save(cfg, path=None):
    p = Path(path or os.environ.get("RR_CONFIG", ROOT / "config.json"))
    with open(p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
