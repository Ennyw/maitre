"""Which reviews would make a good poster, and the best line in each. Nothing here is made up or reworded:
a poster can only use whole sentences the guest wrote."""
import re

LOVE = {"amazing": 3, "best": 3, "brilliant": 3, "incredible": 3, "outstanding": 3, "perfect": 3, "fantastic": 3, "wonderful": 3,
        "exceptional": 3, "superb": 3, "favourite": 3, "favorite": 3, "unforgettable": 3, "delicious": 2, "excellent": 2, "beautiful": 2,
        "lovely": 2, "love": 2, "loved": 2, "gorgeous": 2, "stunning": 2, "great": 1, "friendly": 1, "special": 2, "recommend": 1,
        "enormous": 1, "generous": 1, "gem": 2, "spotless": 2, "flawless": 3, "magic": 2, "faultless": 3}
BUT = re.compile(r"\b(but|however|although|though|except|only (issue|problem|downside)|slow|cold|rude|pricey|expensive|overpriced|"
                 r"disappoint\w*|not|never|wait(ed|ing)?|wasn'?t|weren'?t|didn'?t|couldn'?t|won'?t|let down|unfortunately|shame)\b", re.I)
MAX_LINE = 180                      # a longer sentence can't be read from across a room


def sentences(text):
    """The review as the guest's own sentences, in order."""
    text = re.sub(r"\s+", " ", text or "").strip()
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+(?=[^\s.!?…])", text) if re.search(r"\w", s)]


def score(line):
    """How well a sentence works on a wall: warm, short and with nothing negative in it. Below 1 means don't."""
    words = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", line.lower())
    if not 2 <= len(words) or len(line) > MAX_LINE or "?" in line or BUT.search(line):
        return 0
    warm = sum(LOVE.get(w, 0) for w in set(words))
    return warm + (1 if 4 <= len(words) <= 16 else 0) + (.5 if line.endswith("!") else 0) if warm else 0


def first_name(name):
    """'Hannah Price' -> 'Hannah'. A surname never goes on a wall unless the guest used it as their only name."""
    first = (name or "").strip().split(" ")[0].strip(".,")
    return first if len(first) > 1 and first.lower() not in ("anonymous", "a", "google", "guest", "local") else ""


def candidates(rows, limit=60):
    """Reviews worth a poster, best first: 4 or 5 stars with at least one line that stands on its own, and nothing
    in them that a person was asked to look at because it was sensitive."""
    out = []
    for r in rows:
        if (r.get("rating") or 0) < 4 or r.get("urgent") or r.get("reasons") and r.get("status") in ("needs_human", "error"):
            continue
        lines = [{"text": s, "score": score(s)} for s in sentences(r.get("text"))]
        best = max((x["score"] for x in lines), default=0)
        if best < 1:
            continue
        for i, x in enumerate(lines):
            x["on"] = x["score"] == best and all(y["score"] != best for y in lines[:i])
        first = first_name(r.get("reviewer"))
        out.append(dict(id=r["id"], first=first, initial=first[:1] and first[:1].upper() + ".", rating=r["rating"], lines=lines,
                        where=(r.get("platform") or "").strip(), at=(r.get("created_at") or "")[:10], score=best + (r["rating"] == 5)))
    out.sort(key=lambda x: (x["score"], x["at"]), reverse=True)
    return out[:limit]
