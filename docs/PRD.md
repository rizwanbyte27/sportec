# Sportec — Product Requirements Document (PRD)

| | |
|---|---|
| **Status** | **Approved v1.24** (2026-12-30) — v1.1 adds per-sport points, penalties and meet info; v1.2 adds live scores (polling) and defers the player page; v1.3 adds Mr./Ms. Sportec medal leaderboards and roster lock; v1.4 adds per-player match events and stat leaderboards; v1.5 applies the Sportec 2026 rulebook (18 events, singles/doubles entries, formats, squad sizes, winner/runner-up points, no 3rd place); v1.6 serves four College-only settings (FR-13, FR-21, FR-29–31) from the Django admin instead of console screens; v1.7 names each sport's decider for a level match (BR-29), adding kabaddi's five raids each; v1.8 adds my department, today's schedule and add-to-calendar (FR-43–45) and a conditional department page (FR-46); v1.9 corrects player events by delete and re-add, with no edit (FR-33); v1.10 adds a football Penalty goal event (BR-18) and a developer credit in the public footer; v1.11 states how a walkover counts in a table (BR-27); **v1.12 redesigns live scoring after the mentor's test (BR-30–BR-53, P5-18–P5-26)**; v1.13 shows who scored, was booked or came on beside the score and the line-ups (FR-41); v1.15 counts the balls of a cricket over (BR-45); v1.16 moves the target to 2027-01-15 and adds score animations (FR-49); v1.17 adds players pasted from a spreadsheet and filled in from a scanned ID card (FR-50, FR-51, BR-56); v1.18 lets a clean scan of a current card confirm eligibility (BR-25, BR-56); v1.19 adds hold to confirm, swipe to confirm players, toasts and smaller touches (FR-52); v1.20 brings the fan features back (FR-43–45) and changes my department from sorting to a label plus a department filter, because a script cannot reach matches on another page of the list and moving rows would break the day order; v1.21 makes Scan ID read a card reliably and lets first-year cards, which print GEN, be saved with a department picked by hand (FR-51, BR-57); v1.22 restyles the public site and puts the live score first on the home page (FR-01, FR-07, FR-53); v1.24 counts football's added time as 15+2 (BR-58) |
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
| FR-41 | **Match timeline**: each match page lists its player events in order (e.g. "23' Goal — Rohan Verma (COMP)", "Over 14: Six — Sahil Shaikh (IT)"), refreshing with the live score. *(v1.13)* It also sums up **who did what**, under the score and beside each player in the line-ups. Football: every goal (penalty and own goals marked), card and substitution with its minute. Kabaddi: raid, bonus and tackle points per player, each side's top three scorers, and all outs. Cricket: runs and wickets per player, and each innings' top batter and best bowler. Worked out from the recorded events, never stored. While a cricket innings is played, the Live card and the match page also show who is batting (the striker marked \*, with their runs) and who is bowling, with the ball of the over (2026-12-17, a developer's report). |
| FR-42 | **Player stat leaderboards per event**: Football — top scorer (goals including penalty goals, then assists), best goalkeeper (saves), best defender (tackles); Cricket — **highest run-scorer** (total runs, then highest single innings), **best bowler** (wickets), most sixes, most fours; Kabaddi — top raider (raid + bonus points), top defender (tackle points); Volleyball — most points (spikes + aces + blocks); Throwball — most points. |
| FR-09 | Pages showing live matches **auto-refresh scores every ~15 seconds** without a full page reload (polling a lightweight, cacheable endpoint). No WebSockets in the MVP. |
| FR-43 | **My department:** a visitor can pick their department once; the browser remembers it (local storage, no login, nothing stored on the server) and match lists mark that department's matches with a highlight and the words "Your department". The fixtures list also has a **Department filter** in its address, so "only MECH" finds every match on every page and can be shared. Changeable or clearable at any time. |
| FR-44 | **Today's schedule:** one page lists every match of the current day (Indian time) across all sports, in time order, live matches marked. A match being played now is listed whatever its planned time. On a day with no matches it shows the next match day. |
| FR-45 | **Add to calendar:** each upcoming fixture with a date and time offers, on its match page, a calendar file (`.ics`: title, start, venue, link back to the match page) that Google, Apple and Outlook calendars accept. The entry lasts one hour (match lengths aren't stored) and says to check the match page, since a saved entry can't follow a later change. Fixtures without a time have no link. |
| FR-53 | *(v1.22)* **Public look:** the public and login pages use bold slanted condensed headings, large scores and the badge's navy and orange, in light and dark. On the home page the first live match is on the first screen of a phone, and the general championship compares departments with bars. A live football card names the scorers with their minutes. The admin console keeps its own look, because the scorers already know it. |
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
| FR-25 | Add/remove players on a team roster, and change a player's jersey number or captain there *(P5-42)* | ✔ all | ✔ own events |
| FR-26 | Create groups and assign teams to them | ✔ all | ✔ own events |
| FR-27 | Create fixtures (group and knockout), set date/time/venue | ✔ all | ✔ own events |
| FR-28 | Enter and correct match results | ✔ all | ✔ own events |
| FR-28a | Start/end a match and update the live score from a phone: a change is prepared in a panel and saved with **Update score** (v1.12, BR-30) | ✔ all | ✔ own events |
| FR-29 | Configure championship points (winner / runner-up, outdoor and indoor) | ✔ | ✘ |
| FR-30 | Configure each sport's win/draw/loss points and whether draws are allowed | ✔ | ✘ |
| FR-31 | Edit the meet info shown publicly (dates, venue, rules, prizes, contacts) | ✔ | ✘ |
| FR-32 | Record an event during a live match from a phone, **on the match page**: the event's button opens a panel in place (player, value, minute), and **Update score** saves it (v1.12, BR-30); kabaddi points can carry a ×2–×4 multiplier; cricket team runs and extras need no player; undo the newest entry (BR-31) | ✔ all | ✔ own events |
| FR-33 | Add or delete player events of a completed match (correction). To fix an event, delete it and record it again | ✔ all | ✔ own events |
| FR-47 | *(v1.14)* **Scoring duty page**, for signed-in admins only: every active event with the Sport Admins assigned to it, its live matches and scores, and who last changed each match (a goal, the clock, a squad…) and how long ago. It refreshes itself every 30 seconds while in view. An admin's own events come first, and **pressing one goes straight to the score screen**: of its live match; if several are live, each match is its own button; if none is, of its next scheduled match (squads and Start are there); with no match left, the event's fixtures. Other people's events can't be pressed. Highlighted: an event with nobody assigned, and a match two people recorded in during the last 5 minutes (BR-55) | ✔ all, can assign | ✔ view only |
| FR-48 | *(v1.14)* Assign Sport Admins to an event from the Scoring duty page: tick names, save, effective at once. One person can have several events and an event several people. Creating accounts stays in the Django admin (FR-13) | ✔ | ✘ |
| FR-49 | *(v1.16)* **Score changes show:** on the public pages that refresh by themselves (home, live, event, match), the number that changed fades in, a tinted blob behind it morphs into a pill around it, and a short label above, with the sport's own icon, says what happened (GOAL, WICKET, +4, POINT, SET, PULL); both hold about 2.5 s, as Google's live scores do. Only what changed moves; a correction downwards gets no label. The admin console never animates (scorers use it all match). Under reduce motion: the pill and label, without the morph. |
| FR-50 | *(v1.17)* **Paste players from a spreadsheet:** copy rows from Google Sheets or Excel (Name, Roll number, Department code, Gender M/F, Year FE/SE/TE/BE; a header row is skipped) into one box. A preview lists every row as **new**, **already added** (the same roll number with the same details: skipped, so an updated sheet can be pasted again) or a **problem** with its fix (a roll number already used by someone else, an unknown department, a missing field, the same roll number twice in the paste). Nothing is saved while any problem remains; then one click adds all the new players. At most 500 rows a paste. Imported players start with eligibility not confirmed (BR-25). | ✔ | ✘ |
| FR-51 | *(v1.17, v1.18)* **Scan ID** (its own page, for any admin): the website opens the phone camera and reads Terna ID cards one after another (the developer's idea), at most 50 a batch. From each card it reads the **barcode** (it holds the Student Id, the roll number) and the printed name, Student Id, Class (e.g. "TE-B(COMP)" = third year, Computer) and Year. Gender is not on the card: the admin picks Men or Women once for the batch. Each card becomes a row in a checked list like FR-50's; **Add all** saves them, and the eligibility each card earns is applied (BR-56). A card whose student already exists (same roll number) confirms that player instead of adding a copy. The photo is read on the phone only: it is **never uploaded or stored**, so the card's photo and date of birth never reach Sportec; only the text read from it is sent. | ✔ | ✔ |
| FR-52 | *(v1.19)* **Touch details** (from a video of UI micro-interactions the developer shared): **hold to confirm** (press and hold about a second, a bar fills) on actions that are hard to take back: Finish match, Reopen to correct, a walkover result and every Delete; a keyboard press still asks a plain question. Update score stays a single tap (it is used all match and has Undo and double-tap protection). **Swipe a player** on the Players list right to confirm eligibility, left to edit; the buttons stay. The match setup steps as a connected **stepper**; the change-password page ticks off its **rules as you type**; the light/dark switch **spreads out in a circle** from its button; good news in the console is a small **toast** whose tick pops with a burst of sparks and that leaves by itself after 5 s (a problem stays in the page). | ✔ | Hold to confirm ✔; swipe ✘ (confirming is College Admin only) |

### 7.4 Business rules (backend-enforced)

| ID | Rule |
|---|---|
| BR-01 | In a **team** event a department enters one team; in a **singles/doubles** event it may enter up to the event's limit (default 4, configurable). |
| BR-02 | A player can only join a team of **their own department**. |
| BR-03 | A player can only join a team whose event gender matches theirs. |
| BR-04 | A player can be in at most one entry per event; they may play several events (e.g. Carrom Singles and Carrom Doubles). |
| BR-05 | Jersey numbers are unique within a team. A jersey number or captain can be changed after adding the player, until the event is completed. *(P5-42)* |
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
| BR-19 | *(From P5-20: the team's match-day squad, BR-32; in football, a player on the field, BR-38.)* A player event's player must be on the roster of the team it is recorded for. A scoring event may leave the player blank ("not recorded") so the score is never blocked by a missed name; team-only types (Team runs, Extra) never have a player; stat-only types always need one. |
| BR-20 | In **Football, Kabaddi and Cricket** the score (and cricket wickets) change **only** through events: recording or undoing an event updates the stored score **in the same database transaction**, so the score always equals the sum of its events' effects. Volleyball sets and Chess/Carrom/Tug of War/Table Tennis results keep manual controls. |
| BR-21 | Player events can be added while a match is LIVE; after it is COMPLETED only through a correction (FR-33). Each event records who entered it and when. |
| BR-22 | Stat leaderboards (FR-42) are calculated from events, not stored. Each event has a **value**: 1 by default; **1–4 for kabaddi points** (from P5-22: raid 1–4, bonus 1, tackle 1–2) (the ×2/×3/×4 multiplier records a multi-point raid as one event); 1–3 for Team runs; **0–999 for a batter's Runs entry**. An event's effect on the score = the type's amount × value (a Six adds 6 × 1; a Raid ×3 adds 1 × 3). Leaderboards sum values (a Raid ×3 counts as 3 raid points). Ties are broken by the rule named in FR-42 where there is one, then fewer matches played, then shared rank. |
| BR-24 | **Entry kind and squad size** per event: team events have a rulebook squad (players + subs, e.g. Football 9 + 4 = 13); singles = 1 player; doubles = 2. Adding a player beyond `squad_max` is refused; an entry below `squad_min` is flagged as incomplete and can't start a match. |
| BR-25 | **Eligibility** (rulebook): only students with an active ERP may play; year-drop students may not; carry-on students show their latest fee receipt. Each player has an *eligibility confirmed* flag set by a College Admin, or by a clean scan of a current ID card (BR-56); an unconfirmed player can't be added to a roster. |
| BR-26 | **Format per event:** *Groups → knockouts* (e.g. Football: top 2 per group qualify), *League* (Girls' box cricket: the table decides winner and runner-up) or *Knockout only* (Throwball, Chess, Carrom, Table Tennis). Winner and runner-up come from the final, or from the league table. |
| BR-27 | **Result types:** a match is *played*, a *walkover* (opponent absent, rulebook "by-win") or a *disqualification*; walkovers and disqualifications record the winner without a score. In a group or league table such a match counts as a win and a loss and adds nothing to either side's score difference (to be confirmed with the organiser; the alternative, a fixed score such as 3–0, would be a small change). |
| BR-28 | **Unresolved ties:** when the table can't separate entries (e.g. Football: points and goal difference equal, then a 5-penalty shootout), the sport admin records the decider and its winner ranks higher. |
| BR-29 | **Knockout draws:** a level match that needs a winner (any knockout, or any match in a sport without draws) is settled by the sport's decider: Football a penalty shoot-out, Kabaddi **five raids each**, Cricket a super over, Chess an Armageddon game. Penalties and five raids record their own score, and the winner follows from it; a super over or Armageddon records the winner. Best-of-3 sports (Volleyball, Throwball, Tug of War, Carrom, Table Tennis) can't end level. The deciding method is recorded with the result. |
| BR-23 | *(Replaced by BR-49 in P5-21a: no longer enforced.)* A batter had at most **one Runs entry per match**; correcting it replaces it. Batters' Runs entries are not checked against the team total, because extras, team-run taps and batters nobody entered make them differ legitimately. |
| BR-30 | **Prepare, then Update score.** Picking a player, a value or an option only fills a panel on the match page; the score changes only when the admin presses **Update score**. Exception: a rally point in a set sport is one tap, with a big Undo (P5-19). *(P5-18)* |
| BR-31 | **Undo** removes the newest entry of any kind (an event, a substitution, a set point, the end of a set or an over); older events are deleted from the timeline, within BR-41 and BR-44. *(P5-18 for events; the other kinds with their stages)* |
| BR-32 | **Match-day squad:** in team events, Start is refused until both squads are saved with exactly the event's number of players on the field (`squad_min`) as starters; bench players are optional. Singles and doubles take the roster. Only squad players appear in events. A team short of players is a walkover (BR-27). *(P5-20)* |
| BR-33 | **Not sure who:** a scoring event may be saved without its player, so the score is never held up *(P5-18)*. Exceptions, where the name is the point: raid and bonus points *(P5-22)*, cards *(P5-23)* and cricket runs *(P5-21)*. |
| BR-34 | **Settings are copied at Start:** best of N, overs, the bowler limit and half length are set per event in the Django admin and copied into a match when it starts, so a later change only affects matches not yet started. *(P5-19 onward)* |
| BR-35 | A player in the squad of a live or completed match can't be removed from the roster. *(P5-20)* |
| BR-36 | **Clock** (football, kabaddi): Start, Pause/Resume, End half, **Break** (shown without a timer), second half, Full time. Kabaddi counts down from the half length and can't start without it; at 0:00 it shows Time up and the raid in progress can still be recorded. Football counts up with no limit (the referee's whistle ends a half); added time never blocks an event. Time is computed from stored timestamps, never a server timer. *(P5-22)* |
| BR-37 | An event's minute fills in from the clock and continues across halves (5 minutes into the second half of 20-minute halves is 25'); the admin can edit it before Update score. *(P5-22)* |
| BR-38 | **On the field (football and kabaddi):** only a player on the field at the event's minute can score, assist or get a card; a substitution is one off and one on from the squad, with its minute; re-entry is unlimited; a sent-off player can't come back on. Kabaddi outs and revivals are not tracked. *(P5-25)* |
| BR-39 | **Cards:** a second yellow sends the player off for the rest of the match (no ban for the next one); undoing it undoes the sending-off. *(P5-23)* |
| BR-40 | **Extra time:** never in a group match (added time only). A knockout level at full time: Extra time (two halves, ended by the referee) or Penalties; still level after extra time: penalties. Changes v1.7's "no sport uses extra time". Penalties are taken only at full time or at the end of extra time when the clock is used; a match scored without the clock can take them whenever level. *(P5-24)* |
| BR-41 | A substitution can't be deleted once either player has a later event or substitution; undoing it as the newest entry always works. *(P5-25)* |
| BR-42 | **Kabaddi All out:** +2 to the team that put the whole opposing side out, a team event; it can be saved together with the raid or tackle points that caused it, in one Update score. *(P5-22)* |
| BR-43 | **Cricket toss:** Start needs the toss winner and their choice (bat or bowl), which decides who bats first. *(P5-21)* |
| BR-44 | **One innings at a time:** only the batting side's batters score and only the fielding side bowls; the second innings opens after the first ends, with its openers and first bowler. *(P5-21)* |
| BR-45 | **Overs:** every ball that counts is entered, a **dot ball** as Runs 0 *(v1.15)*. Runs, byes, leg-byes and wickets count towards the over's six; wides, no-balls and strike swaps don't. The count is worked out on read and only shown ("Ball 4 of 6", "2.3 ov"; after six balls the screen asks for End over); End over stays a press, never automatic. Known limit: a run-out on a ball that also scored runs counts twice; **End over** asks for the next bowler and refuses one who has reached the event's max overs per bowler (empty = no limit; P5-26). Consecutive overs are not checked. *(P5-21)* |
| BR-46 | **Strike** swaps by itself on 1 and 3 runs (byes and leg-byes too) and at the end of an over; Swap strike corrects it; after a wicket the admin says who is out and who comes in. *(P5-21)* |
| BR-47 | An innings ends at all out (players on the field − 1 wickets: 10 or 6), when its overs are finished, or when the chasing side passes the target. *(P5-21)* |
| BR-48 | **Bowler figures:** every wicket counts for the bowler of that over (no dismissal types, so run outs too: a known limitation); byes and leg-byes are not charged to the bowler, wides and no-balls are. *(P5-21)* |
| BR-49 | A batter's runs are the sum of their Runs entries; replaces BR-23. *(P5-21)* |
| BR-50 | **Set points:** points are single taps; **End set** gives the set to the side with more points and refuses a level set; the target (e.g. 15) is a hint only. Tug of war records only who won each pull. A repeated or stale **End set** changes nothing: it names the set it ends. *(P5-19; double-tap guard 2026-12-09)* |
| BR-51 | Once a side has (N + 1) / 2 sets, no new set starts and Finish is offered; Finish is refused before (BR-07). N is odd: 1, 3, 5 or 7. *(P5-19)* |
| BR-52 | A completed set match is corrected by **Reopen to correct**: it goes back to live (refused if its winner already plays in a later round, or if a knockout already drawn depends on its group), is fixed with Undo, points and End set, and is finished again, so the winner still has exactly (N + 1) / 2 sets. The typed result form is refused for set sports, except a match finished before P5-19, which has no set records. While a match is reopened it doesn't count: its table result, and for a final its medals, championship points and roster lock (BR-16), come back when it is finished again. *(P5-19)* |
| BR-53 | A completed match is corrected with the same panels (FR-33) and settled again; its squads can't change; a walkover has no events, squads, sets or innings. *(P5-18 onward)* |
| BR-54 | *(v1.14)* **Who scores what:** a Sport Admin records only in the events assigned to them (FR-12); only a College Admin assigns. Seeing the Scoring duty page gives no right to score. Removing someone from an event with a live match says so and asks first; their next save there is refused (403). *(P5-28)* |
| BR-55 | *(v1.14)* **Two people on one match:** a goal, point, ball, run, card or substitution is not saved if **someone else** recorded one in the same match after the page was opened. The page comes back up to date and says who recorded what and when, so the admin records theirs again only if it is a different one. Two actions say only that the score changed, not who changed it: a typed Chess or tie-breaker score, and ending a set, pull or over. An admin's own earlier saves and other people's clock or squad changes never trigger it. *(P5-28)* |
| BR-56 | *(v1.17, v1.18)* **What a scanned card proves:** the current academic year is worked out from the meet's start date (June to May: a meet in January 2027 needs **2026-2027**). A card whose **barcode matches its printed Student Id** (a misread O/0 or I/1 is not a mismatch) **and** whose Year line is the current year **confirms eligibility automatically** (BR-25), recording "Confirmed by ID scan" and who scanned it, for a Sport Admin too. A card with a mismatch or another year still adds the player, **not confirmed**, with a note saying why, for a College Admin to check. A card whose Class or Year can't be read is a problem: scan it again, never a guess. *(The developer's rule. A year-drop student also holds a current card; the department's sports secretary checks that when collecting the team, and a College Admin can still clear a confirmation in the Django admin.)* *(P5-34)* |
| BR-57 | *(v1.21)* **What the admin fills in on a scanned card.** A **first-year card prints GEN** instead of a department (students get their department on the card in second year), so the admin picks one of the 8 departments for it; the batch can't be saved until every such card has one. It still confirms eligibility under BR-56, since the barcode and year prove a current student; the player's note says the department was picked by hand. A student already in Sportec keeps the saved department and nothing is asked. GEN on any other year is a problem. The **name** of a new player can be corrected in the list, and typed when it couldn't be read. GEN is never a department of its own: it would appear in the championship. *(P5-36)* |
| BR-58 | **Added time (football):** past the half length set for the event, minutes count by themselves as 15+1, 15+2… until the scorer ends the half; nobody taps anything to begin it. The second half always starts from the half length, however late the first ended, and its added time is 30+1, 30+2…. The scorer can edit both numbers. Added time comes only after minute 15 or 30 (for a 15-minute half) and up to 60 minutes. Without a half length minutes carry on as 16, 17 (never guessed), and the page says so before Start. Kabaddi (counts down) and extra time (no set length) have none. *(P5-43)* |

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
| NFR-05 | Load | Sized for one college: ~hundreds of concurrent viewers on match days. Estimate: 300 viewers polling every 15 s ≈ 20 requests/s to the live endpoint — to be load-tested in Phase 8, not assumed. **Measured 2026-12-18** ([load-test.md](load-test.md)): 800 phones (18,810 requests) with no server errors, one failure, polls within 0.24 s for 99%, 94% from the edge cache; and again on the Preview site while three matches were scored live: one failure in 18,834, polls within 0.27 s for 99%. |
| NFR-09 | Freshness | A live score change is visible to viewers within ~15 s. |
| NFR-06 | Reliability | Daily database backup during the meet. |
| NFR-07 | Auditability | Result changes record who changed them and when. |
| NFR-08 | Maintainability | Automated tests for all business rules (BR-01 … BR-29). |

## 9. Feature prioritization (MoSCoW)

| Priority | Features |
|---|---|
| **Must** (MVP) | Public portal (FR-01–09, except FR-05), live match status and auto-refreshing scores, Mr./Ms. Sportec leaderboards (FR-40), player events, match timelines and stat leaderboards (FR-32, FR-33, FR-41, FR-42), my department, today's schedule and add-to-calendar (FR-43–45), department page (FR-46, conditional), admin auth & roles (FR-10–13), management (FR-20–31), business rules, group tables, knockout rounds (list view), department championship |
| **Should** | Result audit log view, search players and teams, ~~CSV import of players~~ (moved in by v1.17 as FR-50) |
| **Could** | Weighted award formulas (e.g. a combined "best defender" score) on top of FR-42's simple counts; cricket ball-by-ball, balls faced, strike rate and bowling economy; player profile page (FR-05); real-time WebSocket push; automatic group draw, auto-generated round-robin fixtures, photo uploads; visual knockout bracket; installable app (web manifest; offline caching only with care, so live scores are never stale) |
| **Won't (this version)** | Full ball-by-ball cricket (v1.12 brings in over-by-over scoring: scoring balls, wickets and End over), player self-registration, inter-college mode, mobile app, notifications (web push needs a service worker, push keys and a background sender) |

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
- **v1.23 (2026-12-30):** fixes from a UX audit (P5-38 to P5-40): layout and readability only, with one rule made exact. BR-37's filled-in minute is left empty past 200, the most an event may carry, and a half running over 30 minutes (or 10 past its set length, if that is later) warns the scorer and shows no time on public pages. Why: a scorer who forgot to end a half had goals refused. It also adds changing a jersey number or captain on a roster (FR-25, BR-05, P5-42): until now a typing mistake meant removing the player and adding them again, which is refused once they are in a match squad.
- **v1.24 (2026-12-30):** football's added time (BR-58, P5-43), asked for by the developer. Why: a goal two minutes into first-half added time and one in the second minute of the second half both read 17', could be listed in the wrong order, and a first half ended late pushed up every second-half minute.
- **v1.22 (2026-12-25):** the restyle planned for week 7 (FR-53, P5-37, ~1 day), chosen by the developer from a page they could try, in navy and orange over green because it matches the badge. The home page drops its boxes counting sports, events and matches: they said little and pushed the live score off a phone's first screen. A poll with a live football match costs one more query (the scorers), whatever the number of matches. No migration.
- **v1.21 (2026-12-24):** the developer's phone test of Scan ID: more cards failed than succeeded, and every first-year card was refused because it says GEN. Adds BR-57; the scanner reads each card until its lines are complete and agree (P5-36). No migration. Accepted risk: a first-year's department is the student's word, so the sports secretary checks it when collecting the team.
- **v1.19 (2026-12-17):** from a video of 11 micro-interactions, five fit Sportec (FR-52, P5-35, ~1.5 days). Left out: skeleton loading (pages arrive built), elastic overscroll (phones do it), floating toolbars and drag-stacking (nothing to select), whole-page rubber overscroll (built on request, then removed: it didn't look good, and phones already have their own) and swipes on scoring screens or deletes (too easy to trigger by accident). The developer asked for hold to confirm on Update score; it stays a tap, as above.
- **v1.18 (2026-12-17):** the developer's rule for Scan ID: a card whose barcode matches its printed Student Id and whose year is 2026-2027 confirms eligibility at once; anything else adds the player for a College Admin to check, with a note why (one new field, so a migration). Sport Admins can scan too. Accepted risk: a year-drop student holds a current card; the sports secretaries check that when they collect teams.
- **v1.17 (2026-12-17):** entering a few hundred real players one by one was the next big job, so the developer asked for a faster way. FR-50 (paste from a spreadsheet, ~1–1.5 days, P5-33) moves in from *Should*; FR-51 (Scan ID, ~2–3 days, P5-34) and BR-56 (only a card of this academic year fills the form; adding by hand stays allowed, the developer's choice) are new. Reading text from photos in a cloud AI service was rejected: it would send students' ID photos and dates of birth to a third party and needs a paid key. Both come before the stat leaderboards (P5-14), since real data entry comes first.
- **v1.16 (2026-12-17):** the meet is in the last week of January 2027, so the developer set a new completion target, **2027-01-15**, and moved the backlog features in ahead of the restyle: score animations first (FR-49, P5-17), then stat leaderboards, fan features and the department page. The 2026-12-20 MVP is built and live.
- **v1.15 (2026-12-15):** after testing on a phone, the developer asked to see how many balls of the over are bowled. A dot ball becomes a Runs ball worth 0 so balls can be counted (BR-45, P5-29). A scorer who sees "6 balls bowled" is less likely to forget End over. Data-only migration: Runs may be 0.
- **v1.14 (2026-12-14):** the developer asked for a page that shows who is scoring what, with the College Admin assigning the sports, and for protection when two people record the same match. Adds FR-47, FR-48, BR-54 and BR-55, about 1–1.5 days, taken from the Dec 18–19 buffer. Names are shown to admins only, never on public pages. Left out: choosing a scorer per match (needs a migration) and showing who merely has a page open (phones would have to keep contacting the server, which uses up Neon's free hours). If time runs short, BR-55 is built first, because it is what prevents a wrong score.
- **v1.13 (2026-12-14):** the match page shows scorers, cards, substitutions, kabaddi points and cricket figures beside the players (FR-41, the developer's request). Display only: no new data, no migration, nothing more for the admins to enter. Volleyball and throwball stay without scorers: naming one on every rally is too slow for a live match.
- **v1.12 (2026-12-05):** live scoring redesigned after the mentor's test (design: `docs/design/live-scoring-redesign.md`): every action on one match page, saved only by Update score; match-day squads; football cards, rolling substitutions and knockout extra time; kabaddi All out; cricket toss, innings, strike and overs; points within sets and best of N. New rules BR-30–BR-53, each marked with the stage that builds it; FR-28a, FR-32, BR-19, BR-22 and BR-23 amended. Paid for by moving FR-42–46 (P5-14, P5-15, P5-16) and P5-17 to the backlog. Cut order if it slips: the bowler over limit, then extra time, then substitutions.
- **v1.11 (2026-12-04):** BR-27 now says how a walkover or disqualification counts in a table: a win and a loss, no score difference. This is what the code already did (tested since P5-09); written down so it can be confirmed with the organiser.
- **v1.10 (2026-12-04):** football adds a **Penalty goal** event (the developer's request): it scores and counts for the top scorer exactly like a goal, so penalty goals can be told apart in the timeline and stats. Free-kick goals are deliberately not split out. Shoot-out kicks are not events: they stay in the match's tiebreak score (BR-29). Cost: one data migration, no scoring code (event effects are data-driven).
  The public footer also credits the developer: "Built by Rizwan Khan" with a LinkedIn link (the GitHub link was removed on 2026-12-09) (no email or phone on the public site, to avoid spam); the console has no footer.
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
