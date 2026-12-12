import sys
import hmac
import secrets
import os
import threading
import time
from datetime import timedelta
from types import SimpleNamespace
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, Response, g, redirect, render_template, request, session, url_for

from . import config as cfgmod
from . import google_auth as gauth
from . import __version__, account, backup, egress, importer, logs, phone
from .logs import log
from .terms import TERMS_VERSION
from .generator import friendly_error
from .service import Service
from . import business
from .tones import tone_key

from .web.common import BRAND, DONE, PRODUCT, PROVIDERS, SOURCES, TABS, TITLES, _ns, _updater_view, ago, ai_health, brand_tokens, poll_summary  # noqa: F401  (re-exported)
from .web import accounts, dashboard, pages, phone as phone_views, settings as settings_views, setup



SHOW_HOOK = None   # set by the desktop app: brings its window to the front


def _allowed_hosts(cfg):
    """Host names the dashboard answers to. On this computer only: the loopback names. Listening
    more widely (behind a password): any name, unless MAITRE_ALLOWED_HOSTS lists them (comma separated)."""
    extra = {h.strip().lower() for h in os.environ.get("MAITRE_ALLOWED_HOSTS", "").split(",") if h.strip()}
    bind = (os.environ.get("MAITRE_HOST") or cfg["dashboard"].get("host") or "127.0.0.1").strip("[]").lower()
    if bind in LOCAL_HOSTS:
        return {"127.0.0.1", "localhost", "::1"} | extra
    return extra or None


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
        g.phone = None
        if host in phone.hosts():
            # Reached through the phone address: only the phone pages, and only for a paired phone.
            if not request.path.startswith(PHONE_PATHS):
                return Response("Not found", 404)
            g.phone = phone.device_for(request.cookies.get(phone.COOKIE)) or False
            if g.phone is False and not request.path.startswith(PHONE_OPEN):
                return redirect("/pair")
        elif allowed_hosts is not None and host not in allowed_hosts:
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
        if not pw or g.get("phone") is not None:      # the phone address has its own pairing check
            return
        a = request.authorization
        if not a or not hmac.compare_digest(a.password or "", pw):
            return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="Reviews"'})

    def terms_ok():
        return (svc.cfg.get("terms_accepted") or {}).get("version") == TERMS_VERSION

    @app.before_request
    def terms_gate():
        """Nobody gets to the app until they have agreed to the current terms."""
        if terms_ok() or g.get("phone") is not None or request.path.startswith(("/terms", "/static", "/_show")):
            return
        return redirect("/terms")

    @app.before_request
    def account_gate():
        """After the terms: create an account on first use, and sign in after that."""
        if not svc.cfg.get("require_account", True) or g.get("phone") is not None or request.path.startswith(
                ("/terms", "/static", "/_show", "/account/create", "/account/login", "/account/reset")):
            return
        if not account.exists():
            return redirect("/account/create")
        if not session.get("signed_in"):
            return redirect("/account/login")

    @app.before_request
    def gate():
        """Brand-new installs go through the setup guide first."""
        if (svc.cfg.get("onboarded") or g.get("phone") is not None
                or request.path.startswith(("/welcome", "/static", "/google", "/terms", "/account", "/m", "/pair"))
                or request.method != "GET"):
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

    h = SimpleNamespace(go=go, health=health, drop_health=drop_health, checklist=checklist, run_ai_test=run_ai_test,
                        counts=counts, gcfg=gcfg, g_state=g_state, wiz=wiz, STEPS=STEPS, KEY_VARS=KEY_VARS,
                        allowed_hosts=allowed_hosts, terms_ok=terms_ok)
    for area in (dashboard, setup, accounts, settings_views, pages, phone_views):
        area.register(app, svc, h)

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
PHONE_PATHS = ("/m/", "/pair", "/manifest.webmanifest", "/sw.js", "/phone-icon")   # what the phone address serves
PHONE_OPEN = ("/pair", "/manifest.webmanifest", "/sw.js", "/phone-icon")           # ...before a phone is paired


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
    egress.install(cfgmod.ROOT, lambda: svc.cfg)         # Settings > What left this PC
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
