# ADR 0008 — Host on Vercel (serverless) with Neon's pooled connection

- **Status:** Accepted (2026-12-02). Supersedes [ADR 0006](0006-hosting-render.md).

## Context
Free or very low cost; must respond quickly on match days; database on Neon (ADR 0002). ADR 0006 chose Render, but rejected Vercel on outdated grounds. Vercel now deploys Django natively: it detects `manage.py`, runs the WSGI app as a single Vercel Function on Fluid compute, and runs `collectstatic` to serve static files from its CDN (Vercel docs, checked 2026-12-02).

## Decision
- Deploy the Django app to **Vercel** (Hobby plan) as a serverless function.
- Static files (compiled Tailwind CSS, HTMX, Alpine) are collected at build time and served by **Vercel's CDN**. No WhiteNoise or Gunicorn needed in production.
- Connect to Neon through its **pooled connection string** (PgBouncer), with Django `CONN_MAX_AGE = 0`, so many function instances don't exhaust Postgres connections.
- Run **database migrations explicitly** (a controlled step in the deploy process), never implicitly on request. *Update 2026-12-03:* production builds now refuse a database with unapplied migrations, and previews use their own Neon branch: see [ADR 0009](0009-migration-guard.md).
- Scheduled work (daily `pg_dump` backup for NFR-06) runs in **GitHub Actions**, not inside the app.
- **Spike first:** in Sprint 1 (Dec 5–6), deploy an empty Django app with a DB query to Vercel. If it can't be made to work that day, fall back to Render (ADR 0006) immediately.

## Why Vercel over Render
| | Vercel | Render |
|---|---|---|
| Cost for the meet | Free (Hobby) | Paid instance for the meet month |
| Idle behaviour | Short cold start | Free tier sleeps after 15 min; up to ~1 min to wake |
| Traffic spikes | Scales instances automatically | Manual scaling |
| Static files | CDN | Served by the app (WhiteNoise) |
| Preview URL per branch | Yes | Paid feature / extra setup |

Our design already suits serverless: stateless requests, sessions in the DB, polling instead of WebSockets (ADR 0003), no file uploads, no background jobs.

## Consequences
- ✅ Free hosting through the meet; fast first load; automatic scaling for the final.
- ✅ Preview deployments let admins review changes before they go live.
- ❌ Production (function) differs from local (dev server); some issues may appear only after deploy — mitigated by the Sprint 1 spike and preview deploys.
- ❌ Must remember the pooled connection string and `CONN_MAX_AGE = 0`.
- ❌ No background tasks or WebSockets in the app; a future need for either would revisit this ADR.
- ❌ Per-request time limits; fine for millisecond requests, relevant only for future bulk imports.
- ⚠️ Hobby plan is for non-commercial use; confirm the college meet qualifies before go-live (Phase 9).
