# Maitre

Replies to your restaurant's Google reviews in your own voice, and makes sure a person sees
anything that needs one. Self-hosted, works in light and dark mode, and runs with a paid AI,
a free cloud AI, or a free model on your own PC.

- **Drafts replies** that mention what the guest actually said, never sound like a template, and avoid repeating recent replies.
- **Triage in code, not in the model.** Low ratings, illness, allergy, hygiene, legal or refund wording, questions, non-English reviews, prompt-injection attempts and risky drafts always go to a person.
- **Two ways to work.** Assisted mode (copy, paste, done) needs no Google approval. The Google Business Profile API mode fetches and posts automatically.
- **Safe by default.** A person approves every reply, and a test mode keeps anything from posting until you switch it on.
- **White-label.** Black and white out of the box. Choose two colours in Settings and the whole interface follows.

## Quick start
Needs Python 3.10+.

```
start.bat                      # Windows: sets up and opens http://127.0.0.1:8080
```
or
```
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip
.venv/bin/python run.py
```
`config.json` is created from `config.example.json` on first run. Secrets go in `.env` (see `.env.example`).
Set `DASHBOARD_PASSWORD` if anyone else can reach the machine.

## First run
The first time you open it, a six-step setup guide walks you through your restaurant's details, how
replies should sound (four presets with sample replies), choosing and testing the AI (paste a key
and press *Save and test*), how reviews arrive, and what should always get a human look. Keys are
saved to `.env`, never to `config.json`. Afterwards a short checklist on the dashboard shows what is
left, and everything can be changed in Settings or by re-running the guide.

Day to day: *Add a review*, check the drafted reply, press *Copy and open Google*, paste, then
*I've posted it*. Skipped or finished reviews can be reopened, and *All reviews* exports to a spreadsheet.

## Getting reviews in
| Mode | Needs | How it works |
|---|---|---|
| **Sign in with Google** (default) | a Google project approved for the Business Profile API, once | Press *Sign in with Google* in the setup guide. Maitre finds your listing, fetches new reviews and posts replies. Clean 4 and 5 star reviews are answered automatically after a human-looking delay; everything else waits for a person. |
| **Paste by hand** | nothing | A fallback. Add reviews on the *Add reviews* page, copy the approved reply into Google yourself. |

Google offers no other sanctioned way to post replies, and automating the website with a stored login
breaks its terms, so Maitre does not do that. Google must approve Business Profile API access for the
OAuth client before anyone can sign in through it. The setup guide walks through creating the client
and takes its downloaded JSON file; a hosted version of Maitre would ship one approved client
(`GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`) so its users only ever see the sign-in button.
Only unreplied reviews are ever handled, newest first. Reviews older than `max_age_days` (30) are
ignored, and at most `max_per_poll` (25) new ones are drafted per check so a first connection works
through the newest first. If someone answers a review on Google directly, Maitre drops it from the
queue, and it checks again immediately before posting so it can never overwrite an existing reply.
New installs start in test mode: replies are drafted and logged but not posted until you tick
*Post replies to Google for real*.

## Choosing the AI (Settings > AI)
| Option | Cost | Notes |
|---|---|---|
| Google Gemini (default, `gemini-flash-lite-latest`) | free tier, no card | Key from aistudio.google.com/app/apikey. Reviews are sent to Google. |
| Claude (`claude-haiku-5-5`) | well under a cent per reply | Best wording. `ANTHROPIC_API_KEY`, or `ant auth login`. |
| Groq free tier | free, daily limits | Key in `.env`. Reviews are sent to that provider. |
| Ollama on your PC | free | `ollama pull llama3.2`. Reviews never leave the machine. Plainer wording. |
| Any OpenAI-style server | varies | Set address, model and key variable. |

Choosing automatic replies in the setup guide also lets a non-Claude model auto-reply; the risk checks
below run in code either way. Use *Save and test the AI* to check a setup.

## Safety model
A review reaches a person if any of these is true: under 4 stars; sensitive wording (editable list);
the AI reports risk, a question, a non-English review or non-positive sentiment; the AI call fails;
or the draft contains a blocked phrase, an address other than your own contact details, or is too long.
These checks run in code regardless of what the model says, and the reply is re-validated immediately
before it is posted. Reviews are untrusted input: the prompt tells the model to ignore instructions inside them,
and any such attempt is routed to a person.

## Tests
```
python tests/test_pipeline.py
python tests/test_app.py
```

## Related projects
The space is young. Worth a look: [FrostSue/g-comment-telegram-bot](https://github.com/FrostSue/g-comment-telegram-bot)
(approve drafts from Telegram) and [aiaihuman/autoreplyman](https://github.com/aiaihuman/autoreplyman)
(a Chrome extension that adds an AI reply button inside Google's own page). Both informed our roadmap.

## Roadmap ideas
Approve from your phone (Telegram or email links), a browser helper for one-click paste into Google,
several locations in one dashboard, reply-quality feedback ("this was edited") to improve drafts.

## License
MIT
