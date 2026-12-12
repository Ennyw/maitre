import sys
import csv
import hmac
import secrets
import io
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from flask import Flask, Response, redirect, render_template, request, session, url_for

from . import config as cfgmod
from . import google_auth as gauth
from . import __version__, account, backup, guests, importer, logs
from .logs import log
from .terms import TERMS, TERMS_VERSION
from .envfile import set_key
from .generator import CLAUDE_MODELS, PRESETS, friendly_error
from .service import Service
from .settings_form import apply_form
from . import business
from .tones import tone_key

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


SHOW_HOOK = None   # set by the desktop app: brings its window to the front


def _allowed_hosts(cfg):
    """Host names the dashboard answers to. On this computer only: the loopback names. Listening
    more widely (behind a password): any name, unless MAITRE_ALLOWED_HOSTS lists them (comma separated)."""
    extra = {h.strip().lower() for h in os.environ.get("MAITRE_ALLOWED_HOSTS", "").split(",") if h.strip()}
    bind = (os.environ.get("MAITRE_HOST") or cfg["dashboard"].get("host") or "127.0.0.1").strip("[]").lower()
    if bind in LOCAL_HOSTS:
        return {"127.0.0.1", "localhost", "::1"} | extra
    return extra or None


def _updater_view():
    from . import updater
    return dict(version=updater.__version__, status=updater.STATE["status"], packaged=updater.is_packaged())


def create_app(svc: Service):
    app = Flask(__name__)
    if os.environ.get("MAITRE_BEHIND_PROXY"):     # behind Caddy/nginx: trust its X-Forwarded-Proto/Host (one hop)
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.secret_key = (account.load() or {}).get("secret") or secrets.token_hex(32)
    app.permanent_session_lifetime = timedelta(days=30)
    app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True)
    allowed_hosts = _allowed_hosts(svc.cfg)

    @app.before_request
    def request_guard():
        """Stops other websites open in the same browser from using Maitre.

        Host: a page on attacker.example can point its own name at 127.0.0.1 (DNS rebinding) and
        then talk to Maitre as if it were the same site. Only the names Maitre is really served on
        are accepted. Origin: a form on another site can still post to 127.0.0.1 directly, so a
        change must come from Maitre's own pages. Requests with neither header (the desktop app's
        own calls, scripts) are not browsers acting for another site, so they are let through."""
        host = (request.host or "").rsplit(":", 1)[0].strip("[]").lower()
        if allowed_hosts is not None and host not in allowed_hosts:
            return Response("Unknown host", 400)
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return
        origin = request.headers.get("Origin")
        if origin is not None:
            o = urlparse(origin)
            if origin == "null" or o.netloc.lower() != (request.host or "").lower():
                return Response("Cross-site request blocked", 403)
        elif request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return Response("Cross-site request blocked", 403)

    @app.before_request
    def show_window():
        """A second launch of the desktop app asks the running copy to raise its window."""
        if request.path == "/_show" and request.method == "POST" and request.remote_addr in ("127.0.0.1", "::1"):
            if SHOW_HOOK:
                SHOW_HOOK()
            return Response("ok")
    pw_env = svc.cfg["dashboard"].get("password_env", "DASHBOARD_PASSWORD")
    app.jinja_env.filters["ago"] = ago

    @app.before_request
    def auth():
        pw = os.environ.get(pw_env)
        if not pw:
            return
        a = request.authorization
        if not a or not hmac.compare_digest(a.password or "", pw):
            return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="Reviews"'})

    def terms_ok():
        return (svc.cfg.get("terms_accepted") or {}).get("version") == TERMS_VERSION

    @app.before_request
    def terms_gate():
        """Nobody gets to the app until they have agreed to the current terms."""
        if terms_ok() or request.path.startswith(("/terms", "/static", "/_show")):
            return
        return redirect("/terms")

    @app.before_request
    def account_gate():
        """After the terms: create an account on first use, and sign in after that."""
        if not svc.cfg.get("require_account", True) or request.path.startswith(
                ("/terms", "/static", "/_show", "/account/create", "/account/login", "/account/reset")):
            return
        if not account.exists():
            return redirect("/account/create")
        if not session.get("signed_in"):
            return redirect("/account/login")

    @app.before_request
    def gate():
        """Brand-new installs go through the setup guide first."""
        if svc.cfg.get("onboarded") or request.path.startswith(("/welcome", "/static", "/google", "/terms", "/account")) or request.method != "GET":
            return
        return redirect("/welcome/1")

    _h = {"t": 0.0, "v": None}

    def health():
        if _h["v"] is None or time.time() - _h["t"] > 45:
            _h["v"], _h["t"] = ai_health(svc.cfg), time.time()
        return _h["v"]

    def drop_health():
        _h["v"] = None

    def checklist():
        h = health()
        contact = svc.cfg["restaurant"].get("contact_for_complaints", "")
        contact_ok = bool(contact.strip()) and "example.com" not in contact and "add the real" not in contact.lower()
        items = [
            dict(done=h["ok"], title="Connect the AI", href="/settings#ai",
                 sub="Connected" if h["ok"] else h["label"]),
            dict(done=contact_ok, title="Add your contact details", href="/settings#restaurant",
                 sub="So replies to unhappy guests tell them how to reach you"),
            dict(done=bool(svc.db.counts()), title="Add your first review", href="/import",
                 sub="Paste one from Google and see a drafted reply"),
            dict(done=svc.source.can_post, title="Connect your Google account", href="/google/connect?next=settings",
                 sub="Reviews arrive and replies post by themselves")]
        done = sum(i["done"] for i in items)
        if done == len(items):
            return None
        nxt = next(i for i in items if not i["done"])
        return dict(items=items, done=done, total=len(items), pct=round(100 * done / len(items)),
                    collapsed=bool(svc.cfg.get("checklist_dismissed")), next=nxt)

    def run_ai_test():
        sample = dict(reviewer="Hannah B", rating=5, text="Lovely roast and the salad bar was brilliant. Tim looked after us really well.")
        try:
            analysis, reply = svc.gen.generate(sample, [])
            return True, reply, analysis
        except Exception as e:
            return False, friendly_error(e), {}

    def counts():
        c = svc.db.counts()
        return {"needs_human": c.get("needs_human", 0) + c.get("error", 0),
                "auto_scheduled": c.get("auto_scheduled", 0),
                "done": sum(c.get(x, 0) for x in DONE), "all": 0}

    @app.context_processor
    def shared():
        from . import updater
        updater.check_soon()
        return dict(update=updater.available(), cfg=_ns(svc.cfg), brand=brand_tokens({**BRAND, **{k: v for k, v in svc.cfg.get("brand", {}).items() if k in BRAND}}),
                    product=PRODUCT, tabs=TABS, biz=business.info(svc.cfg), biz_key=business.key(svc.cfg),
                    biz_types=business.TYPES, biz_measured=business.is_measured(svc.cfg),
                    counts=counts(), last_check=svc.last_poll, can_post=svc.source.can_post, page="", tab="")

    def go(msg, **kw):
        return redirect(url_for("index", msg=msg, **kw))

    # ---- dashboard ------------------------------------------------------------
    @app.get("/")
    def index():
        tab = request.args.get("tab", "needs_human")
        c = counts()
        sts = {"needs_human": ["needs_human", "error"], "auto_scheduled": ["auto_scheduled"],
               "done": DONE, "all": None}.get(tab)
        everyone = svc.db.list(None, 5000)
        allr = everyone[:500]
        gi = guests.GuestIndex(everyone)
        week = datetime.now(timezone.utc) - timedelta(days=7)
        replied = [r for r in allr if r["status"] in ("posted", "dry_run_posted")
                   and (_dt(r["posted_at"]) or week) >= week]
        rated = [r["rating"] for r in allr[:50] if r["rating"]]
        top = max([rated.count(j) for j in range(1, 6)] + [1])
        stats = {"waiting": c["needs_human"], "scheduled": c["auto_scheduled"], "replied_week": len(replied),
                 "auto_pct": round(100 * sum(r["posted_by"] == "auto" for r in replied) / len(replied)) if replied else 0,
                 "avg": f"{sum(rated) / len(rated):.1f}" if rated else "–", "n": len(rated),
                 "dist": [{"stars": k, "n": rated.count(k), "pct": round(100 * rated.count(k) / top)} for k in (5, 4, 3, 2, 1)]}
        title, sub = TITLES.get(tab, TITLES["needs_human"])
        return render_template("dashboard.html", page="dashboard", tab=tab, stats=stats,
                               reviews=[_ns({**r, "guest": gi.profile(r)}) for r in svc.db.list(sts)],
                               msg=request.args.get("msg"), tab_title=title, tab_sub=sub, poll=svc.last_poll,
                               focus=int(request.args.get("focus") or 0), checklist=checklist(),
                               ai_warn=None if health()["ok"] else health())

    @app.post("/review/<int:rid>/approve")
    def approve(rid):
        ok = svc.approve(rid, request.form["text"])
        return go("Reply sent" if ok else "Could not send, see the error on the review")

    @app.post("/review/<int:rid>/posted")
    def posted(rid):
        svc.mark_posted(rid, request.form["text"])
        return go("Marked as posted")

    @app.post("/review/<int:rid>/regenerate")
    def regen(rid):
        try:
            svc.regenerate(rid)
            return go("New draft written")
        except Exception as e:
            return go(friendly_error(e))

    @app.post("/review/<int:rid>/skip")
    def skip(rid):
        svc.skip(rid)
        return go("Skipped. You can bring it back from All reviews.")

    @app.post("/review/<int:rid>/reopen")
    def reopen(rid):
        return go("Back in the queue" if svc.reopen(rid) else "That can't be undone here")

    @app.post("/checklist/hide")
    def checklist_hide():
        """Tucks the steps away, but a slim reminder stays until every step is done."""
        svc.cfg["checklist_dismissed"] = True
        cfgmod.save(svc.cfg)
        return redirect(url_for("index"))

    @app.post("/checklist/show")
    def checklist_show():
        svc.cfg["checklist_dismissed"] = False
        cfgmod.save(svc.cfg)
        return redirect(url_for("index"))

    @app.get("/export.csv")
    def export():
        def cell(v):
            v = "" if v is None else str(v)
            return "'" + v if v[:1] in ("=", "+", "-", "@") else v  # stop spreadsheet formula injection
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["date", "reviewer", "stars", "review", "status", "reply", "replied_by", "replied_at"])
        for r in svc.db.list(None, 5000):
            w.writerow([cell(x) for x in (r["created_at"], r["reviewer"], r["rating"], r["text"], r["status"],
                                          r["final_reply"] or r["draft"], r["posted_by"], r["posted_at"])])
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=reviews.csv"})

    @app.post("/review/<int:rid>/hold")
    def hold(rid):
        svc.hold(rid)
        return go("Moved to the queue")

    @app.post("/poll")
    def poll():
        if svc.lock.locked():
            return go("A check is already running. Its results will appear here shortly.")
        try:
            svc.poll()
            svc.post_due()
        except Exception as e:
            return go("Couldn't check Google: " + friendly_error(e))
        return go(poll_summary(svc.last_poll))

    @app.post("/toggle")
    def toggle():
        key, _, val = request.form.get("set", "").partition(":")
        pol = svc.cfg["policy"]
        if key == "mode" and val in ("draft", "auto"):
            pol["mode"] = val
        elif key == "paused" and val in ("0", "1"):
            pol["paused"] = val == "1"
        elif key == "dry_run" and val in ("0", "1"):
            pol["dry_run"] = val == "1"
        cfgmod.save(svc.cfg)
        return redirect(url_for("index"))

    # ---- add reviews (assisted mode) -------------------------------------------
    @app.get("/import")
    def import_page():
        return render_template("import.html", page="import", msg=request.args.get("msg"), inbox=str(cfgmod.ROOT / "inbox"))

    @app.post("/import/file")
    def import_file():
        from . import importer
        f = request.files.get("file")
        if not f or not f.filename:
            return redirect(url_for("import_page", msg="Choose a CSV file first."))
        try:
            n = importer.import_bytes(svc, f.read())
        except Exception as e:
            return redirect(url_for("import_page", msg=f"Could not read that file: {e}"))
        return go(importer.summary(n) + ".")

    @app.post("/import")
    def import_one():
        try:
            rid = svc.add_manual(request.form["reviewer"] or "Anonymous", request.form.get("rating", "5"), request.form.get("text", ""))
        except Exception as e:
            return redirect(url_for("import_page", msg=f"Could not add it: {e}"))
        return go("Review added. Check the draft reply below.", focus=rid)

    @app.post("/import/bulk")
    def import_bulk():
        n = bad = 0
        base = datetime.now(timezone.utc)
        for line in request.form.get("bulk", "").splitlines():
            if not line.strip():
                continue
            parts = [p.strip() for p in line.split("|", 2)]
            try:
                # Google lists newest first, so each later line is one second older
                when = (base - timedelta(seconds=n)).isoformat(timespec="seconds")
                svc.add_manual(parts[0] or "Anonymous", int(parts[1]), parts[2] if len(parts) > 2 else "", created_at=when)
                n += 1
            except Exception:
                bad += 1
        return go(f"{n} review(s) added" + (f", {bad} line(s) skipped (check the format)" if bad else ""))

    # ---- first-run setup guide -----------------------------------------------------
    STEPS = 6
    KEY_VARS = {"claude": "ANTHROPIC_API_KEY", "groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY"}

    def gcfg():
        return svc.cfg["source"]["google"]

    def g_state():
        g = gcfg()
        return dict(has_client=bool(gauth.client_config(g)),
                    connected=svc.source.can_post and "YOUR_" not in g["location_id"],
                    location=g["location_id"])

    def wiz(step, **extra):
        extra.setdefault("msg", request.args.get("msg"))
        return render_template("wizard.html", page="wizard", step=step, steps=STEPS, tones=business.tones_for(svc.cfg), g=g_state(),
                               tone_now=tone_key(svc.cfg["restaurant"]["tone"]), **extra)

    # ---- Google sign-in -------------------------------------------------------------
    where = {}        # oauth state -> "wizard" | "settings"
    choices = []      # locations offered after sign-in when there is more than one

    def g_back(next_, msg, ok=False):
        if next_ == "wizard":
            return redirect("/welcome/5" if ok else "/welcome/4?" + urlencode({"msg": msg}))
        return redirect("/settings?" + urlencode({"msg": msg}) + "#reviews")

    def use_location(loc, next_):
        g = gcfg()
        g["account_id"], g["location_id"] = loc["account"], loc["location"]
        svc.cfg["source"]["type"] = "google"
        svc.cfg["wants_google"] = True
        if "Example" in svc.cfg["restaurant"]["name"]:
            svc.cfg["restaurant"]["name"] = loc["title"]
            svc.cfg["restaurant"]["signoff"] = f"The {loc['title']} team"
        cfgmod.save(svc.cfg)
        svc.rebuild()
        drop_health()
        return g_back(next_, f"Connected to {loc['title']}", ok=True)

    @app.get("/google/connect")
    def google_connect():
        next_ = "wizard" if request.args.get("next") == "wizard" else "settings"
        if not gauth.client_config(gcfg()):
            return g_back(next_, "Add your Google credentials first.") if next_ == "wizard" \
                else redirect("/welcome/4")
        url = gauth.start(gcfg(), url_for("google_callback", _external=True))
        where[parse_qs(urlparse(url).query)["state"][0]] = next_
        return redirect(url)

    @app.get("/google/callback")
    def google_callback():
        next_ = where.pop(request.args.get("state", ""), "settings")
        if request.args.get("error"):
            return g_back(next_, "Google sign-in was cancelled. Press the button to try again.")
        try:
            locs = gauth.finish(gcfg(), request.args.get("state", ""), request.url)
        except Exception as e:
            return g_back(next_, "Couldn't finish signing in with Google: " + friendly_error(e))
        if not locs:
            gauth.disconnect(gcfg())
            return g_back(next_, "That Google account doesn't manage any business listings. "
                                 "Sign in with the account that owns your Business Profile.")
        if len(locs) == 1:
            return use_location(locs[0], next_)
        choices[:] = locs
        return redirect("/google/choose?next=" + next_)

    @app.get("/google/choose")
    def google_choose():
        return render_template("google_choose.html", page="settings", locs=choices, next_=request.args.get("next", "settings"))

    @app.post("/google/choose")
    def google_choose_save():
        try:
            loc = choices[int(request.form.get("i", ""))]
        except (ValueError, IndexError):
            return redirect("/google/choose?next=" + request.form.get("next", "settings"))
        return use_location(loc, request.form.get("next", "settings"))

    @app.post("/google/disconnect")
    def google_disconnect():
        gauth.disconnect(gcfg())
        svc.cfg["source"]["type"] = "manual"
        cfgmod.save(svc.cfg)
        svc.rebuild()
        drop_health()
        return redirect("/settings?" + urlencode({"msg": "Google disconnected. You can paste reviews in by hand."}) + "#reviews")

    @app.get("/terms")
    def terms_page():
        return render_template("terms.html", terms=TERMS, accepted=svc.cfg.get("terms_accepted") if terms_ok() else None,
                               msg=request.args.get("msg"), page="terms")

    @app.post("/terms/accept")
    def terms_accept():
        who = " ".join((request.form.get("who") or "").split())[:80]
        if request.form.get("agree") != "1" or len(who) < 2:
            return redirect("/terms?" + urlencode({"msg": "Please enter your name and tick the box to agree."}))
        svc.cfg["terms_accepted"] = {"version": TERMS_VERSION, "by": who, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        cfgmod.save(svc.cfg)
        return redirect(url_for("index"))

    def signed_in(stay=True):
        """Stay signed in = a cookie that lasts 30 days. Otherwise it ends when the window closes."""
        session.clear()
        session.permanent = bool(stay)
        session["signed_in"] = True

    @app.route("/account/create", methods=["GET", "POST"])
    def account_create():
        if account.exists():
            return redirect("/account/login")
        msg, f = None, request.form
        if request.method == "POST":
            try:
                d = account.create(f.get("name"), f.get("email"), f.get("password"), f.get("confirm"))
            except ValueError as e:
                msg = str(e)
            else:
                app.secret_key = d["secret"]
                signed_in(f.get("stay") == "1")
                return redirect(url_for("index"))
        return render_template("account.html", mode="create", msg=msg, name=f.get("name", ""), email=f.get("email", ""), page="account")

    @app.route("/account/login", methods=["GET", "POST"])
    def account_login():
        if not account.exists():
            return redirect("/account/create")
        msg = request.args.get("msg")
        if request.method == "POST":
            try:
                ok = account.check(request.form.get("password"))
                msg = None if ok else "That password is not right."
            except ValueError as e:
                ok, msg = False, str(e)
            if ok:
                signed_in(request.form.get("stay") == "1")
                return redirect(url_for("index"))
        return render_template("account.html", mode="login", msg=msg, who=(account.load() or {}).get("name", ""), page="account")

    @app.post("/account/reset")
    def account_reset():
        """Forgotten password: remove the account (reviews and settings stay) and start a new one.
        Only on this computer: on a server anyone who reached the sign-in page could take the account over."""
        if allowed_hosts is None or allowed_hosts - {"127.0.0.1", "localhost", "::1"}:
            return redirect("/account/login?" + urlencode({"msg": "Reset is switched off on a server. Ask whoever runs it to delete account.json in the data folder."}))
        if request.form.get("confirm", "").strip().upper() == "RESET":
            try:
                account.path().unlink()
            except FileNotFoundError:
                pass
            account.reset_lockout()
            session.clear()
            return redirect("/account/create")
        return redirect("/account/login")

    @app.get("/account")
    def account_page():
        return render_template("account.html", mode="manage", acct=account.load() or {}, msg=request.args.get("msg"), page="account")

    @app.post("/account/password")
    def account_password():
        f = request.form
        try:
            account.change_password(f.get("old"), f.get("password"), f.get("confirm"))
        except ValueError as e:
            return redirect("/account?" + urlencode({"msg": str(e)}))
        return redirect("/account?" + urlencode({"msg": "Password changed."}))

    @app.post("/account/logout")
    def account_logout():
        session.clear()
        return redirect("/account/login")

    @app.get("/welcome")
    def welcome():
        return redirect("/welcome/1")

    @app.get("/welcome/<int:step>")
    def wizard(step):
        step = max(1, min(STEPS, step))
        if step == STEPS:
            svc.cfg["onboarded"] = True
            cfgmod.save(svc.cfg)
        return wiz(step)

    @app.post("/welcome/skip")
    def wizard_skip():
        svc.cfg["onboarded"] = True
        cfgmod.save(svc.cfg)
        return redirect(url_for("index"))

    @app.post("/welcome/<int:step>")
    def wizard_save(step):
        f, cfg = request.form, svc.cfg
        if step == 2:
            r = cfg["restaurant"]
            if f.get("r_type") in business.TYPES:
                r["business_type"] = f["r_type"]
            old_auto = r.get("signoff", "") in ("", f"The {r['name']} team") or "Example" in r.get("signoff", "")
            r["name"] = f.get("r_name", r["name"]).strip() or r["name"]
            r["location"] = f.get("r_location", "").strip()
            r["cuisine"] = f.get("r_cuisine", "").strip() or r["cuisine"]
            r["contact_for_complaints"] = f.get("r_contact", "").strip()
            r["spelling"] = "American" if f.get("r_spelling") == "American" else "British"
            if old_auto:
                r["signoff"] = f"The {r['name']} team"
            for k, _, text, _ in business.tones_for(cfg):
                if f.get("tone_key") == k:
                    r["tone"] = text
        elif step == 3:
            choice = f.get("ai_choice", "later")
            ai = cfg["ai"]
            provider = {"claude": "claude", "gemini": "gemini", "groq": "groq", "local": "local"}.get(choice, "offline")
            ai["provider"], ai["base_url"], ai["api_key_env"], ai["trust_for_auto"] = provider, "", "", False
            ai["model"] = "claude-haiku-5-5" if provider == "claude" else ""
            if provider in KEY_VARS:
                set_key(KEY_VARS[provider], f.get(f"ai_key_{provider}", ""))
        elif step == 4:
            cfg["wants_google"] = f.get("source") != "manual"
            if not cfg["wants_google"]:
                cfg["source"]["type"] = "manual"
            else:
                err = gauth.save_client_json(gcfg(), f["client_json"]) if f.get("client_json", "").strip() else None
                if err or not gauth.client_config(gcfg()):
                    return wiz(4, g_error=err or "Paste the file from Google first, or choose to paste reviews in by hand.")
                if not g_state()["connected"]:
                    return redirect("/google/connect?next=wizard")
        elif step == 5:
            pol = cfg["policy"]
            extra = [w.strip().lower() for w in f.get("extra_words", "").replace(",", "\n").split("\n") if w.strip()]
            have = {k.lower() for k in pol["always_human_keywords"]}
            pol["always_human_keywords"] += [w for w in extra if w not in have]
            if f.get("mode") in ("draft", "auto") and svc.source.can_post:
                pol["mode"] = f["mode"]
                pol["dry_run"] = not f.get("live")
                # the risk checks run in code, so a free model may auto-reply once the user has chosen automation
                if f["mode"] == "auto" and cfg["ai"]["provider"] in ("gemini", "groq", "local", "openai_compatible"):
                    cfg["ai"]["trust_for_auto"] = True
        cfgmod.save(cfg)
        svc.rebuild()
        drop_health()
        if step == 3 and f.get("action") == "test":
            ok, text, analysis = run_ai_test()
            return wiz(3, test_ok=ok, test_text=text)
        return redirect(f"/welcome/{min(step + 1, STEPS)}")

    # ---- settings -------------------------------------------------------------
    def settings_page(msg=None, test=None, anchor=None):
        return render_template("settings.html", page="settings", msg=msg, test_result=test, anchor=anchor, tones=business.tones_for(svc.cfg),
                               tone_now=tone_key(svc.cfg["restaurant"]["tone"]),
                               providers=PROVIDERS, sources=SOURCES, claude_models=CLAUDE_MODELS, g=g_state(),
                               ai_status=_ns(ai_health(svc.cfg)), upd=_ns(_updater_view()), voice_count=svc.db.count_examples(),
                               tg_saved=bool(os.environ.get("TELEGRAM_BOT_TOKEN")),
                               slack_saved=bool(os.environ.get("SLACK_WEBHOOK_URL")),
                               pass_saved=bool(os.environ.get("SMTP_PASSWORD")),
                               rp_saved=bool(os.environ.get("REPUTATION_API_KEY")))

    @app.get("/settings")
    def settings():
        return settings_page(request.args.get("msg"))

    def save_form():
        apply_form(svc.cfg, request.form)
        for field, env in (("n_tg_token", "TELEGRAM_BOT_TOKEN"), ("n_slack_hook", "SLACK_WEBHOOK_URL"),
                           ("n_pass", "SMTP_PASSWORD"), ("rp_key", "REPUTATION_API_KEY")):
            set_key(env, request.form.get(field, ""))     # secrets go to .env, never config.json
        cfgmod.save(svc.cfg)
        svc.rebuild()
        drop_health()

    @app.post("/settings/reset-brand")
    def settings_reset_brand():
        svc.cfg.pop("brand", None)
        cfgmod.save(svc.cfg)
        return settings_page("Back to black and white")

    @app.post("/settings/save")
    def settings_save():
        save_form()
        return settings_page("Settings saved")

    @app.post("/settings/test-ai")
    def settings_test():
        save_form()
        ok, text, analysis = run_ai_test()
        if ok:
            return settings_page("Saved. The AI works. Here is a sample reply:", text, anchor="ai")
        return settings_page("Saved, but the AI isn't working yet:", text, anchor="ai")

    # ---- alerts, voice, insights, shadow check ----------------------------------
    @app.post("/settings/test-alert")
    def settings_test_alert():
        save_form()
        from .notify import send_alert
        sent = send_alert(svc.cfg, "Maitre test alert", "If you can read this, alerts are working.")
        return settings_page("Test alert sent to: " + ", ".join(sent) if sent else
                             "No alert could be sent. Turn on a channel and check its details.", anchor="alerts")

    @app.post("/settings/test-reputation")
    def settings_test_reputation():
        from .sources import ReputationSource
        save_form()
        try:
            ok, text = ReputationSource(svc.cfg).test()
        except ValueError as e:
            ok, text = False, str(e)
        return settings_page(("Saved. " if ok else "Saved, but: ") + text, anchor="reputation")

    @app.post("/settings/digest-now")
    def settings_digest_now():
        save_form()
        sent = svc.weekly_digest(force=True)
        return settings_page("Summary sent to: " + ", ".join(sent) if sent else
                             "Couldn't send. Turn on a channel in Alerts first.", anchor="alerts")

    @app.post("/settings/learn-paste")
    def settings_learn_paste():
        n = svc.add_past_replies(request.form.get("voice_text", ""))
        return settings_page(f"Learned from {n} repl{'y' if n == 1 else 'ies'}." if n else
                             "Paste replies with a blank line between each one.", anchor="voice")

    @app.post("/settings/learn-google")
    def settings_learn_google():
        try:
            n = svc.learn_from_google()
        except Exception as e:
            return settings_page("Couldn't read your replies: " + friendly_error(e), anchor="voice")
        return settings_page(f"Learned from {n} of your replies on Google." if n else
                             "No new replies found to learn from.", anchor="voice")

    @app.post("/update/install")
    def update_install():
        """The sidebar's Update now button: download, verify and run the installer, which restarts Maitre."""
        from . import updater
        rel = updater.available()
        if not rel:
            return go("There is no update to install.")
        try:
            path = updater.download(rel)
        except Exception as e:
            return go("Couldn't download the update: " + str(e)[:140])
        updater.apply(path)
        return go(f"Updating to version {rel['version']}. Maitre will close and restart in a moment. Open it again from the tray if it doesn't appear.")

    @app.post("/settings/check-update")
    def settings_check_update():
        from . import updater
        save_form()
        rel = updater.check()
        if updater.STATE["error"]:
            return settings_page("Couldn't check for updates. Is the internet connection working?", anchor="updates")
        if rel:
            return settings_page(f"Version {rel['version']} is available. " + (
                "It installs by itself shortly." if updater.is_packaged() and svc.cfg.get("updates", {}).get("auto", True)
                else "Download it from the releases page."), anchor="updates")
        return settings_page("Maitre is up to date.", anchor="updates")

    @app.post("/review/<int:rid>/claim")
    def claim(rid):
        svc.claim(rid, request.form.get("name", ""))
        return go("Noted: someone is on it")

    @app.get("/insights")
    def insights_page():
        from .insights import build
        return render_template("insights.html", page="insights", ins=_ns(build(svc.db.list(None, 3000))))

    @app.get("/regulars")
    def regulars_page():
        rows = svc.db.list(None, 5000)
        g = guests.regulars(rows)
        return render_template("regulars.html", page="regulars", regs=g, total=len(rows), msg=request.args.get("msg"),
                               slipping=sum(1 for x in g if x["slipping"]), quiet=sum(1 for x in g if x["quiet"]),
                               can_load=bool(getattr(svc.source, "fetch_history", None)))

    @app.post("/history/backfill")
    def history_backfill():
        """Loads the listing's earlier reviews as guest history. Read-only; nothing is drafted or posted."""
        try:
            n = svc.backfill_history()
        except Exception as e:
            return redirect("/regulars?" + urlencode({"msg": "Couldn't load your review history: " + friendly_error(e)}))
        svc.cfg["history_loaded"] = True
        cfgmod.save(svc.cfg)
        return redirect("/regulars?" + urlencode({"msg": f"Added {n} earlier review{'s' if n != 1 else ''} to your guest history."}))

    @app.get("/diagnostics")
    def diagnostics():
        return render_template("diagnostics.html", page="settings", checks=[_ns(c) for c in health_checks()],
                               problems=logs.recent(), log_path=str(cfgmod.ROOT / "maitre.log"), msg=request.args.get("msg"))

    def health_checks():
        """Plain checks a person (or someone helping them) can read. ok: True, False, or None for info."""
        out = [dict(name="Version", ok=None, detail=f"{PRODUCT} {__version__}"),
               dict(name="Data folder", ok=None, detail=str(cfgmod.ROOT))]
        h = ai_health(svc.cfg)
        out.append(dict(name="AI", ok=h["ok"], detail=h["label"]))
        p = svc.last_poll
        if svc.source.can_post:
            out.append(dict(name="Last check for reviews", ok=None if not p else bool(p.get("ok")),
                            detail=poll_summary(p) + (f" ({ago(p['at'])})" if p else "") if p else "Not checked yet since start-up."))
        else:
            out.append(dict(name="Reviews", ok=None, detail="Added by hand or imported (not connected to Google)."))
        c = svc.db.counts()
        out.append(dict(name="Reviews stored", ok=None, detail=f"{sum(c.values())} in total, {c.get('needs_human', 0) + c.get('error', 0)} waiting for a person"))
        errs = c.get("error", 0)
        if errs:
            out.append(dict(name="Failed posts", ok=False, detail=f"{errs} repl{'y' if errs == 1 else 'ies'} could not be posted. Open the inbox to retry."))
        b = backup_info()
        out.append(dict(name="Backups", ok=bool(b), detail=b or "No backup yet. One is made each day while Maitre runs."))
        pol = svc.cfg["policy"]
        mode = "Test mode (nothing is posted)" if pol.get("dry_run") else ("Automatic replies" if pol.get("mode") == "auto" else "A person approves every reply")
        out.append(dict(name="Sending", ok=None, detail=mode + (", paused" if pol.get("paused") else "")))
        return out

    def backup_info():
        last = backup.latest(cfgmod.ROOT)
        return f"Latest {ago(last['at'])}, {len(backup.listing(cfgmod.ROOT))} kept in {backup.folder(cfgmod.ROOT)}" if last else ""

    @app.get("/shadow")
    def shadow():
        rows = [r for r in svc.db.list(None, 300) if r.get("draft")]
        graded = [r for r in rows if r.get("shadow_verdict")]
        stats = {"total": len(rows), "would_auto": sum(1 for r in rows if r.get("would_auto")),
                 "with_reply": sum(1 for r in rows if r.get("human_reply")),
                 "good": sum(1 for r in graded if r["shadow_verdict"] == "good"),
                 "bad": sum(1 for r in graded if r["shadow_verdict"] == "bad"),
                 "auto_good": sum(1 for r in graded if r.get("would_auto") and r["shadow_verdict"] == "good"),
                 "auto_bad": sum(1 for r in graded if r.get("would_auto") and r["shadow_verdict"] == "bad")}
        return render_template("shadow.html", page="shadow", rows=[_ns(r) for r in rows], s=_ns(stats),
                               msg=request.args.get("msg"))

    @app.post("/shadow/<int:rid>")
    def shadow_save(rid):
        if "human_reply" in request.form:
            svc.set_human_reply(rid, request.form["human_reply"])
        if request.form.get("verdict"):
            svc.set_verdict(rid, request.form["verdict"])
        return redirect("/shadow#r" + str(rid))

    return app


def load_dotenv(path):
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def start(background=False):
    """Set everything up and return (server, url, service). With background=False the caller
    just calls server.serve_forever(); the desktop app runs it on a thread instead."""
    from werkzeug.serving import make_server
    load_dotenv(cfgmod.ROOT / ".env")
    cfg = cfgmod.load()
    cfgmod.ROOT.mkdir(parents=True, exist_ok=True)
    if os.name != "nt" and not (cfgmod.ROOT / "run.py").exists():
        os.chmod(cfgmod.ROOT, 0o700)          # reviews, keys and backups: this user only (not a source checkout)
    d = cfg["dashboard"]
    host = os.environ.get("MAITRE_HOST") or d["host"]
    port = int(os.environ.get("MAITRE_PORT") or d["port"])
    pw_env = d.get("password_env", "DASHBOARD_PASSWORD")
    if host not in LOCAL_HOSTS and not os.environ.get(pw_env):
        raise SystemExit(f"Refusing to listen on {host} without a password: anyone on the network could approve "
                         f"replies. Set {pw_env} and start again.")
    windowless = sys.stdout is None
    if windowless:  # started without a console: the log file is the only output
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
        os.environ["MAITRE_NO_BROWSER"] = "1"
    logs.setup(cfgmod.ROOT, console=not windowless)
    svc = Service(cfg, db_path=str(cfgmod.ROOT / "reviews.db"))
    (cfgmod.ROOT / "inbox").mkdir(exist_ok=True)

    def loop():
        last = 0
        try:
            svc.startup_check()
        except Exception as e:
            log.warning("Start-up check failed: %s", e)
        while True:
            try:
                if time.time() - last >= svc.cfg["policy"]["poll_minutes"] * 60:
                    last = time.time()
                    try:
                        svc.poll()
                        if svc.source.can_post and not svc.db.count_examples("past"):
                            svc.learn_from_google()           # first connection: learn how the team writes
                        if svc.source.can_post and not svc.cfg.get("history_loaded"):
                            svc.backfill_history()            # first connection: remember returning guests
                            svc.cfg["history_loaded"] = True
                            cfgmod.save(svc.cfg)
                    except Exception as e:
                        log.warning("Check for reviews failed: %s", e)
                for name, note in importer.scan_inbox(svc, cfgmod.ROOT / "inbox"):
                    log.info("Inbox file %s: %s", name, note)
                svc.post_due()
                svc.remind_unattended()
                svc.weekly_digest()
                svc.beat()
                backup.daily(svc.db.path, cfgmod.ROOT)
            except Exception as e:
                log.exception("Background loop error: %s", e)
            time.sleep(30)

    server = make_server(host, port, create_app(svc), threaded=True)   # fails fast if the port is taken
    threading.Thread(target=loop, daemon=True).start()
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}"
    log.info("%s %s running at %s (data folder: %s)", PRODUCT, __version__, url, cfgmod.ROOT)
    return server, url, svc


def run():
    server, url, _ = start()
    if url.startswith(("http://127.0.0.1", "http://localhost")) and not os.environ.get("MAITRE_NO_BROWSER"):
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    server.serve_forever()
