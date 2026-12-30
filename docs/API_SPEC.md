# Sportec — URL & Endpoint Specification

| | |
|---|---|
| **Status** | **Approved** (2026-12-02) |
| **Phase** | 3 — Database & API design |
| **Based on** | [PRD v1.3](PRD.md), [Database design](DATABASE.md) |

---

## 1. What "API" means in this project

Sportec is a server-rendered Django app ([ADR 0001](adr/0001-django-monolith.md)), so its interface is a set of **URLs that return HTML**, not a JSON API. There are three kinds of response:

| Kind | Returned to | Example |
|---|---|---|
| **Full page** | Normal browser navigation | `GET /events/cricket/women/` |
| **HTMX fragment** | A part of the page that HTMX swaps in | `GET /live/fragment/` returns just the live-score cards |
| **Redirect after POST** | Form submissions (Post/Redirect/Get) | `POST /console/teams/new/` → `302` to the team list |

**Versioning:** not needed. Only our own pages call these URLs, and they are deployed together. If a JSON API is added later (e.g. for a mobile app), it would live under `/api/v1/` and reuse the same services.

## 2. Conventions

### Authentication levels
| Label | Meaning |
|---|---|
| **Public** | No login |
| **Admin** | Logged-in user with either role |
| **College** | Logged-in College Admin only |
| **Event** | College Admin, or Sport Admin assigned to the object's event (`can_manage_event`) |

### Status codes
| Code | When |
|---|---|
| `200` | Page or fragment rendered (including a form re-rendered with errors on a normal POST) |
| `200` + `HX-Reswap: none` (empty body) | Live poll: nothing changed since `since` (not `204`: Vercel caches 200s only) |
| `302` | Successful POST (redirect), or not logged in (→ login page with `?next=`) |
| `403` | Logged in but not allowed (wrong role or not your event) |
| `404` | Object doesn't exist, or is an inactive event on a public page |
| `405` | Wrong HTTP method (e.g. GET on a delete URL) |
| `422` | HTMX POST failed validation — body is the fragment with inline errors |
| `500` | Unexpected error — friendly page, error logged |

### Error responses
- **Forms:** errors are shown next to the field (`aria-describedby`), plus a summary at the top when there are several.
- **Business rules:** the service raises a domain `ValidationError` with a plain-language message, shown like a field error.
- **Permissions:** a `403` page that says what happened ("You don't manage Cricket (Women)") and links back to the console.

### Security on every write
- `POST` only (never `GET`) for anything that changes data.
- CSRF token required; HTMX sends it in the `X-CSRFToken` header.
- Permission is checked **in the service**, even if the view already hid the button.

### Pagination & filtering
| List | Pagination | Filters |
|---|---|---|
| Public fixtures | 50 per page, by date | `sport`, `gender`, `status` |
| Console player list | 25 per page | `q` (name or roll number), `department` |
| Everything else | None (small lists: 18 events, 8 departments, ≤ ~25 roster rows) | — |

Filters are query parameters so filtered views can be bookmarked and shared (e.g. `/fixtures/?sport=football&gender=F`).

## 3. Public routes (no login)

| Method | Path | Returns | PRD |
|---|---|---|---|
| GET | `/` | Home: meet info, live now, upcoming, recent results, championship top 5, current Mr./Ms. Sportec leaders, sport list | FR-01, FR-08, FR-40 |
| GET | `/sports/<sport_code>/` | Sport page: men's and women's events with status, entries, groups and the winner once placed; `404` for an unknown sport or one with no active events | FR-02 |
| GET | `/events/<sport_code>/<men\|women>/[<discipline>/]` | Event page: group tables, fixtures, results, knockout rounds. The discipline segment appears only for sports with several events per gender (carrom: `/events/carrom/men/doubles/`), since sport + gender alone can't tell those apart. The segment matches the discipline case-insensitively; `/events/carrom/men/` is a `404`, never a guess. `404` for an inactive event | FR-03 |
| GET | `/teams/<team_id>/` | Team page: department, event, roster (names, jersey numbers, captain; no roll numbers) and the entry's matches; `404` when its event is inactive | FR-04 |
| GET | `/fixtures/` | All fixtures/results of active events under day headings; filters `sport` (a sport code), `gender` (`men`, `women`), `status` (`scheduled`, `live`, `finished`), `dept` (a department code, either side). Schedule order (by time, untimed last); `status=finished` is newest first. An unknown filter value is ignored, not an error; `?page=` out of range or not a number gives the nearest real page. Page links keep the filters | FR-06 |
| GET | `/live/` | All live matches | FR-08 |
| GET | `/today/` | Every match of the current day (Asia/Kolkata), all sports, in time order, plus any match live now; with none, the next day that has matches | FR-44 |
| GET | `/matches/<match_id>/calendar.ics` | `text/calendar` file for one fixture (title, start, venue, match link); `404` when the fixture has no time yet | FR-45 |
| GET | `/departments/<short_code>/` | Department page: its entries per event, rosters (no roll numbers), results, championship position. *Conditional (FR-46)* | FR-46 |

*My department (FR-43) has no route on purpose:* the choice is kept in the visitor's browser (`localStorage`) and a small script labels the matching rows. No cookie, no login, nothing sent to the server, so pages stay identical for everyone and remain cacheable. "Show only" is the ordinary `/fixtures/?dept=` filter.
| GET | `/championship/` | The **General championship** (the department points table; the site's name for it): full leaderboard (every department, 0 points included; level departments share a place) and how each finished event's points were won | FR-01, BR-09 |
| GET | `/awards/` | Mr. Sportec and Ms. Sportec medal tables (rank, player, department, gold, silver, total, events played) | FR-40, BR-14, BR-15 |
| GET | `/matches/<match_id>/` | Match page: score, status and **timeline** of player events; `404` for a match of an inactive event | FR-41 |
| GET | `/matches/<match_id>/fragment/?since=` | **HTMX:** the match page's score and timeline if the match changed since `since`, else an empty `200` + `HX-Reswap: none` (same rules and settle window as the live fragment). Polled only while the match isn't finished | FR-41, FR-09 |
| GET | `/events/<sport_code>/<men\|women>/stats/` | Player stat leaderboards for that event (top scorer, best defender, best goalkeeper, highest run-scorer, best bowler, most sixes, top raider…) | FR-42, BR-22, BR-23 |
| GET | `/live/fragment/?since=<iso-timestamp>&event=<id?>` | **HTMX:** the live section if anything changed since `since`, else an empty `200` with `HX-Reswap: none` | FR-09 |

### Live fragment contract (the one endpoint called repeatedly)

```http
GET /live/fragment/?since=2026-12-14T10:15:30Z HTTP/1.1
HX-Request: true
```

| Case | Response |
|---|---|
| Nothing changed since `since`, and the newest change is at least 20 s old (the settle window: a late-committing update with an older timestamp is never missed) | `200` with an **empty body** and header `HX-Reswap: none`: HTMX swaps nothing. Not `204`: measured on production, Vercel's edge caches 200s but never 204s, and this is the common answer |
| Something changed | `200` + the whole live section, re-rendered. Its own `hx-get` carries the new `since` (the newest `updated_at`) and it replaces itself (`hx-swap="outerHTML"`), so the next poll asks for changes after it. No header or script needed (P5-12) |
| `since` missing or invalid | `200` + all live cards (first load) |

"Changed" means any match of the scope updated after `since`: a score, a start or finish, or any player event (every record or delete touches the match's `updated_at`, stat-only ones too). Pages poll with `hx-trigger="every 15s [document.visibilityState === 'visible']"`, so hidden tabs stop polling. `event` must be an active event's id (`404` otherwise).

Response header: `Cache-Control: public, s-maxage=5` so Vercel's edge can answer identical polls for 5 s without running Django ([ARCHITECTURE §9](ARCHITECTURE.md)).

## 4. Authentication routes

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET, POST | `/accounts/login/` | Public | Email + password; `?next=` redirect. **Rate limited (P7-01):** after 5 wrong passwords for one email or 20 failures from one IP within 15 minutes, `429` with "Too many sign-in attempts. Try again in a few minutes." (the same for real and unknown emails; even a correct password is refused until the window passes). `/django-admin/login/` redirects here (`403` for a signed-in user without Django admin access). |
| POST | `/accounts/logout/` | Admin | POST only, so a link can't log you out |
| GET, POST | `/accounts/password/change/` | Admin | Django built-in view |

There is no sign-up and no public password reset in the MVP; a College Admin resets passwords for other admins (FR-13).

## 5. Console routes (logged in)

### 5.1 Dashboard
| Method | Path | Auth | Returns |
|---|---|---|---|
| GET | `/console/` | Admin | College Admin: all events. Sport Admin: only assigned events, with quick links to today's matches |
| GET | `/console/duty/` | Admin | Scoring duty: events, their Sport Admins, live matches and who last changed them (FR-47). Refreshes itself every 30 s |
| GET, POST | `/console/events/<id>/admins/` | College | Set the event's Sport Admins (FR-48). Removing someone while a match is live needs `confirm=1` |

### 5.2 College-only setup

> **MVP (PRD v1.6):** only the departments routes are built. Events, sport rules, admins/assignments and meet info are edited in the Django admin (§5.6) until after the meet; the routes below are kept as the post-MVP design.

| Method | Path | Auth | Purpose | PRD |
|---|---|---|---|---|
| GET, POST | `/console/departments/` | College | List + add department | FR-20 |
| GET, POST | `/console/departments/<id>/edit/` | College | Rename | FR-20 |
| POST | `/console/departments/<id>/delete/` | College | Delete (blocked if it has teams/players) | FR-20 |
| GET | `/console/events/` | College | All 18 events | FR-21 |
| GET, POST | `/console/events/<id>/settings/` | College | Active on/off, qualifiers per group | FR-21, BR-11 |
| GET, POST | `/console/sports/<sport_code>/rules/` | College | Win/draw/loss points, draws allowed | FR-30 |
| GET, POST | `/console/admins/` | College | List + create admin | FR-13 |
| GET, POST | `/console/admins/<id>/edit/` | College | Role, active, event assignments, reset password | FR-13 |
| GET, POST | `/console/meet/` | College | Meet info + championship points | FR-29, FR-31 |

### 5.3 Players (shared pool)
| Method | Path | Auth | Purpose | PRD |
|---|---|---|---|---|
| GET | `/console/players/?q=&department=` | Admin | Search/list | — |
| GET, POST | `/console/players/new/` | Admin | Create player | FR-23 |
| GET, POST | `/console/players/scan/` | Admin | Scan ID cards: `gender`, `cards` (JSON list of `text`, `barcode`, and `name` or `department` when filled in by hand); saves all or none | FR-51, BR-56, BR-57 |
| POST | `/console/players/scan/check/` | Admin | The checked list for the cards so far (HTML fragment); saves nothing | FR-51 |
| GET, POST | `/console/players/<id>/edit/` | College | Edit core details | FR-24 |
| POST | `/console/players/<id>/delete/` | College | Delete (blocked if on a roster) | FR-24 |
| POST | `/console/players/<id>/confirm/` | College | Confirm eligibility (active ERP, not year-drop) | BR-25 |

A player's department and gender can't change while they are on a roster (BR-02, BR-03).

### 5.4 Event-scoped management
All routes below check `can_manage_event(user, <the event>)` → `403` if false.

| Method | Path | Purpose | PRD |
|---|---|---|---|
| GET | `/console/events/<id>/` | Event workspace: teams, groups, fixtures, results | — |
| POST | `/console/events/<id>/teams/new/` | Add a department's team | FR-22, BR-01 |
| POST | `/console/teams/<id>/delete/` | Remove team (blocked if it has matches) | FR-22 |
| GET | `/console/teams/<id>/roster/` | Roster editor: search the existing player pool, or create a new player inline if not found | FR-25, BR-17 |
| POST | `/console/teams/<id>/roster/add/` | Add an existing player (+ jersey, captain) | FR-25, BR-02–05, BR-16 |
| POST | `/console/roster/<entry_id>/edit/` | P5-42: `jersey_number` (blank clears it), `is_captain`; a refusal shows the roster with that player's form open. Refused for everyone once the event is completed | FR-25, BR-05, BR-16 |
| POST | `/console/roster/<entry_id>/remove/` | Remove player from roster | FR-25, BR-16 |

Roster add/remove on a **locked** roster (event completed, BR-16): Sport Admin gets a `403` "This event is completed, so its rosters are locked." and the editor shows no add or remove controls; a College Admin is allowed with a `reason` field (required, max 200), and the override is recorded in `meet_rosteroverride`.
| POST | `/console/events/<id>/groups/new/` | Create group | FR-26 |
| POST | `/console/groups/<id>/teams/` | Set which teams are in the group | FR-26 |
| POST | `/console/events/<id>/matches/new/` | Create fixture (group or knockout stage). A knockout entry must be in its group's top N once the event has groups; one final per event; league entries meet once | FR-27, BR-06, BR-11 |
| POST | `/console/events/<id>/decider/` | `group` (not for a league), `rank_<team_id>` per level entry: record the decider between entries level on a qualifying line. Group tables show on the Groups tab, a league's on its Fixtures tab | BR-28 |
| GET, POST | `/console/matches/<id>/edit/` | Change time/venue/teams (only while `SCHEDULED`) | FR-27 |
| POST | `/console/matches/<id>/delete/` | Delete (only while `SCHEDULED`) | FR-27 |

### 5.5 Live scoring & results (HTMX, phone-first)
| Method | Path | Body | Effect | PRD |
|---|---|---|---|---|
| GET | `/console/matches/<id>/score/` | `?open=<panel id>` re-opens a panel after a refusal | Live scoring screen: each action is a panel that opens in place and saves on **Update score** (P5-18, BR-30); the newest entry's Undo sits in the scoreboard | FR-28a, FR-32 |
| POST | `/console/matches/<id>/start/` | — | `SCHEDULED → LIVE` | FR-08 |
| POST | `/console/matches/<id>/unstart/` | — | `LIVE → SCHEDULED` after a mistaken start, only while nothing is scored | FR-28 |
| POST | `/console/matches/<id>/adjust/` | `field=score\|tiebreak`, `change=home:1\|home:-1\|away:1\|away:-1` (or `side` + `delta`) | Sent by the score panel's Update score; nothing picked → back with the panel open; the row is locked (`select_for_update`) so concurrent taps aren't lost. **`score` refused in Football, Kabaddi and Cricket**, which change only through events (BR-20); `tiebreak` is the penalty shoot-out or five raids, only while a level match needs a winner | FR-28a, BR-29 |
| POST | `/console/matches/<id>/walkover/` | `result_type=WALKOVER\|DISQUALIFIED`, `winner` | From scheduled or live → `COMPLETED`, winner without a score | BR-27 |
| POST | `/console/matches/<id>/events/` | `stat_type`, `team`, `player` (per the type's player rule), `minute` / `over_number`, `added_minute` (football: the 2 of 15+2, BR-58), `value` (kabaddi multiplier 1–4, team runs 1–3, a batter's Runs 0–999; otherwise 1) | Records a player event; a scoring event also updates the score in the same transaction. Sent by an event panel's Update score (P5-18). Redirects to the top of the match screen (message and score in view); an error comes back as a message with the panel re-opened (`?open=ev-<type>-<team>`). No player picked where one is needed: refused before the service. `all_out=1` (raid or tackle points, P5-22) saves a linked All out (+2) in the same transaction; `assist=<player id>` (a goal only, P5-23) saves a linked assist by a squad teammate. A player sent off (a red, or a second yellow) is refused (BR-39). The separate picker page (`events/new/`) was removed in P5-18 | FR-32, BR-18–21 |
| POST | `/console/player-events/<id>/undo/` | — | Deletes the player event (and reverts the score if it was scoring). Used for "undo last" and for corrections | FR-32, FR-33, BR-20 |
| POST | `/console/matches/<id>/finish/` | `winner` (only for a level super over / Armageddon) | `LIVE → COMPLETED`; the score decides the winner, else a draw where allowed, else the sport's decider (BR-07, BR-29) | FR-28 |
| GET, POST | `/console/matches/<id>/result/` | scores (read-only for event-scored sports), tiebreak scores or winner, per the sport's decider | Correct a completed, played result (refused for set sports: they use Reopen); refused if a knockout winner is already in the next round | FR-28, BR-10 |
| POST | `/console/matches/<id>/squad/` | `team`, `pick-<roster entry id>` = `out` / `bench` / `start` for each roster player | P5-20: saves one team's match-day squad; exactly the event's players on the field as starters; refused once the match is finished (and for a walkover); while live, a player with events stays in it. A refusal re-opens that team's card with the reason | BR-32, BR-35 |
| POST | `/console/matches/<id>/clock/` | `action=start\|pause\|resume\|end_half\|second_half\|full_time\|back_to_first\|back_to_second` and (P5-24, BR-40) `extra_time\|end_et_half\|et_second_half\|end_extra_time\|back_to_full_time\|back_to_et_first\|back_to_et_second`; `extra_time` only in a knockout level at full time with no penalties entered, `expected` (the period the button showed) | P5-22: moves the match clock; a repeated request finds it moved on and changes nothing | BR-36 |
| POST | `/console/matches/<id>/substitutions/` | `team`, `off`, `on` (roster entry ids), `minute` (required; filled in from the clock), `added_minute` (BR-58), `request_key` | P5-25: one substitution in a football or kabaddi match, live or (a correction) finished; a refusal reopens that team's panel with the reason | BR-38 |
| POST | `/console/substitutions/<id>/delete/` | `match` | Undo the newest substitution, or delete an older one with nothing later for either player; a double tap says "Already removed." | BR-41 |
| POST | `/console/matches/<id>/cricket/toss/` | `winner`, `choice=BAT\|BOWL` | P5-21b: the toss, before Start; refused once started | BR-43 |
| POST | `/console/matches/<id>/cricket/innings/` | `striker`, `non_striker`, `bowler` (roster entry ids) | Opens innings 1 (after Start) or 2 (once 1 is over): batting starters open, a fielding starter bowls | BR-44 |
| POST | `/console/matches/<id>/cricket/ball/` | `code=BAT\|WIDE\|NO_BALL\|BYE\|LEG_BYE\|WICKET\|SWAP`, `value`, `out_end`, `incoming`, `request_key` | One ball in the over being bowled (runs go to the striker; `value=0` with `BAT` is a dot ball, P5-29); `404` for an unknown code; a refusal re-opens its panel | BR-45–BR-49 |
| POST | `/console/matches/<id>/cricket/end-over/` | `next_bowler` | Ends the over; the next starts with that fielding starter unless the innings is over. P5-26: a bowler who has bowled the match's max overs per bowler is refused (the picker greys them out and shows overs bowled, e.g. 2/2) | BR-45 |
| POST | `/console/matches/<id>/cricket/undo/` | — | Removes the newest ball, End over or innings opening | BR-31 |
| POST | `/console/matches/<id>/sets/point/` | `team`, `request_key` | Set sports with points (P5-19): one tap = one point in the set being played; a repeated key counts once; refused once the match is decided | BR-50, BR-51 |
| POST | `/console/matches/<id>/sets/end/` | `winner` (tug of war only) | Ends the set being played: on points the leader wins it, a level set is refused (panel re-opened with the reason); a new set opens only while nobody has won (N + 1) / 2 | BR-50, BR-51 |
| POST | `/console/matches/<id>/sets/undo/` | — | Removes the newest point; if the open set has none, reopens the last set | BR-31 |
| POST | `/console/matches/<id>/reopen/` | — | A finished, played set match goes back to live to be corrected; refused if its winner already plays in a later round, or a drawn knockout depends on its group | BR-52 |

`delta=-1` exists to undo a mis-tap; scores never go below 0 (DB `CHECK`).

Naming: `/console/events/<id>/…` always means a **competition event** (e.g. Cricket (Women)). A goal, six or tackle is a **player event**, under `/console/player-events/…`, so the two never share a URL.

Every write sets `updated_by` and `updated_at` (NFR-07).

### 5.6 Django admin site
| Path | Auth | Purpose |
|---|---|---|
| `/django-admin/` | College (`is_staff`) | Emergency data fixes. Not linked from the public site; path is not the default `/admin/`. |

## 6. Sample request/response

### Record a goal (Sport Admin, HTMX)
```http
POST /console/matches/42/score/ HTTP/1.1
HX-Request: true
X-CSRFToken: <token>
Content-Type: application/x-www-form-urlencoded

side=home&field=score&delta=1
```

| Case | Status | Body |
|---|---|---|
| Allowed, match is live | `200` | Score fragment: `COMP 2 – 1 MECH` |
| Match not live | `422` | Score fragment + "Start the match before scoring." |
| Not assigned to this event | `403` | "You don't manage Football (Men)." |
| Not logged in | `302` | → `/accounts/login/?next=/console/matches/42/score/` |
| Missing/invalid CSRF token | `403` | Django CSRF failure page |

### Add a player to a roster
```http
POST /console/teams/7/roster/add/ HTTP/1.1
Content-Type: application/x-www-form-urlencoded

player=118&jersey_number=10&is_captain=on
```

| Case | Status | Result |
|---|---|---|
| Valid | `302` | → `/console/teams/7/roster/` with "Rohan Verma added." |
| Player from another department | `200` | Form re-rendered: "Rohan Verma is in Mechanical; this is Computer's team." (BR-02) |
| Gender doesn't match event | `200` | "This is a women's event." (BR-03) |
| Already on another team in this event | `200` | "Rohan Verma already plays for MECH in this event." (BR-04) |
| Jersey taken | `200` | "Jersey 10 is already used in this team." (BR-05) |
| Event completed, Sport Admin | `403` | "This event is completed, so its rosters are locked." (BR-16) |

## 7. Route → requirement coverage

Every *Must* requirement in PRD §9 maps to at least one route above. FR-05 (player page) is intentionally absent: it was deferred in PRD v1.2.

**Live scoring layout (P5-11b, P5-18):** on the match screen each event panel sits under the team whose score it changes. An own goal and a wicket are recorded for the *other* team (the player's), and their panel lists that team's roster. Opening a panel closes any other (`<details name>`, no JavaScript). A completed match shows the same controls folded under "Correct player events".

**Public page caching (P5-13):** every public page is the same for everyone and sends `Cache-Control: public, s-maxage=30`; the live parts inside poll on their own (≈15 s). No public view reads or sets a cookie (tested), and no public page shows roll numbers or admin data (tested).
