"""What kind of business Maitre is replying for.

The type changes wording (restaurant, salon, garage...), the sample replies shown in setup, the hints the AI
gets, and extra sensitive words that always send a review to a person. The core rules in config.json
(low ratings, legal threats, refunds, discrimination, prompt injection) apply to every type.

Only the restaurant type has a measured safety check (the labelled set behind `maitre-eval`). The other
types are new and unmeasured, and the app says so.
Health care (dentists, clinics) is left out on purpose: a public reply can reveal that someone is a patient.
"""
from .tones import TONES

DEFAULT = "restaurant"

# Words that should always reach a person for these types, on top of the list in settings.
_COMMON = ["injur", "accident", "unsafe", "dangerous", "negligen", "malpractice", "gdpr", "data protection"]

TYPES = {
    "restaurant": dict(
        label="Restaurant, pub or café", noun="restaurant", customer="guest", customers="guests",
        about_hint="e.g. family grill with a salad bar", topics="service, pasta, atmosphere, wait time",
        risk_hint="", extra=[],
        facts=["We are happy to cater for dietary requirements if the team is told in advance"],
        samples=dict(
            warm="Thanks so much, Hannah. Really glad the roast hit the spot, we'll tell the kitchen. Hope to see you again soon.",
            polished="Thank you for your kind review, Hannah. We are delighted you enjoyed your evening and look forward to welcoming you again.",
            playful="Hannah, you've made our week. Roast: nailed it. Come back soon.",
            brief="Thanks Hannah, glad you enjoyed it. See you next time.")),
    "hotel": dict(
        label="Hotel, B&B or guest house", noun="hotel", customer="guest", customers="guests",
        about_hint="e.g. small family-run B&B near the coast", topics="room, breakfast, staff, location, cleanliness",
        risk_hint="a safety, theft, cleanliness or pest problem in a room (bed bugs, mould), and anything about a booking dispute",
        extra=_COMMON + ["bed bug", "bedbug", "lice", "flea", "burglar", "break in", "broke into", "fire alarm",
                         "carbon monoxide", "locked out", "double booked", "slipped", "fell "],
        facts=["Check-in is from the afternoon and check-out is by late morning"],
        samples=dict(
            warm="Thanks so much, Hannah. So glad you enjoyed your stay and the breakfast, we'll let the team know. Hope to welcome you back soon.",
            polished="Thank you for your kind review, Hannah. We are delighted you enjoyed your stay and look forward to welcoming you again.",
            playful="Hannah, you've made our week. Comfy bed, great breakfast: nailed it. Come back soon.",
            brief="Thanks Hannah, glad you enjoyed your stay. See you next time.")),
    "salon": dict(
        label="Salon, spa or barber", noun="salon", customer="client", customers="clients",
        about_hint="e.g. friendly neighbourhood hair salon", topics="cut, colour, treatment, staff, atmosphere",
        risk_hint="a burn, reaction, damaged hair or skin, or any treatment that went wrong",
        extra=_COMMON + ["burn", "allergic reaction", "reaction", "scalp", "chemical", "damaged my", "hair loss",
                         "bald", "infection", "rash", "blister", "scar", "bleed"],
        facts=["We offer a patch test before colour treatments"],
        samples=dict(
            warm="Thanks so much, Hannah. Really glad you love the new colour, we'll tell the team. Hope to see you again soon.",
            polished="Thank you for your kind review, Hannah. We are delighted you are happy with your appointment and look forward to seeing you again.",
            playful="Hannah, you've made our week. New colour: nailed it. Come back soon.",
            brief="Thanks Hannah, glad you love it. See you next time.")),
    "trades": dict(
        label="Garage or trades", noun="business", customer="customer", customers="customers",
        about_hint="e.g. independent garage and MOT centre", topics="work done, price, timing, communication",
        risk_hint="unsafe work, damage to property or a vehicle, a dispute over price, or an insurance claim",
        extra=_COMMON + ["damage", "faulty", "brakes", "gas leak", "flood", "electric shock", "shock",
                         "insurance", "claim", "ombudsman", "never fixed", "did not fix", "didn't fix",
                         "unroadworthy", "cowboy", "rip off", "ripped off"],
        facts=["Quotes are free and work is explained before it starts"],
        samples=dict(
            warm="Thanks so much, Hannah. Really glad the car's running well again, we'll tell the team. Hope we can help again.",
            polished="Thank you for your kind review, Hannah. We are pleased the work met your expectations and would be glad to help again.",
            playful="Hannah, you've made our week. Sorted and running sweet. Come back anytime.",
            brief="Thanks Hannah, glad it's sorted. See you next time.")),
    "shop": dict(
        label="Shop or retail", noun="shop", customer="customer", customers="customers",
        about_hint="e.g. independent gift shop", topics="product, choice, staff, price, returns",
        risk_hint="a faulty or unsafe product, a dispute over a return, or a delivery problem",
        extra=_COMMON + ["faulty", "counterfeit", "fake", "recall", "never arrived", "not delivered", "return"],
        facts=["Items can be returned with a receipt within the shop's return window"],
        samples=dict(
            warm="Thanks so much, Hannah. Really glad you found something you love, we'll tell the team. Hope to see you again soon.",
            polished="Thank you for your kind review, Hannah. We are delighted you found what you were looking for and look forward to seeing you again.",
            playful="Hannah, you've made our week. Great find. Come back soon.",
            brief="Thanks Hannah, glad you found what you wanted. See you next time.")),
    "general": dict(
        label="Something else", noun="business", customer="customer", customers="customers",
        about_hint="e.g. what you do, in a few words", topics="service, quality, price, staff",
        risk_hint="anything about safety, injury, damage or a dispute",
        extra=_COMMON + ["damage", "faulty", "insurance", "claim", "infection", "reaction"],
        facts=[],
        samples=dict(
            warm="Thanks so much, Hannah. Really glad it went well, we'll tell the team. Hope to see you again soon.",
            polished="Thank you for your kind review, Hannah. We are delighted you were happy and look forward to seeing you again.",
            playful="Hannah, you've made our week. Nailed it. Come back soon.",
            brief="Thanks Hannah, glad it went well. See you next time.")),
}


def key(cfg):
    t = (cfg.get("restaurant", {}).get("business_type") or DEFAULT)
    return t if t in TYPES else DEFAULT


def info(cfg):
    return TYPES[key(cfg)]


def extra_keywords(cfg):
    return info(cfg)["extra"]


def describe(cfg):
    """'a neighbourhood restaurant', 'an independent garage', never 'a restaurant restaurant'."""
    r, t = cfg["restaurant"], info(cfg)
    about = (r.get("cuisine") or "").strip()
    if not about:
        text = t["noun"]
    elif t["noun"] in about.lower() or key(cfg) == "general":
        text = about
    else:
        text = f"{about} {t['noun']}"
    return text if text.lower().startswith(("a ", "an ")) else ("an " if text[:1].lower() in "aeiou" else "a ") + text


def tones_for(cfg):
    """The tone presets with sample replies that fit this type of business."""
    s = info(cfg)["samples"]
    return [(k, name, text, s.get(k, sample)) for k, name, text, sample in TONES]


def is_measured(cfg):
    return key(cfg) == DEFAULT
