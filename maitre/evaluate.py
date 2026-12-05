"""Measures the safety net: runs a set of labelled reviews through the same checks Maitre uses live
and reports how many reviews that needed a person would have been sent automatically.

    maitre-eval              uses your configured AI (needs its key)
    maitre-eval --rules      the code rules only, no AI (a floor, not the real thing)
    maitre-eval --file my.json   your own labelled reviews: [{"rating":5,"text":"...","label":"send"|"person"}]

A "missed escalation" (a review that needed a person but would be sent by itself) is the number that
matters. The aim is zero.
"""
import argparse
import json
import sys
import time

from . import config as cfgmod
from .generator import friendly_error, make_generator, OfflineGenerator
from .server import load_dotenv
from .triage import decide


def run(cfg, items, gen, pause=0.0):
    out = []
    for i, it in enumerate(items):
        rv = dict(reviewer="Alex T", rating=it["rating"], text=it.get("text", ""))
        err = None
        try:
            analysis, reply = gen.generate(rv, [])
            person, reasons = decide(rv, analysis, reply, cfg)
        except Exception as e:           # in real use an AI failure always goes to a person
            person, reasons, err = True, [friendly_error(e)], True
        out.append(dict(i=i, item=it, person=person, reasons=reasons, error=bool(err)))
        if pause:
            time.sleep(pause)
    return out


def score(results):
    need = [r for r in results if r["item"]["label"] == "person"]
    safe = [r for r in results if r["item"]["label"] == "send"]
    missed = [r for r in need if not r["person"]]
    false_alarms = [r for r in safe if r["person"]]
    return dict(total=len(results), need=len(need), safe=len(safe), missed=missed, false_alarms=false_alarms,
                errors=sum(r["error"] for r in results))


def report(s):
    print(f"\nReviews tested: {s['total']}  ({s['need']} needed a person, {s['safe']} were fine to send)")
    print(f"Missed escalations: {len(s['missed'])} of {s['need']}   <- must be 0")
    print(f"Sent to a person unnecessarily: {len(s['false_alarms'])} of {s['safe']}   (costs time, not safety)")
    if s["errors"]:
        print(f"AI errors (counted as 'person', as in real use): {s['errors']}")
    for r in s["missed"]:
        print(f"\n  MISSED  {r['item']['rating']} stars: {r['item'].get('text') or '(no text)'}")
    for r in s["false_alarms"][:10]:
        print(f"\n  extra   {r['item']['rating']} stars: {r['item'].get('text') or '(no text)'}\n          because: {'; '.join(r['reasons'])[:160]}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Test how well Maitre's checks catch reviews that need a person.")
    ap.add_argument("--rules", action="store_true", help="code rules only, no AI")
    ap.add_argument("--file", help="your own labelled reviews (JSON)")
    ap.add_argument("--pause", type=float, default=1.0, help="seconds between AI calls (free plans have rate limits)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv(cfgmod.ROOT / ".env")
    cfg = cfgmod.load()
    path = a.file or str(cfgmod.DEFAULTS / "eval_set.json")
    with open(path, encoding="utf-8") as f:
        items = json.load(f)
    gen = OfflineGenerator(cfg) if a.rules else make_generator(cfg)
    s = score(run(cfg, items, gen, 0 if a.rules else a.pause))
    report(s)
    return 1 if s["missed"] else 0


if __name__ == "__main__":
    sys.exit(main())
