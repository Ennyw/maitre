"""The terms of use and the local account: create, sign in, reset, change password, sign out."""
from datetime import datetime, timezone
from urllib.parse import urlencode

from flask import redirect, render_template, request, session, url_for

from .. import config as cfgmod
from .. import account
from ..terms import TERMS, TERMS_VERSION



def register(app, svc, h):
    allowed_hosts, terms_ok = h.allowed_hosts, h.terms_ok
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
