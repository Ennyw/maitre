"""Names, email addresses and phone numbers out of what the AI sees, and back into the draft.

Before a review goes to an AI provider on the internet, the reviewer's name, any staff names listed in Settings,
email addresses and phone numbers are swapped for placeholders such as [GUEST] or [STAFF_1]. The AI writes its draft
with the placeholders, and Maitre puts the real words back before anyone sees it. Style examples and recent replies
(which hold earlier guests' names) have known guest names replaced by [NAME], with nothing to put back.

A model on this PC (Ollama) or the built-in templates see the review as it is: nothing leaves the PC either way.
"""
import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w+])\+?\d[\d ().-]{7,}\d(?!\w)")
TOKEN = re.compile(r"\[\s*(GUEST|NAME|STAFF_\d+|EMAIL_\d+|PHONE_\d+)\s*\]", re.I)
LOCAL_PROVIDERS = {"local", "offline"}
SKIP = {"a", "an", "the", "google", "user", "anonymous", "guest", "local", "guide", "mr", "mrs", "ms", "miss", "dr"}


def enabled(cfg):
    ai = cfg.get("ai", {})
    return bool(ai.get("redact", True)) and ai.get("provider") not in LOCAL_PROVIDERS


def _name_parts(name):
    return [p for p in re.split(r"[\s.,'’\-]+", name or "") if len(p) >= 2 and p.isalpha() and p.lower() not in SKIP]


def _word(w):
    return re.compile(r"(?<!\w)" + re.escape(w) + r"(?!\w)", re.I)


class Redactor:
    def __init__(self, staff=(), known_names=()):
        self.map = {}                                   # placeholder -> the real words
        self.staff = []
        for s in staff:
            s = (s or "").strip()
            if len(s) >= 2:
                tok = f"[STAFF_{len(self.staff) + 1}]"
                self.staff.append((s, tok))
                self.map[tok] = s
        self.known = sorted({n for n in known_names if n and len(n) >= 2 and n.lower() not in SKIP}, key=len, reverse=True)
        self._n = {"EMAIL": 0, "PHONE": 0}

    def _contacts(self, text):
        def sub(kind):
            def f(m):
                if kind == "PHONE" and sum(c.isdigit() for c in m.group(0)) < 9:
                    return m.group(0)                    # a date, a price or a booking number, not a phone
                for tok, real in self.map.items():
                    if real == m.group(0) and tok.startswith("[" + kind):
                        return tok
                self._n[kind] += 1
                tok = f"[{kind}_{self._n[kind]}]"
                self.map[tok] = m.group(0)
                return tok
            return f
        text = EMAIL.sub(sub("EMAIL"), text)
        return PHONE.sub(sub("PHONE"), text)

    def _staff(self, text):
        for real, tok in sorted(self.staff, key=lambda x: len(x[0]), reverse=True):   # "Sam Lee" before "Sam"
            text = _word(real).sub(tok, text)
        return text

    def review(self, rv):
        """A copy of the review with the reviewer, staff and contact details replaced."""
        out = dict(rv)
        text = self._contacts(rv.get("text") or "")
        text = self._staff(text)
        parts = _name_parts(rv.get("reviewer"))
        if parts:
            self.map["[GUEST]"] = parts[0].capitalize()
            for p in sorted(parts, key=len, reverse=True):
                text = _word(p).sub("[GUEST]", text)
            out["reviewer"] = "[GUEST]"
            out["first_name"] = "[GUEST]"
        else:
            out["first_name"] = ""
        out["text"] = text
        return out

    def scrub(self, text):
        """Style examples and recent replies: hide contacts, staff and any known guest name. Nothing is put back."""
        text = self._staff(self._contacts(text or ""))
        for n in self.known:
            text = _word(n).sub("[NAME]", text)
        return text

    def examples(self, ex):
        if not ex:
            return ex
        return {"past": [self.scrub(p) for p in ex.get("past", [])],
                "edits": [{**e, "draft": self.scrub(e.get("draft")), "reply": self.scrub(e.get("reply"))} for e in ex.get("edits", [])]}

    def restore(self, text):
        """Puts the real words back. A placeholder the AI made up, or [NAME], is dropped rather than shown."""
        def f(m):
            tok = "[" + m.group(1).upper() + "]"
            return self.map.get(tok, "")
        out = TOKEN.sub(f, text or "")
        out = re.sub(r"\s+([,.!?])", r"\1", out)       # "Thanks , see you" after a dropped placeholder
        return re.sub(r"[ \t]{2,}", " ", out).strip()

    def restore_obj(self, obj):
        if isinstance(obj, str):
            return self.restore(obj)
        if isinstance(obj, list):
            return [self.restore_obj(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self.restore_obj(v) for k, v in obj.items()}
        return obj


NOTE = ("\n\nPRIVACY\nNames, email addresses and phone numbers in the review have been replaced with placeholders such as "
        "[GUEST], [STAFF_1] or [EMAIL_1]. Where you would use the reviewer's first name, write [GUEST] exactly; to mention a "
        "staff member the reviewer praised, write their placeholder exactly. The real words are put back before anyone "
        "reads the reply. [NAME] in the examples stands for an earlier guest.")
