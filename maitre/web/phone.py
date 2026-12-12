"""Phone pages (/m/...), pairing (/pair) and the PC's Phone settings page (/settings/phone)."""
import json

from flask import Response, g, make_response, redirect, render_template, request, url_for

from .. import config as cfgmod
from .. import phone
from .common import DONE, PRODUCT

QUEUE = ["needs_human", "error"]


def _secure():
    return request.is_secure or request.headers.get("X-Forwarded-Proto", "").lower() == "https"


def register(app, svc, h):
    terms_ok = h.terms_ok

    def queue():
        return svc.db.list(QUEUE, 200)

    # ---- the phone ---------------------------------------------------------------
    @app.get("/m/")
    def m_index():
        if not terms_ok():
            return render_template("m_note.html", title="Almost there",
                                   text="Finish setting up Maitre on the PC first, then come back here.")
        c = svc.db.counts()
        return render_template("m_list.html", reviews=queue(), msg=request.args.get("msg"),
                               scheduled=c.get("auto_scheduled", 0), done=sum(c.get(x, 0) for x in DONE),
                               can_post=svc.source.can_post, last=svc.last_poll, device=g.get("phone"))

    @app.get("/m/r/<int:rid>")
    def m_review(rid):
        r = svc.db.get(rid)
        if not r:
            return redirect(url_for("m_index", msg="That review is gone"))
        return render_template("m_review.html", r=r, can_post=svc.source.can_post,
                               open=r["status"] in ("needs_human", "error", "auto_scheduled"))

    def back(msg):
        return redirect(url_for("m_index", msg=msg))

    @app.post("/m/r/<int:rid>/approve")
    def m_approve(rid):
        text = request.form.get("text", "").strip()
        if not text:
            return back("The reply was empty, so nothing was sent")
        return back("Reply sent" if svc.approve(rid, text) else "Could not send. Open it on the PC to see why")

    @app.post("/m/r/<int:rid>/posted")
    def m_posted(rid):
        return back("Marked as posted" if svc.mark_posted(rid, request.form.get("text", "")) else "Already handled")

    @app.post("/m/r/<int:rid>/skip")
    def m_skip(rid):
        svc.skip(rid)
        return back("Skipped. You can bring it back from the PC.")

    @app.post("/m/unpair")
    def m_unpair():
        dev = g.get("phone")
        if dev:
            phone.remove(dev["id"])
        resp = make_response(redirect("/pair"))
        resp.delete_cookie(phone.COOKIE, path="/")
        return resp

    # ---- pairing -----------------------------------------------------------------
    @app.route("/pair", methods=["GET", "POST"])
    def pair():
        if g.get("phone"):
            return redirect(url_for("m_index"))
        err = None
        if request.method == "POST":
            try:
                token, _dev = phone.pair(request.form.get("code", ""), request.form.get("name", ""))
            except ValueError as e:
                err = str(e)
            else:
                resp = make_response(redirect(url_for("m_index", msg="Paired. Add Maitre to your home screen.")))
                resp.set_cookie(phone.COOKIE, token, max_age=400 * 86400, path="/", httponly=True,
                                secure=_secure() or g.get("phone") is not None, samesite="Strict")
                return resp
        return render_template("m_pair.html", code=request.values.get("code", ""), err=err,
                               on_phone_address=g.get("phone") is not None)

    # ---- installable app (PWA) ---------------------------------------------------
    @app.get("/manifest.webmanifest")
    def manifest():
        name = svc.cfg["restaurant"].get("name") or PRODUCT
        body = {"name": f"{PRODUCT} · {name}", "short_name": PRODUCT, "start_url": "/m/", "scope": "/",
                "display": "standalone", "background_color": "#F7F7F5", "theme_color": "#111111",
                "icons": [{"src": f"/phone-icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png", "purpose": "any maskable"}
                          for n in (192, 512)]}
        return Response(json.dumps(body), mimetype="application/manifest+json")

    @app.get("/sw.js")
    def service_worker():
        # Network only: review text is never cached on the phone. Offline, a short note is shown instead.
        js = """const OFFLINE = '<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">'
  + '<body style="font:16px system-ui;padding:32px;color:#111">'
  + '<h1 style="font-size:22px">Can\\u2019t reach Maitre</h1>'
  + '<p>Your phone needs to reach the PC running Maitre. Check the PC is on and the phone is connected '
  + '(for example, Tailscale is switched on), then pull down to try again.</p></body>';
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.mode !== 'navigate') return;
  e.respondWith(fetch(e.request).catch(() => new Response(OFFLINE, {headers: {'Content-Type': 'text/html'}})));
});
"""
        return Response(js, mimetype="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/phone-icon-<int:size>.png")
    def phone_icon(size):
        if size not in (192, 512):
            return Response("Not found", 404)
        return Response((cfgmod.DEFAULTS / f"phone-icon-{size}.png").read_bytes(), mimetype="image/png",
                        headers={"Cache-Control": "public, max-age=86400"})

    # ---- the PC's settings page --------------------------------------------------
    def settings_page(code=None, err=None, msg=None):
        d = phone.load()
        host = (d["hosts"] or [""])[0]
        url = f"https://{host}/pair?code={code}" if code and host else None
        qr = None
        if url:
            import segno
            qr = segno.make(url, error="m").svg_inline(scale=5, border=2, dark="#111111", light="#ffffff")
        return render_template("phone_settings.html", page="settings", ph=d, host=host, devices=phone.devices(),
                               code=code, url=url, qr=qr, err=err, msg=msg)

    @app.get("/settings/phone")
    def phone_settings():
        return settings_page(msg=request.args.get("msg"))

    @app.post("/settings/phone")
    def phone_settings_save():
        try:
            phone.configure(request.form.get("enabled") == "1", request.form.get("host", ""))
        except ValueError as e:
            return settings_page(err=str(e))
        return redirect(url_for("phone_settings", msg="Saved"))

    @app.post("/settings/phone/pair")
    def phone_pair_start():
        if not phone.hosts():
            return settings_page(err="Switch phone access on and add its address first.")
        return settings_page(code=phone.start_pairing())

    @app.post("/settings/phone/remove/<device_id>")
    def phone_remove(device_id):
        phone.remove(device_id)
        return redirect(url_for("phone_settings", msg="Phone removed. It can no longer reach Maitre."))
