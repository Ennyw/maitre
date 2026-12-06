"""Decides whether a review may be answered automatically or must go to a human.

The rule layer is deliberately conservative and does NOT depend on the AI: a keyword
or rating hit always routes to a human, whatever the model says.
"""
import re

from . import business


def _kw(k):
    """Keyword -> regex. Matches at a word start ('allerg' catches 'allergic');
    a trailing space in the config means whole word only ('ill' must not match 'still')."""
    word = '\\b'
    pat = word + re.escape(k.strip().lower())
    return re.compile(pat + (word if k.endswith(" ") else ""))


def rule_flags(rating, text, cfg):
    pol = cfg["policy"]
    reasons = []
    if rating is None or rating < pol["auto_max_rating_floor"]:
        reasons.append(f"Rating is {rating}★ (auto-reply only at {pol['auto_max_rating_floor']}★ and above)")
    low = (text or "").lower()
    words = list(pol["always_human_keywords"]) + business.extra_keywords(cfg)   # the type's own words, on top of yours
    hits = sorted({k.strip() for k in words if _kw(k).search(low)})
    if hits:
        reasons.append("Sensitive wording: " + ", ".join(hits))
    if len(text or "") < pol.get("min_chars_for_auto", 0):
        reasons.append("Review too short for auto-reply")
    return reasons


def validate_reply(reply, cfg):
    """Checks the generated reply itself. Returns a list of problems (empty = ok)."""
    pol = cfg["policy"]
    problems = []
    if not reply or not reply.strip():
        return ["Empty reply"]
    if len(reply) > pol["max_reply_chars"]:
        problems.append(f"Reply too long ({len(reply)} chars)")
    low = reply.lower()
    # The restaurant's own contact details (from settings) are allowed; any other link or address is not.
    contact = cfg["restaurant"].get("contact_for_complaints", "").lower()
    for tok in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+|https?://\S+|www\.\S+", contact):
        low = low.replace(tok.rstrip(".,"), " ")
    for bad in pol["blocked_in_reply"]:
        if bad.lower() in low:
            problems.append(f"Reply contains blocked phrase '{bad.strip()}'")
    if re.search(r"\b(as an ai|language model)\b", low):
        problems.append("Reply sounds like an AI disclaimer")
    if "—" in reply:
        problems.append("Contains em dash (reads as AI-written)")
    return problems


def decide(review, analysis, reply, cfg):
    """Returns (needs_human: bool, reasons: list[str])."""
    reasons = rule_flags(review["rating"], review["text"], cfg)

    risk = analysis.get("risk", "high")
    if risk != "none":
        why = "; ".join(analysis.get("risk_reasons") or [])
        reasons.append(f"AI flagged risk '{risk}'" + (f": {why}" if why else ""))
    if analysis.get("needs_human"):
        reasons.append("AI asked for human review")
    if analysis.get("sentiment") not in ("positive", "neutral_positive"):
        reasons.append(f"Sentiment is '{analysis.get('sentiment')}'")
    if analysis.get("language", "en") != "en":
        reasons.append(f"Non-English review ({analysis.get('language')})")
    if analysis.get("contains_question"):
        reasons.append("Reviewer asked a question that needs a factual answer")

    reasons += validate_reply(reply, cfg)
    return (len(reasons) > 0), reasons
