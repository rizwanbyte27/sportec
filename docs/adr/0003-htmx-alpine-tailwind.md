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

## Implementation note (P5-12, 2026-12-04)
- **HTMX 2.0.11** is vendored as `static/js/htmx.min.js`, byte for byte from the `htmx.org` npm package: the downloaded tarball matched npm's published SHA-512 integrity, and a test pins the file's SHA-256 so any change fails CI. `.gitattributes` marks it `-text` so line-ending conversion can never alter it.
- The live section **replaces itself**: its `hx-get` carries the newest `since`, so no response header or script is needed. Polling pauses in hidden tabs. `aria-live` sits on a stable wrapper, because a region that replaces itself isn't announced reliably.
- **Settle window (review fix):** timestamps are taken before commit, so updates can commit out of timestamp order (or with a few ms of clock difference between serverless instances). A 204 therefore also needs the newest change to be 20 s old, longer than the 15 s poll, so the next poll after any change is a full answer that includes stragglers. Cost: one or two extra full responses per viewer after each change, still edge-cached.
- **Alpine.js is not used.** The theme toggle is a small script and menus are `<details>`; a library we don't need would only add weight and risk. Revisit only if a real need appears.
- If a Content-Security-Policy is added later (P7-03), HTMX's `[ … ]` trigger filters evaluate JavaScript and need `htmx.config.allowEval` or a nonce-based policy: check before enabling CSP.
- **"Nothing changed" is an empty `200` with `HX-Reswap: none`, not a `204` (2026-12-04, measured).** On production, Vercel's edge cached the `200` fragment (`X-Vercel-Cache: HIT`) but answered every `204` with `MISS`, so the common quiet poll always reached Django. An empty 200 is cacheable; the header stops HTMX from swapping the section for nothing (checked in a browser: two quiet polls, page untouched).
