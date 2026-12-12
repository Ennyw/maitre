# Working on Maitre

## Set up

```
python -m venv .venv
.venv/bin/pip install -e ".[app]" ruff      # Windows: .venv\Scripts\pip
```

Running from a clone keeps all data (settings, keys, reviews) in the project folder, which is git-ignored.
Set `MAITRE_HOME` to use a scratch folder instead.

## Licence of contributions

Maitre is AGPL-3.0 and is also offered under a paid commercial licence. By opening a pull request you agree
that your contribution is licensed under the AGPL-3.0 and that the maintainer may also license it under
other terms, including the commercial licence. If you can't agree to that, say so in the pull request.

## Before you open a pull request

```
python -m unittest discover -s tests
ruff check .
```

CI runs both on Linux and Windows, checks the locked app dependencies with `pip-audit`, and builds the
Windows installer whenever packaging changes. `main` is protected: changes land through a pull request
with green checks.

## Where things live

- `maitre/server.py` builds the Flask app: request guards, the sign-in and terms checks, shared helpers,
  and the background loop. Routes live in `maitre/web/`, one module per area (`dashboard`, `setup`,
  `accounts`, `settings`, `pages`); each has a `register(app, svc, h)` that receives the shared helpers.
  `maitre/web/common.py` holds the view helpers that don't need the app.
- `maitre/service.py` is the review workflow (check, triage, draft, post); `generator.py` talks to the AI;
  `sources.py` to Google and other review sources; `db.py` owns the SQLite schema and its migrations.

## Contract tests from real API responses

`tests/fixtures/reputation/` holds Reputation `/reviews3` responses, and `tests/test_reputation_limits.py`
checks every one still parses. The file there now is written by hand from the API docs. To add real ones,
with a working key:

```
MAITRE_RECORD_FIXTURES=tests/fixtures maitre      # Windows: set MAITRE_RECORD_FIXTURES=tests\fixtures
```

Press *Check now* once, stop Maitre, then read each new file before committing it. Recording removes names,
review and reply text, emails, phone numbers and links, and keeps ids, dates, ratings and flags.

## Dependencies

- `pyproject.toml` lists what Maitre needs, with lower bounds.
- `packaging/requirements-windows.txt` locks every package in the Windows app, with hashes. The release
  build installs only from it. After changing dependencies, regenerate it with the command at the top
  of that file and commit the result.
- Dependabot opens weekly pull requests for Python packages and GitHub Actions. Actions are pinned to a
  commit SHA, with the version in a comment.

## Releasing

1. Bump `__version__` in `maitre/__init__.py` and add a section to `CHANGELOG.md`, in a pull request.
2. After it merges, tag that commit `v<version>` and push the tag.
3. The *windows app* workflow checks the tag matches `__version__`, runs the tests, builds
   `Maitre-Setup.exe` from the locked dependencies, and attaches it to the GitHub release.
4. Installed apps pick the release up after `delay_hours` (24 by default), so a bad release can be
   pulled in that window: delete the release, or mark it as a pre-release.
