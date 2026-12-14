# Sportec — System Design & Architecture

| | |
|---|---|
| **Status** | **Approved** (2026-12-02) |
| **Phase** | 2 — System design & architecture |
| **Based on** | [PRD v1.2](PRD.md) |
| **Decisions** | [ADRs 0001–0008](adr/) (0006 superseded by 0008) |

---

## 1. Technology stack

| Layer | Choice | Why (details in ADR) |
|---|---|---|
| Language | Python 3 | What you know; one language end to end |
| Web framework | Django (LTS line; exact version pinned in Phase 4) | Auth, ORM, migrations, forms, CSRF, admin built in — [ADR 0001](adr/0001-django-monolith.md) |
| Database | PostgreSQL on Neon | Relational data + constraints; free plan doesn't expire — [ADR 0002](adr/0002-postgresql-on-neon.md) |
| Live updates | HTMX polling every ~15 s | Partial HTML refresh, no WebSockets — [ADR 0003](adr/0003-htmx-alpine-tailwind.md) |
| Small UI state | Alpine.js | Theme toggle, menus, dialogs — ADR 0003 |
| Styling | Tailwind CSS via standalone CLI | Matches Stitch designs; no Node.js — ADR 0003 |
| Auth & roles | Django auth + custom User + `EventAssignment` | Per-event permissions — [ADR 0004](adr/0004-auth-roles-service-layer.md) |
| Standings | Computed on read | No stale data after corrections — [ADR 0005](adr/0005-derived-standings.md) |
| Host | Vercel (serverless Django function); static files on Vercel's CDN; Neon pooled connection | Free, fast cold starts, auto-scaling, preview URLs — [ADR 0008](adr/0008-hosting-vercel.md) |
| Scheduled jobs | GitHub Actions (daily DB backup) | No background work inside a serverless app — ADR 0008 |
| Testing / CI | pytest, pytest-django, factory_boy, Ruff, GitHub Actions | Business rules tested on every push — [ADR 0007](adr/0007-testing-ci.md) |

**Deliberately not used:** React, Redis, Celery, WebSockets, Docker in production, microservices. None of them solves a problem this project has (PRD scale: ~15 departments, ~240 teams, a few hundred matches).

## 2. High-level architecture

```mermaid
flowchart LR
    V["Visitor<br/>(phone browser)"]
    A["Sport Admin / College Admin<br/>(phone or laptop)"]

    subgraph Vercel["Vercel"]
        CDN["CDN<br/>(compiled CSS / JS)"]
        F["Django app<br/>(one Vercel Function,<br/>instances scale with traffic)"]
    end

    subgraph Neon["Neon"]
        PB["Connection pooler<br/>(PgBouncer)"] --> DB[("PostgreSQL")]
    end

    GH["GitHub repo"] -->|"push → build + deploy<br/>(preview URL per branch)"| Vercel
    GA["GitHub Actions<br/>(CI tests, daily backup)"] --> PB

    V -->|"HTTPS: pages + live poll every 15 s"| F
    V --> CDN
    A -->|"HTTPS: login, forms, live scoring"| F
    F -->|"SQL over TLS, pooled"| PB
```

One Django codebase serves everything, running as a serverless function. Public pages are read-only and need no login; the admin console and Django admin site are behind login. Because each request may hit a different function instance, the app keeps **no state in memory** between requests: sessions live in the database.

## 3. Component diagram (Django apps)

```mermaid
flowchart TB
    subgraph Web["Presentation"]
        PUB["web<br/>views + templates<br/>(home, sport, event, team, live)"]
        CON["console<br/>admin console views<br/>(setup, rosters, fixtures, live scoring)"]
        DJA["Django admin site<br/>(College Admin backup)"]
    end

    subgraph Domain["Domain (models + services)"]
        ACC["accounts<br/>User, EventAssignment,<br/>can_manage_event()"]
        MEET["meet<br/>Sport, Department, Event,<br/>Team, Player, RosterEntry, MeetInfo"]
        COMP["competition<br/>Group, Match, scoring services,<br/>standings.py, championship.py"]
    end

    PUB --> MEET
    PUB --> COMP
    CON --> ACC
    CON --> MEET
    CON --> COMP
    DJA --> MEET
    COMP --> MEET
    COMP --> ACC
    MEET --> ACC
```

**Dependency rule:** presentation → domain, never the reverse. Domain apps never import views or templates. `competition` may depend on `meet`, but not the other way round.

| App | Responsibility |
|---|---|
| `accounts` | Custom user, roles, event assignments, the single permission check |
| `meet` | The "who": sports & per-sport rules, departments, events, teams, players, rosters, meet info |
| `competition` | The "what happened": groups, matches, live scoring, results, standings, championship |
| `web` | Read-only public pages + HTMX live fragments. Not named `public`: Vercel's Python bundler leaves folders called `public` out of the server function (see the tracker's decision log, 2026-12-04) |
| `console` | Admin screens built from the Stitch admin dashboard design |

## 4. Request lifecycle (layers)

```mermaid
flowchart LR
    R["HTTP request"] --> U["urls.py"] --> VW["View<br/>(parse input, pick template)"]
    VW --> F["Form<br/>(shape/format validation)"]
    VW --> S["Service<br/>(permission check + business rules,<br/>inside a DB transaction)"]
    S --> M["Models / ORM"] --> DB[("PostgreSQL<br/>constraints = last line of defence")]
    VW --> T["Template → HTML (full page or HTMX fragment)"]
```

Validation happens at three levels, each with a different job:

1. **Form** — is the input well-formed? (number, required, max length)
2. **Service** — is it allowed? (permissions, BR-01 … BR-13)
3. **Database** — can it never be inconsistent? (FK, `UNIQUE`, `CHECK`)

## 5. Key data flows

### 5.1 Live score update (FR-08, FR-09, FR-28a)

```mermaid
sequenceDiagram
    actor SA as Sport Admin (phone)
    participant C as console view
    participant S as competition.services
    participant DB as PostgreSQL
    actor VI as Visitor (phone)
    participant P as public live view

    SA->>C: POST /console/matches/42/score (+1 home), CSRF token
    C->>S: add_score(user, match 42, side=home, amount=1)
    S->>S: can_manage_event(user, match.event)? else 403
    S->>S: match.status == LIVE? else validation error
    S->>DB: UPDATE match SET home_score = home_score + 1, updated_at = now() (transaction, row lock)
    S-->>C: updated match
    C-->>SA: HTMX fragment with new score

    loop every ~15 s
        VI->>P: GET /live/fragment?since=<last updated_at>
        P->>DB: SELECT live matches changed since <since>
        P-->>VI: HTML fragment (or 204 No Content if nothing changed)
    end
```

Two details worth explaining in an interview:
- `home_score = home_score + 1` is done **in the database** (Django `F()` expression) so two quick taps — or two admins — can't overwrite each other (no lost update).
- The `since` parameter lets the server answer "nothing changed" cheaply, which is most polls.

### 5.2 Result correction → standings (BR-10, ADR 0005)

```mermaid
sequenceDiagram
    actor AD as Admin
    participant S as competition.services
    participant DB as PostgreSQL
    actor VI as Visitor
    participant ST as standings.py

    AD->>S: correct_result(user, match, new scores)
    S->>S: permission + rule checks (draw allowed? knockout needs winner)
    S->>DB: UPDATE match (scores, winner, updated_by, updated_at)
    Note over DB: No standings table to update
    VI->>ST: view group table
    ST->>DB: SELECT completed matches in group
    ST-->>VI: table computed from facts (always correct)
```

## 6. Authentication & authorization

| Concern | Approach |
|---|---|
| Who logs in | Admins only; visitors are anonymous |
| Login | Django session auth, email + password; passwords hashed (Django default PBKDF2) |
| Roles | `User.role` ∈ {`COLLEGE_ADMIN`, `SPORT_ADMIN`} |
| Scope | `EventAssignment(user, event)` rows |
| Enforcement | `can_manage_event(user, event)` called inside **every** write service; views only hide buttons for convenience |
| Account creation | Only a College Admin creates/disables admins (FR-13); no public sign-up |
| Django admin site | College Admin only (`is_staff`), as an emergency data-fix tool |

## 7. Error handling

| Situation | User sees | Server does |
|---|---|---|
| Invalid form input | Field-level error next to the input | 200 with form re-rendered |
| Business-rule violation (e.g. wrong department) | Plain-language error near the field | Service raises `ValidationError` |
| Not allowed (other event) | "You don't manage this event" page | 403, logged |
| Not found | Friendly 404 page | 404 |
| Live poll fails (network) | Last score stays; small "reconnecting…" note | HTMX retries on next interval |
| Unexpected error | Friendly 500 page | Logged with traceback (error tracking chosen in Phase 9) |

## 8. Security considerations (relevant to this architecture)

- **CSRF:** Django middleware on all POSTs, including HTMX requests (token sent in a header).
- **XSS:** Django templates auto-escape; no `|safe` on user-entered text.
- **SQL injection:** ORM only; no raw SQL with string formatting.
- **Authorization:** server-side per-event check (above); tested with negative cases (acceptance criterion 2).
- **Brute force:** login rate limiting in the database (P7-01); an attempt is saved before its password is checked, so simultaneous guesses are limited too (P7-03). Locked out: [runbook](runbooks/login-lock.md).
- **Secrets:** `SECRET_KEY`, `DATABASE_URL` from environment variables; `.env` never committed.
- **Transport:** HTTPS only (Vercel), `SECURE_*` and secure-cookie settings in production.
- **Response headers:** `config/middleware.py` (P7-03) adds a partial Content-Security-Policy to every response and `Cache-Control: private, no-store` to any that doesn't name its own caching (the console).
- **Personal data:** only name, department, gender, roll number, year (PRD Q3). Roll numbers shown to admins only, not on public pages.

## 9. Scalability & performance

- Scale target: one college, ~hundreds of concurrent viewers on match days (NFR-05).
- Heaviest path is the live poll: ~300 viewers ÷ 15 s ≈ **20 requests/s** (estimate). Mitigations: `since` short-circuit (204), indexed `(status, updated_at)` lookup, and short HTTP caching (`Cache-Control: s-maxage`) on the live fragment so Vercel's edge can answer repeat polls without running Django.
- In-process caching (Django's local-memory cache) is **not** shared between serverless instances, so it is not relied on for correctness.
- Database connections go through Neon's pooler with `CONN_MAX_AGE = 0`, so instance count doesn't translate into Postgres connection count.
- Avoid N+1 queries with `select_related` / `prefetch_related` on list pages.
- All of this is **measured with a load test in Phase 8** before any claim is made.
- Scaling out is automatic: Vercel adds function instances; the app is stateless.

## 10. Initial folder structure

```text
sportec/                         ← Git repository root
├── manage.py
├── ruff.toml                    ← Ruff config
├── pytest.ini                   ← pytest config
│                                  (no pyproject.toml: Vercel would install deps from it
│                                   instead of requirements.txt — found in P4-04)
├── requirements.txt             ← production deps (Django, psycopg, dj-database-url), listed
│                                  directly: Vercel doesn't support "-r" includes
├── requirements/
│   └── dev.txt                  ← -r ../requirements.txt + pytest, factory_boy, ruff, dotenv
├── .env.example                 ← documented env vars, no real secrets
├── .gitignore
├── vercel.json                  ← only if Vercel's Django defaults need overriding
├── .github/workflows/
│   ├── ci.yml                   ← lint + tests on PostgreSQL
│   └── backup.yml               ← scheduled pg_dump (NFR-06)
├── config/                      ← project settings package
│   ├── settings/
│   │   ├── base.py
│   │   ├── dev.py
│   │   └── prod.py
│   ├── urls.py
│   └── wsgi.py
├── apps/
│   ├── accounts/                ← models.py, permissions.py, services.py, tests/
│   ├── meet/                    ← models.py, services.py, tests/
│   ├── competition/             ← models.py, services.py, standings.py, championship.py, awards.py, tests/
│   ├── web/                     ← views.py, urls.py, templates/web/ (public pages)
│   └── console/                 ← views.py, forms.py, urls.py, templates/console/
├── templates/                   ← base.html, partials/, 403/404/500 pages
├── frontend/input.css           ← Tailwind source: design tokens, light/dark, shared utilities
├── static/
│   ├── css/sportec.css          ← compiled Tailwind, COMMITTED (CI fails if out of date)
│   └── js/theme.js              ← light/dark toggle
└── docs/                        ← PRD, architecture, ADRs, tracker
```

Tests live **inside each app** (`apps/<app>/tests/`) so each domain owns its tests.

## 11. Environments

| | Development (your laptop) | Preview (Vercel, per branch) | Production (Vercel) |
|---|---|---|---|
| Settings | `config.settings.dev` | `config.settings.prod` | `config.settings.prod` |
| Database | Local PostgreSQL (or a Neon dev branch) | Neon preview branch (seed data) | Neon main branch |
| Debug | On | Off | Off |
| Static files | Django dev server | Vercel CDN | Vercel CDN |
| Data | Seed script with fake departments/teams | Seed data | Real data entered by admins after Dec 20 |
