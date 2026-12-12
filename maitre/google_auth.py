"""In-app "Sign in with Google": OAuth, then finds the account and locations by itself.

The OAuth client (who the app is) comes from GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET, or from
a client_secret.json pasted into the setup guide. A product that ships its own approved client
gives its users a plain one-click sign-in; a self-hoster supplies their own once.
"""
import json
import os

import requests

from .config import ROOT, write_private

SCOPE = ["https://www.googleapis.com/auth/business.manage"]
ACCOUNTS = "https://mybusinessaccountmanagement.googleapis.com/v1/accounts"
LOCATIONS = "https://mybusinessbusinessinformation.googleapis.com/v1/{account}/locations"

_pending = {}   # oauth state -> Flow (kept in memory between redirect and callback)


def _path(g, key):
    p = ROOT / g[key]
    return p


def client_config(g):
    cid, sec = os.environ.get("GOOGLE_CLIENT_ID", ""), os.environ.get("GOOGLE_CLIENT_SECRET", "")
    if cid and sec:
        return {"web": {"client_id": cid, "client_secret": sec,
                        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                        "token_uri": "https://oauth2.googleapis.com/token"}}
    p = _path(g, "client_secret_file")
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if "web" in data or "installed" in data:
                return data
        except ValueError:
            pass
    return None


def save_client_json(g, text):
    """Validates a pasted client_secret.json. Returns an error message, or None when saved."""
    try:
        data = json.loads(text)
    except ValueError:
        return "That doesn't look like the JSON file from Google. Open it in Notepad and paste everything."
    inner = data.get("web") or data.get("installed")
    if not inner or not inner.get("client_id") or not inner.get("client_secret"):
        return "That file has no client ID. Create an OAuth client of type Desktop app and download its JSON."
    write_private(_path(g, "client_secret_file"), json.dumps(data))
    return None


def connected(g):
    return _path(g, "token_file").exists()


def _allow_http_if_local(redirect_uri):
    """Google allows a plain-http redirect only to this computer. Anywhere else the sign-in must use
    https, so the library's safety check stays on (put Maitre behind HTTPS, see the README)."""
    from urllib.parse import urlparse
    if urlparse(redirect_uri).hostname in ("127.0.0.1", "localhost", "::1"):
        os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
    else:
        os.environ.pop("OAUTHLIB_INSECURE_TRANSPORT", None)


def start(g, redirect_uri):
    from google_auth_oauthlib.flow import Flow
    _allow_http_if_local(redirect_uri)
    flow = Flow.from_client_config(client_config(g), scopes=SCOPE, redirect_uri=redirect_uri)
    url, state = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    _pending[state] = flow
    return url


def finish(g, state, authorization_response):
    """Exchanges the code, saves the token, and returns the locations the user can manage."""
    flow = _pending.pop(state, None)
    if flow is None:
        raise RuntimeError("That sign-in expired. Please try again.")
    _allow_http_if_local(flow.redirect_uri)
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
    flow.fetch_token(authorization_response=authorization_response)
    write_private(_path(g, "token_file"), flow.credentials.to_json())
    return discover(flow.credentials.token)


def discover(token):
    h = {"Authorization": f"Bearer {token}"}
    out = []
    r = requests.get(ACCOUNTS, headers=h, timeout=30)
    r.raise_for_status()
    for a in r.json().get("accounts", []):
        lr = requests.get(LOCATIONS.format(account=a["name"]), headers=h, timeout=30,
                          params={"readMask": "name,title,storefrontAddress", "pageSize": 100})
        lr.raise_for_status()
        for loc in lr.json().get("locations", []):
            addr = (loc.get("storefrontAddress") or {})
            where = ", ".join(x for x in [(addr.get("addressLines") or [""])[0], addr.get("locality", "")] if x)
            out.append(dict(account=a["name"], location=loc["name"], title=loc.get("title", loc["name"]), where=where))
    return out


def disconnect(g):
    p = _path(g, "token_file")
    if p.exists():
        p.unlink()
