# Sportec — Product Requirements Document (PRD)

| | |
|---|---|
| **Status** | **Approved v1.11** (2026-12-04) — v1.1 adds per-sport points, penalties and meet info; v1.2 adds live scores (polling) and defers the player page; v1.3 adds Mr./Ms. Sportec medal leaderboards and roster lock; v1.4 adds per-player match events and stat leaderboards; v1.5 applies the Sportec 2026 rulebook (18 events, singles/doubles entries, formats, squad sizes, winner/runner-up points, no 3rd place); v1.6 serves four College-only settings (FR-13, FR-21, FR-29–31) from the Django admin instead of console screens; v1.7 names each sport's decider for a level match (BR-29), adding kabaddi's five raids each; v1.8 adds my department, today's schedule and add-to-calendar (FR-43–45) and a conditional department page (FR-46); v1.9 corrects player events by delete and re-add, with no edit (FR-33); v1.10 adds a football Penalty goal event (BR-18) and a developer credit in the public footer; **v1.11 states how a walkover counts in a table (BR-27)** |
| **Phase** | 1 — Idea validation & requirements |
| **Last updated** | 2026-12-02 |

---

## 1. Project overview

Sportec is a web portal for a college's **annual sports meet**. Departments field men's and women's teams, pairs and players across 9 sports (18 events). The portal publishes teams, rosters, fixtures, results, group tables, knockout brackets and an **overall department championship**, and gives admins a controlled way to manage all of it.

## 2. Problem statement

Annual meets are usually run on spreadsheets, paper draw sheets and WhatsApp groups. As a result:

- Students don't know when their match is, who qualified, or the current standings.
- Results live in one coordinator's head or file; corrections don't propagate.
- There's no single source of truth for which student plays for which department in which event.
- Overall championship points are tallied by hand at the end and are easy to dispute.
- Every sport coordinator needs edit access, but nobody should be able to change another sport's data.

## 3. Target users

| User | Needs | Logs in? |
|---|---|---|
| **Visitor** (students, players, faculty, fans) | See fixtures, results, tables, rosters and the department leaderboard, on a phone | No |
| **Sport Admin** (coordinator of one or more sports) | Manage teams, rosters, groups, fixtures and results **only for assigned events** | Yes |
| **College Admin** (sports committee head) | Manage everything: departments, events, sport admins, points rules, and correct any data | Yes |

## 4. Existing alternatives

| Alternative | Strength | Gap for this use case |
|---|---|---|
| Google Sheets + WhatsApp | Free, familiar | No access control per sport, no public view, manual tallies |
| Challonge / generic bracket tools | Good brackets | No department championship, no rosters, no gender split, no college branding |
| CricHeroes / sport-specific apps | Deep stats for one sport | One sport only; overkill for chess or tug of war |
| tasa.app (visual reference only) | Friendly, clean layout | A task app, not a sports product |

## 5. Unique value proposition

One branded portal for the whole meet: **every sport, both genders, groups → knockouts, and a live department championship**, with permissions scoped per sport so coordinators work independently without stepping on each other.

## 6. Domain model (conceptual)

- **Sport** — 9 fixed sports: Football, Cricket, Kabaddi, Volleyball, Throwball, Tug of War, Chess, Carrom, Table Tennis.
- **Department** — e.g. Computer, Mechanical. Managed by College Admin.
- **Event** — a Sport × Gender (× discipline) competition, e.g. *Cricket (Women)* or *Carrom Doubles (Men)*. **18 events**: Football men only, Throwball women only, Carrom singles **and** doubles, the rest men's and women's (never mixed teams). Each event has an entry kind (team / singles / doubles), a format, a squad size and a limit on entries per department.
- **Team (entry)** — one entry in an event: a department's squad, pair or single player. Team events allow one per department; singles/doubles allow several.
- **Team** — one department's entry in one event, e.g. *Computer – Cricket (Women)*.
- **Player** — a student belonging to exactly one department, with a gender category, unique roll number and year of study.
- **Roster entry** — a player on a team, with jersey number and optional role (captain).
- **Group** — a pool of teams within an event's group stage.
- **Match** — two teams, a stage (group / QF / SF / final), schedule, score and winner.
- **Placement points** — points awarded to departments by final event placement.

## 7. Functional requirements

### 7.1 Public portal

| ID | Requirement |
|---|---|
| FR-01 | Home page shows meet overview and info (dates, venue, rules, prizes, contacts), sport list, upcoming/recent matches and the department championship leaderboard (shown on the site as the **General championship**). |
| FR-02 | Sport page lists its events (men's/women's) with teams, groups and status. |
| FR-03 | Event page shows group tables, fixtures, results and the knockout bracket. |
| FR-04 | Team page shows department, event and roster. |
| ~~FR-05~~ | ~~Player page shows department and every event/team the player is in.~~ **Deferred to post-MVP (v1.2) to make room for live scores.** |
| FR-06 | Filter fixtures/results by sport, gender, department and date. |
| FR-07 | Light and dark mode, following the provided Sportec 2027 design system. |
| FR-08 | Every match has a status: **Scheduled → Live → Completed**. Home and event pages show live matches first, marked "LIVE" (text + icon, not colour alone). |
| FR-40 | **Mr. Sportec and Ms. Sportec leaderboards**: men's and women's individual medal tables (gold / silver / total / events played), ranked by BR-15. The current leaders are spotlighted on the home page. |
| FR-41 | **Match timeline**: each match page lists its player events in order (e.g. "23' Goal — Rohan Verma (COMP)", "Over 14: Six — Sahil Shaikh (IT)"), refreshing with the live score. |
| FR-42 | **Player stat leaderboards per event**: Football — top scorer (goals including penalty goals, then assists), best goalkeeper (saves), best defender (tackles); Cricket — **highest run-scorer** (total runs, then highest single innings), **best bowler** (wickets), most sixes, most fours; Kabaddi — top raider (raid + bonus points), top defender (tackle points); Volleyball — most points (spikes + aces + blocks); Throwball — most points. |
| FR-09 | Pages showing live matches **auto-refresh scores every ~15 seconds** without a full page reload (polling a lightweight, cacheable endpoint). No WebSockets in the MVP. |
| FR-43 | **My department:** a visitor can pick their department once; the browser remembers it (local storage, no login, nothing stored on the server) and fixture lists highlight and sort that department's matches first. Changeable or clearable at any time. |
| FR-44 | **Today's schedule:** one page lists every match of the current day (Indian time) across all sports, in time order, live matches marked. |
| FR-45 | **Add to calendar:** each fixture with a date and time offers a calendar file (`.ics`: title, start, venue, link back to the match page) that Google, Apple and Outlook calendars accept. Fixtures without a time have no link. |
| FR-46 | **Department page:** one page per department with its entries in every event, their rosters (no roll numbers), its results and its championship position. *Conditional:* built only if Sprint 3 is still at least 1 day ahead after P5-12; otherwise moves to Should. |

### 7.2 Authentication & authorization

| ID | Requirement |
|---|---|
| FR-10 | Admins log in with email + password. Visitors never need an account. |
| FR-11 | Two roles: **College Admin** and **Sport Admin**. |
| FR-12 | A Sport Admin is assigned one or more **events** and can only modify data in those events. Enforced by the backend, not just hidden in the UI. |
| FR-13 | Only College Admin can create/disable admin accounts and assign events. |

### 7.3 Management (admin console)

| ID | Requirement | College Admin | Sport Admin |
|---|---|---|---|
| FR-20 | Manage departments | ✔ | ✘ |
| FR-21 | Enable/disable events (sport × gender) | ✔ | ✘ |
| FR-22 | Create/edit/delete teams | ✔ all | ✔ own events |
| FR-23 | Create players | ✔ | ✔ |
| FR-24 | Edit/delete any player's core details | ✔ | ✘ |
| FR-25 | Add/remove players on a team roster | ✔ all | ✔ own events |
| FR-26 | Create groups and assign teams to them | ✔ all | ✔ own events |
| FR-27 | Create fixtures (group and knockout), set date/time/venue | ✔ all | ✔ own events |
| FR-28 | Enter and correct match results | ✔ all | ✔ own events |
| FR-28a | Start/end a match and update the live score from a phone using large one-tap increment controls (+1 goal/point/set, runs/wickets) | ✔ all | ✔ own events |
| FR-29 | Configure championship points (winner / runner-up, outdoor and indoor) | ✔ | ✘ |
| FR-30 | Configure each sport's win/draw/loss points and whether draws are allowed | ✔ | ✘ |
| FR-31 | Edit the meet info shown publicly (dates, venue, rules, prizes, contacts) | ✔ | ✘ |
| FR-32 | Record an event during a live match from a phone (choose team and event type, then the player; kabaddi points can carry a ×2–×4 multiplier; cricket team runs and extras need no player), and undo any recent event | ✔ all | ✔ own events |
| FR-33 | Add or delete player events of a completed match (correction). To fix an event, delete it and record it again | ✔ all | ✔ own events |

### 7.4 Business rules (backend-enforced)

| ID | Rule |
|---|---|
| BR-01 | In a **team** event a department enters one team; in a **singles/doubles** event it may enter up to the event's limit (default 4, configurable). |
| BR-02 | A player can only join a team of **their own department**. |
| BR-03 | A player can only join a team whose event gender matches theirs. |
| BR-04 | A player can be in at most one entry per event; they may play several events (e.g. Carrom Singles and Carrom Doubles). |
| BR-05 | Jersey numbers are unique within a team. |
| BR-06 | A match is between two different teams of the **same event**. |
| BR-07 | Group matches may end in a draw only if the sport allows it; knockout matches must have a winner. A drawn football knockout is decided by a penalty shootout, whose score is recorded separately. |
| BR-08 | Group table points are set **per sport** (win / draw / loss) along with whether draws are allowed. Defaults: Football 3/1/0; Kabaddi 2/1/0; Cricket 2/1/0 (tie); Volleyball, Throwball, Tug of War, Chess, Carrom, Table Tennis 2/–/0 (no draws: best-of-3 sets/pulls, chess draws go to Armageddon). Tie-breakers (rulebook): points, then score difference; if still level, a decider recorded by the sport admin (e.g. a 5-penalty shootout in football, BR-28). |
| BR-09 | Championship points (rulebook): **outdoor** events winner 5 / runner-up 3; **indoor** events (Chess, Carrom, Table Tennis) winner 3 / runner-up 1. No points for other places. Configurable by College Admin. If one department's entries finish 1st and 2nd, it earns both. |
| BR-10 | Correcting a result recalculates group tables and championship standings automatically. |
| BR-11 | Each event's group stage has a qualifier count (1 or 2 per group) set by an admin; only that many teams per group advance. |
| BR-12 | ~~3rd-place match~~ **Removed in v1.5:** the rulebook has no 3rd-place match. |
| BR-13 | A player's roll number is unique across the college. |
| BR-14 | **Medals:** when an event is completed (its final played, or its league table final), every player on the winning entry gets **gold** and every player on the runner-up entry gets **silver**. No bronze (no 3rd place). Calculated, not entered by hand. |
| BR-15 | **Mr./Ms. Sportec ranking** (separately for men and women): most **total medals**, then most golds, then most silvers, then most **events played**. Players still tied share the rank. |
| BR-16 | **Roster lock:** a team's roster cannot be changed once its event is completed. Only a College Admin can change a locked roster; the change records who made it and when. |
| BR-17 | A player is created once and can be added to the rosters of several events of their gender category; their details are never re-entered per event. |
| BR-18 | **Event types per sport** (fixed list, seeded with the sports). Each type says whether it changes the score, by how much, on which team, and whether the admin enters a value. Football: Goal (+1 own score), **Penalty goal** (a penalty kick during the match; +1 own score, counts as a goal), Own goal (+1 **opponent's** score), Assist, Save, Tackle. Cricket: **Four** (batter; +4 runs), **Six** (batter; +6 runs), **Wicket** (bowler; +1 wicket to the **batting** team, i.e. the bowler's opponent), **Team runs** (no player; +1/+2/+3 runs), **Extra** (no player; +1 run), **Runs** (a batter's innings total, entered once; stat only, since those runs were already counted). Kabaddi: Raid point, Bonus point, Tackle point (each +1 × multiplier, own score). Volleyball: Spike, Ace, Block (stats only; sets entered separately). Throwball: Point (stat only). Chess, Carrom, Tug of War: none. |
| BR-19 | A player event's player must be on the roster of the team it is recorded for. A scoring event may leave the player blank ("not recorded") so the score is never blocked by a missed name; team-only types (Team runs, Extra) never have a player; stat-only types always need one. |
| BR-20 | In **Football, Kabaddi and Cricket** the score (and cricket wickets) change **only** through events: recording or undoing an event updates the stored score **in the same database transaction**, so the score always equals the sum of its events' effects. Volleyball sets and Chess/Carrom/Tug of War/Table Tennis results keep manual controls. |
| BR-21 | Player events can be added while a match is LIVE; after it is COMPLETED only through a correction (FR-33). Each event records who entered it and when. |
| BR-22 | Stat leaderboards (FR-42) are calculated from events, not stored. Each event has a **value**: 1 by default; **1–4 for kabaddi points** (the ×2/×3/×4 multiplier records a multi-point raid as one event); 1–3 for Team runs; **0–999 for a batter's Runs entry**. An event's effect on the score = the type's amount × value (a Six adds 6 × 1; a Raid ×3 adds 1 × 3). Leaderboards sum values (a Raid ×3 counts as 3 raid points). Ties are broken by the rule named in FR-42 where there is one, then fewer matches played, then shared rank. |
| BR-24 | **Entry kind and squad size** per event: team events have a rulebook squad (players + subs, e.g. Football 9 + 4 = 13); singles = 1 player; doubles = 2. Adding a player beyond `squad_max` is refused; an entry below `squad_min` is flagged as incomplete and can't start a match. |
| BR-25 | **Eligibility** (rulebook): only students with an active ERP may play; year-drop students may not; carry-on students show their latest fee receipt. Each player has an *eligibility confirmed* flag set by an admin; an unconfirmed player can't be added to a roster. |
| BR-26 | **Format per event:** *Groups → knockouts* (e.g. Football: top 2 per group qualify), *League* (Girls' box cricket: the table decides winner and runner-up) or *Knockout only* (Throwball, Chess, Carrom, Table Tennis). Winner and runner-up come from the final, or from the league table. |
| BR-27 | **Result types:** a match is *played*, a *walkover* (opponent absent, rulebook "by-win") or a *disqualification*; walkovers and disqualifications record the winner without a score. In a group or league table such a match counts as a win and a loss and adds nothing to either side's score difference (to be confirmed with the organiser; the alternative, a fixed score such as 3–0, would be a small change). |
| BR-28 | **Unresolved ties:** when the table can't separate entries (e.g. Football: points and goal difference equal, then a 5-penalty shootout), the sport admin records the decider and its winner ranks higher. |
| BR-29 | **Knockout draws:** a level match that needs a winner (any knockout, or any match in a sport without draws) is settled by the sport's decider: Football a penalty shoot-out, Kabaddi **five raids each**, Cricket a super over, Chess an Armageddon game. Penalties and five raids record their own score, and the winner follows from it; a super over or Armageddon records the winner. Best-of-3 sports (Volleyball, Throwball, Tug of War, Carrom, Table Tennis) can't end level. The deciding method is recorded with the result. |
| BR-23 | A batter has at most **one Runs entry per match**; correcting it replaces it. Batters' Runs entries are not checked against the team total, because extras, team-run taps and batters nobody entered make them differ legitimately. |

### 7.5 Result formats (MVP)

| Sport | Recorded |
|---|---|
| Football, Kabaddi, Throwball | Score per team + winner |
| Volleyball | Sets won per team + winner |
| Cricket | Runs/wickets per team + winner |
| Chess, Carrom, Tug of War | Winner (+ score where applicable) |
| Table Tennis | Games won + winner |

## 8. Non-functional requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-01 | Usability | Mobile-first; public pages usable at 375 px width. |
| NFR-02 | Accessibility | WCAG 2.1 AA contrast in both themes; keyboard navigable. |
| NFR-03 | Security | Passwords hashed; role checks on every write endpoint; no admin data on public endpoints. |
| NFR-04 | Performance | Public pages load in under 2 s on a 4G phone (to be measured, not assumed). |
| NFR-05 | Load | Sized for one college: ~hundreds of concurrent viewers on match days. Estimate: 300 viewers polling every 15 s ≈ 20 requests/s to the live endpoint — to be load-tested in Phase 8, not assumed. |
| NFR-09 | Freshness | A live score change is visible to viewers within ~15 s. |
| NFR-06 | Reliability | Daily database backup during the meet. |
| NFR-07 | Auditability | Result changes record who changed them and when. |
| NFR-08 | Maintainability | Automated tests for all business rules (BR-01 … BR-29). |

## 9. Feature prioritization (MoSCoW)

| Priority | Features |
|---|---|
| **Must** (MVP) | Public portal (FR-01–09, except FR-05), live match status and auto-refreshing scores, Mr./Ms. Sportec leaderboards (FR-40), player events, match timelines and stat leaderboards (FR-32, FR-33, FR-41, FR-42), my department, today's schedule and add-to-calendar (FR-43–45), department page (FR-46, conditional), admin auth & roles (FR-10–13), management (FR-20–31), business rules, group tables, knockout rounds (list view), department championship |
| **Should** | Result audit log view, search players and teams, CSV import of players |
| **Could** | Weighted award formulas (e.g. a combined "best defender" score) on top of FR-42's simple counts; cricket ball-by-ball, balls faced, strike rate and bowling economy; player profile page (FR-05); real-time WebSocket push; automatic group draw, auto-generated round-robin fixtures, photo uploads; visual knockout bracket; installable app (web manifest; offline caching only with care, so live scores are never stale) |
| **Won't (this version)** | Ball-by-ball cricket, player self-registration, inter-college mode, mobile app, notifications (web push needs a service worker, push keys and a background sender) |

## 10. MVP scope

**In:** everything marked *Must* above.
**Out:** everything marked *Should*, *Could* and *Won't*. Moving any item in requires an explicit scope change.

**Deadline:** the MVP must be **complete and deployed by 2026-12-20** (build only; admins enter the real meet data after handover), which leaves **18 days** from approval through design, build, testing and deployment. To fit that:

- *Should* items are deferred until after the meet.
- The knockout stage is shown as a **round-by-round list**; a drawn visual bracket is out of scope.
- FR-06 filters are reduced to **sport and gender** only (no department/date filters).
- NFR-07 auditability is reduced to `updated_by` / `updated_at` on each match; no audit-history screen.
- Live scores (FR-08/09) were added in v1.2 at a cost of ~1.5 days, paid for by deferring the player profile page (FR-05).
- Mr./Ms. Sportec (FR-40, BR-14–16) was added in v1.3 at an estimated ~0.5 day, because it reuses the placement logic the championship already needs. It is absorbed into Sprint 3 with no further cut; if Sprint 3 slips, the cut list below applies.
- Player events and stat leaderboards (FR-32, FR-33, FR-41, FR-42, BR-18–22) were added in v1.4 at an estimated **2.5–3.5 days**, plus ~0.5 day for per-batter runs and the cricket leaderboards (BR-23). This uses up the 3-day lead Sprint 1 built; the schedule now has **no buffer**. Feasible because each sport has 1–2 Sport Admins (one keeps the score, one records stats); when one admin runs a match alone, they record scoring events and skip tackles.
- Cut order if the schedule slips: visual polish → remaining filters → stat leaderboards (FR-42; events and timelines stay) → non-scoring events (assists, saves, tackles, volleyball/throwball stats).
- **v1.11 (2026-12-04):** BR-27 now says how a walkover or disqualification counts in a table: a win and a loss, no score difference. This is what the code already did (tested since P5-09); written down so it can be confirmed with the organiser.
- **v1.10 (2026-12-04):** football adds a **Penalty goal** event (the developer's request): it scores and counts for the top scorer exactly like a goal, so penalty goals can be told apart in the timeline and stats. Free-kick goals are deliberately not split out. Shoot-out kicks are not events: they stay in the match's tiebreak score (BR-29). Cost: one data migration, no scoring code (event effects are data-driven).
  The public footer also credits the developer: "Built by Rizwan Khan" with GitHub and LinkedIn links (no email or phone on the public site, to avoid spam); the console has no footer.
- **v1.9 (2026-12-03):** FR-33 drops "edit": a wrong event is deleted and recorded again. An edit would reverse one effect and apply another, possibly on the other team or field, which is the most bug-prone path for a rare action; delete and record reuse the two tested paths. A scoring correction re-settles the result with the P5-08 rules; if it leaves a knockout level, the match goes back to Live for its decider.
- **v1.8 (2026-12-03):** FR-43–45 (~1 day) and FR-46 (~0.5 day, conditional) are paid for by Sprint 3's lead: P5-06…P5-08 finished on Dec 3 instead of Dec 7. They sit on public pages P5-13 builds anyway. Search stays *Should*; notifications stay *Won't*; a visual bracket and an installable app are *Could*, for after the meet.
- **v1.7 (2026-12-03):** BR-29 names each sport's decider; kabaddi's five raids each (confirmed by the organiser from the rulebook) records its own score like a penalty shoot-out. No sport uses extra time.
- **v1.6:** FR-13 (admin accounts and event assignments), FR-21 (event settings), FR-29/FR-31 (meet info, championship points) and FR-30 (sport points) are met through the **Django admin** (`/django-admin/`, College Admin only by DB constraint) instead of dedicated console screens. Only the College Admin uses them, and they change a handful of times per meet. Saves ~1 day for Sprint 3. Departments (FR-20) and everything Sport Admins use stay in the console.
- Business rules, permissions and tests are never cut.

## 11. Constraints & assumptions

- Single college, single meet per year; data from past years can be archived but isn't a feature.
- 9 sports, 18 events and 8 departments, from the meet organiser's list and the Sportec 2026 rulebook (2026-12-03). This replaces the earlier assumption of 8 sports × 2 genders.
- Not stated in the rulebook, confirmed by the organiser (2026-12-03): Kabaddi, Volleyball and Tug of War are groups (league) → knockouts and the limit of 4 entries per department in singles/doubles events.
- Groups, brackets and fixtures are created **manually** by admins in the MVP.
- Visual design follows `sportec_2027_design_system.md` (dark-mode version), **except** its rule forbidding fixtures and win/loss records, which this PRD overrides.
- The made-up "Season Index" in the designs is dropped; the spotlight becomes the department championship.
- Built and maintained by one student developer; hosting should be free or very low cost.

## 12. Open questions

| # | Question | Needed by |
|---|---|---|
| ~~Q1~~ | ~~When is the meet?~~ **Answered: within one month; MVP complete by 2026-12-20.** | Roadmap |
| ~~Q2~~ | **Answered (updated 2026-12-03):** 8 departments: Computer (COMP), AI & DS (AIDS), Electronics & Telecom (EXTC), Electronics (ELEC), Mechanical (MECH), Mechatronics (MCT), Information Technology (IT), Civil (CIVIL). At most 8 teams per event, 128 in total. | DB / load sizing |
| ~~Q3~~ | **Answered:** name, department, gender, **roll number** (unique), **year of study**. No contact details. | DB design |
| ~~Q4~~ | **Answered:** qualifiers per group (top 1 or 2) are set by the admin per event. | Phase 3 |
| ~~Q5~~ | **Answered (updated 2026-12-03, rulebook):** no 3rd-place match. | Phase 3 |

All open questions are answered.

## 13. Acceptance criteria for the MVP

1. A College Admin can set up departments, events and sport admins from scratch.
2. A Sport Admin can run one event end to end — teams, rosters, groups, fixtures, results, knockouts — and is **rejected** (HTTP 403) when touching another event.
3. Group tables, the championship leaderboard and the Mr./Ms. Sportec medal tables update correctly after every result, including corrections.
4. Every business rule BR-01 … BR-29 has passing automated tests.
6. During a live football match, recording a goal for a player updates the team score and the match timeline together, and undoing it reverts both. The same holds for a cricket Six (+6 runs) and a kabaddi Raid ×3 (+3 points).
5. A visitor on a phone can find any match result within three taps from the home page.
