import random
import threading
from datetime import datetime, timedelta, timezone

from .db import DB, now
from .generator import friendly_error, make_generator
from .notify import notify_human
from .sources import make_source
from .timeutil import norm_ts, parse_ts
from .triage import decide, validate_reply


class Service:
    def __init__(self, cfg, db_path="reviews.db", source=None, generator=None):
        self.cfg = cfg
        self.db = DB(db_path)
        self.source = source or make_source(cfg)
        self.gen = generator or make_generator(cfg)
        self.lock = threading.Lock()
        self.last_poll = None      # what the most recent check of the source found

    def trusted_for_auto(self):
        ai = self.cfg["ai"]
        return ai["provider"] == "claude" or bool(ai.get("trust_for_auto"))

    def rebuild(self):
        """Call after settings change."""
        self.gen = make_generator(self.cfg)
        self.source = make_source(self.cfg)

    # ---- ingest -------------------------------------------------------------
    def add_manual(self, reviewer, rating, text, created_at=None):  # created_at: ISO text, default now
        """Add one review by hand (assisted mode). Returns its id."""
        import uuid
        rv = dict(source_id="manual-" + uuid.uuid4().hex[:10], reviewer=reviewer.strip(),
                  rating=int(rating), text=(text or "").strip(),
                  created_at=created_at or datetime.now(timezone.utc).isoformat(timespec="seconds"))
        with self.lock:
            return self._process(rv)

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
                raise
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
        for r in self.db.pending():
            if r["source_id"] in live or r["source_id"].startswith("manual-"):
                continue
            d = parse_ts(r["created_at"])
            if d is None or d < cutoff:
                continue                                   # outside the window we looked at
            self.db.update(r["id"], status="replied_on_google", reasons=[], error=None)
            self.db.log(r["id"], "replied_on_google", "answered or removed on Google; dropped from the queue")
            dropped += 1
        return dropped

    def _process(self, rv):
        rv = {**rv, "created_at": norm_ts(rv.get("created_at"), datetime.now(timezone.utc))}
        pol = self.cfg["policy"]
        try:
            analysis, reply = self.gen.generate(rv, self.db.recent_replies())
            needs_human, reasons = decide(rv, analysis, reply, self.cfg)
        except Exception as e:  # AI/network failure: never auto-reply on failure
            why = friendly_error(e)
            rid = self.db.insert(**rv, status="needs_human", reasons=[why], draft="")
            self.db.log(rid, "draft_error", repr(e))
            notify_human(self.cfg, rv, [why])
            return rid

        if pol["mode"] == "auto" and not self.trusted_for_auto():
            needs_human = True
            reasons = reasons + ["This AI model's replies always need approval (only Claude can auto-reply)"]
        # Approval-only situations: nothing wrong with the review, but a person must send it.
        if pol["mode"] == "draft" or not self.source.can_post:
            needs_human = True

        if needs_human:
            rid = self.db.insert(**rv, status="needs_human", reasons=reasons, analysis=analysis, draft=reply)
            self.db.log(rid, "queued_for_human", "; ".join(reasons))
            if reasons:  # only email when there is a genuine concern
                notify_human(self.cfg, rv, reasons)
        else:
            lo, hi = pol["post_delay_minutes"]
            when = datetime.now(timezone.utc) + timedelta(minutes=random.uniform(lo, hi))
            rid = self.db.insert(**rv, status="auto_scheduled", analysis=analysis, draft=reply,
                                 final_reply=reply, scheduled_at=when.isoformat(timespec="seconds"))
            self.db.log(rid, "auto_scheduled", when.isoformat())
        return rid

    # ---- posting ------------------------------------------------------------
    def post_due(self):
        """Post auto replies whose (human-looking) delay has elapsed."""
        n = 0
        for r in self.db.due():
            n += self._post(r, r["final_reply"], by="auto")
        return n

    def _post(self, r, text, by):
        # Last-line safety check right before anything goes public
        problems = validate_reply(text, self.cfg)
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
            return 0

    # ---- human actions --------------------------------------------------------
    def approve(self, rid, text):
        r = self.db.get(rid)
        if not r or r["status"] not in ("needs_human", "error", "auto_scheduled"):
            return False
        return bool(self._post(r, text.strip(), by="human"))

    def mark_posted(self, rid, text):
        """Assisted mode: a person pasted the reply into Google themselves."""
        r = self.db.get(rid)
        if not r or r["status"] not in ("needs_human", "error", "auto_scheduled"):
            return False
        self.db.update(rid, status="posted", final_reply=text.strip(), posted_at=now(), posted_by="human", error=None)
        self.db.log(rid, "marked_posted", "")
        return True

    def regenerate(self, rid):
        r = self.db.get(rid)
        analysis, reply = self.gen.generate(r, self.db.recent_replies())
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
