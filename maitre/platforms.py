"""Names of the sites a review can come from, so a TripAdvisor review is labelled as one."""
import re

KNOWN = (("tripadvisor", "TripAdvisor"), ("google", "Google"), ("facebook", "Facebook"), ("yelp", "Yelp"),
         ("opentable", "OpenTable"), ("trustpilot", "Trustpilot"), ("thefork", "TheFork"), ("booking", "Booking.com"),
         ("expedia", "Expedia"), ("airbnb", "Airbnb"), ("instagram", "Instagram"), ("deliveroo", "Deliveroo"),
         ("justeat", "Just Eat"), ("ubereats", "Uber Eats"), ("foursquare", "Foursquare"))


def clean(name):
    """'TRIPADVISOR', 'Trip Advisor', 'tripadvisor.co.uk' -> 'TripAdvisor'. Unknown sites keep a tidy version of their name."""
    raw = (name or "").strip()
    if not raw:
        return ""
    key = re.sub(r"[^a-z]", "", raw.lower())
    for frag, nice in KNOWN:
        if frag in key:
            return nice
    key = re.sub(r"[_\-]+", " ", raw)
    return key.title() if key.isupper() or key.islower() else key
