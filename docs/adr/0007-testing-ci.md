# ADR 0007 — pytest, factory_boy and GitHub Actions CI

- **Status:** Accepted (2026-12-02)

## Context
Every business rule needs automated tests (PRD NFR-08, acceptance criterion 4), and with no schedule buffer, regressions must be caught on every push.

## Decision
- **pytest + pytest-django** as the test runner (plain `assert`, fixtures, parametrised tests for per-sport rules).
- **factory_boy** to build test data (departments, teams, matches) in one line.
- **Ruff** for linting and formatting.
- **GitHub Actions** runs lint + tests against a real PostgreSQL service container on every push and pull request.

## Why
- Parametrised tests suit per-sport rules (e.g. "draws allowed?" × 8 sports).
- Testing against PostgreSQL, not SQLite, catches constraint and query differences before production.

## Consequences
- ✅ `main` is always deployable; production deploys only from `main`, after CI has passed (branch protection).
- ❌ CI setup costs ~half a day in Sprint 1.
