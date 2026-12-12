"""Turns the Settings form into config changes (with validation)."""
import re
from . import business
from .generator import PRESETS


def _lines(v):
    return [x.strip("\r") for x in (v or "").split("\n") if x.strip()]


def _int(v, default, lo=0, hi=10**6):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def apply_form(cfg, f):
    r, ai, pol, src = cfg["restaurant"], cfg["ai"], cfg["policy"], cfg["source"]
    r["name"] = f.get("r_name", r["name"]).strip() or r["name"]
    for k, fld in (("location", "r_location"), ("cuisine", "r_cuisine"), ("signoff", "r_signoff"),
                   ("tone", "r_tone"), ("contact_for_complaints", "r_contact")):
        r[k] = f.get(fld, r[k]).strip()
    if f.get("r_type") in business.TYPES:
        r["business_type"] = f["r_type"]
    if f.get("r_spelling") in ("British", "American"):
        r["spelling"] = f["r_spelling"]
    r["facts_you_may_mention"] = _lines(f.get("r_facts"))
    r["never_mention"] = _lines(f.get("r_never"))

    old = ai["provider"]
    ai["provider"] = f.get("ai_provider", old)
    ai["effort"] = f.get("ai_effort", ai.get("effort", "medium"))
    ai["model"] = f.get("ai_model", ai["model"]).strip()
    ai["base_url"] = f.get("ai_base_url", "").strip()
    ai["api_key_env"] = f.get("ai_key_env", "").strip()
    ai["trust_for_auto"] = f.get("ai_trust") == "1"
    if "ai_redact_shown" in f:                  # only the AI section of Settings carries these
        ai["redact"] = f.get("ai_redact") == "1"
        ai["hide_names"] = _lines(f.get("ai_hide_names"))[:50]
    # Switching provider: don't carry another provider's model name over.
    if ai["provider"] != old:
        is_claude_name = ai["model"].startswith("claude")
        if (ai["provider"] == "claude") != is_claude_name:
            ai["model"] = "claude-haiku-5-5" if ai["provider"] == "claude" else PRESETS.get(ai["provider"], ("", "", ""))[1]
        ai["base_url"] = ai["base_url"] if ai["provider"] in PRESETS and f.get("ai_base_url") else ""
        ai["api_key_env"] = ""

    src["type"] = f.get("s_type", src["type"])
    src["google_reply_url"] = f.get("s_url", "").strip() or "https://business.google.com/reviews"
    src["google"]["account_id"] = f.get("g_account", src["google"]["account_id"]).strip()
    src["google"]["location_id"] = f.get("g_location", src["google"]["location_id"]).strip()

    if f.get("rp_form"):                      # the Reputation section was on the page
        rp = src.setdefault("reputation", {})
        for k, fld in (("tenant_id", "rp_tenant"), ("location_ids", "rp_locations"), ("source_ids", "rp_sources"),
                       ("responder_name", "rp_name")):
            if fld in f:
                rp[k] = re.sub(r"\s+", "", f[fld]) if k != "responder_name" else f[fld].strip()
        if "rp_region" in f:
            rp["region"] = f["rp_region"] if f["rp_region"] in ("us", "eu") else "us"
        if "rp_base" in f:
            base = f["rp_base"].strip().rstrip("/")
            rp["base_url"] = base if base.startswith("https://") else ""     # only https; blank uses the region
        rp["authorised"] = f.get("rp_auth") == "1"            # must be ticked on purpose, never assumed
        rp["allow_posting"] = f.get("rp_post") == "1"         # reading is the default; posting is a second decision
        if f.get("rp_use") == "1" and rp["authorised"]:
            src["type"] = "reputation"
        elif src["type"] == "reputation":
            src["type"] = "manual"

    pol["auto_max_rating_floor"] = _int(f.get("p_floor"), pol["auto_max_rating_floor"], 1, 5)
    pol["max_age_days"] = _int(f.get("p_age"), pol.get("max_age_days", 30), 1)
    pol["poll_minutes"] = _int(f.get("p_poll"), pol["poll_minutes"], 1)
    lo = _int(f.get("p_dmin"), pol["post_delay_minutes"][0])
    hi = _int(f.get("p_dmax"), pol["post_delay_minutes"][1])
    pol["post_delay_minutes"] = [min(lo, hi), max(lo, hi)]
    pol["max_reply_chars"] = _int(f.get("p_len"), pol["max_reply_chars"], 100, 4000)
    kw = _lines(f.get("p_kw"))
    if kw:  # never let the safety list be saved empty by accident
        pol["always_human_keywords"] = kw
    pol["blocked_in_reply"] = _lines(f.get("p_block"))

    pol["daily_post_cap"] = _int(f.get("p_cap"), pol.get("daily_post_cap", 20), 0, 500)
    pol["quiet_hours"] = [_int(f.get("p_qs"), 23, 0, 23), _int(f.get("p_qe"), 7, 0, 23)] if f.get("p_quiet") == "1" else None
    if f.get("n_form"):                       # the alerts section was on the page
        n = cfg.setdefault("notify", {})
        n["email_enabled"] = f.get("n_email") == "1"
        n["telegram_enabled"] = f.get("n_tg") == "1"
        n["slack_enabled"] = f.get("n_slack") == "1"
        n["to"] = [x.strip() for x in re.split(r"[,;\s]+",f.get("n_to") or "") if "@" in x]
        for k, fld in (("from", "n_from"), ("smtp_host", "n_host"), ("smtp_user", "n_user"),
                       ("telegram_chat_id", "n_chat"), ("heartbeat_url", "n_beat")):
            if fld in f:
                n[k] = f[fld].strip()
        n["smtp_port"] = _int(f.get("n_port"), n.get("smtp_port", 587), 1, 65535)
        n["alert_detail"] = "full" if f.get("n_detail") == "1" else "summary"
        n["urgent_reminder_minutes"] = _int(f.get("n_remind"), n.get("urgent_reminder_minutes", 60), 5, 1440)

    if f.get("u_form"):
        cfg.setdefault("updates", {})["auto"] = f.get("u_auto") == "1"

    b = cfg.setdefault("brand", {})
    for k, fld in (("primary", "b_primary"), ("accent_dark", "b_accent")):
        v = f.get(fld, "")
        if len(v) == 7 and v.startswith("#"):
            b[k] = v
    return cfg
