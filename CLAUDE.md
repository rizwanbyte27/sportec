# Sportec: notes for AI coding sessions

Read this before changing anything. It holds the rules that aren't obvious from the code.
**What is done and what comes next** lives in [docs/PROJECT_TRACKER.md](docs/PROJECT_TRACKER.md), not here.

## What it is

A web portal for one college's annual sports meet (Sportec 2027): 9 sports, 18 events,
8 departments. Visitors read scores on their phones without logging in. Two admin roles
manage it: the **College Admin** (everything) and **Sport Admins** (only the events
assigned to them). It is not a multi-tenant product: no customers, no payments, no
uploads. Live at <https://sportec-mauve.vercel.app>; MVP built and live (December 2026); features and restyle by **2027-01-15**, meet in the last week of January 2027.

The developer is a Computer Engineering student who is learning. Explain decisions
simply, recommend one option, and push back on ideas that are wrong or too complex.

## Where things are decided

| Question | Look in |
|---|---|
| What must it do, which rules (FR-xx, BR-xx) | [docs/PRD.md](docs/PRD.md) |
| Task status, and why past decisions were made | [docs/PROJECT_TRACKER.md](docs/PROJECT_TRACKER.md) (decision log at the end) |
| How it is built, and why | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/adr/](docs/adr/) |
| Tables and constraints | [docs/DATABASE.md](docs/DATABASE.md) |
| Every URL and who may call it | [docs/API_SPEC.md](docs/API_SPEC.md) |
| Running the live site (backups, errors, locked-out admins, secrets) | [docs/runbooks/](docs/runbooks/) |
| Last security review | [docs/security-review.md](docs/security-review.md) |

A change to scope goes into the PRD (a new version, with a line on why) and the tracker
**before** it is built.

## Stack (don't change without asking)

Python **3.14** (the code relies on its lazy annotations) · Django 5.2 LTS, server-rendered
templates, function-based views · PostgreSQL 18 (Neon in production) · Tailwind 4.3.5
through the standalone CLI (no Node) · HTMX 2.0.11, vendored · Vercel (serverless) ·
pytest, factory_boy, Ruff · Sentry for errors. No React, no Alpine.js, no `pyproject.toml`
(Vercel would install from it instead of `requirements.txt`).

## Commands (PowerShell, from the project folder)

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe manage.py runserver
.\tailwindcss.exe -i frontend/input.css -o static/css/sportec.css --minify
```

- The full suite takes about 9 minutes. **Never run two pytest runs at once**: they share
  one test database.
- Before every commit: `ruff check .`, `ruff format --check .`,
  `manage.py makemigrations --check --dry-run`, the tests, and the Tailwind build above
  if a template changed. CI rebuilds the CSS and fails if the committed file differs.
- Before every push: `scripts/secret_scan.sh <path to gitleaks.exe>`.
- `manage.py check_scores` compares every match's stored score with its events.

## Rules of the code

- **Permissions live in the services.** Every function in `apps/*/services.py` and
  `apps/competition/*.py` that changes data takes a required keyword `actor` and calls
  `apps/accounts/permissions.py` first. Views stay thin: read the request, call a
  service, redirect. A view that forgets a check must still be refused.
- **Rules live in one place:** `apps/meet/rules.py` and the services. Model `clean()`
  calls the same rules, so the Django admin follows them too. Database constraints are
  the backstop.
- **Scores come from events.** In football, kabaddi and cricket the score changes only
  through player events, inside the same transaction, with the match row locked
  (`select_for_update`). Each `StatType` declares its own effect: there is no per-sport
  code for scoring.
- **Derived data is computed on read:** tables, championship, medals and match-page
  marks are never stored, so a correction can't leave them stale.
- **Double taps and two scorers.** Forms carry a one-time `request_key`; score pages also
  carry `seen` (`apps/competition/together.py`), which refuses a save made without
  seeing another admin's record. Keep both on any new recording form.
- **Public pages are the same for everyone** and are cached by Vercel's edge (`s-maxage`).
  They must never read the session or the user, and never show a roll number, an email
  or an admin's name. Console pages are `private, no-store` (`config/middleware.py`).
- **Numbers from requests** go through `config/numbers.whole_number`, never
  `str.isdigit()` plus `int()`.
- `meet` must not import `competition`.
- **Don't change the site's look** without the developer asking for it.

## How we work

- Design or findings first. Build only after the developer approves.
- `main` is protected. Work on a branch. **Commit and push only when the developer says
  so**; they open the pull request and squash-merge it. Stage files by name.
- After "merged": fetch, check that `main` matches the branch, and only then delete the
  local branch with `-D`.
- Never commit `.env`, `HANDOFF.md`, `AI_CONTEXT.txt`, `.agents/` or `skills-lock.json`.
- A migration needs a warning first. The developer runs it on Neon by hand, following
  [docs/runbooks/production-migration.md](docs/runbooks/production-migration.md) exactly
  (the deploy refuses an unmigrated database, ADR 0009). A migration that **removes** a
  column breaks the running site until the redeploy: plan it with the developer.
- Never ask for, print or echo a secret, and never read values from `.env`. A placeholder
  password in docs is written `<password>`.
- Never edit a test just to make it pass. Each fix gets a test that fails without it.
- The live site is look-only for you: plain GET requests to public pages, no logins, no
  test data.
- Give click-by-click steps for GitHub, Vercel and Neon screens. Say plainly what you
  checked and what you didn't.

## Trying things in a browser

- Use the launch config `django-demo-ipv6` on `http://[::1]:8002`. On `localhost` and
  `127.0.0.1` the browser pane holds the developer's own login.
- Sign in as the local QA users `qa-college@sportec.test` or `qa-sport@sportec.test`
  by creating a session in a Django shell. Delete the session afterwards. Never use
  the developer's own account.
- The server runs with `--noreload`, so restart it after changing code or templates.

## Traps that have already happened

- **Vercel drops folders named `public`** from the server function, which crashed
  production once (`config/test_vercel_bundle.py` guards it). A pull request that adds
  an app or a top-level folder is checked on its Preview link before merging.
- `frontend/input.css` uses `source(none)`, so Tailwind scans only `templates/` and
  `apps/`. Automatic scanning once picked up untracked files and broke CI.
- PowerShell 5.1 writes a BOM with `Set-Content -Encoding utf8`; write files from Python.
- `Invoke-WebRequest` drops error bodies; use `curl.exe`.
- After an Instant Rollback, Vercel stops promoting new deploys until one is promoted by
  hand.
