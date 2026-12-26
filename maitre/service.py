import inspect
import logging
import random
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import redact
from .db import DB, now
from .generator import friendly_error, make_generator
from .notify import notify_human, send_alert, channels, dashboard_url
from .sources import make_source
from .timeutil import norm_ts, parse_ts
from .triage import _kw, decide, validate_reply

log = logging.getLogger("maitre.service")

# Wording that makes a review urgent: it triggers a louder alert and a reminder if nobody picks it up.
URGENT_WORDS = ["food poisoning", "poison", "sick", "ill ", "vomit", "diarrhoea", "diarrhea", "allerg", "anaphyla",
                "hospital", "ambulance", "lawyer", "solicitor", "legal", "sue ", "police", "hygiene",
                "environmental health", "health department", "cockroach", "insect", "raw chicken", "undercooked"]


class Service:
    def __init__(self, cfg, db_path="reviews.db", source=None, generator=None):
        self.cfg = cfg
        self.db = DB(db_path)
        self.source = source or make_source(cfg)
        self.gen = generator or make_generator(cfg)
        self.lock = threading.Lock()        # one check of Google (or history load) at a time
        self.post_lock = threading.Lock()   # one post at a time, so a review is never answered twice
        self.last_poll = None      # what the most recent check of the source found
        self.fail_count = 0        # consecutive failed checks
        self.fail_alerted = False
        self.beat_file = Path(db_path).with_name("heartbeat.txt")

    def trusted_for_auto(self):
        ai = self.cfg["ai"]
        return ai["provider"] == "claude" or bool(ai.get("trust_for_auto"))

    def rebuild(self):
        """Call after settings change."""
        self.gen = make_generator(self.cfg)
        self.source = make_source(self.cfg)

    # ---- drafting with the team's own voice -------------------------------------
    def _examples(self):
        past = [e["reply"] for e in self.db.examples("past", 40)]
        random.shuffle(past)
        return {"past": past[:5], "edits": self.db.examples("edit", 3)}

    def _generate(self, rv):
        recent = self.db.recent_replies()
        takes_examples = "examples" in inspect.signature(self.gen.generate).parameters
        ex = self._examples() if takes_examples else None
        red = None
        if redact.enabled(self.cfg):            # an AI on the internet: names and contacts stay on this PC
            known = {p for n in self.db.reviewer_names() for p in redact._name_parts(n)[:1]}
            red = redact.Redactor(self.cfg["ai"].get("hide_names") or [], known)
            rv, recent, ex = red.review(rv), [red.scrub(x) for x in recent], red.examples(ex)
        analysis, reply = self.gen.generate(rv, recent, ex) if takes_examples else self.gen.generate(rv, recent)
        if red:
            analysis, reply = red.restore_obj(analysis), red.restore(reply)
        return analysis, reply

    def add_past_replies(self, text):
        """Replies the team wrote themselves, pasted in (blank line between each)."""
        n = 0
        for chunk in (text or "").replace("\r", "").split("\n\n"):
            chunk = chunk.strip()
            if len(chunk) > 15:
                self.db.add_example("past", chunk)
                n += 1
        return n

    def learn_from_google(self, limit=50):
        """Imports the replies a human already posted on Google, as style examples. Returns how many."""
        fetch = getattr(self.source, "fetch_replied", None)
        if not fetch:
            return 0
        have = {e["reply"] for e in self.db.examples("past", 500)}
        n = 0
        for rv in fetch(limit):
            if rv["reply"] not in have and (rv.get("rating") or 0) >= 4:
                self.db.add_example("past", rv["reply"], rv.get("text", ""))
                have.add(rv["reply"])
                n += 1
        return n

    def backfill_history(self):
        """Stores the listing's earlier reviews as guest history, with no drafting and nothing posted.
        Answered reviews become 'replied_on_google'; unanswered ones that are too old to chase become
        'history'. Recent unanswered reviews are left for the normal check to draft. Returns how many were added."""
        fetch = getattr(self.source, "fetch_history", None)
        if not fetch:
            return 0
        cutoff = datetime.now(timezone.utc) - timedelta(days=self.cfg["policy"].get("max_age_days", 30))
        n = 0
        with self.lock:
            for rv in fetch():
                if self.db.exists(rv["source_id"]):
                    continue
                when = norm_ts(rv.get("created_at"), datetime.now(timezone.utc))
                base = dict(source_id=rv["source_id"], reviewer=rv.get("reviewer", ""), rating=rv.get("rating"),
                            text=rv.get("text", ""), created_at=when, platform=rv.get("platform"), reasons=[])
                if rv.get("reply"):
                    self.db.insert(**base, status="replied_on_google", human_reply=rv["reply"])
                elif parse_ts(when) < cutoff:
                    self.db.insert(**base, status="history")
                else:
                    continue
                n += 1
        return n

    # ---- ingest -------------------------------------------------------------
    def add_manual(self, reviewer, rating, text, created_at=None):  # created_at: ISO text, default now
        """Add one review by hand (assisted mode). Returns its id."""
        import uuid
        rv = dict(source_id="manual-" + uuid.uuid4().hex[:10], reviewer=reviewer.strip(),
                  rating=int(rating), text=(text or "").strip(),
                  created_at=created_at or datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return self._process(rv)        # unique id, so it needn't wait for a running check of Google

    def poll(self):
        """Fetch unreplied reviews and draft + triage the new ones, newest first.

        Reviews that are already answered on Google (a manager replied directly) are dropped from
        the queue, and at most `max_per_poll` new reviews are handled per run so a first connection
        with a backlog works through the newest ones first without flooding the AI's rate limit."""
        with self.lock:
            pol = self.cfg["policy"]
            cutoff = datetime.now(timezone.utc) - timedelta(days=pol.get("max_age_days", 30))
            try:
                fetched = self.source.fetch_unreplied()
            except Exception as e:
                self.last_poll = dict(at=now(), ok=False, error=friendly_error(e))
                self._failed(friendly_error(e))
                raise
            self._succeeded()
            answered = self._reconcile(fetched, cutoff)
            fresh, old, known = [], 0, 0
            for rv in fetched:
                d = parse_ts(rv.get("created_at"))
                if d is None:
                    d = datetime.now(timezone.utc)        # unreadable date: treat as new, never as old
                if self.db.exists(rv["source_id"]):
                    known += 1
                elif d < cutoff:
                    old += 1                              # ignore the old backlog; focus on recent reviews
                else:
                    fresh.append((d, {**rv, "created_at": d.isoformat(timespec="seconds")}))
            fresh.sort(key=lambda x: x[0], reverse=True)  # newest first
            cap = pol.get("max_per_poll", 25)
            n = 0
            for _, rv in fresh[:cap]:
                self._process(rv)
                n += 1
            self.last_poll = dict(at=now(), ok=True, unreplied=len(fetched), new=n, known=known, answered=answered,
                                  old=old, left=max(0, len(fresh) - cap), days=pol.get("max_age_days", 30))
            return n

    def _reconcile(self, fetched, cutoff):
        """Reviews we still hold as pending but Google no longer lists as unreplied have been
        answered (or removed) elsewhere. Only trusted when the fetch covered the whole window.
        Returns how many were dropped from the queue."""
        if not (self.source.can_post and getattr(self.source, "complete", False)):
            return 0
        dropped = 0
        live = {rv["source_id"] for rv in fetched}
        get_reply = getattr(self.source, "get_reply", None)
        for r in self.db.pending():
            if r["source_id"] in live or r["source_id"].startswith("manual-"):
                continue
            d = parse_ts(r["created_at"])
            if d is None or d < cutoff:
                continue                                   # outside the window we looked at
            fields = {}
            if get_reply:                                  # keep what the team wrote, for the shadow comparison
                try:
                    fields["human_reply"] = get_reply(r["source_id"])
                except Exception as e:
                    log.info("Couldn't read the team's reply to %s: %s", r["source_id"], type(e).__name__)
            self.db.update(r["id"], status="replied_on_google", reasons=[], error=None, **fields)
            self.db.log(r["id"], "replied_on_google", "answered or removed on Google; dropped from the queue")
            dropped += 1
        return dropped

    # ---- alerts, heartbeat, failures ------------------------------------------
    def beat(self):
        try:
            self.beat_file.write_text(now(), encoding="utf-8")
        except OSError:
            pass

    def startup_check(self):
        """If Maitre was switched off for a while, say so, because reviews may have waited."""
        try:
            last = parse_ts(self.beat_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            last = None
        self.beat()
        hours = self.cfg.get("notify", {}).get("offline_alert_hours", 6)
        if last and datetime.now(timezone.utc) - last > timedelta(hours=hours) and channels(self.cfg):
            gap = datetime.now(timezone.utc) - last
            send_alert(self.cfg, "Maitre was switched off",
                       f"Maitre wasn't running for about {int(gap.total_seconds() // 3600)} hours "
                       f"(since {last.strftime('%d %b %H:%M')} UTC). It is back now and is catching up on any new "
                       f"reviews.\n\nOpen Maitre: {dashboard_url(self.cfg)}")

    def _failed(self, why):
        self.fail_count += 1
        if self.fail_count >= 3 and not self.fail_alerted and channels(self.cfg):
            self.fail_alerted = True
            send_alert(self.cfg, "Maitre can't check for reviews",
                       f"The last {self.fail_count} checks failed: {why}\n\nNew reviews are not being picked up "
                       f"until this is fixed.\n\nOpen Maitre: {dashboard_url(self.cfg)}")

    def _succeeded(self):
        self.fail_count, self.fail_alerted = 0, False
        url = self.cfg.get("notify", {}).get("heartbeat_url", "").strip()
        if url.startswith("https://"):          # e.g. healthchecks.io: it alerts you when these pings stop
            try:
                import requests
                requests.get(url, timeout=10)
            except Exception as e:
                log.warning("Heartbeat ping failed: %s", type(e).__name__)

    def remind_unattended(self):
        """An urgent review nobody has picked up is announced a second time."""
        mins = self.cfg.get("notify", {}).get("urgent_reminder_minutes", 60)
        before = (datetime.now(timezone.utc) - timedelta(minutes=mins)).isoformat(timespec="seconds")
        for r in self.db.unattended_urgent(before):
            notify_human(self.cfg, r, r["reasons"], urgent=True, reminder=True)
            self.db.update(r["id"], reminded_at=now())

    def weekly_digest(self, force=False):
        """Sends last week's summary once, on Monday morning. Returns the channels used."""
        from .insights import build, digest_text, week_start
        if not channels(self.cfg):
            return []
        marker = self.beat_file.with_name("digest.txt")
        local = datetime.now()
        wk = str(week_start(datetime.now(timezone.utc)))
        if not force:
            if local.weekday() != 0 or local.hour < 8:
                return []
            try:
                if marker.read_text(encoding="utf-8").strip() == wk:
                    return []
            except OSError:
                pass
        # Look back one week so Monday's summary covers the week that just finished.
        ins = build(self.db.list(None, 3000), today=datetime.now(timezone.utc) - (timedelta(days=0) if force else timedelta(days=1)))
        sent = send_alert(self.cfg, f"{self.cfg['restaurant']['name']}: weekly review summary",
                          digest_text(ins, self.cfg["restaurant"]["name"]) + f"\n\nOpen Maitre: {dashboard_url(self.cfg)}")
        if sent and not force:
            try:
                marker.write_text(wk, encoding="utf-8")
            except OSError:
                pass
        return sent

    def claim(self, rid, name):
        self.db.update(rid, claimed_by=(name or "").strip()[:40] or None)
        self.db.log(rid, "claimed", name)

    def set_human_reply(self, rid, text):
        self.db.update(rid, human_reply=(text or "").strip() or None)

    def set_verdict(self, rid, verdict):
        self.db.update(rid, shadow_verdict=verdict if verdict in ("good", "bad") else None)

    # ---- processing --------------------------------------------------------------
    def _urgent(self, rv):
        words = self.cfg["policy"].get("urgent_keywords", URGENT_WORDS)
        low = (rv.get("text") or "").lower()
        return int(any(_kw(k).search(low) for k in words))

    def _process(self, rv):
        """Drafts and triages one new review. If the same review was stored meanwhile (a check of
        Google and an import overlapping), the stored one wins and nothing is drafted twice."""
        existing = self.db.by_source(rv["source_id"])
        if existing:
            return existing["id"]
        try:
            return self._process_new(rv)
        except sqlite3.IntegrityError:
            return self.db.by_source(rv["source_id"])["id"]

    def _process_new(self, rv):
        rv = {**rv, "created_at": norm_ts(rv.get("created_at"), datetime.now(timezone.utc))}
        pol = self.cfg["policy"]
        urgent = self._urgent(rv)
        try:
            analysis, reply = self._generate(rv)
            needs_human, reasons = decide(rv, analysis, reply, self.cfg)
        except Exception as e:  # AI/network failure: never auto-reply on failure
            why = friendly_error(e)
            rid = self.db.insert(**rv, status="needs_human", reasons=[why], draft="", urgent=urgent, would_auto=0)
            self.db.log(rid, "draft_error", repr(e))
            log.warning("Drafting failed for review %s: %s", rid, why)
            self._alert(rid, rv, [why], urgent)
            return rid

        would_auto = int(not needs_human)      # what the safety checks alone decided, whatever the mode
        if pol["mode"] == "auto" and not self.trusted_for_auto():
            needs_human = True
            reasons = reasons + ["This AI model's replies always need approval (only Claude can auto-reply)"]
        # Approval-only situations: nothing wrong with the review, but a person must send it.
        if pol["mode"] == "draft" or not self.source.can_post:
            needs_human = True

        if needs_human:
            rid = self.db.insert(**rv, status="needs_human", reasons=reasons, analysis=analysis, draft=reply,
                                 urgent=urgent, would_auto=would_auto)
            self.db.log(rid, "queued_for_human", "; ".join(reasons))
            if reasons:  # only alert when there is a genuine concern
                self._alert(rid, rv, reasons, urgent)
        else:
            lo, hi = pol["post_delay_minutes"]
            when = datetime.now(timezone.utc) + timedelta(minutes=random.uniform(lo, hi))
            rid = self.db.insert(**rv, status="auto_scheduled", analysis=analysis, draft=reply, urgent=urgent,
                                 final_reply=reply, scheduled_at=when.isoformat(timespec="seconds"), would_auto=1)
            self.db.log(rid, "auto_scheduled", when.isoformat())
        return rid

    def _alert(self, rid, rv, reasons, urgent):
        if notify_human(self.cfg, rv, reasons, urgent=bool(urgent)):
            self.db.update(rid, alerted_at=now())

    # ---- posting ------------------------------------------------------------
    def posting_allowed(self):
        """Returns (ok, reason). Automatic posting waits while paused, overnight, or past the daily cap."""
        pol = self.cfg["policy"]
        if pol.get("paused"):
            return False, "Automatic replies are paused"
        qh = pol.get("quiet_hours")
        if qh:
            h = datetime.now().hour
            quiet = (h >= qh[0] or h < qh[1]) if qh[0] > qh[1] else (qh[0] <= h < qh[1])
            if quiet:
                return False, f"Quiet hours ({qh[0]}:00 to {qh[1]}:00): replies wait until morning"
        cap = pol.get("daily_post_cap", 20)
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
        if cap and self.db.auto_posted_since(since) >= cap:
            return False, f"Daily limit of {cap} automatic replies reached"
        return True, ""

    def post_due(self):
        """Post auto replies whose (human-looking) delay has elapsed."""
        n = 0
        for r in self.db.due():
            ok, _ = self.posting_allowed()
            if not ok:
                break
            n += self._post(r, r["final_reply"], by="auto")
        return n

    def _post(self, r, text, by):
        """Posts one reply. The background loop and a person pressing Send can reach the same review
        at once, and a person may Hold a reply while it is due, so the review's status is read again
        under a lock: an automatic post only goes out if it is still scheduled."""
        with self.post_lock:
            cur = self.db.get(r["id"])
            allowed = ("auto_scheduled",) if by == "auto" else ("needs_human", "error", "auto_scheduled")
            if not cur or cur["status"] not in allowed:
                return 0
            return self._post_locked(cur, text, by)

    def _post_locked(self, r, text, by):
        # Last-line safety check right before anything goes public
        problems = validate_reply(text, self.cfg, r.get("platform") or "")
        if problems and by == "auto":
            self.db.update(r["id"], status="needs_human", reasons=problems, error=None)
            self.db.log(r["id"], "blocked_at_post", "; ".join(problems))
            return 0
        try:
            if self.cfg["policy"]["dry_run"]:
                status = "dry_run_posted"
            else:
                if self.source.has_reply(r["source_id"]):    # never overwrite a reply someone else wrote
                    self.db.update(r["id"], status="replied_on_google", reasons=[], error=None)
                    self.db.log(r["id"], "replied_on_google", "already answered on Google; not posting")
                    return 0
                self.source.post_reply(r["source_id"], text)
                status = "posted"
            self.db.update(r["id"], status=status, final_reply=text, posted_at=now(), posted_by=by, error=None)
            self.db.log(r["id"], status, by)
            return 1
        except Exception as e:
            self.db.update(r["id"], status="error", error=str(e))
            self.db.log(r["id"], "post_error", str(e))
            log.error("Posting the reply to review %s failed: %s", r["id"], e)
            return 0

    # ---- human actions --------------------------------------------------------
    def _learn_edit(self, r, text):
        """When the team changes a draft, remember the change so later drafts sound more like them."""
        draft, final = (r.get("draft") or "").strip(), (text or "").strip()
        if draft and final and " ".join(draft.split()) != " ".join(final.split()):
            self.db.add_example("edit", final, r.get("text") or "", draft)
            self.db.log(r["id"], "edited", f"{len(draft)} -> {len(final)} characters")

    def approve(self, rid, text):
        r = self.db.get(rid)
        if not r or r["status"] not in ("needs_human", "error", "auto_scheduled"):
            return False
        ok = bool(self._post(r, text.strip(), by="human"))
        if ok:
            self._learn_edit(r, text)
        return ok

    def clean_ready(self):
        """Reviews waiting only because a person approves every reply: the safety checks found nothing, the draft is
        there, and Maitre can post it. These are the only ones that may be approved together."""
        if not self.source.can_post:
            return []
        return [r for r in self.db.list(["needs_human"], 500)
                if not r["reasons"] and r.get("would_auto") and (r.get("draft") or "").strip()
                and not r.get("urgent") and not r.get("error")]

    def approve_clean(self, ids):
        """Approves each listed review with its draft unchanged, re-checking every one first. Returns (sent, failed)."""
        ready = {r["id"]: r for r in self.clean_ready()}
        sent = failed = 0
        for rid in ids:
            r = ready.get(rid)
            if not r:
                continue
            if self.approve(rid, r["draft"]):
                sent += 1
            else:
                failed += 1
        return sent, failed

    def mark_posted(self, rid, text):
        """Assisted mode: a person pasted the reply into Google themselves."""
        r = self.db.get(rid)
        if not r or r["status"] not in ("needs_human", "error", "auto_scheduled"):
            return False
        self.db.update(rid, status="posted", final_reply=text.strip(), posted_at=now(), posted_by="human", error=None)
        self.db.log(rid, "marked_posted", "")
        self._learn_edit(r, text)
        return True

    def regenerate(self, rid):
        r = self.db.get(rid)
        analysis, reply = self._generate(r)
        self.db.update(rid, draft=reply, analysis=analysis)
        return reply

    def skip(self, rid):
        self.db.update(rid, status="skipped")
        self.db.log(rid, "skipped", "")

    def reopen(self, rid):
        """Undo a skip (or an assisted-mode 'posted') and put the review back in the queue."""
        r = self.db.get(rid)
        if not r or r["status"] not in ("skipped", "posted"):
            return False
        if r["status"] == "posted" and self.source.can_post:
            return False  # already public on Google; can't be undone here
        self.db.update(rid, status="needs_human", posted_at=None, posted_by=None, reasons=[])
        self.db.log(rid, "reopened", "")
        return True

    def hold(self, rid):
        """Pull a scheduled auto reply back to the human queue."""
        self.db.update(rid, status="needs_human", reasons=["Held by a person before posting"])
        self.db.log(rid, "held", "")

    def tick(self):
        self.poll()
        self.post_due()
