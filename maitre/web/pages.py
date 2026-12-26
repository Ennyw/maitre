"""Insights, Regulars, Diagnostics and the Shadow check."""
from urllib.parse import urlencode

from flask import Response, redirect, render_template, request

from .. import config as cfgmod
from .. import __version__, backup, egress, guests, logs, poster
from ..generator import friendly_error

from .common import PRODUCT, _ns, ago, ai_health, poll_summary


def register(app, svc, h):
    go = h.go
    @app.post("/review/<int:rid>/claim")
    def claim(rid):
        svc.claim(rid, request.form.get("name", ""))
        return go("Noted: someone is on it")

    @app.get("/insights")
    def insights_page():
        from ..insights import build
        return render_template("insights.html", page="insights", ins=_ns(build(svc.db.list(None, 3000))))

    @app.get("/regulars")
    def regulars_page():
        rows = svc.db.list(None, 5000)
        g = guests.regulars(rows)
        return render_template("regulars.html", page="regulars", regs=g, total=len(rows), msg=request.args.get("msg"),
                               slipping=sum(1 for x in g if x["slipping"]), quiet=sum(1 for x in g if x["quiet"]),
                               can_load=bool(getattr(svc.source, "fetch_history", None)))

    @app.get("/posters")
    def posters_page():
        """Turns a great review into something to print or post. Drawn in the page, so nothing leaves this PC."""
        rows = poster.candidates(svc.db.list(None, 5000))
        want = request.args.get("id", type=int)
        return render_template("posters.html", page="posters", rows=rows,
                               first=want if any(r["id"] == want for r in rows) else (rows[0]["id"] if rows else 0),
                               missed=bool(want) and all(r["id"] != want for r in rows))

    @app.get("/static-font/<name>.woff2")
    def poster_font(name):
        if name not in ("bold", "menu", "chalk", "ticket"):
            return Response("Not found", 404)
        return Response((cfgmod.DEFAULTS / f"font-{name}.woff2").read_bytes(), mimetype="font/woff2",
                        headers={"Cache-Control": "max-age=86400"})

    @app.post("/history/backfill")
    def history_backfill():
        """Loads the listing's earlier reviews as guest history. Read-only; nothing is drafted or posted."""
        try:
            n = svc.backfill_history()
        except Exception as e:
            return redirect("/regulars?" + urlencode({"msg": "Couldn't load your review history: " + friendly_error(e)}))
        svc.cfg["history_loaded"] = True
        cfgmod.save(svc.cfg)
        return redirect("/regulars?" + urlencode({"msg": f"Added {n} earlier review{'s' if n != 1 else ''} to your guest history."}))

    @app.get("/diagnostics")
    def diagnostics():
        return render_template("diagnostics.html", page="settings", checks=[_ns(c) for c in health_checks()],
                               problems=logs.recent(), log_path=str(cfgmod.ROOT / "maitre.log"), msg=request.args.get("msg"))

    @app.get("/privacy")
    def privacy_page():
        """Every connection Maitre has made to another computer: where, why, and what kind of data went."""
        rows = egress.summary()
        internet = [r for r in rows if not r["local"]]
        return render_template("privacy.html", page="settings", rows=rows, internet=internet,
                               recent=egress.recent(200), total=len(egress.recent()), keep=egress.MAX_KEEP)

    def health_checks():
        """Plain checks a person (or someone helping them) can read. ok: True, False, or None for info."""
        out = [dict(name="Version", ok=None, detail=f"{PRODUCT} {__version__}"),
               dict(name="Data folder", ok=None, detail=str(cfgmod.ROOT))]
        h = ai_health(svc.cfg)
        out.append(dict(name="AI", ok=h["ok"], detail=h["label"]))
        p = svc.last_poll
        if svc.source.can_post:
            out.append(dict(name="Last check for reviews", ok=None if not p else bool(p.get("ok")),
                            detail=poll_summary(p) + (f" ({ago(p['at'])})" if p else "") if p else "Not checked yet since start-up."))
        else:
            out.append(dict(name="Reviews", ok=None, detail="Added by hand or imported (not connected to Google)."))
        c = svc.db.counts()
        out.append(dict(name="Reviews stored", ok=None, detail=f"{sum(c.values())} in total, {c.get('needs_human', 0) + c.get('error', 0)} waiting for a person"))
        errs = c.get("error", 0)
        if errs:
            out.append(dict(name="Failed posts", ok=False, detail=f"{errs} repl{'y' if errs == 1 else 'ies'} could not be posted. Open the inbox to retry."))
        b = backup_info()
        out.append(dict(name="Backups", ok=bool(b), detail=b or "No backup yet. One is made each day while Maitre runs."))
        pol = svc.cfg["policy"]
        mode = "Test mode (nothing is posted)" if pol.get("dry_run") else ("Automatic replies" if pol.get("mode") == "auto" else "A person approves every reply")
        out.append(dict(name="Sending", ok=None, detail=mode + (", paused" if pol.get("paused") else "")))
        return out

    def backup_info():
        last = backup.latest(cfgmod.ROOT)
        return f"Latest {ago(last['at'])}, {len(backup.listing(cfgmod.ROOT))} kept in {backup.folder(cfgmod.ROOT)}" if last else ""

    @app.get("/shadow")
    def shadow():
        rows = [r for r in svc.db.list(None, 300) if r.get("draft")]
        graded = [r for r in rows if r.get("shadow_verdict")]
        stats = {"total": len(rows), "would_auto": sum(1 for r in rows if r.get("would_auto")),
                 "with_reply": sum(1 for r in rows if r.get("human_reply")),
                 "good": sum(1 for r in graded if r["shadow_verdict"] == "good"),
                 "bad": sum(1 for r in graded if r["shadow_verdict"] == "bad"),
                 "auto_good": sum(1 for r in graded if r.get("would_auto") and r["shadow_verdict"] == "good"),
                 "auto_bad": sum(1 for r in graded if r.get("would_auto") and r["shadow_verdict"] == "bad")}
        return render_template("shadow.html", page="shadow", rows=[_ns(r) for r in rows], s=_ns(stats),
                               msg=request.args.get("msg"))

    @app.post("/shadow/<int:rid>")
    def shadow_save(rid):
        if "human_reply" in request.form:
            svc.set_human_reply(rid, request.form["human_reply"])
        if request.form.get("verdict"):
            svc.set_verdict(rid, request.form["verdict"])
        return redirect("/shadow#r" + str(rid))
