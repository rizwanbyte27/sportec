# ADR 0009 — Production builds refuse an unmigrated database; previews get their own database

- **Status:** Accepted (2026-12-03). Fills in the migration step ADR 0008 left open.

## Context
Production migrations are a manual step after merging ([runbook](../runbooks/production-migration.md)): run `migrate` from the laptop against Neon's direct URL. On 2026-12-03 we found it had been forgotten. `accounts.0002` (PR #7) and `competition.0001` (PR #10) were both missing on Neon while the code that needs them was live. Nothing reported it, because a missing table only fails on the pages that query it.

The same check found that Vercel **Preview** deployments shared Production's `DATABASE_URL`, so unmerged code from any branch read and wrote real data.

## Decision
1. **Migration guard.** `vercel.json` sets `buildCommand` to `python -m config.vercel_build`. On **production** builds (`VERCEL_ENV=production`) it asks Django's migration planner which migrations the database has not applied. If any are missing, it prints them and exits 1, so Vercel fails the deploy and the previous deployment stays live. Preview and local builds skip the check.
2. **Migrations stay manual.** The guard only checks (read-only); it never runs `migrate`. ADR 0008's "explicit, never implicit" stands.
3. **Previews use their own database.** Neon branch `preview` (a copy of `production`, never expires) has its own `DATABASE_URL` in Vercel, scoped to **Preview**; Production's `DATABASE_URL` is scoped to **Production** only.

## Spike (2026-12-03, branch `chore/migration-guard`)
| Question | Result |
|---|---|
| Does a failing build command fail the deploy? | Yes: a forced `exit 1` left the preview in **Error** |
| Are dependencies installed and Django importable when our command runs? | Yes: log shows `Installing required dependencies from requirements.txt...`, then `Migration guard: skipped (preview build, Django 5.2.19).` |
| Does Vercel still run `collectstatic` with a custom build command? | Yes: `Running collectstatic...` follows our step |

`pyproject.toml` (`[tool.vercel.scripts]`) was rejected: when a `pyproject.toml` exists, Vercel installs dependencies from it instead of `requirements.txt` (P4-04 spike; see `ruff.toml`).

## Options considered
| Option | Stops a broken deploy? | Where the DB secret lives | Why not |
|---|---|---|---|
| **Build-time check (chosen)** | Yes | Vercel only (already there) | — |
| GitHub Action after merge, check only | No, only warns | Also GitHub Secrets | The site still goes live half-broken |
| GitHub Action runs `migrate` (with approval) | Yes | GitHub, with write access | A second home for a write credential; more setup than a 2-week MVP needs |

## Consequences
- ✅ Forgetting a production migration is loud (failed deploy plus an email from Vercel) instead of silent.
- ✅ Unmerged code never touches production data.
- ❌ After merging a PR with a migration, the production deploy fails until Neon is migrated. Routine: merge → deploy fails → [production migration runbook](../runbooks/production-migration.md) → **Redeploy** in Vercel.
- ❌ Production builds need Neon. If Neon is down, deploys fail (the site would be down anyway).
- ❌ The `preview` branch holds a copy of real student data and drifts from production. Refresh it with Neon → Branches → preview → **Reset from parent**.
