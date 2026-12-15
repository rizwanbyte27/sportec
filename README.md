# Sportec 2027

[![CI](https://github.com/rizwanbyte27/sportec/actions/workflows/ci.yml/badge.svg)](https://github.com/rizwanbyte27/sportec/actions/workflows/ci.yml)

The website for Terna Engineering College's annual sports meet: 9 sports, 18 events and
8 departments. Students follow live scores on their phones, and coordinators score each
match from theirs.

**Live site: <https://sportec-mauve.vercel.app>**

It replaces spreadsheets, paper draw sheets and WhatsApp messages. Nobody knew the next
fixture, and the department championship was added up by hand at the end.

![Home page with six matches being played](docs/screenshots/home.png)

| Scoring a match | Following it | The points table |
|---|---|---|
| ![Scoring screen on a phone](docs/screenshots/phone-scoring.png) | ![Match page on a phone](docs/screenshots/phone-match.png) | ![General championship table](docs/screenshots/championship.png) |

*Screenshots use made-up players and results.*

## What it does

**Visitors** (no account needed)

- Live scores that refresh by themselves about every 15 seconds
- Match pages with scorers, cards, substitutions, line-ups and a timeline; kabaddi points
  and a full cricket scorecard
- Fixtures and results with filters, group tables, knockout rounds and team rosters
- The department championship, and the Mr. and Ms. Sportec medal tables
- Light and dark mode

**Sport Admins** (one or more events each)

- Enter teams, rosters, groups and fixtures for their own events only
- Score live from a phone, with a screen built for each kind of sport: player events and a
  match clock, sets, tug-of-war pulls, cricket overs, or just a result
- Undo the last entry, and correct a finished match

**College Admins**

- Everything above for every event, plus departments, players, admin accounts, points and
  meet details

## Technology

| Part | Choice | Why |
|---|---|---|
| Backend | Python 3.14, Django 5.2 LTS | Login, ORM, forms and admin in one framework ([ADR 0001](docs/adr/0001-django-monolith.md)) |
| Database | PostgreSQL 18, hosted on Neon | Related data that needs real constraints ([ADR 0002](docs/adr/0002-postgresql-on-neon.md)) |
| Front end | Django templates, HTMX, Tailwind CSS 4 | Live updates without a JavaScript app or Node.js ([ADR 0003](docs/adr/0003-htmx-alpine-tailwind.md)) |
| Hosting | Vercel | Free, scales on a busy day, a preview for every branch ([ADR 0008](docs/adr/0008-hosting-vercel.md)) |
| Tests and checks | pytest, Ruff, gitleaks, GitHub Actions | Runs on every pull request ([ADR 0007](docs/adr/0007-testing-ci.md)) |
| Monitoring | Sentry | Errors and uptime, with personal data switched off |

React, Redis, Celery and WebSockets are left out on purpose: nothing here needs them.

## Architecture

```mermaid
flowchart LR
    V["Visitor's phone"] -->|"pages, live poll every 15 s"| E["Vercel edge cache"]
    A["Admin's phone"] -->|"login, scoring"| D
    E --> D["Django app<br/>(Vercel function)"]
    D --> P["Neon connection pooler"] --> DB[("PostgreSQL")]
    G["GitHub: merge to main"] -->|"tests pass, then deploy"| D
    DB -->|"nightly encrypted backup"| B["GitHub Actions"]
    D -.->|"errors"| S["Sentry"]
```

A request goes through the same steps everywhere: **view** (reads the request) → **form**
(is the input well formed?) → **service** (is it allowed? runs in one transaction) →
**database** (constraints as the last line of defence).

| App | What it holds |
|---|---|
| `apps/accounts` | Users, roles, which admin manages which event, login rate limit |
| `apps/meet` | Sports, departments, events, teams, players, rosters |
| `apps/competition` | Groups, matches, scoring, standings, championship, medals |
| `apps/console` | The admins' screens |
| `apps/web` | The public, read-only pages |

`meet` never imports `competition`, and neither imports a view. More in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Engineering decisions worth reading

- **Tables are calculated, never stored.** Standings, championship points and medals are
  worked out from the results on each request, so a corrected score can't leave a stale
  table behind. ([ADR 0005](docs/adr/0005-derived-standings.md), [`standings.py`](apps/competition/standings.py))
- **Permissions live in the services, not in the pages.** Every write takes the acting user
  and checks their events first, so a hidden button is never the only protection.
  ([ADR 0004](docs/adr/0004-auth-roles-service-layer.md), [`permissions.py`](apps/accounts/permissions.py))
- **A double tap scores once.** Each scoring form carries a one-time key, and changes lock
  the match row, so a slow phone or two admins can't count a goal twice.
  ([`events.py`](apps/competition/events.py))
- **Live scores stay cheap.** A poll that finds nothing new returns an empty answer, which
  the edge cache shares between visitors for 5 seconds. ([`views.py`](apps/web/views.py))
- **A forgotten migration can't break the site.** The production build stops if the database
  is missing one, and the old version stays live. ([ADR 0009](docs/adr/0009-migration-guard.md))

## Run it on your computer

You need **Python 3.14**, **PostgreSQL 18** and **Git**. Node.js isn't needed.

**1. Get the code**

```powershell
git clone https://github.com/rizwanbyte27/sportec.git
cd sportec
```

**2. Create the database.** Open `psql` as the `postgres` user and run this with a password
of your own. `CREATEDB` lets the tests make their own temporary database.

```sql
CREATE ROLE sportec LOGIN CREATEDB PASSWORD 'choose-a-password';
CREATE DATABASE sportec OWNER sportec;
```

**3. Install the packages**

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements/dev.txt
```

If PowerShell refuses to run `Activate.ps1`, allow it for this window first:
`Set-ExecutionPolicy -Scope Process RemoteSigned`

On macOS or Linux: `python3.14 -m venv .venv`, then `source .venv/bin/activate`, then the same
`pip install`.

**4. Add your settings**

```powershell
copy .env.example .env
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

(`cp` instead of `copy` on macOS or Linux.) In `.env`, put the printed key after
`DJANGO_SECRET_KEY=` inside single quotes, and your database password in `DATABASE_URL`.

**5. Create the tables and your account, then start**

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open <http://127.0.0.1:8000>. The 9 sports, 18 events and 8 departments are already there;
teams and players are not. Log in at `/accounts/login/` to add them. Sport Admin accounts are
made in the Django admin, at `/django-admin/`.

### Settings

| Variable | Needed | What it is |
|---|---|---|
| `DJANGO_SECRET_KEY` | Always | A long random value that signs logins |
| `DATABASE_URL` | Always | `postgres://<user>:<password>@<host>:<port>/<name>` |
| `DJANGO_SETTINGS_MODULE` | Production | `config.settings.prod`; on your computer it is already `dev` |
| `DJANGO_ALLOWED_HOSTS` | Production | Domains the site answers on, separated by commas |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Production | The same domains with `https://` |
| `SENTRY_DSN` | Optional | Turns on error reports |

### Changing the styles

The compiled CSS is committed, so you only need this after editing a template or
`frontend/input.css`. Download the [Tailwind CSS 4.3.5 standalone program](https://github.com/tailwindlabs/tailwindcss/releases/tag/v4.3.5)
into the project folder as `tailwindcss.exe`, then:

```powershell
.\tailwindcss.exe -i frontend/input.css -o static/css/sportec.css --minify
```

CI fails if the committed CSS doesn't match the templates.

## Tests

```powershell
pytest
ruff check .
ruff format --check .
```

There are about 900 tests and they take several minutes, because they run on a real
PostgreSQL database. They cover the business rules, permissions, database constraints,
scoring for each sport, and the pages. To run one part: `pytest apps/web`.

CI runs all of this on every pull request, and also checks for missing migrations, outdated
CSS and leaked secrets anywhere in the Git history.

## Running it in production

Merging to `main` deploys to Vercel. A change with a migration needs the database migrated by
hand first; until then the deploy stops on purpose.

| Topic | Where |
|---|---|
| Migrating the database after a merge | [production-migration.md](docs/runbooks/production-migration.md) |
| Nightly encrypted backups, and how to restore one | [backup-restore.md](docs/runbooks/backup-restore.md) |
| An admin locked out of signing in | [login-lock.md](docs/runbooks/login-lock.md) |
| Error reports and the uptime check | [monitoring.md](docs/runbooks/monitoring.md) |
| A leaked secret, and weekly package updates | [secrets-and-updates.md](docs/runbooks/secrets-and-updates.md) |

## Known limits

- It is built for one college and one meet a year.
- Live scores can be about 15 to 20 seconds old.
- Cricket doesn't record how a batter got out, so a run-out counts for the bowler.
- Volleyball and throwball record points by team, not by player.
- Knockouts are listed round by round, not drawn as a bracket.
- It runs on free plans: the first visit after a quiet spell can be slow.

**Planned for later:** top-scorer tables, a page per department, "my department" highlights,
add to calendar, and match notifications.

## Documentation

| Document | What's in it |
|---|---|
| [PRD](docs/PRD.md) | Requirements and every business rule |
| [Architecture](docs/ARCHITECTURE.md) | Components, data flow, security |
| [Database](docs/DATABASE.md) | Tables, constraints, indexes |
| [URLs and responses](docs/API_SPEC.md) | Every page and form |
| [Decisions](docs/adr/) | Why each big choice was made |
| [Project tracker](docs/PROJECT_TRACKER.md) | Tasks, dates and the decision log |

## Author and licence

Built by **Rizwan Khan**, Computer Engineering student ·
[LinkedIn](https://www.linkedin.com/in/rizwan-khan-00570824a/)

© 2026 Rizwan Khan. All rights reserved: you are welcome to read the code, but please ask
before using it.
