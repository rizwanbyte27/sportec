# ADR 0003 — HTMX for live updates, Alpine.js for small UI state, Tailwind via standalone CLI

- **Status:** Accepted (2026-12-02)

## Context
Live scores must refresh about every 15 s without a full reload (PRD FR-09). The UI also needs a dark-mode toggle, mobile menu and confirm dialogs. The Stitch designs use Tailwind classes. We want to avoid a JavaScript build pipeline.

## Decision
- **HTMX** polls a server endpoint that returns a ready-rendered **HTML fragment** (`hx-trigger="every 15s"`), and swaps it into the page.
- **Alpine.js** handles small client-side state (theme toggle, menus, dialogs).
- **Tailwind CSS** is compiled with the **standalone Tailwind CLI** (single binary, no Node.js), using the colour/typography tokens from `sportec_2027_design_system.md`.
- *Update 2026-12-03 (Sprint 2):* pinned to Tailwind **v4.3.5**. The compiled `static/css/sportec.css` is **committed**, so Vercel serves it with no build step (the Linux binary is ~100 MB); CI downloads the same version, verifies its SHA-256, rebuilds, and fails if the result differs from the committed file. Body font changed from Alatsi to **Sofia Sans** (Alatsi's "1" reads like "I").

## Why
- Polling returns HTML rendered by the same templates as the full page, so there is one source of truth for how a score looks.
- No Node toolchain to install, configure or deploy.
- Both libraries are small and loaded from pinned versions.

## Alternatives considered
| Option | Why not |
|---|---|
| WebSockets (Django Channels + Redis) | ~3–4 days, extra Redis service and ASGI server; ~1 s latency isn't needed when scores are typed by hand (PRD v1.2 decision). |
| Hand-written `fetch` + JSON | Duplicates rendering logic in JavaScript. |
| Tailwind Play CDN (as in Stitch exports) | Compiles in the browser on every page load; not for production. |

## Consequences
- ✅ Live scores cost ~1–1.5 days instead of 3–4.
- ✅ Polling load is predictable and cacheable (see ARCHITECTURE §Scalability).
- ❌ Up to ~15 s delay; acceptable per NFR-09.
