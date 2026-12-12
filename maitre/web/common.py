"""Constants and small helpers shared by the dashboard's pages."""
import os
from datetime import datetime, timezone
from pathlib import Path


from ..generator import PRESETS


TABS = [("needs_human", "Needs a person", "inbox"), ("auto_scheduled", "Scheduled", "clock"),
        ("done", "Replied", "check"), ("all", "All reviews", "list")]
TITLES = {"needs_human": ("Needs a person", "Reviews to check and send. Newest first."),
          "auto_scheduled": ("Scheduled", "Automatic replies waiting for their send time. Hold any you're unsure about."),
          "done": ("Replied", "Everything that has been answered or skipped."),
          "all": ("All reviews", "Every review the desk has seen, newest first.")}
DONE = ["posted", "dry_run_posted", "skipped", "replied_on_google"]

PROVIDERS = [("claude", "Claude (best quality, pay per use)"), ("local", "Ollama on this PC (free)"),
             ("groq", "Groq free tier"), ("gemini", "Google Gemini free tier"),
             ("openai_compatible", "Other OpenAI-style server"), ("offline", "No AI (simple templates)")]
SOURCES = [("manual", "I add reviews myself (no Google API needed)"),
           ("google", "Google Business Profile API (automatic)"),
           ("reputation", "Reputation.com API (automatic)"),
           ("file", "Test file"), ("mock", "Demo reviews")]

PRODUCT = "Maitre"

# Default look is black and white. Two colours drive the whole theme; the rest is derived.
BRAND = {"primary": "#111111", "accent_dark": "#F2F2F0"}


def poll_summary(p):
    """One plain sentence about what a check of Google found, so a person can verify it."""
    if not p:
        return "Checked."
    if not p.get("ok"):
        return "Couldn't check Google: " + p.get("error", "unknown problem")
    s = lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"
    parts = [f"Checked Google: {s(p['unreplied'], 'unreplied review')} in the last {p['days']} days."]
    parts.append(f"{p['new']} new {'one' if p['new'] == 1 else 'ones'} drafted." if p["new"] else "Nothing new to draft.")
    if p["answered"]:
        parts.append(f"{s(p['answered'], 'review')} already answered on Google, removed from your queue.")
    if p["known"]:
        parts.append(f"{p['known']} already in your queue.")
    if p["old"]:
        parts.append(f"{p['old']} older than {p['days']} days ignored.")
    if p["left"]:
        parts.append(f"{p['left']} more will be drafted at the next check.")
    return " ".join(parts)


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(c):
    return "#%02X%02X%02X" % tuple(max(0, min(255, round(x))) for x in c)


def _mix(a, b, t):
    return _hex(tuple(x * (1 - t) + y * t for x, y in zip(_rgb(a), _rgb(b), strict=True)))


def _lum(h):
    def f(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (f(x) for x in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _on(h):  # readable text colour on top of h
    return "#FFFFFF" if _lum(h) < 0.35 else "#0B0B0C"


def brand_tokens(b):
    p, d = b["primary"], b["accent_dark"]
    return {"primary": p, "accent_dark": d,
            "primary_hi": _mix(p, "#000000", .18) if _lum(p) > .05 else _mix(p, "#FFFFFF", .22),
            "on_primary": _on(p), "tint": _mix(p, "#FFFFFF", .92),
            "accent_dark_hi": _mix(d, "#FFFFFF", .18) if _lum(d) < .6 else _mix(d, "#000000", .12),
            "on_accent_dark": _on(d), "tint_dark": _mix(d, "#30302E", .92)}


def _dt(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def ago(s, future=False):
    d = _dt(s or "")
    if not d:
        return ""
    sec = (d - datetime.now(timezone.utc)).total_seconds() * (1 if future else -1)
    if future and sec <= 0:
        return "any moment"
    if not future and sec < 60:
        return "just now"
    for n, u in ((86400, "day"), (3600, "hour"), (60, "min")):
        if sec >= n:
            k = int(sec // n)
            t = f"{k} {u}{'s' if k > 1 and u != 'min' else ''}"
            return ("in " + t) if future else t + " ago"
    return "in under a minute"


class _ns(dict):
    """dict with attribute access for Jinja."""
    def __init__(self, d):
        super().__init__({k: (_ns(v) if isinstance(v, dict) else v) for k, v in d.items()})
    __getattr__ = dict.get


def ai_health(cfg):
    import requests
    p = cfg["ai"]["provider"]
    if p == "claude":
        ok = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                  or (Path.home() / ".config" / "anthropic").exists())
        return {"ok": ok, "label": "Claude credentials found" if ok else "No Claude credentials found",
                "text": "Typical cost is about a cent or less per reply with the smallest Claude model."}
    if p == "offline":
        return {"ok": False, "label": "No AI selected", "text": "Replies are simple templates and always need a person."}
    base, _, keyenv = PRESETS.get(p, ("", "", ""))
    base = cfg["ai"].get("base_url") or base
    keyenv = cfg["ai"].get("api_key_env") or keyenv
    if keyenv and not os.environ.get(keyenv):
        return {"ok": False, "label": f"Key missing: set {keyenv}", "text": "Put it in the .env file next to run.py."}
    try:
        requests.get(base.rstrip("/") + "/models", timeout=2,
                     headers={"Authorization": f"Bearer {os.environ.get(keyenv, '')}"} if keyenv else {})
        return {"ok": True, "label": "Reachable", "text": ""}
    except Exception:
        return {"ok": False, "label": f"Cannot reach {base or 'the AI server'}",
                "text": "For Ollama, install it from ollama.com and run: ollama pull llama3.2" if p == "local" else ""}


def _updater_view():
    from .. import updater
    return dict(version=updater.__version__, status=updater.STATE["status"], packaged=updater.can_self_update(), store=updater.is_store(),
                portable=updater.is_portable())
