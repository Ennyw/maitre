"""The inbox, review actions, Check now, the pause switches, CSV export and adding reviews."""
import csv
import io
from datetime import datetime, timedelta, timezone

from flask import Response, redirect, render_template, request, url_for

from .. import config as cfgmod
from .. import guests, importer, poster
from ..generator import friendly_error

from .common import _dt, DONE, TITLES, _ns, poll_summary


def register(app, svc, h):
    checklist, counts, go, health = h.checklist, h.counts, h.go, h.health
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
                               ai_warn=None if health()["ok"] else health(),
                               posters={x["id"] for x in poster.candidates(allr, 500)},
                               clean=svc.clean_ready() if tab == "needs_human" else [])

    @app.post("/review/<int:rid>/approve")
    def approve(rid):
        ok = svc.approve(rid, request.form["text"])
        return go("Reply sent" if ok else "Could not send, see the error on the review")

    @app.post("/review/approve-clean")
    def approve_clean():
        ids = [int(x) for x in request.form.getlist("ids") if x.isdigit()]
        sent, failed = svc.approve_clean(ids)
        msg = f"Sent {sent} repl{'y' if sent == 1 else 'ies'}" if sent else "Nothing was sent"
        if failed:
            msg += f"; {failed} could not be sent, see the error on each"
        return go(msg)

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
