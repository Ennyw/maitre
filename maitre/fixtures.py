"""Saves real API responses, with personal and business text removed, as test fixtures.

Set MAITRE_RECORD_FIXTURES to a folder (for example tests/fixtures) and use Maitre as normal with a real key.
Each successful GET is written to <folder>/<source>/ as JSON. Review text, names, emails, phone numbers and
links are replaced; ids, dates, ratings, flags and the shape of the response are kept, so contract tests can
check Maitre still understands the API. Check a file before committing it.
"""
import json
import logging
import os
import re
from pathlib import Path

log = logging.getLogger(__name__)

# Strings worth keeping as they are: identifiers, dates, enum-like codes and numbers.
KEEP_KEY = re.compile(r"(^id$|id$|ids$|^date|date$|At$|^range$|^sort$|^status$|^type$|^source|^limit$)", re.I)
CODE = re.compile(r"^[A-Z0-9_.:-]{1,40}$")
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}([T ][\d:.]+(Z|[+-]\d{2}:?\d{2})?)?$")
NUMERIC = re.compile(r"^-?\d+(\.\d+)?$")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
PHONE = re.compile(r"\+?\d[\d ().-]{7,}\d")
TEXT_KEY = re.compile(r"(name|comment|title|text|author|email|phone|address|body|message|url|link)", re.I)


def folder():
    v = os.environ.get("MAITRE_RECORD_FIXTURES", "").strip()
    return Path(v) if v else None


def _scrub_str(key, val):
    key = key or ""
    if key in ("next", "previous", "prev", "self") and "offset=" in val:     # paging links: keep only the cursor
        token = re.search(r"offset=([^&]+)", val)
        return f"https://api.example.invalid/v3/reviews3?offset={token.group(1) if token else 'TOKEN'}"
    if not val:
        return val
    if TEXT_KEY.search(key) and not KEEP_KEY.search(key):
        return f"redacted text ({len(val)} chars)"
    if ISO.match(val) or NUMERIC.match(val) or val in ("true", "false"):
        return val
    if EMAIL.search(val) or PHONE.search(val) or val.startswith(("http://", "https://")):
        return "redacted"
    if KEEP_KEY.search(key) or CODE.match(val):
        return val
    return f"redacted text ({len(val)} chars)"


def scrub(obj, key=""):
    """A copy of obj with free text replaced. Structure, keys, numbers, booleans and ids are kept."""
    if isinstance(obj, dict):
        return {k: scrub(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v, key) for v in obj]
    if isinstance(obj, str):
        return _scrub_str(key, obj)
    return obj


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "root"


def record(source, method, path, params, response):
    """Writes a scrubbed copy of a successful JSON GET response, when recording is switched on."""
    base = folder()
    if not base or method != "GET" or not getattr(response, "ok", False):
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    try:
        out = base / source
        out.mkdir(parents=True, exist_ok=True)
        stem = f"get_{_slug(re.sub(r'/[0-9a-f-]{6,}', '/ID', path))}"
        n = len(list(out.glob(stem + "_*.json"))) + 1
        target = out / f"{stem}_{n:02d}.json"
        doc = {"recorded": True, "request": {"method": method, "path": path,
                                             "params": sorted((params or {}).keys())},
               "status": response.status_code, "body": scrub(body)}
        target.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return target
    except OSError as e:
        log.warning("Could not save fixture: %s", e)
        return None
