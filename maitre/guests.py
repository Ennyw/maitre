"""Guest history, built only from reviews this venue has already received.

Reviewers are matched by display name and by the site they wrote on, because that is all a review gives us.
That is a best guess: two different "Sarah M"s would be merged, so a single-word name is marked as a weak match.
Nothing here reaches the AI or any public reply. It is a note for the person reading the review.
"""
import re
from datetime import datetime, timedelta, timezone

from .timeutil import parse_ts

# Names that say nothing about who wrote the review.
_GENERIC = {"", "anonymous", "anon", "guest", "a guest", "a google user", "google user", "a customer",
            "customer", "a diner", "a tripadvisor traveller", "tripadvisor traveller", "a facebook user",
            "facebook user", "unknown", "?"}
QUIET_DAYS = 90


def key(name):
    """'  Sarah  M. ' and 'sarah m' are the same guest."""
    k = re.sub(r"[^\w\s]", "", (name or "").lower(), flags=re.UNICODE)
    return re.sub(r"\s+", " ", k).strip()


def usable(name):
    k = key(name)
    return bool(k) and k not in _GENERIC and not k.startswith(("a google ", "a tripadvisor "))


def weak(name):
    """One word only ("Sarah") is far more likely to be two different people."""
    return len(key(name).split()) < 2


def _site(r):
    return key(r.get("platform") or "")


def _when(r):
    return parse_ts(r.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc)


class GuestIndex:
    """Groups reviews by guest once, so each review card can ask 'have we seen them before?' cheaply."""

    def __init__(self, rows):
        self.names = {}
        for r in rows:
            if usable(r.get("reviewer")):
                self.names.setdefault(key(r["reviewer"]), []).append(r)
        for v in self.names.values():
            v.sort(key=_when)

    @property
    def by(self):
        """Reviews grouped per guest. A review with no site (pasted by hand) joins the one site that
        guest wrote on; if they wrote on several sites, each site is its own group and blanks are left out."""
        out = {}
        for k, rs in self.names.items():
            sites = {_site(r) for r in rs if _site(r)}
            if len(sites) <= 1:
                out[(k, next(iter(sites), ""))] = rs
            else:
                for s in sites:
                    out[(k, s)] = [r for r in rs if _site(r) == s]
        return out

    def history(self, review):
        """The same guest's earlier reviews, newest first. A blank site matches any site."""
        if not usable(review.get("reviewer")):
            return []
        mine, site = _when(review), _site(review)
        return [r for r in reversed(self.names.get(key(review["reviewer"]), []))
                if r.get("id") != review.get("id") and _when(r) < mine
                and (not site or not _site(r) or _site(r) == site)]

    def profile(self, review):
        """Summary for a review card, or None when there is nothing to say (anonymous, or a first review)."""
        if not usable(review.get("reviewer")):
            return None
        prev = self.history(review)
        rated = [p["rating"] for p in prev if p.get("rating")]
        avg = round(sum(rated) / len(rated), 1) if rated else None
        now_rating = review.get("rating") or 0
        return dict(count=len(prev), avg=avg, weak=weak(review["reviewer"]),
                    first=prev[-1]["created_at"] if prev else None, last=prev[0]["created_at"] if prev else None,
                    regular=len(prev) >= 2,
                    slipping=bool(prev and avg and avg >= 4 and 0 < now_rating <= 2),
                    prev=[dict(id=p.get("id"), rating=p.get("rating"), created_at=p.get("created_at"),
                               text=(p.get("text") or "").strip(), replied=bool(p.get("final_reply") or p.get("human_reply")))
                          for p in prev[:5]])


# What a guest praises or complains about, found by plain keyword matching on their own words (no AI involved).
_LIKE = [("the salad bar", r"salad"), ("the chicken", r"chicken|rotisserie"), ("the grill", r"\bgrill|steak|burger"),
         ("breakfast", r"breakfast|coffee"), ("the food", r"\bfood\b|delicious|tasty|\bmeal\b|dinner|lunch"),
         ("the staff", r"staff|team|waiter|waitress|server|friendly|welcom|attentive|looked after"),
         ("good value", r"value|cheap|affordable|worth"), ("family friendly", r"\bkids?\b|child|family|grand(?:kids|children|parents)"),
         ("the atmosphere", r"atmosphere|cosy|cozy|ambien|lovely evening"), ("being clean", r"\bclean|spotless")]
_DISLIKE = [("cold food", r"\bcold\b|lukewarm|not hot|barely warm"), ("long waits", r"\bwait|ages\b|slow|took .* minutes|hour"),
            ("no one checking in", r"nobody (?:came|told|checked)|no one (?:came|told|checked)|ignored|asked if everything"),
            ("cleanliness", r"sticky|dirty|filthy|\bhair\b|not cleared|unclean|grubby"),
            ("food quality", r"overcook|undercook|dry\b|bland|raw\b|burnt|tasteless"), ("noise", r"noisy|\bloud\b"),
            ("rude staff", r"rude|shrugg|dismissive|unhelpful"), ("being busy", r"\bbusy\b|crowded|packed|car park")]


def themes(text, table):
    low = (text or "").lower()
    return [label for label, rx in table if re.search(rx, low)]


def _top(rows, table, rating_ok, n=3):
    count = {}
    for r in rows:
        if rating_ok(r.get("rating") or 0):
            for t in themes(r.get("text"), table):
                count[t] = count.get(t, 0) + 1
    return [t for t, _ in sorted(count.items(), key=lambda kv: -kv[1])[:n]]


def _snippet(text, n=110):
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def regulars(rows, today=None):
    """Guests with two or more reviews, with who looks unhappy or has gone quiet. Most worrying first."""
    today = today or datetime.now(timezone.utc)
    out = []
    for (k, site), rs in GuestIndex(rows).by.items():
        if len(rs) < 2:
            continue
        last, earlier = rs[-1], rs[:-1]
        rated = [r["rating"] for r in earlier if r.get("rating")]
        avg_before = sum(rated) / len(rated) if rated else None
        avg = [r["rating"] for r in rs if r.get("rating")]
        quiet = _when(last) < today - timedelta(days=QUIET_DAYS)
        slipping = bool(avg_before and avg_before >= 4 and 0 < (last.get("rating") or 0) <= 3)
        out.append(dict(name=last["reviewer"], platform=last.get("platform") or "", count=len(rs),
                        avg=round(sum(avg) / len(avg), 1) if avg else None, last_at=last["created_at"],
                        first_at=rs[0]["created_at"], last_rating=last.get("rating"), last_id=last.get("id"),
                        slipping=slipping, quiet=quiet, weak=weak(last["reviewer"]),
                        likes=_top(rs, _LIKE, lambda x: x >= 4),
                        # what went wrong: the themes in their latest unhappy review, else across their low ratings
                        gripes=(themes(last.get("text"), _DISLIKE) if 0 < (last.get("rating") or 0) <= 3 else [])
                               or _top(rs, _DISLIKE, lambda x: 0 < x <= 3),
                        said=_snippet(last.get("text")) if 0 < (last.get("rating") or 0) <= 3 else ""))
    out.sort(key=lambda g: (not g["slipping"], -g["count"], -_when({"created_at": g["last_at"]}).timestamp()))
    return out
