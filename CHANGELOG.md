# Changelog

## Unreleased

- Security: the dashboard refuses requests from other websites (cross-site posts and DNS rebinding).
- Settings, keys, the account and Google sign-in are saved atomically and readable only by the user.
- A review can no longer be answered twice when the background check and a person act at the same moment,
  and a reply that was put on hold is never posted.
- Releases are built from locked, hash-checked dependencies; the PowerShell installer installs the latest
  release instead of the main branch.

## 0.2.13 and earlier

See the [GitHub releases](https://github.com/Ennyw/maitre/releases).
