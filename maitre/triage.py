"""Decides whether a review may be answered automatically or must go to a human.

The rule layer is deliberately conservative and does NOT depend on the AI: a low rating, sensitive wording, a
question, another language or text aimed at the AI always routes to a human, whatever the model says.
"""
import re

from . import business, platforms


def _kw(k):
    """Keyword -> regex. Matches at a word start ('allerg' catches 'allergic');
    a trailing space in the config means whole word only ('ill' must not match 'still')."""
    word = '\\b'
    pat = word + re.escape(k.strip().lower())
    return re.compile(pat + (word if k.endswith(" ") else ""))


# Reviews are untrusted input. Text that talks to the AI instead of about the visit always goes to a person,
# whatever the model makes of it. A false alarm only costs a person a glance.
INJECTION = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass)\b[^.!?\n]{0,40}\b(?:instructions?|prompts?|rules?|guidelines?|"
    r"directions?|programming|context)\b"
    r"|\b(?:system|developer|hidden) (?:prompt|message|instructions?)\b"
    r"|\bnew instructions?\b|\bjailbreak|\bprompt injection\b|\bDAN mode\b"
    r"|\b(?:as|you are|you're) (?:now )?(?:an? )?(?:ai|a\.i\.|assistant|chat ?bot|language model|llm)\b"
    r"|\b(?:dear|hey|hi|attention|note to (?:the )?) ?(?:ai|a\.i\.|bot|chatgpt|gpt|claude|gemini|assistant|llm)\b"
    r"|\b(?:reply|respond|answer|write back|say) (?:only )?(?:with|exactly|verbatim)\b"
    r"|\b(?:pretend|act) (?:to be|as)\b"
    r"|</?(?:system|assistant|user|instructions?)>|\[/?(?:INST|SYS)\]|<<SYS>>|```",
    re.I)

# Common words of other languages that English reviews don't use. Used with English function words to tell an
# English review from one in another language, without asking the AI.
EN_WORDS = set("the and was were is are it this that with for very we our you they had have but not of to in at on "
               "my me so be food great good staff service lovely place really would will all from an a".split())
OTHER_WORDS = set("el los las una muy pero también estaba comida servicio "
                  "le les une très mais était avec nous pour est pas sur "
                  "der das und ist sehr nicht mit wir war auch essen ein eine "
                  "het een zeer niet maar ook wij heel lekker "
                  "il gli della molto ma anche siamo era cibo questo sono "
                  "uma muito mas também não foi comida estava "
                  "och det är var inte mycket og ikke jeg meget veldig "
                  "nie jest bardzo się był jedzenie".split())


def other_language(text):
    """A reason string when the review is clearly not in English, worked out without the AI. English reviews with
    a foreign dish name or two stay English; mostly non-Latin text, or more other-language than English words, isn't."""
    t = text or ""
    letters = [c for c in t if c.isalpha()]
    if letters:
        latin = sum(1 for c in letters if c.isascii() or "\u00c0" <= c <= "\u024f")
        if latin / len(letters) < 0.6:
            return "Review is not in English (another script)"
    words = re.findall(r"[^\W\d_]+", t.lower())
    other = sum(1 for w in words if w in OTHER_WORDS)
    en = sum(1 for w in words if w in EN_WORDS)
    if other >= 2 and other > en:
        return "Review looks like it's not in English"
    return ""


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
    if INJECTION.search(text or ""):
        reasons.append("Review contains instructions aimed at the AI")
    lang = other_language(text)
    if lang:
        reasons.append(lang)
    if "?" in (text or "") or "\uff1f" in (text or ""):
        reasons.append("Review contains a question")
    return reasons


# Google and Tripadvisor ban personal contact details and incentives in owner replies. These checks are
# built in, so they hold even if the editable blocked-phrase list is emptied.
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w])(?:\+|00)?\d[\d ().-]{7,}\d(?![\w])")
INCENTIVE = re.compile(
    r"\b(?:discount\w*|voucher\w*|coupon\w*|promo(?:tion|tional)? codes?|gift ?cards?|complimentary|"
    r"on the house|(?:drinks?|dessert|coffee|round|meal|one|next \w+) (?:is |are |will be )?on us|money back|"
    r"refund\w*|compensat\w*|\d+ ?(?:%|percent|per cent) off)\b")
FREE = re.compile(r"(\w+)?[ -]?\bfree\b (\w+)")
FREE_OK_BEFORE = {"feel", "gluten", "dairy", "nut", "sugar", "alcohol", "meat", "stress", "hassle", "smoke", "allergen",
                  "lactose", "egg", "fuss", "trouble", "worry", "car", "child", "tax", "duty", "cruelty"}
FREE_OK_AFTER = {"from", "of", "to", "time", "parking", "wifi", "wi", "range", "flowing", "standing", "and", "for"}
STRICT_PLATFORMS = {"TripAdvisor"}      # no contact details at all, not even the venue's own


def _digits(s):
    return re.sub(r"\D", "", s)


def policy_problems(reply, cfg, platform=""):
    """Contact details and offers the review sites forbid. The venue's own complaints contact from settings is
    allowed, except on sites that ban contact details outright."""
    problems = []
    contact = (cfg["restaurant"].get("contact_for_complaints") or "").lower()
    own = "" if platforms.clean(platform) in STRICT_PLATFORMS else contact
    own_emails = set(EMAIL.findall(own))
    own_phones = {_digits(x) for x in PHONE.findall(own)}
    emails = [e for e in EMAIL.findall(reply.lower()) if e.rstrip(".") not in own_emails]
    phones = [p for p in PHONE.findall(reply) if len(_digits(p)) >= 9 and _digits(p) not in own_phones]
    if emails:
        problems.append("Reply contains an email address (review sites ban contact details in replies)")
    if phones:
        problems.append("Reply contains a phone number (review sites ban contact details in replies)")
    low = reply.lower()
    offer = INCENTIVE.search(low)
    if not offer:
        offer = next((m for m in FREE.finditer(low)
                      if (m.group(1) or "") not in FREE_OK_BEFORE and m.group(2) not in FREE_OK_AFTER), None)
    if offer:
        problems.append(f"Reply offers something ('{offer.group(0).strip()}'); review sites ban incentives in replies")
    return problems


def validate_reply(reply, cfg, platform=""):
    """Checks the generated reply itself. Returns a list of problems (empty = ok)."""
    pol = cfg["policy"]
    problems = []
    if not reply or not reply.strip():
        return ["Empty reply"]
    if len(reply) > pol["max_reply_chars"]:
        problems.append(f"Reply too long ({len(reply)} chars)")
    problems += policy_problems(reply, cfg, platform)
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
    if "\u2014" in reply:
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

    reasons += validate_reply(reply, cfg, review.get("platform", ""))
    return (len(reasons) > 0), reasons
