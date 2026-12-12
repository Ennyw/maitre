"""Alerts to people: email, Telegram and Slack. Never allowed to break review processing."""
import logging
import os
import smtplib
from email.message import EmailMessage

log = logging.getLogger("maitre.notify")


def dashboard_url(cfg):
    d = cfg["dashboard"]
    host = "127.0.0.1" if d["host"] in ("0.0.0.0", "::") else d["host"]
    return cfg.get("notify", {}).get("dashboard_url") or f"http://{host}:{d['port']}/"


def channels(cfg):
    n = cfg.get("notify", {})
    return [c for c in ("email", "telegram", "slack") if n.get(c + "_enabled")]


def send_alert(cfg, subject, body):
    """Sends to every enabled channel. Returns the list of channels that worked."""
    import requests
    n = cfg.get("notify", {})
    ok = []
    if n.get("email_enabled"):
        try:
            m = EmailMessage()
            m["Subject"], m["From"], m["To"] = subject, n["from"], ", ".join(n["to"])
            m.set_content(body)
            with smtplib.SMTP(n["smtp_host"], n["smtp_port"], timeout=20) as s:
                s.starttls()
                if n.get("smtp_user"):
                    s.login(n["smtp_user"], os.environ.get(n["smtp_password_env"], ""))
                s.send_message(m)
            ok.append("email")
        except Exception as e:
            log.warning("Email alert failed: %s", type(e).__name__)
    if n.get("telegram_enabled"):
        try:
            tok = os.environ.get(n.get("telegram_token_env") or "TELEGRAM_BOT_TOKEN", "")
            text = (subject + "\n\n" + body)[:4000]
            r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", timeout=20,
                              json={"chat_id": n.get("telegram_chat_id", ""), "text": text,
                                    "disable_web_page_preview": True})
            r.raise_for_status()
            ok.append("telegram")
        except Exception as e:
            log.warning("Telegram alert failed: %s", type(e).__name__)   # the URL holds the bot token; never print it
    if n.get("slack_enabled"):
        try:
            hook = os.environ.get(n.get("slack_webhook_env") or "SLACK_WEBHOOK_URL", "")
            requests.post(hook, json={"text": ("*" + subject + "*\n" + body)[:3900]}, timeout=20).raise_for_status()
            ok.append("slack")
        except Exception as e:
            log.warning("Slack alert failed: %s", type(e).__name__)
    return ok


def notify_human(cfg, review, reasons, urgent=False, reminder=False):
    """Tells the team a review needs a person. With alert_detail "summary" the reviewer's name and
    words stay on this computer: the alert carries only the stars, why it was flagged and the link."""
    r = review.get("rating")
    stars = f"{r} star{'' if r == 1 else 's'}" if r else "Rating only"
    full = cfg.get("notify", {}).get("alert_detail", "full") != "summary"
    who = (review.get("reviewer") or "a guest") if full else "a guest"
    lead = "URGENT, still waiting: " if reminder else ("URGENT: " if urgent else "")
    subject = f"{lead}Review needs a person: {stars} from {who}"
    words = (review.get("text") or "(no text)") if full else "(Open Maitre to read it. Review text is not sent in alerts.)"
    body = (f"{stars} review from {who}:\n\n{words}\n\n"
            "Why it was flagged:\n- " + "\n- ".join(reasons or ["Needs a person"]) +
            f"\n\nOpen Maitre: {dashboard_url(cfg)}")
    return send_alert(cfg, subject, body)
