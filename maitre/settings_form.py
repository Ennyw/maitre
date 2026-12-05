"""Turns the Settings form into config changes (with validation)."""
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

    b = cfg.setdefault("brand", {})
    for k, fld in (("primary", "b_primary"), ("accent_dark", "b_accent")):
        v = f.get(fld, "")
        if len(v) == 7 and v.startswith("#"):
            b[k] = v
    return cfg
