"""Reads review exports (CSV) from other tools, such as Reputation, and feeds them into Maitre.

It works out which column is which from the header names, so a different export layout usually
just works. Reviews that the export says were already answered are filed as done (and the reply is
kept so Maitre can learn the team's voice); the rest are drafted and triaged like any other review.
A "Maitre inbox" folder can be watched, so a scheduled export that lands there is picked up by itself.
"""
import csv
import hashlib
import io
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import platforms
from .timeutil import norm_ts, parse_ts

# header names (lower case, letters and digits only) that mean each field
SYNONYMS = dict(
    id=["reviewid", "id", "externalid", "uniqueid", "reviewuid", "sourceid"],
    reviewer=["reviewer", "reviewername", "author", "authorname", "name", "customer", "customername", "guest", "guestname", "user", "username"],
    rating=["rating", "stars", "starrating", "score", "reviewrating", "overallrating", "reviewscore"],
    text=["review", "reviewtext", "text", "comment", "comments", "content", "body", "reviewcontent", "feedback", "message", "reviewbody"],
    date=["date", "reviewdate", "created", "createdat", "createddate", "posted", "postedon", "datecreated", "time", "timestamp", "reviewcreated"],
    reply=["reply", "response", "ownerresponse", "businessresponse", "ownerreply", "replytext", "responsetext", "managerresponse", "yourresponse", "merchantreply"],
    replied=["responded", "replied", "hasresponse", "hasreply", "responsestatus", "replystatus", "status"],
    source=["source", "site", "sourcename", "platform", "network", "reviewsource"],
)
DATE_FORMATS = ["%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y",
                "%b %d, %Y", "%B %d, %Y", "%Y/%m/%d", "%d/%m/%y"]
YES = {"yes", "y", "true", "1", "replied", "responded", "answered", "done", "complete", "completed"}


def _key(h):
    return re.sub(r"[^a-z0-9]", "", str(h or "").lower())


def read_table(raw):
    """Bytes of a CSV file -> (headers, list of row dicts)."""
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
    else:
        text = raw
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return [], []
    headers = [h.strip() for h in rows[0]]
    return headers, [dict(zip(headers, r, strict=False)) for r in rows[1:]]  # short rows: missing cells stay empty


def map_columns(headers):
    """{field: header} for every field we could recognise."""
    found, keyed = {}, {_key(h): h for h in headers}
    for field, names in SYNONYMS.items():
        for n in names:
            if n in keyed and keyed[n] not in found.values():
                found[field] = keyed[n]
                break
    return found


def _rating(v):
    m = re.search(r"\d+(?:\.\d+)?", str(v or ""))
    if not m:
        return None
    n = round(float(m.group()))
    return n if 1 <= n <= 5 else None


def _date(v):
    s = (v or "").strip()
    if not s:
        return None
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(s, f).replace(tzinfo=timezone.utc).isoformat(timespec="seconds")
        except ValueError:
            continue
    d = parse_ts(s)
    return d.isoformat(timespec="seconds") if d else None


def normalise(rows, cols):
    """Row dicts -> clean review dicts: source_id, reviewer, rating, text, created_at, reply."""
    out = []
    for r in rows:
        get = lambda f, r=r: (r.get(cols[f]) or "").strip() if f in cols else ""
        rating, text = _rating(get("rating")), get("text")
        if rating is None:
            continue
        reviewer, created = get("reviewer") or "Anonymous", _date(get("date"))
        reply = get("reply")
        if not reply and "replied" in cols and _key(get("replied")) in {_key(x) for x in YES}:
            reply = "(answered in the other tool)"          # the export says so, but not what was written
        raw_id = get("id")
        sid = "csv-" + (re.sub(r"\W+", "", raw_id) if raw_id else
                        hashlib.sha1(f"{reviewer}|{created}|{rating}|{text}".encode()).hexdigest()[:14])
        out.append(dict(source_id=sid, reviewer=reviewer, rating=rating, text=text, created_at=created, reply=reply,
                        platform=platforms.clean(get("source"))))
    out.sort(key=lambda x: x["created_at"] or "", reverse=True)      # newest first, like Google lists them
    return out


def import_rows(svc, reviews):
    """Adds the reviews to the service. Returns counts of what happened."""
    from datetime import timedelta
    pol = svc.cfg["policy"]
    cutoff = datetime.now(timezone.utc) - timedelta(days=pol.get("max_age_days", 30))
    cap = pol.get("max_per_poll", 25)
    n = dict(new=0, replied=0, known=0, old=0, waiting=0)
    for rv in reviews:
        existing = svc.db.by_source(rv["source_id"])
        if existing:
            if rv["reply"] and existing["status"] in ("needs_human", "auto_scheduled", "error"):
                svc.db.update(existing["id"], status="replied_on_google", reasons=[], error=None, human_reply=rv["reply"])
                svc.db.log(existing["id"], "replied_elsewhere", "the export shows it was answered")
                n["replied"] += 1
            else:
                n["known"] += 1
            continue
        when = norm_ts(rv["created_at"], datetime.now(timezone.utc))
        base = dict(source_id=rv["source_id"], reviewer=rv["reviewer"], rating=rv["rating"], text=rv["text"], created_at=when,
                    platform=rv.get("platform", ""))
        if rv["reply"]:                                    # already answered: keep for history and voice, no AI call
            svc.db.insert(**base, status="replied_on_google", reasons=[], human_reply=rv["reply"])
            if len(rv["reply"]) > 15 and not rv["reply"].startswith("("):
                svc.db.add_example("past", rv["reply"])
            n["replied"] += 1
            continue
        d = parse_ts(when)
        if d and d < cutoff:
            n["old"] += 1
            continue
        if n["new"] >= cap:
            n["waiting"] += 1                              # next import picks these up
            continue
        svc._process(base)                                 # no lock: a check of Google can run alongside
        n["new"] += 1
    return n


def import_bytes(svc, raw):
    headers, rows = read_table(raw)
    cols = map_columns(headers)
    if "rating" not in cols:
        raise ValueError("Could not find a star rating column. The columns in this file are: "
                         + ", ".join(headers[:12]) + (" …" if len(headers) > 12 else ""))
    if "text" not in cols and "reply" not in cols:
        raise ValueError("Could not find the review text column. The columns in this file are: " + ", ".join(headers[:12]))
    return import_rows(svc, normalise(rows, cols))


def summary(n):
    bits = [f"{n['new']} new review(s) drafted"]
    if n["replied"]:
        bits.append(f"{n['replied']} already answered")
    if n["known"]:
        bits.append(f"{n['known']} already known")
    if n["old"]:
        bits.append(f"{n['old']} too old to reply to")
    if n["waiting"]:
        bits.append(f"{n['waiting']} waiting for the next import")
    return ", ".join(bits)


def scan_inbox(svc, folder, settle_seconds=5):
    """Imports every CSV waiting in the inbox folder, then files it under done/ (or failed/)."""
    import time
    folder = Path(folder)
    results = []
    if not folder.exists():
        return results
    for f in sorted(folder.glob("*.csv")):
        # still being written? (Windows file times can sit a few ms ahead of time.time(), so a check
        # with settle_seconds=0 must not compare at all.)
        if settle_seconds > 0 and time.time() - f.stat().st_mtime < settle_seconds:
            continue
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        try:
            n = import_bytes(svc, f.read_bytes())
            dest, note = folder / "done", summary(n)
        except Exception as e:
            dest, note = folder / "failed", str(e)[:200]
        dest.mkdir(exist_ok=True)
        shutil.move(str(f), str(dest / f"{stamp}-{f.name}"))
        results.append((f.name, note))
    return results
