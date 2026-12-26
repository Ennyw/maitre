# Changelog

## Unreleased

- **Posters: put your best reviews on the wall.** Maitre picks the 4 and 5 star reviews with a line worth reading and
  turns them into an A4 poster, a square post or a story, in four looks (bold, menu, chalkboard, order ticket) and
  your colours. You can leave sentences out, but the guest's words are never changed, surnames are left off, and
  sensitive reviews are never offered. Everything is drawn on your PC; nothing is uploaded.
- **Fix: saving files from the app window.** The Windows app blocked downloads, so *Download as spreadsheet* only
  worked in a browser. Downloads now work in the app too.

## 0.3.0 (2026-12-26)

The first release since 0.2.13 (6 December). Highlights: Windows downloads that work on more PCs (a portable
zip and checksums, every file installed and tested before release), approving replies from your phone, names
hidden from internet AI, a record of every outgoing connection, and safety checks that no longer rely on the AI.
Maitre is now licensed under the AGPL-3.0, so you are asked to agree to the updated terms once.

- `docs/troubleshooting.md`: what to do when Windows blocks the install, the app doesn't open, the AI key is
  rejected, reviews don't appear or replies aren't posted. Linked from the README's Install section.

- **Safety: questions, other languages and text aimed at the AI are now held by code, not the AI.** A review
  with a question mark, one in another language or script, or wording like "ignore your instructions", "reply
  with" or "dear AI" now always waits for a person, even if the AI says all is well. Before, these depended on the
  AI noticing. None of the 30 clean reviews in the built-in test set is held by the new checks.

- **Insights shows how often drafts get changed.** When someone edits a draft before approving it, Maitre now
  counts it (spacing-only changes don't count) and the Insights page and weekly summary show the share of approved
  drafts that were changed. Each change is also written to the review's history.

- **Fix: Claude calls were missing from "What left this PC".** Current releases of the Claude SDK send requests
  through `httpx2` instead of `httpx`, so the record never saw them. Maitre now records calls through either library,
  sync and async, and a test makes a real Claude SDK call to check it.

- **Names stay on your PC.** Before a review goes to an AI on the internet, Maitre replaces the reviewer's name,
  staff names you list, email addresses and phone numbers with placeholders such as [GUEST], and puts the real words
  back in the draft. Earlier guests' names in style examples are hidden too. On by default; Settings > AI turns it
  off. A model on your own PC (Ollama) sees the review as it is.

- Windows: each release now also ships `Maitre-Portable.zip` (the app with no installer) and `SHA256SUMS.txt`.
  Release CI installs, starts and uninstalls the installer, and starts the portable copy, on a clean Windows
  machine before anything is published. `Maitre.exe --self-test` runs those checks. The portable copy tells
  you about updates but never installs one. `start.bat` explains when Python is missing or downloads are blocked,
  and repairs a half-finished setup on the next run. README covers work PCs that block unsigned apps, and
  docs/code-signing.md compares the signing options.

- Phone: pair a phone in Settings > Phone (QR code, one-time code) and approve, edit or skip replies from it.
  It installs to the home screen as a web app. The phone reaches the PC over an https address you control
  (Tailscale Serve is the simple route). Paired phones see only the phone pages, and each can be removed.

- **Send the safe ones together.** When replies wait only because a person approves every reply, the inbox offers
  them as one list (nothing flagged, a draft ready, not urgent). Untick any you want to change, then send the rest in
  one go. Each is checked again before it is sent.

- **What left this PC.** Settings > What left this PC lists every connection Maitre makes to another computer:
  which service, what kind of data goes there, how often and whether it worked. Only the address, size and result
  are recorded, never the content, path or query string. The newest 2,000 are kept in `egress.jsonl`.

- Licence: Maitre is now free and open-source under the GNU AGPL-3.0 (AGPL-3.0-only), with a paid commercial
  licence for anyone who wants to keep their changes private. Agencies may run it for clients. Earlier releases keep
  their licence: MIT up to v0.2.7, PolyForm Internal Use 1.0.0 for v0.2.8 to v0.2.13. The in-app terms change
  to match, so everyone is asked to agree again.

- Security: the dashboard refuses requests from other websites (cross-site posts and DNS rebinding).

- Settings, keys, the account and Google sign-in are saved atomically and readable only by the user.

- A review can no longer be answered twice when the background check and a person act at the same moment,
  and a reply that was put on hold is never posted.

- Releases are built from locked, hash-checked dependencies; the PowerShell installer installs the latest
  release instead of the main branch.

- Adding or importing a review no longer waits behind a slow check of Google, and AI calls give up sooner
  (two minutes per try, four tries at most) instead of hanging for up to half an hour.

- Settings > Diagnostics: health checks and recent problems. A size-capped log file replaces unbounded output.

- A daily backup of reviews and settings, 14 days kept. The database records its schema version and upgrades
  itself step by step.

- Claude replies use structured outputs, so an unreadable answer can't happen; a cut-off answer goes to a person.

- A review can no longer break out of its place in the AI prompt.

- On a server: the forgotten-password reset is off, Google sign-in requires https, and `MAITRE_BEHIND_PROXY`
  supports a reverse proxy.

- Drafts with a phone number, an email address (other than the venue's own complaints contact) or an offer
  such as a discount or a free dish go to a person, because Google and Tripadvisor ban them in owner replies.
  These checks hold even if the blocked-phrase list is emptied; on Tripadvisor even the venue's own contact is held.

- Reputation: rate-limited calls (429) wait as Reputation asks and try again, while checking and posting.
  Settings gain a US/EU region choice and an optional API address.

- The web routes are split from one 900-line file into an area per module under `maitre/web/`.

## 0.2.13 and earlier

See the [GitHub releases](https://github.com/Ennyw/maitre/releases).
