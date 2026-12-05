import os
import smtplib
from email.message import EmailMessage


def notify_human(cfg, review, reasons):
    n = cfg["notify"]
    if not n.get("email_enabled"):
        return
    try:
        m = EmailMessage()
        m["Subject"] = f"[Review needs attention] {review['rating']}★ from {review['reviewer']}"
        m["From"] = n["from"]
        m["To"] = ", ".join(n["to"])
        d = cfg["dashboard"]
        m.set_content(
            f"{review['rating']}★ review from {review['reviewer']}:\n\n{review['text']}\n\n"
            f"Why it was flagged:\n- " + "\n- ".join(reasons) +
            f"\n\nOpen the dashboard: http://{d['host']}:{d['port']}/")
        with smtplib.SMTP(n["smtp_host"], n["smtp_port"], timeout=20) as s:
            s.starttls()
            if n.get("smtp_user"):
                s.login(n["smtp_user"], os.environ.get(n["smtp_password_env"], ""))
            s.send_message(m)
    except Exception as e:  # notifications must never break processing
        print("[notify] failed:", e)
