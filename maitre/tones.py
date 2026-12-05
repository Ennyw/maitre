TONES = [
    ("warm", "Warm and friendly",
     "Warm, genuine and down to earth. Sounds like a real person who works here, not a corporate template.",
     "Thanks so much, Hannah. Really glad the roast hit the spot, we'll tell the kitchen. Hope to see you again soon."),
    ("polished", "Polished and professional",
     "Courteous, polished and understated. Complete sentences, no slang, never over-familiar.",
     "Thank you for your kind review, Hannah. We are delighted you enjoyed your evening and look forward to welcoming you again."),
    ("playful", "Playful and fun",
     "Light-hearted with a touch of humour, but never at the guest's expense. Short sentences.",
     "Hannah, you've made our week. Roast: nailed it. Come back soon."),
    ("brief", "Short and to the point",
     "Brief and direct, two sentences at most. Friendly but no fuss.",
     "Thanks Hannah, glad you enjoyed it. See you next time."),
]


def tone_key(text):
    for k, _, t, _ in TONES:
        if t == text:
            return k
    return "keep"
