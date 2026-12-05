"""One way to read and write review timestamps, so ordering and age checks are always right."""
import re
from datetime import datetime, timezone

_FRAC = re.compile(r"(\.\d{1,9})")


def parse_ts(s, default=None):
    """Any ISO-8601 timestamp (Z or offset, up to nanoseconds) -> aware UTC datetime.
    Returns `default` when it cannot be read."""
    if isinstance(s, datetime):
        return s if s.tzinfo else s.replace(tzinfo=timezone.utc)
    if not s:
        return default
    t = str(s).strip().replace("Z", "+00:00").replace("z", "+00:00")
    t = _FRAC.sub(lambda m: (m.group(1) + "000000")[:7], t, count=1)   # keep microseconds only
    try:
        d = datetime.fromisoformat(t)
    except ValueError:
        return default
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def norm_ts(s, default=None):
    """Canonical text form that sorts correctly as a string: 2026-12-05T10:00:00+00:00"""
    d = parse_ts(s, default)
    return d.isoformat(timespec="seconds") if d else None
