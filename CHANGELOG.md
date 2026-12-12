# Changelog

## Unreleased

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
- The web routes are split from one 900-line file into an area per module under `maitre/web/`.

## 0.2.13 and earlier

See the [GitHub releases](https://github.com/Ennyw/maitre/releases).
