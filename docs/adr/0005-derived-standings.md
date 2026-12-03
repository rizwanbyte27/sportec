# ADR 0005 — Compute standings and championship on read, don't store them

- **Status:** Accepted (2026-12-02)

## Context
Group tables and the department championship must update after every result **and every correction** (PRD BR-10). At our size, a group has ~3–5 teams and an event at most ~60 matches; the whole meet has a few hundred matches.

## Decision
Store only **facts** (matches, scores, winners, championship points config). **Calculate** group tables and championship standings from those facts when a page asks for them, in pure Python functions (`standings.py`, `championship.py`). Cache the result briefly and invalidate on any match change.

## Why
- No stale data: a corrected result is automatically reflected — there is nothing to "recalculate" or get out of sync.
- Pure functions (matches in → table out) are the easiest code to unit-test, including all tie-breakers.
- Data volume is tiny; computing a table is microseconds of Python plus one query.

## Alternatives considered
| Option | Why not |
|---|---|
| Stored `standings` table updated on every result | Two sources of truth; every correction path must remember to update it; classic source of bugs. |
| Database views / SQL window functions | Tie-breakers (head-to-head) are awkward in SQL and harder to test. |

## Consequences
- ✅ BR-10 holds by construction.
- ❌ If the meet ever grew to thousands of matches per event this would need caching or materialisation — far outside our scope.
