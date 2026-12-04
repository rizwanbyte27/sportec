# Sportec — Project Tracker

Statuses: Not Started / In Progress / Blocked / Completed

## Phase 1 — Requirements

| ID | Task | Priority | Status | Depends on | Validation criteria |
|---|---|---|---|---|---|
| P1-01 | Review provided Stitch designs (light + dark) | High | Completed | — | Pages, roles and design tokens identified |
| P1-02 | Review tasa.app reference | Low | Completed | — | Reusable patterns noted (layout only; not a sports product) |
| P1-03 | Clarify scope: results, format, team identity, championship | High | Completed | — | Decisions recorded below |
| P1-04 | Draft PRD (`docs/PRD.md`) | High | Completed | P1-03 | All Phase 1 deliverables present |
| P1-05 | Answer PRD open questions Q1–Q5 | High | Completed | P1-04 | Answers recorded in PRD |
| P1-06 | User approves PRD | High | Completed | P1-05 | Explicit approval from user (2026-12-02) |

## Phase 2 — System design & architecture

| ID | Task | Priority | Status | Depends on | Validation criteria |
|---|---|---|---|---|---|
| P2-01 | Tech stack with justification + ADRs | High | Completed | P1-06 | `docs/adr/0001–0007` |
| P2-02 | Architecture, component and data-flow diagrams | High | Completed | P2-01 | Mermaid diagrams in `docs/ARCHITECTURE.md` |
| P2-03 | Initial folder structure | Medium | Completed | P2-01 | `docs/ARCHITECTURE.md` §10 |
| P2-04 | User approves architecture | High | Completed | P2-01..03 | Explicit approval from user (2026-12-02) |

## Phase 3 — Database & API design

| ID | Task | Priority | Status | Depends on | Validation criteria |
|---|---|---|---|---|---|
| P3-01 | ER diagram + table/constraint design | High | Completed | P2-04 | `docs/DATABASE.md`; every BR mapped (§4) |
| P3-02 | URL/endpoint specification (pages, forms, HTMX fragments) | High | Completed | P3-01 | `docs/API_SPEC.md`; each Must FR has a route + auth level |
| P3-03 | User approves database + URL design | High | Completed | P3-01, P3-02 | Explicit approval from user |

## Phase 4 — Environment & project setup (Sprint 1, Dec 5–6)

| ID | Task | Priority | Status | Depends on | Validation criteria |
|---|---|---|---|---|---|
| P4-01 | Git repo, branching strategy, `.gitignore`, GitHub remote | High | Completed | P3-03 | First commit pushed |
| P4-02 | Python venv, pinned requirements, Ruff, pytest config | High | Completed | P4-01 | `ruff check` passes; `pytest` runs (0 tests yet, exit 5); `pip check` clean |
| P4-03 | Django project skeleton with split settings + custom User | High | Completed | P4-02 | `migrate` ran on local PostgreSQL 18.7; 13 User tests pass |
| P4-04 | Neon project + Vercel deploy spike | High | Completed | P4-03 | https://sportec-mauve.vercel.app/health/ returns `{"status": "ok", "database": "ok"}`; admin page + CSS served |
| P4-05 | GitHub Actions CI on PostgreSQL | High | Completed | P4-02 | CI green on PR rizwanbyte27/sportec#1 and on `main` after merge |

## Phase 5 — Implementation, Sprint 2 (Dec 3–7)

| ID | Task | Priority | Status | Depends on | Validation criteria |
|---|---|---|---|---|---|
| P5-01 | Frontend foundation: Tailwind v4 build, design tokens, base layout, light/dark toggle, error pages | High | Completed | P4-05 | 21 tests pass; light + dark + 375 px checked in browser; CI rebuilds CSS and it matches (rizwanbyte27/sportec#4); live with custom 404 |
| P5-02 | `meet` app: Sport, StatType (seeded), Event (18 seeded), Department (8 seeded), MeetInfo | High | Completed | P5-01 | Seed matches the 2026 rulebook; 111 tests pass (rizwanbyte27/sportec#5); migrated on Neon (9 sports, 18 events, 8 departments) |
| P5-03 | `meet` app: Team (entry), Player, RosterEntry + business rules BR-01–05, BR-13, BR-17, BR-24, BR-25 (BR-16 roster lock needs match data: Sprint 3) | High | Completed | P5-02 | Rule tests pass, incl. DB-level constraint tests; 138 tests pass (rizwanbyte27/sportec#6); migrated on Neon |
| P5-04 | `accounts`: EventAssignment + `can_manage_event()` | High | Completed | P5-02 | Services refuse a Sport Admin outside assigned events (`PermissionDenied` → 403); 161 tests pass (rizwanbyte27/sportec#7); migrated on Neon |
| P5-05 | Admin login + console: departments, teams, players, roster editor | High | Completed | P5-03, P5-04 | A College Admin sets up a full event's teams in the browser; Sport Admin gets 403 outside own events (tests); 241 tests pass (rizwanbyte27/sportec#8); phone layout fixed in a follow-up |

## Phase 5 — Implementation, Sprint 3 (Dec 4–13)

Re-planned 2026-12-03: Sprint 2 finished 4 days early. Player events move forward to sit with live scoring, because Football, Kabaddi and Cricket scores change only through events (BR-20).

| ID | Task | Priority | Status | Depends on | Validation criteria |
|---|---|---|---|---|---|
| P5-06 | `competition` models: Group, GroupEntry, Match (+ constraints, migration) | High | Completed | P5-05 | DB refuses home = away, a group match without a group, a completed knockout without a winner, a winner outside the match (tests) |
| P5-07 | Groups + fixtures: services and console screens | High | Completed | P5-06 | Both teams from the same event (and group), a group pairing once, stage fits the format (BR-06, BR-26); Sport Admin 403 outside own events. BR-11 moved to P5-09: it needs the group tables |
| P5-08 | Results: start/finish/correct, walkover/DQ, knockout deciders, manual score controls for sports without events | High | Completed | P5-07 | Draw refused where the sport disallows it and in knockouts; walkover records a winner without a score; each sport's decider (BR-07, BR-27, BR-29); 30 service + 15 screen tests; checked at 375 px |
| P5-09 | Computed standings, placements, championship, Mr./Ms. Sportec | High | Completed | P5-08 | Pure-function tests for every tie-breaker; a corrected result changes the table; only the top N of each group enter the first knockout round (BR-08–11, 14, 15, 26, 28). 40 new tests (pure maths, services, screens); 3 deliberate mutations caught; group and league tables and the decider form checked at 375 px |
| P5-10 | Roster lock (the team-with-fixtures delete guard shipped early in PR #12) | High | Completed | P5-08 | Sport Admin refused after the event completes; College Admin override logged (BR-16). 20 new tests; 3 deliberate mutations caught; both roles checked at 375 px, and an override recorded through the screen. Review fixes: the Django admin's roster inline is read-only once completed (it skipped the record), and an over-long reason is refused instead of a 500 |
| P5-11a | Player events: model, services, `check_scores` | High | Completed | P5-08 | Score always equals the sum of event effects, incl. undo (recount test); events only while LIVE except corrections (BR-18–23). 27 new tests incl. a 60-step random record/delete recount; 2 deliberate mutations caught |
| P5-11b | Live scoring screens: event buttons, player picker, timeline, undo, corrections | High | Completed | P5-11a | Two taps per goal at 375 px; team runs one tap; undo last; a correction that levels a knockout says the match is live again. 13 screen tests; a goal, an own goal and an undo recorded through the screens at 375 px. Review fixes (6 more tests): a double tap records once (one-time `request_key` per form, UNIQUE, migration `competition.0005`), a repeated Undo says "Already removed" instead of a 404, the picker refuses walkovers and team-only types, and warning messages show in amber |
| P5-12 | HTMX (vendored, checksum-pinned) + live poll endpoint | High | Completed | P5-11 | `204` when nothing changed since `since`; cacheable 5 s (FR-09). 17 new tests (contract, filter, shared-cache safety, 2 queries per poll, HTMX checksum, late commits); 3 deliberate mutations caught; review fixes: a 20 s settle window so out-of-order commits are never missed, `aria-live` on a stable wrapper; a goal recorded from the shell appeared on `/live/` within one poll without a reload (log: one 200, then 204s). Edge caching of 204s on Vercel and real load (NFR-05) are still to be measured in Phase 8 |
| P5-13a | Public pages: home, match page (live timeline), site header, error-page fix | High | Completed | P5-09, P5-12 | 17 new tests (empty meet, real data, one-query event status, query budget, roll numbers, cache, 404 with no database access); 2 mutations caught; 375 px and desktop, light and dark |
| P5-13b | Public pages: sport, event (group tables, fixtures, knockout rounds, teams), team (roster) | High | Completed | P5-13a | 26 new tests (carrom URLs and 404s, inactive events, group/league/knockout-only events, level line, console and public agree, no roll numbers, cache, flat query count); 2 mutations caught; 375 px and desktop |
| P5-13c | Public pages: fixtures (filters, pages), championship, awards | High | Completed | P5-13a | 25 new tests (each filter and combinations, unknown values ignored, schedule and results order, pages keep filters, every department, shared ranks, BR-09 double, medal ranks and ties, no roll numbers, header links, cache, flat query count); 2 mutations caught; 375, 800, 1024, 1280 px, light and dark |
| P5-15 | Fan features: my department (FR-43), today's schedule (FR-44), add to calendar (FR-45) | High | Not Started | P5-13 | Chosen department survives a browser restart and nothing about it reaches the server; `/today/` uses Indian time (a 23:30 and a 00:30 match land on the right days, test); `.ics` imports into Google Calendar with the right local time; no link for an unscheduled fixture |
| P5-16 | Department page (FR-46), **conditional** | Medium | Not Started | P5-09, P5-13 | Build only if Sprint 3 is still at least 1 day ahead after P5-12, else move to the backlog. Shows every entry, roster without roll numbers, results and championship position; matches `/championship/` |
| P5-14 | Stat leaderboards | Medium | Not Started | P5-11 | FR-42 tables match hand-counted fixtures (first on the cut list); football top scorer counts GOAL + PENALTY_GOAL |

## Phase 6–10 — Sprint 4: hardening and launch readiness (Dec 14–17)

Added 2026-12-03 after checking the project against a 15-layer SaaS playbook. Layers that assume a paid multi-tenant product (tenant IDs, payment webhooks, Redis caching) don't apply to a single-college app and are left out on purpose. Items 3, 4 and 7 were already open issues; 1 and 8 come from Phase 10; 2, 5 and 6 are new scope.

Estimated ~3.5 days for 4 sprint days, so Sprint 4's mobile/dark-mode QA and bug fixes lean on the Dec 18–19 buffer. **If time runs short, cut from the bottom** (Low first).

| ID | Task | Priority | Status | Est. | Depends on | Validation criteria |
|---|---|---|---|---|---|---|
| P10-01 | README.md: what it is, screenshots, stack, architecture diagram, local setup, env vars, tests, deploy, known limitations | High | Not Started | 0.5 d | P5-13 | A fresh clone runs by following the README alone (tried in a clean folder) |
| P7-01 | Login rate limit (open issue #3) | High | Not Started | 0.5 d | — | 6th wrong password in 15 min from one IP or for one email is refused with 429; counts live in the database, so they survive redeploys and serverless instances; "wrong password" and "no such user" read the same (tests) |
| P9-01 | Automated Neon backups + one practice restore (open issue #4, NFR-06) | High | Not Started | 0.5 d | — | Scheduled `pg_dump` (or Neon's history) documented in a runbook; a backup actually restored into a separate database and its row counts checked |
| P7-02 | Django admin: matches read-only (no edit or delete), so results change only through the rule-checked console | High | Not Started | 0.25 d | P5-08 | Admin can view matches but has no change or delete; console flows unchanged (test). Found 2026-12-03 when an admin bulk delete removed live matches |
| P7-03 | Independent security review against the playbook's 10b list, run in a **fresh session**, not the one that wrote the code | High | Not Started | 0.5–1 d | P5-13 | Written findings with file, severity and fix; every High fixed or accepted in the decision log; `<script>` pasted into every text field stays inert |
| P9-02 | Error tracking (Sentry free tier) + uptime check on `/health/` | Medium | Not Started | 0.5 d | — | A deliberate error in a preview reaches Sentry with a readable trace and no personal data; stopping the check target sends an alert email |
| P7-04 | Gitleaks secret scan in CI + Dependabot for pip and GitHub Actions | Low | Not Started | 0.25 d | — | A test commit containing a fake key fails CI; Dependabot opens its first PR |
| P10-02 | Project `CLAUDE.md` in the repo (stack, rules, commands, where decisions live), replacing what HANDOFF.md does untracked | Low | Not Started | 0.25 d | — | A new agent session follows the project's rules from the file alone |

## Backlog: after handover (not in the MVP)

Recorded so they aren't lost; each needs its own design when picked up.

| Idea | PRD class | Why later |
|---|---|---|
| Search for a player or team | Should | With 8 departments, the department page (P5-16) and team pages cover most lookups |
| Notifications when your department's match starts | Won't (this version) | Web push needs a service worker, push keys and a background sender; Vercel serverless has no long-running process |
| Visual knockout bracket | Could | Cut in PRD §10; the round-by-round list carries the same information |
| Installable app (home-screen icon) | Could | Manifest and icons are cheap; offline caching must never show a stale live score, so it needs careful design |

## Roadmap (MVP complete by 2026-12-20)

18 days. The phases are shortened, not skipped. Tests are written alongside each milestone rather than saved for the end. There is **no buffer**, so any slip triggers the cut list in PRD §10.

Re-planned 2026-12-02 after PRD v1.4: Sprints 0 and 1 finished on Dec 2 (3 days early), and the 3 days gained pay for player events and stats (~2.5–3.5 days). **No buffer remains.**

| Sprint | Dates | Goal | Done when |
|---|---|---|---|
| 0 | ~~Dec 2 – Dec 4~~ **Done Dec 2** | Approve PRD; tech stack + ADRs; DB schema and API spec | Design docs approved |
| 1 | ~~Dec 5 – Dec 6~~ **Done Dec 2** | Repo, tooling, CI, **Vercel deploy spike** | Empty Django app on Vercel reads from Neon; CI runs tests |
| 2 | ~~Dec 3 – Dec 7~~ **Done Dec 3** | **Frontend foundation** (Tailwind build, tokens, base layout, light/dark, error pages); auth + roles; departments, events, stat types, teams, players, rosters (with business-rule tests) | Admin can set up a full event's teams; Sport Admin blocked from other events |
| 3a | Dec 4 – Dec 7 | Competition core: groups, fixtures, results, walkovers, standings, knockouts, championship, Mr./Ms. Sportec (P5-06 … P5-10) | One event run end to end in the console |
| 3b | Dec 8 – Dec 10 | **Live**: player events + live scoring (score kept in sync), 15 s polling, timelines (P5-11, P5-12) | A goal updates score + timeline; undo reverts both |
| 3c | Dec 11 – Dec 13 | Public pages, fan features, stat leaderboards (P5-13, P5-15, P5-14; P5-16 if still ahead) | A visitor follows an event end to end and sees today's matches for their department |
| 4 | Dec 14 – Dec 17 | Hardening P10-01, P7-01 … P7-04, P9-01, P9-02, P10-02; mobile/dark-mode QA; bug fixes | Acceptance criteria 1–6 pass; every High hardening task done |
| Buffer | Dec 18 – Dec 19 | Slack for slips; cut list in PRD §10 still applies | — |
| — | Dec 20 | **MVP complete and deployed** (build only) | Handed to admins, who then enter real data |

## Decision log

| Date | Decision |
|---|---|
| 2026-12-02 | MVP includes match fixtures and results, not just rosters. |
| 2026-12-02 | Event format: group stage, then knockouts. |
| 2026-12-02 | Teams are departments within one college. |
| 2026-12-02 | Overall department championship is in the MVP. |
| 2026-12-02 | Assumed: 8th sport is Tug of War; an event is a sport × gender pair. |
| 2026-12-02 | Meet is within one month; ~3 weeks of build time. *Should* items deferred; knockouts shown as a list. |
| 2026-12-02 | 9–15 departments; players store roll number (unique) and year; qualifiers per group set per event; 3rd-place match played. |
| 2026-12-02 | Deadline moved to 2026-12-20. Filters cut to sport + gender; audit trail cut to updated_by/updated_at; no buffer. |
| 2026-12-02 | PRD v1.1 after reviewing a friend's football site: points per sport (football 3/1/0), football knockout penalties, editable meet info. Individual awards race deferred to first post-MVP feature. |
| 2026-12-02 | PRD v1.2: live match status + live scores via ~15 s auto-refresh (polling, no WebSockets). Player profile page (FR-05) deferred to pay for it. |
| 2026-12-02 | Stack: Django monolith + PostgreSQL (Neon) + HTMX/Alpine + Tailwind CLI, Gunicorn on Render. Render free Postgres rejected (expires after 30 days). Paid Render instance for the meet month to avoid cold starts. |
| 2026-12-02 | Hosting switched from Render to **Vercel** (ADR 0008 supersedes 0006): free, short cold starts, auto-scaling. Neon pooled connection + `CONN_MAX_AGE=0`; backups via GitHub Actions. Sprint 1 spike on Vercel; fall back to Render the same day if it fails. |
| 2026-12-02 | PRD v1.3: Mr./Ms. Sportec medal leaderboards. Medals derived from event placements × rosters; ranked by total medals, then gold, silver, events played. Rosters lock when the event completes (College Admin override, logged). Players created once, reused across events. ~0.5 day, absorbed in Sprint 3. |
| 2026-12-02 | Project moved out of OneDrive to `C:\dev\sportec`. Git repo on `main`, pushed to github.com/rizwanbyte27/sportec. Branching: GitHub Flow (short-lived `feature/*` branches, PRs into `main`), Conventional Commits. |
| 2026-12-02 | Dependencies pinned: Django 5.2.19 (LTS), psycopg 3.3.9, dj-database-url 3.1.2; dev: pytest 9.2.0, pytest-django 4.14.0, factory-boy 3.3.3, ruff 0.17.6. Tool config in pyproject.toml with no [project] table so Vercel installs from requirements.txt (verify in P4-04). |
| 2026-12-02 | Local PostgreSQL 18.7 installed via the browser installer (winget download failed with 403 twice). App uses a least-privilege `sportec` role with CREATEDB for pytest. |
| 2026-12-02 | Custom User (email login, COLLEGE_ADMIN / SPORT_ADMIN role) created before the first migrate. Case-insensitive unique email enforced in manager, login and DB. Code relies on Python 3.14 lazy annotations, so 3.14 must stay pinned everywhere. |
| 2026-12-02 | Neon project `sportec`: Postgres 18, AWS Singapore, default branch `production`. Migrations run from the laptop over the direct (non-pooler) URL; Vercel uses the pooled URL. |
| 2026-12-03 | Neon was found missing `accounts.0002` (since PR #7) and `competition.0001`; both applied. Production builds now fail on unapplied migrations, and Vercel Preview uses its own Neon branch `preview` ([ADR 0009](adr/0009-migration-guard.md)). |
| 2026-12-03 | P5-08: each sport's decider for a level match fixed in BR-29 (PRD v1.7). Kabaddi uses five raids each, scored like football penalties, so `*_penalties` became `*_tiebreak`; extra time dropped (no sport uses it). Score taps lock the match row. |
| 2026-12-03 | Sprint 4 gains 8 hardening tasks from a 15-layer SaaS playbook check (README, login rate limit, backups + restore, read-only match admin, independent security review, Sentry + uptime, gitleaks + Dependabot, project CLAUDE.md). Multi-tenant, payment and cache layers judged not applicable. 3 of the 8 are new scope, approved by the developer. |
| 2026-12-03 | PRD v1.8: the developer's fan-feature list triaged. In: my department, today's schedule, add to calendar (FR-43–45, P5-15, ~1 day) and a conditional department page (FR-46, P5-16, ~0.5 day), paid for by Sprint 3's lead (P5-06…P5-08 done Dec 3, planned for Dec 4–7). Already planned: live-now banner (FR-08), sport filter (FR-02/06), stat leaderboards (P5-14). Backlog: search, notifications, visual bracket, installable app. |
| 2026-12-02 | Deploy spike finding: when `pyproject.toml` exists, Vercel installs deps from it and ignores `requirements.txt` (first build failed: no module named django). Tool config moved to `ruff.toml` + `pytest.ini`; `pyproject.toml` removed. Second finding: Vercel's requirements parser doesn't support `-r` includes, so production deps now live directly in `requirements.txt`; `requirements/dev.txt` includes it. `requirements/base.txt` removed. |
| 2026-12-02 | Spike passed on Vercel (production URL sportec-mauve.vercel.app). Vercel function region moved from iad1 (Washington) to **sin1 (Singapore)**, next to Neon. Measured `/health/` from the developer's network in India, 8 requests each: before median ≈ 2,093 ms; after median ≈ 411 ms (min 156 ms, first request 1,244 ms = cold start). Small sample, one network; proper load test in Phase 8. |
| 2026-12-02 | Sprint 1 complete (planned Dec 5–6). `main` protected by ruleset `protect-main`: no deletion, no force push, PR required (0 approvals, squash only), required check `Lint and test`, branches must be up to date. |
| 2026-12-02 | Visual mockups: 9 screens × light/dark as PNGs in `docs/mockups/` (HTML sources in `docs/mockups/html/`). Noted: Alatsi's digit "1" reads like "I"; body font to be reviewed before Sprint 2. |
| 2026-12-02 | **PRD v1.4: per-player match events** (goals, own goals, assists, saves, tackles; fours, sixes, wickets; raid/bonus/tackle points; volleyball spikes/aces/blocks; throwball points), match timelines and stat leaderboards. Football/Kabaddi score changes only via scoring events, in one transaction. Feasible because each sport gets 1–2 Sport Admins. Uses the full 3-day lead; Sprint 3b added; new cut order in PRD §10. |
| 2026-12-02 | PRD v1.4 refined from the admin-input mockups: cricket Four/Six add runs and Wicket adds a team wicket; cricket team runs/extras become player-less events, so Football, Kabaddi **and** Cricket scores are always the sum of event effects (one rule). Kabaddi points take a ×1–×4 multiplier as the event's value. Stat types now declare effect field/amount/side, player rule and value range. |
| 2026-12-03 | **PRD v1.5 from the Sportec 2026 rulebook:** 18 events (Carrom singles + doubles); entry kinds team/singles/doubles with several entries per department in individual events; per-event format (groups→knockouts, league, knockout) and rulebook squad sizes; championship points winner/runner-up only (outdoor 5/3, indoor 3/1: Chess, Carrom, TT); **no 3rd-place match, so no bronze medals**; new rules BR-24–29 (squad size, eligibility, format, walkovers, tie deciders, knockout deciders). Adds ~1 day; no buffer. |
| 2026-12-03 | **Real meet data from the organiser:** 9 sports (Table Tennis added); Football men only, Throwball women only, the others separate men's and women's events = 16 events; 8 departments (COMP, AIDS, EXTC, ELEC, MECH, MCT, IT, CIVIL), each with men's and women's teams. Replaces the 8-sport and 9–15-department assumptions. |
| 2026-12-03 | **P5-04 permissions:** the Django admin stays College Admin only, enforced by a DB check (`is_staff`/`is_superuser` require role COLLEGE_ADMIN) rather than filtering every admin page per event; Sport Admins work only in the console (P5-05). Every write service takes a required keyword `actor` and checks `can_manage_event` first (`confirm_eligibility`: College Admin only, FR-24); `actor` replaces `add_player(added_by=…)`. Checks test `is_active` themselves, so a disabled admin is refused even outside a login request. |
| 2026-12-03 | **PRD v1.6 (scope):** College-only settings (admin accounts + event assignments, event settings, sport points, meet info + championship points) stay in the Django admin for the MVP; the console gets login, dashboard, departments, players, event workspace and roster editor. Saves ~1 day for Sprint 3. P5-05 uses function-based views and plain forms (Post/Redirect/Get); HTMX arrives with live scoring in Sprint 3. |
| 2026-12-03 | **Sprint 3 plan approved.** Sprint 2 done 4 days early; dates re-planned with a 2-day buffer (Dec 18–19). Player events move into Sprint 3b with live scoring (BR-20 ties them). Knockout fixtures are **created by hand**; the service checks each team qualified when the first knockout round is created (BR-11). Group membership is a `competition_groupentry` table (`UNIQUE(team)`), so `meet` never imports `competition`. |
| 2026-12-02 | Design base: the dark-mode Stitch export; its "no fixtures/records" rule is overridden. |
| 2026-12-03 | **P5-09 standings design:** tables, placements, championship and medals computed on read with no cache yet (ADR 0005 note). Tie-breakers exactly as the rulebook: points, score difference, then a recorded decider (new `competition_tabledecider`); no head-to-head. A walkover counts as a win and a loss with **no score** (BR-27), so it adds no score difference: assumption to confirm with the organiser. BR-11 applies once an event has groups (an event with none goes straight to knockouts); knockout fixtures need the group played out, so they can't be drawn in advance. A correction or decider that would push out an entry already in the knockouts is refused. Also: one final per event, league entries meet once, no new group after knockouts are drawn. Championship and medal ties share the place (the rulebook names no tie-breaker). |
| 2026-12-03 | **P5-10 roster lock design:** "completed" reuses P5-09's placement rule (final completed, or league winner and runner-up settled). `meet` learns it through a hook `competition` registers at startup (dependency inversion), keeping `meet` free of `competition` imports. College Admin overrides need a reason and go to a new `meet_rosteroverride` table instead of the application log (Vercel's runtime logs are short-lived; a removal leaves no row). The lock covers adding and removing roster players only; entering a new team in a completed event is not in BR-16 and stays open. |
| 2026-12-03 | **P5-11 split and design:** P5-11 ships as two PRs, 11a (model, services, recount command) and 11b (phone screens), each reviewable on its own. The score stays a stored cache of event effects, updated in the same transaction with the match row locked; `manage.py check_scores` compares it with a recount. **PRD v1.9:** no event edit; delete and record again. A scoring correction re-settles the result (P5-08 rules); one that levels a knockout reopens the match to Live for its decider, so a correction through a level score means finishing the match again. Events are frozen on a walkover or disqualification (no score, BR-27), and undo-start is refused while any event exists. |
| 2026-12-03 | **P5-11b live scoring layout:** each event button sits under the team whose score it changes (an own goal under the team that gains it, a wicket under the batting side); the event is still recorded for the player's team. The player picker is a normal page, one form whose player buttons each submit their own value, so no JavaScript is needed until HTMX (P5-12). Stat-only types sit in a folded "More stats"; deleting an older event is folded with a confirm, while undoing the latest is one tap. |
| 2026-12-03 | **P5-11b review: idempotent event forms.** Every event form carries a one-time `request_key`; the service returns the existing event for a repeated key, and the match row lock makes a simultaneous second request wait and see it (UNIQUE as backstop). Chosen over disabling the button with JavaScript, which is unreliable on slow phones, and over a session-stored key, which races on exactly the near-simultaneous double tap it should catch. |
| 2026-12-04 | **PRD v1.10: football Penalty goal.** A new seeded stat type (data migration `meet.0006`) scoring +1 like a goal, so penalty goals show separately in the timeline; P5-14's top scorer counts both. Chosen over a "How was it scored?" choice on the picker: with a single variant, a separate button is fewer taps and needs no new column. Free-kick goals are not split out (the developer's call). |
| 2026-12-04 | **P5-12 live updates:** a new public-pages app (first named `public`, renamed `web` the same day, see below). The live section replaces itself, carrying the newest `since`, instead of an `X-Live-Updated-At` header read by a script. A change returns all current live cards (handles matches that finish), and every event change touches the match's `updated_at` so stat-only events and deletions are seen. Hidden tabs stop polling. HTMX 2.0.11 vendored and checksum-tested; Alpine.js dropped as unused. Responses never read or set cookies, so the edge cache can share them (tested). |
| 2026-12-04 | **Production outage, fixed: the `public` app.** P5-12's app lived in `apps/public`. Vercel's Python bundler leaves folders named `public` out of the server function (it serves them as static files), so production crashed on every request at startup (`FUNCTION_INVOCATION_FAILED`, `ModuleNotFoundError: No module named 'apps.public'`) while all 500 tests and a local run under production settings passed. Restored within minutes by an Instant Rollback to PR #20 (no migration was involved). Fix: the app is renamed `web`, and `config/test_vercel_bundle.py` fails CI if any tracked folder is named `public`. **Process change:** a PR that adds an app or a top-level folder is checked on its Vercel **Preview** URL before merging. |
| 2026-12-04 | **Measured on production after P5-12:** Vercel's edge caches the `200` fragment (`X-Vercel-Cache: HIT`, `Age` rising) but **not** the `204` (`MISS` on every request), so quiet polls still reach Django (2 queries each). Follow-up done the same day: "nothing changed" is now an empty `200` + `HX-Reswap: none` (HTMX swaps nothing, and the edge can cache it); tests assert "changed" and "unchanged" explicitly, since both are 200s now. After an Instant Rollback, Vercel pauses automatic promotion; the fix deploy (#22) had to be promoted by hand. |
| 2026-12-04 | **P5-13 split into a/b/c** (home + match page; sport/event/team; fixtures/championship/awards), each live on its own; the header links only to pages that exist. Public pages are edge-cached 30 s and identical for everyone. Event URLs gain a discipline segment only where a sport has several events per gender (carrom). Error pages render the header without the live count, so they never query the database (it may be what failed). The home championship lists only departments with points. |
| 2026-12-04 | **P5-13b:** who is through is computed once, in `standings.summarise`, and the table markup is one partial (`partials/_table.html`) used by the console and the public event page, so the two can never disagree. `/events/carrom/men/` is a 404 rather than a guess between Singles and Doubles. The match row's winner is preloaded (`winner__department`, `winner__event`): without it each finished match cost two queries, found by measuring. An event that skips its groups says nothing about groups. Review fix: an event's sport, gender, discipline and entry kind are read-only in the Django admin (a non-slug discipline would have broken every page linking the event). BR-27 written down: a walkover adds no score difference (PRD v1.11, to confirm with the organiser). |
| 2026-12-04 | **P5-13c (P5-13 complete):** fixtures filters live in the URL (shareable, and pages stay identical for everyone, so edge-cacheable); unknown values are ignored and a bad page number gives a real page. The championship page lists how every event's points were won, so a department can check its total. The header carries the meet's own Sportec 2027 badge (the developer's choice over the college logo; a white tile so it reads as an app icon in dark mode) and a favicon; the five links take their own row below 1024 px (they need about 1000 px), and Admin login stays in the top row on every screen. |
| 2026-12-04 | The department championship is called the **General championship** on the site (the developer's choice). Same rules (BR-09), same `/championship/` URL; only the visible name changed. |
