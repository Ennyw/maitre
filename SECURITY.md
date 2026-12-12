# Security

Please report security problems privately, through GitHub's
[private vulnerability reporting](https://github.com/Ennyw/maitre/security/advisories/new),
not in a public issue. Include what you found, how to reproduce it, and the version (Settings > Updates).

Only the latest release gets fixes. Installed Windows apps update themselves to it.

Maitre runs on the user's own computer. Its dashboard listens on `127.0.0.1` by default, refuses
requests addressed to any other host name, and refuses form posts from other websites. Keys are kept in
`.env` in the data folder, written readable only by the user on macOS and Linux.
