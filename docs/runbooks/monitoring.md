# Runbook: errors and uptime (P9-02)

Two things tell the owner something is wrong, by email:

| What | Tool | Watches |
|---|---|---|
| **An error** on any page (a crash, a database failure) | **Sentry** (free Developer plan: 5,000 errors a month, 30 days of history) | Every request in production and preview |
| **The site is down** (no answer at all) | **Sentry uptime monitor** (one included free); UptimeRobot's free plan is the fallback | `https://sportec-mauve.vercel.app/health/live/` |

## What Sentry receives, and what it never does

Set up in `config/monitoring.py`; on only where `SENTRY_DSN` is set, which is Vercel
alone (local runs and tests send nothing).

- **Sent:** the error type and message, the stack trace with a few lines of *our code*
  around each frame, the page's path and route, the browser's name, production or
  preview, and the git commit.
- **Never sent:**
  - the signed-in user, their email or IP;
  - cookies (session, CSRF);
  - form contents: player names, roll numbers, passwords;
  - the query string;
  - the values of variables in the code;
  - SQL parameters.

  Other request headers arrive only as `[Filtered]`.

Sentry SDK 3.x collects most of these **by default**. That's why every category is
switched off by name in `PRIVATE_DATA_COLLECTION`, and `config/test_monitoring.py`
sends a real error through the WSGI entry point and checks the event holds none of them.
Don't remove a line there without reading that test.

## Why the uptime check uses `/health/live/`, not `/health/`

`/health/` runs a database query. Neon's free plan has **100 compute-hours a month**
and puts the database to sleep after 5 idle minutes. A check every 5 minutes would keep
it awake around the clock, about 180 hours a month, so Neon would **suspend the
project mid-month** and take the site down.

`/health/live/` answers without the database. A database outage still shows up: the
pages that need it fail, and those errors reach Sentry.

`/health/` stays for manual checks and after a deploy.

## Current setup (done 2026-12-13)

| | |
|---|---|
| Sentry | Organisation `rizwan-khan`, project `sportec`, data stored in the EU |
| Alert | "Send a notification for high priority issues" → email to the owner |
| Uptime monitor | "Sportec site is up": `/health/live/`, every 5 minutes, 10 s timeout, alert after 3 failed checks in a row (about 15 minutes), recovered after 1 good check |

Both were tested for real: a deliberate error from production, and a simulated outage.
The steps below are for setting it up again from scratch.

## One-time setup (the owner, ~10 minutes)

1. **Sentry account.** Go to sentry.io → sign up (free, Developer) → **Create project**
   → platform **Django** → alert frequency "Alert me on every new issue" → name it
   `sportec`. Copy the **DSN** it shows (`https://…@….ingest.sentry.io/…`). It's not a
   password, but keep it out of the repository: anyone with it can send fake errors.
2. **Vercel.** Project → Settings → Environment Variables → add `SENTRY_DSN` = the DSN,
   for **Production** and **Preview** (not Development) → Save → **Redeploy**
   production so it picks the setting up.
3. **Check it works** (the tracker's test for P9-02):
   1. Open a **preview** deployment.
   2. Sign in as a College Admin and open `/console/system/test-error/`. The normal
      error page shows.
   3. Within a minute Sentry shows a new issue, `MonitoringTestError`, environment
      `preview`, with a readable stack trace.
   4. Open the issue: no email, no IP and no cookies should appear in it.
4. **Uptime monitor.** In Sentry, go to Alerts / Monitors → **Uptime** → new monitor:
   - URL `https://sportec-mauve.vercel.app/health/live/`;
   - method GET;
   - interval 5 minutes (or the free plan's shortest);
   - alert by email to the owner.

   If Sentry's free plan doesn't offer it, use **UptimeRobot** (free: 50 monitors,
   5-minute interval, commercial use allowed) with the same URL.
5. **Check the alert works.** Point the monitor at a URL that doesn't exist, e.g.
   `/health/nope/`. You should get a "down" email within a few checks. Then point it
   back at `/health/live/`.

## When an alert arrives

- **Sentry "new issue":**
  1. Open it. The route and stack trace say which page and which line failed, and the
     release says which commit.
  2. If it began right after a deploy, Vercel → Deployments → the previous one → **Instant
     Rollback** (Hobby can roll back to the immediately previous deployment only).
  3. If it's a database error (`OperationalError`), check Neon's dashboard: is the project
     suspended (compute allowance) or is Neon having an incident?
- **Uptime "down":**
  1. Open `/health/` in a browser:
     - 503 means the database is unavailable (see above);
     - no answer means Vercel is down: check vercel-status.com.
  2. Tell the sport admins to keep paper score sheets until it's back.

## Limits

- 5,000 errors a month. A bug on a busy page during the meet could use that up in a
  day; Sentry then drops new errors until the month resets. Fix or roll back quickly.
- Errors only, with no performance tracing, to stay within the free quota.
- Sentry keeps 30 days of history.
