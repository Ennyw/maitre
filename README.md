<div align="center">

# Maitre

**Free reply drafts for your Google reviews, in your own voice.**
Happy reviews get answered. Anything sensitive waits for a person.

Runs on your own Windows PC. No subscription and no account with us. Maitre has no server: your reviews go only to the AI provider you choose.

[![Download for Windows](https://img.shields.io/badge/%E2%AC%87%20Download%20for%20Windows-Maitre--Setup.exe-111111?style=for-the-badge)](https://github.com/Ennyw/maitre/releases/latest/download/Maitre-Setup.exe)
[![Watch the video](https://img.shields.io/badge/%E2%96%B6%20Watch%20the%2040%20second%20video-555555?style=for-the-badge)](docs/Maitre-video.mp4)

[![tests](https://github.com/Ennyw/maitre/actions/workflows/ci.yml/badge.svg)](https://github.com/Ennyw/maitre/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-black)
![license](https://img.shields.io/badge/license-AGPL--3.0-black)

<img src="docs/img/dashboard.png" alt="The Maitre inbox: reviews in a list on the left, the selected review with its guest history and a drafted reply on the right" width="900">

[How it works](#how-it-works) · [Install](#install) · [Getting reviews in](#getting-reviews-in) · [Safety](#safety-model) · [Licence](#licence)

</div>

> **Status: early release.** Drafting, the safety checks, guest history and the dashboard are built and covered by automated tests. Posting replies straight to Google has not yet been tested against a live, approved listing, so for now the dependable way to use Maitre is to paste reviews in and copy the approved reply into Google yourself. See [Getting reviews in](#getting-reviews-in).

## How it works

1. **Reviews come in.** Pasted or imported today, or read from Google Business Profile once your access is approved.
2. **A reply is drafted** that mentions what the reviewer actually said, in your tone, using an AI key you choose.
3. **The easy ones go out, the risky ones stop.** Clean 4 and 5 star reviews can be answered automatically after a human-looking delay. Low ratings, illness, allergies, legal threats, refunds and anything odd are held for a person, and you are alerted by email, Telegram or Slack.

Out of the box nothing is sent without you: a person approves every reply, and a test mode keeps anything from being posted.

Built first for restaurants and pubs. Setup also offers hotels and B&Bs, salons and spas, garages and trades, shops, and a general type. The type changes the wording, the sample replies and the extra words that always go to a person, such as a burn at a salon or bed bugs at a hotel. See [Safety model](#safety-model) for what has and has not been measured.

## See it in action

<a href="docs/Maitre-video.mp4"><img src="docs/img/video-preview.gif" alt="A 40 second Maitre video: happy reviews get answered, sensitive ones are held for a person, a reply is drafted in your own voice, then a tour of the inbox, Insights, Regulars and Shadow check" width="720"></a>

Maitre in 40 seconds: happy reviews answered, sensitive ones held for a person, a reply drafted in your own voice, and a quick tour of the app. Click for the full video, with music. Made-up reviews only.

## Why Maitre

Answering reviews matters for local search and for customers, but it is slow, repetitive work, and a bad automated reply to a complaint does real damage. Maitre handles the volume and keeps people in charge of the risk.

| | |
|---|---|
| **Sounds like you** | Replies mention what the reviewer actually said, follow your tone and facts, and avoid repeating recent wording. |
| **Triage in code, not in the model** | Low ratings, illness, allergy, hygiene, legal or refund wording, questions, non-English reviews, prompt-injection attempts and risky drafts always go to a person. |
| **Newest, unreplied first** | Only reviews nobody has answered are handled, and Maitre re-checks just before posting so it can never overwrite a reply. |
| **Safe by default** | A person approves every reply, and a test mode keeps anything from posting until you switch it on. |
| **Free software, your own AI** | Maitre itself costs nothing: no subscription, no per-review fee, no account with us. It runs on an AI key you supply (Gemini, Claude, Groq, a model on your own PC, or any OpenAI-style server). Some providers give a free key, others charge a fraction of a penny per reply. That bill, if any, is theirs. |
| **Shows off the good ones** | Turn a great review into a poster, a square post or a story in your colours, using only words the guest wrote. |
| **White-label** | Black and white out of the box. Pick two colours in Settings and the whole interface follows. Light and dark mode included. |

## Screenshots

<table>
<tr>
<td width="50%"><img src="docs/img/setup.png" alt="Setup guide"><br><sub><b>A six-step setup guide.</b> Business details and type, tone presets with sample replies, AI choice and test, how reviews arrive.</sub></td>
<td width="50%"><img src="docs/img/settings.png" alt="Settings"><br><sub><b>Settings, one section at a time.</b> Tone, sensitive wording, automation rules, alerts and colours.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/img/shadow.png" alt="Shadow check"><br><sub><b>Shadow check.</b> Compare Maitre's drafts with what your team really wrote before you let it send anything.</sub></td>
<td width="50%"><img src="docs/img/insights.png" alt="Insights"><br><sub><b>Insights.</b> Reviews per week, rating trend, and what customers praise or complain about.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/img/regulars.png" alt="Regulars"><br><sub><b>Regulars.</b> Who keeps coming back, who was usually happy and now isn't, and what they praise or complain about.</sub></td>
<td width="50%"><img src="docs/img/dashboard-dark.png" alt="The dashboard in dark mode"><br><sub><b>Light and dark mode,</b> and your own two brand colours.</sub></td>
</tr>
<tr>
<td colspan="2"><img src="docs/img/posters.png" alt="Posters: a review as a bold red poster, with four looks, colours and sizes to choose from"><br><sub><b>Posters.</b> A great review becomes something for the wall or Instagram, in your colours and the guest's own words.</sub></td>
</tr>
</table>

## Built so you can trust it

- **Names stay on your PC.** Before a review goes to an AI on the internet, the reviewer's name, the staff names you list, email addresses and phone numbers are swapped for placeholders such as `[GUEST]`, and put back in the draft on your PC. On by default.
- **See what left your PC.** *Settings > What left this PC* lists every connection Maitre has made: the AI provider, Google, your alert channels, the update check. It shows what kind of data goes to each and how often. Only addresses and sizes are recorded, never the content, so you can check that nothing goes anywhere you didn't choose.
- **Shadow check.** Keep Test mode on and Maitre drafts but sends nothing. The *Shadow check* page puts each draft beside what your team actually wrote (read from Google automatically, or pasted) so you can rate it. It shows how many replies Maitre would send by itself and how many of those you'd reject. Go live when that number is zero.
- **Measured safety net.** `maitre-eval` runs 65 labelled restaurant reviews (clean praise, illness and allergy claims, legal threats, hidden complaints inside 5-star reviews, questions, other languages, prompt-injection attempts) through the live checks and reports any review that needed a person but would have been sent automatically. The aim is zero. You can test it on your own labelled reviews with `--file`. On the built-in set, Gemini's free tier missed none of 35 and over-escalated none of 30. That is a small set, so treat it as a regression check, not a guarantee.
- **Alerts where you'll see them.** Email, Telegram or Slack the moment a review needs a person. Urgent ones (illness, allergy, legal, hygiene) are sent again if nobody says "I'm handling this" within an hour.
- **Brakes.** A Pause switch that stops all automatic posting, a daily cap, and quiet hours so replies never appear at 3am. People can still approve by hand.
- **Knows when it's broken.** Alerts if checks keep failing or if Maitre was switched off for hours, and an optional dead-man's switch ping (for example healthchecks.io) that tells you if it stops checking in even when the PC is off.
- **Sounds like your team.** Learns from your past replies on Google (or ones you paste in) and from every draft you edit before sending.
- **Guest history.** Maitre recognises returning customers from the reviews your business has already had (imported from a file, or read from Google once connected), so a regular who suddenly leaves a bad review stands out. The *Regulars* page lists who has reviewed more than once, who was usually happy and now isn't, who hasn't reviewed in a while, and what they praise or complain about. Customers are matched by the name on their review and the site, which is a best guess. This is shown only to you and is never used in a reply. Nothing is scraped, and nothing about anyone's reviews of other places is collected.
- **Insights.** Week-by-week reviews, average rating, time to reply, and the topics behind complaints, with rising problems highlighted. The same summary can arrive by message every Monday morning.

## Install

No repository download needed.

[![Download for Windows](https://img.shields.io/badge/%E2%AC%87%20Download%20for%20Windows-Maitre--Setup.exe-111111?style=for-the-badge)](https://github.com/Ennyw/maitre/releases/latest/download/Maitre-Setup.exe)

**What you will need.** Maitre does not come with its own AI or review access, so setup takes a little technical comfort (the software is free, the keys are yours to get):

- **An AI key** from a provider you choose (see [Choosing the AI](#choosing-the-ai-settings--ai)). Some offer a free key, which is theirs to give, not Maitre's.
- **A way to read your reviews.** Paste them in or import a CSV export (no key needed), or connect the Google Business Profile API (a one-off setup in Google Cloud, with Google approving access).

**Windows app** (recommended). Download `Maitre-Setup.exe` with the button above, or from the [latest release](https://github.com/Ennyw/maitre/releases/latest), and run it. It installs for your user only, so it needs no admin rights. Maitre lives in the system tray by the clock, starts at login and keeps checking for reviews in the background. A red number on the tray icon shows how many reviews need a person, and Windows pops a notification when new ones arrive. Click the icon to open the window, or right-click it for *Check reviews now* and *Quit*. It idles at about 55 MB of memory, and the window only uses more while it is open.

**Portable zip** (no installer). Download `Maitre-Portable.zip` from the [latest release](https://github.com/Ennyw/maitre/releases/latest), unzip the whole folder somewhere such as *Documents*, and double-click `Maitre.exe`. It is the same app without an installer. It doesn't update itself, and *READ ME FIRST.txt* inside explains how to update it. The *Source code (zip)* that GitHub lists under every release is the raw code, which needs Python. It is not the app.

**If Windows stops it.** Maitre is not code-signed yet, so:

- *"Windows protected your PC"*: click *More info*, then *Run anyway*.
- *"This app has been blocked by your system administrator"*, or no *Run anyway* button: this is usually a work PC whose IT policy only allows approved programs. Please don't try to get around it. Ask IT to approve Maitre, and give them the release page and its `SHA256SUMS.txt`, which lists each file's checksum so they can check the download. A signed release would fix this for most people: see [docs/code-signing.md](docs/code-signing.md).
- The browser warns that the download *"isn't commonly downloaded"*: choose *Keep*. Every new version starts with no download history, until enough people have downloaded it.

Something else not working? [docs/troubleshooting.md](docs/troubleshooting.md) covers the problems a first install can hit: the app not opening, the AI key being rejected and reviews not appearing.

Each release is built and tested by GitHub Actions from the tagged code. The installer and the portable zip are both installed and started on a clean Windows machine before they are published.

**Windows PowerShell installer** (no app, runs in the background without a tray icon; installs Python if missing, no admin rights, no git):

```powershell
irm https://raw.githubusercontent.com/Ennyw/maitre/main/install.ps1 | iex
```

It adds a *Maitre* shortcut to the desktop and makes Maitre start when you log in. Leave the PC on and logged in, because Maitre only checks reviews while it is running. Run the same line again to update.

**pipx** (any computer with Python 3.10+, nothing to clone):

```
pipx install git+https://github.com/Ennyw/maitre
maitre
```

It opens your browser on `http://127.0.0.1:8080`. Update with `pipx upgrade maitre`. (`pip install` works too.)

**From source** (to change the code): clone the repo, or unzip *Source code (zip)*, and run `start.bat` on Windows (it needs [Python 3.10+](https://www.python.org/downloads/)), or `pip install -e .` and `maitre` elsewhere.

The setup guide does the rest. Maitre keeps a daily backup of your reviews and settings (not your keys) in the `backups` folder inside the data folder, and *Settings > Diagnostics* shows its health and any recent problems. Everything Maitre stores (settings, keys, reviews, the Google sign-in) goes in one data folder: `~/.maitre` for the app and for pip/pipx, the project folder from a clone.

| Variable | What it does |
|---|---|
| `DASHBOARD_PASSWORD` | Password for the dashboard (any username). **Required whenever it listens beyond your own computer**; Maitre refuses to start without it. |
| `MAITRE_HOME` | Use a different data folder. |
| `MAITRE_HOST`, `MAITRE_PORT` | Listen address and port (default `127.0.0.1:8080`). |
| `MAITRE_NO_BROWSER` | Don't open a browser tab on start. |
| `MAITRE_ALLOWED_HOSTS` | Comma-separated host names the dashboard answers to when it listens beyond your computer, for example `reviews.example.com`. On your own computer only `127.0.0.1` and `localhost` are accepted. |
| `MAITRE_BEHIND_PROXY` | Set to `1` behind a reverse proxy (Caddy, nginx), so Maitre uses the proxy's https address for Google sign-in. |
| `MAITRE_RECORD_FIXTURES` | A folder. While set, Maitre saves review-source API responses there with names and review text removed, for contract tests. Off by default. |

Serving it on the internet? Put it behind HTTPS (a reverse proxy such as Caddy). For Google sign-in on a server, create the Google OAuth client as a **Web application** and register `https://your-domain/google/callback` as its redirect address; a Desktop client only works on your own computer.

## First run

The first time you open it, a six-step setup guide walks you through your business's details and type, how replies should sound (four presets with sample replies), choosing and testing the AI (paste a key and press *Save and test*), how reviews arrive, and what should always get a human look. Keys are saved to `.env`, never to `config.json`. Afterwards a short checklist on the dashboard shows what is left, and everything can be changed in Settings or by re-running the guide.

Day to day: *Add a review*, check the drafted reply, press *Copy and open Google*, paste, then *I've posted it*. Skipped or finished reviews can be reopened, and *All reviews* exports to a spreadsheet. Press `j` and `k` to move through the inbox.

## Getting reviews in

| Mode | Needs | How it works |
|---|---|---|
| **Paste or import** | nothing | The dependable way today. Add reviews on the *Add reviews* page (or import a CSV), check the drafted reply, and copy it into Google yourself. |
| **Sign in with Google** | a Google project approved for the Business Profile API, once | Press *Sign in with Google* in the setup guide. Maitre finds your listing, fetches new reviews and, when you allow it, posts replies. Clean 4 and 5 star reviews are answered automatically after a human-looking delay; everything else waits for a person. **Not yet tested against a live listing.** |

Google offers no other sanctioned way to post replies, and automating the website with a stored login breaks its terms, so Maitre does not do that. Google must approve Business Profile API access for the OAuth client before anyone can sign in through it. The setup guide walks through creating the client and takes its downloaded JSON file. The access request is described in [docs/google-api-access-application.md](docs/google-api-access-application.md), with a [privacy policy template](docs/privacy-policy-template.md) to adapt. A hosted version of Maitre would ship one approved client (`GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`) so its users only ever see the sign-in button.

Only unreplied reviews are ever handled, newest first. Reviews older than `max_age_days` (30) are ignored, and at most `max_per_poll` (25) new ones are drafted per check, so a first connection works through the newest first. If someone answers a review on Google directly, Maitre drops it from the queue, and it checks again immediately before posting so it can never overwrite an existing reply. New installs start in test mode: replies are drafted and logged but not posted until you tick *Post replies to Google for real*.

### Other review sites

Maitre labels each review with the site it came from (a small tag on the card) and tells the AI where the reply will appear. TripAdvisor, Facebook and most review sites do not offer an open way for a small business to read and answer reviews from software, so Maitre does not connect to them directly. Export reviews from any tool that has a *Site* column, import the file, and copy the replies back yourself. Google is the only site Maitre can read and reply to directly. Businesses with an existing review-management account can see [Advanced](#advanced-an-existing-review-management-account).

## Choosing the AI (Settings > AI)

Maitre does not include an AI. You bring your own key from whichever provider you prefer. Costs below are what that provider charges, not Maitre.

| Option | Cost | Notes |
|---|---|---|
| Google Gemini (default, `gemini-flash-lite-latest`) | free tier, no card | Key from aistudio.google.com/app/apikey. Reviews are sent to Google. |
| Claude (`claude-haiku-5-5`) | well under a cent per reply | Best wording. `ANTHROPIC_API_KEY`, or `ant auth login`. |
| Groq free tier | free, daily limits | Key in `.env`. Reviews are sent to that provider. |
| Ollama on your PC | free | `ollama pull llama3.2`. Reviews never leave the machine. Plainer wording. |
| Any OpenAI-style server | varies | Set address, model and key variable. |

Choosing automatic replies in the setup guide also lets a non-Claude model auto-reply; the risk checks below run in code either way. Use *Save and test the AI* to check a setup.

## On your phone (Settings > Phone)

Approve, edit and skip replies from your phone, while reviews and keys stay on the PC. Your phone reaches
the PC through an https address that you control. The simplest is [Tailscale](https://tailscale.com/download),
which is free for personal use: install it on both, run `tailscale serve --bg 8080` on the PC, and type the
address it prints into Settings > Phone. Then press *Pair a phone* and scan the QR code. Add Maitre to the
home screen from the browser's share menu and it opens like an app.

- Pairing codes work once, for 10 minutes, with 5 tries.
- Each phone gets its own key, kept in a secure cookie. The PC stores only a hash of it, and you can remove a
  phone at any time.
- The phone address serves only the phone pages. Settings, exports and keys stay reachable from the PC alone.
- Nothing is cached on the phone. Without a connection to the PC, it shows a short note instead.

This is a web app rather than an App Store app, so it works on iPhone and Android alike with nothing to install
beyond Tailscale.

## Safety model

A review reaches a person if any of these is true: under 4 stars; sensitive wording (an editable list, plus extra words for your type of business); a question mark; text in another language or script; wording aimed at the AI rather than about the visit ("ignore your instructions", "reply with", "dear AI"); the AI reports risk, a question, a non-English review or non-positive sentiment; the AI call fails; or the draft contains a blocked phrase, an address other than your own contact details, or is too long. These checks run in code regardless of what the model says, and the reply is re-validated immediately before it is posted. Reviews are untrusted input: the prompt tells the model to ignore instructions inside them, and the code routes any such attempt to a person whether or not the model noticed it.

**What has been measured.** Only the restaurant type has a labelled test set. The other types share the same core rules but add their own words and prompts, and those have not been measured, so with them keep Test mode on and read each draft before it goes out. Health care (dentists, clinics) is deliberately not offered, because even a friendly public reply can reveal that someone is a patient.

## Your account and the terms

The first time Maitre opens, and again whenever the wording changes, it asks the person to read and agree to short terms (their name and the date are recorded on that computer). They say Maitre is free software provided as it is, is for your own business only, that the person using it is responsible for what is published and for the accounts and keys they connect, and that the author is not liable. They are a plain-English draft, not legal advice: have a solicitor check them before you rely on them. The wording is in `maitre/terms.py`.

After agreeing, the first person to open Maitre creates an account (a name, an optional email and a password). It lives on that computer only: the password is stored as a salted hash in `account.json` in the Maitre data folder, nothing is sent anywhere, and five wrong passwords in five minutes pauses sign-in. You can change the password or sign out from *Account* in the menu. If it is forgotten there is no email reset, because nothing is online: on the sign-in page choose *Forgotten your password*, type RESET, and make a new account. Reviews and settings are kept.

This is one login per computer, not a shared cloud account. It keeps other people at the same PC out of the dashboard; it is not a way to manage several users.

## Advanced: an existing review-management account

If your own business already has a Reputation account, an option in Settings can read the review sites that account covers. The API key belongs to your company's account, so get the account holder's agreement first. Reputation's published [service agreement](https://reputation.com/legal-information/service-agreement/) limits the service to the customer's own business and does not allow letting third parties use it (see section 2.3). This is not legal advice, and the API documentation did not show any separate API terms when this was written, so ask your account manager if in doubt. This connection has not yet been tested against a live account.

Maitre builds in these limits:

- **Nothing connects** until you tick *I am authorised by the account holder* in Settings.
- **Read-only by default.** Maitre reads reviews and drafts replies. Posting through that account is a separate switch that is off until you turn it on.
- **Test mode and approval** still apply on top, so nothing is posted without a person unless you have chosen automatic replies.
- **Your own account only.** Do not connect another business's account without their written agreement.

## Tests and contributing

```
python -m unittest discover -s tests
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for linting, dependencies and releases, and [SECURITY.md](SECURITY.md) to report a vulnerability.

## Related projects

The space is young. Worth a look: [FrostSue/g-comment-telegram-bot](https://github.com/FrostSue/g-comment-telegram-bot) (approve drafts from Telegram) and [aiaihuman/autoreplyman](https://github.com/aiaihuman/autoreplyman) (a Chrome extension that adds an AI reply button inside Google's own page). Both informed the roadmap.

## Roadmap ideas

Approve from your phone (Telegram or email links), a browser helper for one-click paste into Google, several locations in one dashboard, reply-quality feedback ("this was edited") to improve drafts.

## Licence

Maitre is **free and open-source software** under the [GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0-only), from v0.2.14 onwards.

- Anyone can use it, change it and share it, including agencies and freelancers running it for client businesses.
- If you share a changed version, or let other people use a changed version over a network (for example as a hosted service), you must make your changed source code available to them under the same licence.
- Running it unchanged, or changing it only for yourself, needs nothing extra.

**Commercial licence.** If you want to build Maitre into a product or offer it as a service without publishing your changes, a paid commercial licence is available. [Open an issue](https://github.com/Ennyw/maitre/issues/new?title=Commercial%20licence) to ask.

Earlier releases keep the licence they were published under: up to v0.2.7 under the MIT licence, and v0.2.8 to v0.2.13 under the PolyForm Internal Use License 1.0.0.
