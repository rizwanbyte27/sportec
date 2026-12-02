# ADR 0002 — PostgreSQL, hosted on Neon

- **Status:** Accepted (2026-12-02)

## Context
The data is strongly relational (departments → teams → rosters → players; events → groups → matches) and many business rules are uniqueness rules (PRD BR-01, BR-04, BR-05, BR-13). Data must survive the whole meet.

## Decision
Use **PostgreSQL** in every environment except fast unit tests, hosted on **Neon's free plan** in production.

## Why
- Relational integrity: foreign keys, `UNIQUE` and `CHECK` constraints enforce rules even if application code has a bug.
- Transactions make result entry + correction atomic.
- Neon free plan (checked 2026-12-02): 1 GB storage per project, 100 CU-hours/month, **no expiry**. Our data is a few MB.

## Alternatives considered
| Option | Why not |
|---|---|
| Render free Postgres | Expires 30 days after creation and has no backups (Render docs, checked 2026-12-02). The meet would outlive it. |
| SQLite in production | Serverless and free-tier hosts have no persistent disk; the file would be lost. |
| MongoDB | Data is relational; we'd re-implement joins and constraints by hand. |

## Consequences
- ✅ Constraints in the database are a second line of defence behind service-layer validation.
- ❌ Neon scales to zero when idle, so the first query after a quiet period is slightly slower.
- ❌ Free plan backups are limited — a scheduled `pg_dump` is planned in Phase 9 to satisfy NFR-06.
- Free-tier terms change often; re-check before go-live.
