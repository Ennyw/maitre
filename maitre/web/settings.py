"""Settings: saving, testing the AI and alerts, learning the team's voice, updates."""
import os

from flask import render_template, request

from .. import config as cfgmod
from ..envfile import set_key
from ..generator import CLAUDE_MODELS, friendly_error
from ..settings_form import apply_form
from .. import business
from ..tones import tone_key

from .common import PROVIDERS, SOURCES, _ns, _updater_view, ai_health


def register(app, svc, h):
    drop_health, g_state, go, run_ai_test = h.drop_health, h.g_state, h.go, h.run_ai_test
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
        from ..notify import send_alert
        sent = send_alert(svc.cfg, "Maitre test alert", "If you can read this, alerts are working.")
        return settings_page("Test alert sent to: " + ", ".join(sent) if sent else
                             "No alert could be sent. Turn on a channel and check its details.", anchor="alerts")

    @app.post("/settings/test-reputation")
    def settings_test_reputation():
        from ..sources import ReputationSource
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
        from .. import updater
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
        from .. import updater
        save_form()
        if updater.is_store():
            return settings_page("This copy came from the Microsoft Store, which installs updates.", anchor="updates")
        rel = updater.check()
        if updater.STATE["error"]:
            return settings_page("Couldn't check for updates. Is the internet connection working?", anchor="updates")
        if rel:
            return settings_page(f"Version {rel['version']} is available. " + (
                "It installs by itself shortly." if updater.can_self_update() and svc.cfg.get("updates", {}).get("auto", True)
                else "Download it from the releases page."), anchor="updates")
        return settings_page("Maitre is up to date.", anchor="updates")
