# ADR 0001 — Django monolith with server-rendered pages

- **Status:** Accepted (2026-12-02)

## Context
One student developer who knows Python, 18 days to an MVP (PRD §10), two admin roles with per-event permissions, and finished HTML + Tailwind designs from Stitch. No mobile app or third-party API consumer is planned.

## Decision
Build a single **Django** project that renders HTML on the server (Django templates). No separate frontend app and no public JSON API in the MVP.

## Alternatives considered
| Option | Why not |
|---|---|
| FastAPI + React | Two codebases, two languages; auth, sessions, CSRF, forms and admin all hand-built; React must be learned under deadline. |
| Django REST Framework + React | Keeps Django's batteries but still needs React. |
| Supabase / Firebase | Little Python; authorization moves into database policies; weak fit for a backend-engineering portfolio. |

## Consequences
- ✅ Built-in auth, password hashing, sessions, CSRF, forms/validation, ORM, migrations, test client and the Django admin site.
- ✅ The Stitch HTML becomes Django templates almost unchanged.
- ✅ One deployable unit; one language.
- ❌ Full page loads between pages (mitigated for live scores by ADR 0003).
- ❌ No API for a future mobile app — can be added later with DRF without rewriting the domain layer, because business logic lives in services (ADR 0004).
