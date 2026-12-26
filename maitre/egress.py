"""What left this PC: a record of every connection Maitre makes to another computer.

install() hooks the libraries every outgoing call goes through (requests, httpx or httpx2 under the Claude SDK, and smtplib
for email alerts), so a new feature can't forget to log itself. Each entry keeps only the host, what that service
is for, what kind of data goes there, the size sent and whether it worked. Never the body, the path or the query
string, because those can hold review text, tokens or keys (a Telegram bot token is part of its URL path).

Entries are kept in memory and in egress.jsonl in the data folder (the newest MAX_KEEP), so the record survives a
restart. Settings > What left this PC shows them.
"""
import collections
import ipaddress
import json
import logging
import threading
from datetime import datetime, timezone
from urllib.parse import urlsplit

log = logging.getLogger("maitre.egress")

MAX_KEEP = 2000
_lock = threading.Lock()
_recent = collections.deque(maxlen=MAX_KEEP)
_state = {"path": None, "installed": False, "since_trim": 0}

AI = ("The review text and star rating, and your business details and tone, to draft a reply. Names, emails and "
      "phone numbers are replaced with placeholders unless you turned that off in Settings > AI")
# host (or a parent domain) -> (what it is, what Maitre sends there)
KNOWN = {
    "api.anthropic.com": ("AI: Claude (Anthropic)", AI),
    "generativelanguage.googleapis.com": ("AI: Google Gemini", AI),
    "api.groq.com": ("AI: Groq", AI),
    "api.openai.com": ("AI: OpenAI", AI),
    "mybusiness.googleapis.com": ("Google Business Profile", "Your Google sign-in; replies you approved or allowed to post"),
    "mybusinessaccountmanagement.googleapis.com": ("Google Business Profile", "Your Google sign-in, to find your listing"),
    "mybusinessbusinessinformation.googleapis.com": ("Google Business Profile", "Your Google sign-in, to find your listing"),
    "oauth2.googleapis.com": ("Google sign-in", "Your Google sign-in, to keep it current"),
    "accounts.google.com": ("Google sign-in", "Your Google sign-in"),
    "api.reputation.com": ("Reputation (your account)", "Your Reputation key; replies you approved or allowed to post"),
    "api-eu.reputation.com": ("Reputation (your account)", "Your Reputation key; replies you approved or allowed to post"),
    "api.telegram.org": ("Alert: Telegram", "The alert message you chose in Settings > Alerts"),
    "hooks.slack.com": ("Alert: Slack", "The alert message you chose in Settings > Alerts"),
    "api.github.com": ("Update check (GitHub)", "Nothing about you or your reviews: asks for the newest version"),
    "github.com": ("Update download (GitHub)", "Nothing about you or your reviews"),
    "objects.githubusercontent.com": ("Update download (GitHub)", "Nothing about you or your reviews"),
    "release-assets.githubusercontent.com": ("Update download (GitHub)", "Nothing about you or your reviews"),
    "hc-ping.com": ("Heartbeat ping", "An empty 'still running' ping, nothing else"),
    "healthchecks.io": ("Heartbeat ping", "An empty 'still running' ping, nothing else"),
}


def is_local(host):
    """True for this PC and the local network: those calls never reach the internet."""
    h = (host or "").strip("[]").lower()
    if h in ("localhost", "") or h.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_loopback or ip.is_private or ip.is_link_local
    except ValueError:
        return False


def classify(host, cfg=None):
    """(what it is, what is sent) for a host."""
    h = (host or "").lower()
    if is_local(h):
        return ("This PC or your own network", "Stays off the internet (for example a model running in Ollama)")
    parts = h.split(".")
    for i in range(len(parts) - 1):
        hit = KNOWN.get(".".join(parts[i:]))
        if hit:
            return hit
    if cfg:
        n = cfg.get("notify", {})
        if n.get("email_enabled") and h == str(n.get("smtp_host", "")).lower():
            return ("Alert: email", "The alert message you chose in Settings > Alerts")
        ai = cfg.get("ai", {}) if isinstance(cfg.get("ai"), dict) else {}
        base = str(ai.get("base_url") or "")
        if base and urlsplit(base).hostname == h:
            return ("AI: your own server", AI)
    return ("Other", "Unrecognised address: check where it came from")


def record(host, method="", size=0, ok=True, status=""):
    cfg = _state.get("cfg")
    try:
        cfg = cfg() if callable(cfg) else cfg
    except Exception:
        cfg = None
    what, sends = classify(host, cfg)
    e = dict(at=datetime.now(timezone.utc).isoformat(timespec="seconds"), host=host or "?", what=what, sends=sends,
             method=method, bytes=int(size or 0), ok=bool(ok), status=str(status)[:40], local=is_local(host))
    with _lock:
        _recent.append(e)
        path = _state["path"]
        if path:
            try:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(e) + "\n")
                _state["since_trim"] += 1
                if _state["since_trim"] >= 200:
                    _state["since_trim"] = 0
                    _trim(path)
            except OSError as err:
                log.warning("Couldn't write the connection record: %s", err)
    return e


def _trim(path):
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) > MAX_KEEP:
            path.write_text("\n".join(lines[-MAX_KEEP:]) + "\n", encoding="utf-8")
    except OSError:
        pass


def recent(limit=None):
    """Entries, newest first."""
    with _lock:
        out = list(reversed(_recent))
    return out[:limit] if limit else out


def summary():
    """One row per destination: what it is, what goes there, how often, when last, and bytes sent."""
    rows = {}
    for e in recent():
        r = rows.setdefault(e["host"], dict(host=e["host"], what=e["what"], sends=e["sends"], local=e["local"],
                                            count=0, bytes=0, last=e["at"], failed=0))
        r["count"] += 1
        r["bytes"] += e["bytes"]
        r["failed"] += 0 if e["ok"] else 1
    out = sorted(rows.values(), key=lambda r: r["last"], reverse=True)
    return sorted(out, key=lambda r: r["local"])       # the internet first, newest first within each


def _body_size(body):
    if body is None:
        return 0
    if isinstance(body, (bytes, bytearray)):
        return len(body)
    if isinstance(body, str):
        return len(body.encode("utf-8", "replace"))
    return 0     # a stream or file: size unknown


def install(folder=None, cfg=None):
    """Starts recording. cfg is the settings dict, or a function returning the current one. Safe to call more than once; a later call can point at a new folder or config."""
    if cfg is not None:
        _state["cfg"] = cfg
    if folder is not None:
        from pathlib import Path
        path = Path(folder) / "egress.jsonl"
        with _lock:
            _state["path"] = path
            _recent.clear()
            try:
                for line in path.read_text(encoding="utf-8").splitlines()[-MAX_KEEP:]:
                    try:
                        _recent.append(json.loads(line))
                    except ValueError:
                        pass
            except OSError:
                pass
    if _state["installed"]:
        return
    _state["installed"] = True
    _hook_requests()
    _hook_httpx()
    _hook_smtp()


def _hook_requests():
    try:
        import requests
    except ImportError:
        return
    orig = requests.Session.send

    def send(self, request, **kw):
        host = urlsplit(request.url).hostname
        size = _body_size(request.body)
        try:
            r = orig(self, request, **kw)
        except Exception as e:
            record(host, request.method, size, ok=False, status=type(e).__name__)
            raise
        record(host, request.method, size, ok=r.status_code < 400, status=r.status_code)
        return r

    requests.Session.send = send


# The Claude SDK has moved from httpx to its fork httpx2; other libraries may still bring httpx. Hook whichever exist.
HTTPX_MODULES = ("httpx", "httpx2")


def _request_size(request):
    try:
        return len(request.content)
    except Exception:
        return 0     # a streamed body: size unknown


def _hook_httpx():
    import importlib
    for name in HTTPX_MODULES:
        try:
            mod = importlib.import_module(name)
        except ImportError:
            continue
        _hook_httpx_client(mod.Client)
        if hasattr(mod, "AsyncClient"):
            _hook_httpx_async(mod.AsyncClient)


def _hook_httpx_client(cls):
    if getattr(cls.send, "_maitre_egress", False):
        return
    orig = cls.send

    def send(self, request, **kw):
        host, size = request.url.host, _request_size(request)
        try:
            r = orig(self, request, **kw)
        except Exception as e:
            record(host, request.method, size, ok=False, status=type(e).__name__)
            raise
        record(host, request.method, size, ok=r.status_code < 400, status=r.status_code)
        return r

    send._maitre_egress = True
    cls.send = send


def _hook_httpx_async(cls):
    if getattr(cls.send, "_maitre_egress", False):
        return
    orig = cls.send

    async def send(self, request, **kw):
        host, size = request.url.host, _request_size(request)
        try:
            r = await orig(self, request, **kw)
        except Exception as e:
            record(host, request.method, size, ok=False, status=type(e).__name__)
            raise
        record(host, request.method, size, ok=r.status_code < 400, status=r.status_code)
        return r

    send._maitre_egress = True
    cls.send = send


def _hook_smtp():
    import smtplib
    orig = smtplib.SMTP.sendmail

    def sendmail(self, from_addr, to_addrs, msg, *a, **kw):
        host = getattr(self, "_host", "") or "email server"
        size = _body_size(msg)
        try:
            out = orig(self, from_addr, to_addrs, msg, *a, **kw)
        except Exception as e:
            record(host, "SMTP", size, ok=False, status=type(e).__name__)
            raise
        record(host, "SMTP", size, ok=True, status="sent")
        return out

    smtplib.SMTP.sendmail = sendmail
