"""Google sign-in and the first-run setup guide."""
from urllib.parse import parse_qs, urlencode, urlparse

from flask import redirect, render_template, request, url_for

from .. import config as cfgmod
from .. import google_auth as gauth
from ..envfile import set_key
from ..generator import friendly_error
from .. import business



def register(app, svc, h):
    KEY_VARS, STEPS, drop_health, g_state, gcfg, run_ai_test, wiz = h.KEY_VARS, h.STEPS, h.drop_health, h.g_state, h.gcfg, h.run_ai_test, h.wiz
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
