"""Week-by-week view of what guests are saying: ratings, response times, and the topics behind the
complaints, so a manager can see what is slipping rather than read every review."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import median

from .timeutil import parse_ts


def week_start(d):
    d = d.astimezone(timezone.utc)
    return (d - timedelta(days=d.weekday())).date()


def _is_complaint(r):
    sentiment = (r.get("analysis") or {}).get("sentiment", "")
    return (r.get("rating") or 5) <= 3 or sentiment in ("negative", "mixed")


def _topics(rs, complaint):
    c = Counter()
    for r in rs:
        if _is_complaint(r) == complaint:
            for t in (r.get("analysis") or {}).get("topics") or []:
                t = str(t).strip().lower()
                if t:
                    c[t] += 1
    return c


def _hours(rs):
    out = []
    for r in rs:
        a, b = parse_ts(r.get("created_at")), parse_ts(r.get("posted_at"))
        if a and b and b >= a and r.get("status") in ("posted", "dry_run_posted"):
            out.append((b - a).total_seconds() / 3600)
    return round(median(out), 1) if out else None


def was_edited(r):
    """True when a person changed Maitre's draft before it was posted. Replies written from scratch (no draft)
    and replies Maitre posted by itself don't count either way."""
    draft, final = " ".join((r.get("draft") or "").split()), " ".join((r.get("final_reply") or "").split())
    return bool(draft and final and draft != final)


def _edits(rs):
    """How often the team changes the draft before posting it: the clearest sign of whether drafts sound right."""
    posted = [r for r in rs if r.get("posted_by") == "human" and r.get("status") in ("posted", "dry_run_posted")
              and (r.get("draft") or "").strip()]
    edited = sum(1 for r in posted if was_edited(r))
    return dict(posted=len(posted), edited=edited, pct=round(100 * edited / len(posted)) if posted else None)


def _avg(rs):
    rated = [r["rating"] for r in rs if r.get("rating")]
    return round(sum(rated) / len(rated), 1) if rated else None


def build(reviews, weeks=8, today=None):
    today = today or datetime.now(timezone.utc)
    cur = week_start(today)
    buckets = {cur - timedelta(weeks=i): [] for i in range(weeks)}
    for r in reviews:
        d = parse_ts(r.get("created_at"))
        if d and week_start(d) in buckets:
            buckets[week_start(d)].append(r)
    rows = []
    for k in sorted(buckets):
        rs = buckets[k]
        rows.append(dict(start=k, label=k.strftime("%d %b"), n=len(rs), avg=_avg(rs),
                         low=sum(1 for r in rs if (r.get("rating") or 5) <= 3),
                         needs=sum(1 for r in rs if r.get("would_auto") == 0)))
    this, last = buckets[cur], buckets[cur - timedelta(weeks=1)]
    top = max([w["n"] for w in rows] + [1])
    for w in rows:
        w["pct"] = round(100 * w["n"] / top)
    topics = []
    now_c, prev_c = _topics(this, True), _topics(last, True)
    for t, n in sorted(now_c.items(), key=lambda x: -x[1])[:6]:
        topics.append(dict(topic=t, now=n, prev=prev_c.get(t, 0), rising=n > prev_c.get(t, 0) and n >= 2))
    praise_now, praise_prev = _topics(this, False), _topics(last, False)
    praise = [dict(topic=t, now=n, prev=praise_prev.get(t, 0)) for t, n in sorted(praise_now.items(), key=lambda x: -x[1])[:6]]
    avg_now, avg_prev = _avg(this), _avg(last)
    return dict(rows=rows, n_now=len(this), n_prev=len(last), avg_now=avg_now, avg_prev=avg_prev,
                delta=round(avg_now - avg_prev, 1) if avg_now is not None and avg_prev is not None else None,
                low_now=sum(1 for r in this if (r.get("rating") or 5) <= 3),
                response_hours=_hours([r for w in (this, last) for r in w]),
                edits=_edits([r for w in buckets.values() for r in w]),
                complaints=topics, praise=praise, any=bool(sum(w["n"] for w in rows)))


def digest_text(ins, name):
    """The weekly summary as plain text, for email, Telegram or Slack."""
    lines = [f"{name}: this week's reviews",
             f"{ins['n_now']} new review{'s' if ins['n_now'] != 1 else ''} (last week {ins['n_prev']})."]
    if ins["avg_now"] is not None:
        trend = ""
        if ins["delta"]:
            trend = f" ({'up' if ins['delta'] > 0 else 'down'} {abs(ins['delta'])} on last week)"
        lines.append(f"Average rating {ins['avg_now']}{trend}. {ins['low_now']} of 3 stars or less.")
    if ins["response_hours"] is not None:
        lines.append(f"Typical time to reply: {ins['response_hours']} hours.")
    e = ins.get("edits") or {}
    if e.get("posted"):
        lines.append(f"Drafts changed before posting: {e['edited']} of {e['posted']} ({e['pct']}%).")
    if ins["complaints"]:
        lines.append("")
        lines.append("What guests were unhappy about:")
        for c in ins["complaints"][:5]:
            lines.append(f"- {c['topic']}: {c['now']} (last week {c['prev']})" + ("  RISING" if c["rising"] else ""))
    if ins["praise"]:
        lines.append("")
        lines.append("What guests praised: " + ", ".join(p["topic"] for p in ins["praise"][:5]))
    return "\n".join(lines)
