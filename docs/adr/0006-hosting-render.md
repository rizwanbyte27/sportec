# ADR 0006 — Host the app on Render, serve static files with WhiteNoise

- **Status:** Superseded by [ADR 0008](0008-hosting-vercel.md) (2026-12-02). The "Vercel" row below was based on outdated information: Vercel now supports Django natively.

## Context
Free or very low cost; one web process; must be reliable on match days. Database is on Neon (ADR 0002).

## Decision
- **Render web service** running **Gunicorn** (WSGI) → Django.
- **WhiteNoise** serves compiled CSS/JS directly from Django (no separate CDN or bucket).
- Free instance for development/staging. **For the meet itself, upgrade to Render's cheapest paid instance** (one month only), because the free instance spins down after 15 minutes without traffic and takes up to a minute to wake (Render docs, checked 2026-12-02) — unacceptable when someone opens the site mid-match.
- Configuration through environment variables; infrastructure described in `render.yaml`.

## Alternatives considered
| Option | Why not |
|---|---|
| Vercel | Optimised for JS/serverless; Django works but with serverless cold starts and no long-running process. |
| PythonAnywhere free | No PostgreSQL on the free plan. |
| A VPS (e.g. a small cloud VM) | We'd manage OS, Nginx, TLS and updates ourselves — time we don't have. |

## Consequences
- ✅ Git push → automatic deploy; HTTPS included.
- ❌ Small cost for the meet month (exact price to be confirmed in Phase 9).
- ❌ Render's free filesystem is wiped on restart — so **no uploads to local disk** (photo uploads are already out of scope).
