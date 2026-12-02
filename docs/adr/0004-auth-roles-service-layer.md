# ADR 0004 — Custom user model, event-scoped roles, and a service layer for business rules

- **Status:** Accepted (2026-12-02)

## Context
Two roles (PRD FR-11). A Sport Admin may only change data in **assigned events**, and this must be enforced by the backend (FR-12). Thirteen business rules (BR-01 … BR-13) must hold no matter which screen triggers a change.

## Decision
1. **Custom `User` model from day one** (email as login, `role` = `COLLEGE_ADMIN` | `SPORT_ADMIN`). Django strongly recommends this at project start; changing it later is painful.
2. **`EventAssignment`** table links a Sport Admin to the events they manage.
3. **One permission function** — `can_manage_event(user, event)` — used by every write path. College Admins always pass.
4. **Service layer** (`services.py` per app) holds all writes and business rules, e.g. `record_result(user, match, ...)`. Views stay thin: parse input → call service → render. Services raise domain errors (`PermissionDenied`, `ValidationError`) that views translate into 403 / form errors.
5. **Database constraints** back up the critical rules (unique roster entry per event, unique jersey per team, unique roll number).

## Why
- Business rules live in one place, so they are tested once and can't be bypassed by a new view.
- Object-level ("this event only") permissions don't fit Django's built-in model permissions, which are per table, not per row.

## Alternatives considered
| Option | Why not |
|---|---|
| Django Groups + model permissions | Per-table, not per-event. |
| django-guardian (per-object permissions) | Extra dependency for a single rule we can express in one function. |
| Rules inside views/forms | Duplicated across screens; easy to forget one. |

## Consequences
- ✅ Authorization tests target one function and the services that call it.
- ✅ A future REST API would reuse the same services.
- ❌ Slightly more files than "fat views"; worth it for testability.
