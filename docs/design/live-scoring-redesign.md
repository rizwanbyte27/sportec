# Live scoring redesign: design for approval

| | |
|---|---|
| **Status** | Assumptions confirmed (2026-12-04); waiting for approval to start P5-18. |
| **Asked by** | Rizwan, after the mentor's test of the live scoring screens |
| **Replaces in the schedule** | P5-15, P5-14, P5-17, P5-16 (all to the backlog; Q1) |
| **Becomes** | PRD v1.12, tracker rows P5-18 … P5-26, decision-log entries |

Reading guide: §1 is what the code does today, §2 the one idea the whole design rests on,
§3 the data model, §4 the business rules, §5 the phone screens, §6 the build plan,
§7 conflicts with what was agreed before, §8 the points still to confirm.

---

## 1. Audit: how it works today

| Area | Today | Problem it causes |
|---|---|---|
| Recording a player event | Every event button (Goal, Raid point, Wicket…) is a **link to a separate picker page** (`console:event_new`); its Record button redirects back. | A1: the admin leaves the scoreboard for every point. |
| One-tap scoring | Cricket Team runs (+1/+2/+3) and Extra, the set sports' **+1/−1**, and the shoot-out / five-raids score change on **one tap** (`results.adjust_score`). Player events already need a Record press. | A2: a stray tap changes a live score. |
| Set sports | Only **sets won** are stored (`home_score`/`away_score`). `adjust_score` has no ceiling and `_settle` only refuses a level score. No points inside a set. | E1: a 3rd set is offered at 2–0, and 3–1 is accepted. |
| Cricket | No toss, no innings, no bowler. Both teams' buttons show at once. A wicket is a stat of the fielding side that adds to the batting side's wickets. A batter's runs are one total typed once (BR-23). | C1–C4. |
| Kabaddi | Raid / Bonus / Tackle point, each ×1–4 on the picker page. No All out. | D1, D3. |
| Football | Goal, Penalty goal, Own goal (+ Assist, Save, Tackle stats). Minute typed by hand, optional. No cards, no substitutions, no clock. | B1–B3, F. |
| Who may score | Anyone on the team's **roster** (BR-19). | A3: no idea who actually played. |
| Settings | Sets, overs and match length are not stored anywhere. | C5, E2, F2. |
| Front-end | HTMX 2.0.11 is already vendored (P5-12, public pages). No Alpine. | — |

## 2. The idea everything rests on: "facts are rows, state is replayed"

Every action an admin takes is saved as **one row** (a goal, a substitution, a point in a set,
the end of an over). Everything else the screen needs is **worked out from those rows** when the
page loads, the same way standings are computed and never stored (ADR 0005):

- who is on the field now = the starters, then each substitution and red card in order;
- who is on strike = the openers, then each run, wicket, swap and end of over in order;
- the points in a set = how many point rows it has;
- whether an innings is over = wickets, overs ended and the target.

**Why this matters for you:** "Undo" becomes *delete the newest row*. Nothing else has to be
"put back", because nothing else was stored. That is what makes undo safe in every sport, and it
is the same reason the existing score cache (`home_score`, recounted by `check_scores`) has never
drifted. A match has at most a few hundred rows, so replaying them on each page load is cheap.

The only stored totals stay the ones we have: `home_score`/`away_score` (goals, points, runs,
**sets won**) and cricket wickets, moved in the same transaction as the row that changes them
(BR-20).

## 3. Data model

```mermaid
erDiagram
    Sport ||--o{ Event : has
    Event ||--o{ Match : has
    Match ||--o{ SquadMember : "match-day squad"
    Match ||--o{ PlayerEvent : timeline
    Match ||--o{ Substitution : "football only"
    Match ||--o{ Innings : "cricket only"
    Innings ||--o{ Over : has
    Over ||--o{ PlayerEvent : "balls in it"
    Match ||--o{ MatchSet : "set sports"
    MatchSet ||--o{ SetPoint : "one row per point"
```

### 3.1 `meet_sport`: how a sport is scored (2 new fields, seeded, read-only in the Django admin)

| Field | Values | Why |
|---|---|---|
| `scoring` | `EVENTS` (football, kabaddi, cricket) · `SET_POINTS` (volleyball, throwball, table tennis, carrom) · `SETS` (tug of war: who won each pull) · `RESULT` (chess) | One clear switch for "which live screen". Replaces guessing from stat types and the hard-coded list in `results.DECIDERS`' comment. Read-only, because the code depends on it. |
| `clock` | `NONE` · `UP` (football: counts up, the referee ends a half) · `DOWN` (kabaddi: counts down, compulsory) | Q16, Q17. |

### 3.2 `meet_event`: settings the College Admin edits in the Django admin

| Field | Type | Database CHECK | Used by |
|---|---|---|---|
| `best_of` | small int, null | NULL or 1, 3, 5, 7 | set sports; default 3 (Q34) |
| `set_target` | small int, null | NULL or 1–99 | a **hint** only ("to 15"), Q12 |
| `overs_per_innings` | small int, null | NULL or 1–50 | cricket |
| `max_overs_per_bowler` | small int, null | NULL, or 1 – `overs_per_innings` | cricket, Q31 (empty = no limit) |
| `half_minutes` | small int, null | NULL or 1–60 | kabaddi countdown (**required to start**, Q9); football minute numbering (see §8) |

The database CHECKs give the ranges. "This field belongs to this sport" (e.g. no overs on
volleyball) needs the Sport row, which a CHECK can't read, so it lives in `Event.clean()`, which
the Django admin always runs. That covers the "Django admin bypasses services" gap (P7-02) for
these fields.

### 3.3 `competition_match`: new fields

| Field | Why |
|---|---|
| `best_of`, `overs_per_innings`, `max_overs_per_bowler`, `half_minutes` | **A copy of the event's settings, taken when the match starts** (Q36). A later change in the admin only affects matches that haven't started. CHECKs as on Event. |
| `toss_winner` (FK Team, null), `toss_choice` (`BAT`/`BOWL`, blank) | C2. CHECK: both or neither; the winner is one of the two teams. |
| `clock_period` | `NOT_STARTED`, `FIRST_HALF`, `BREAK`, `SECOND_HALF`, `ET_FIRST`, `ET_BREAK`, `ET_SECOND`, `FULL_TIME` |
| `clock_running_since` (datetime, null) | Set while the clock runs; NULL when paused or in a break. |
| `clock_banked_seconds` (int) | Seconds already played in this period before the last pause. |

**The clock on serverless (F3).** No server ever "runs" a timer. The time played in the current
period is `banked + (now − running_since)`, computed whenever someone asks. Pause adds the running
part to `banked` and clears `running_since`; Resume sets `running_since = now`. The page gets both
values and ~20 lines of plain JavaScript tick the display. Close the page, switch phones, the
answer is the same, because it comes from two stored values and the current time.

### 3.4 New tables

| Table | Fields | Constraints and notes |
|---|---|---|
| **`SquadMember`** (A3, Q7: the match-day squad) | `match`, `team`, `player`, `is_starter` | UNIQUE (match, player). The player must be on that team's roster (service). Starters = the event's `squad_min` (players on the field: football 9, kabaddi 7, cricket 11/7, volleyball 6, throwball 7, tug of war 8). |
| **`Substitution`** (B3) | `match`, `team`, `player_off`, `player_on`, `minute`, `created_by`, `created_at`, `request_key` | Both players in that team's squad; CHECK off ≠ on. Rolling, re-entry allowed (Q10). Who is on the field is **replayed** from starters + substitutions + red cards. |
| **`Innings`** (C1) | `match`, `number` (1, 2), `batting_team`, `opener_striker`, `opener_non_striker` | UNIQUE (match, number). Whether it is over is **computed** (all out, overs, target), not stored. The super over is not an innings (Q32). |
| **`Over`** (C4) | `innings`, `number`, `bowler`, `ended_at` (null while being bowled) | UNIQUE (innings, number). The bowler is from the fielding team's squad. |
| **`MatchSet`** (E) | `match`, `number`, `winner` (FK Team, null while being played) | UNIQUE (match, number). |
| **`SetPoint`** (Q33) | `match_set`, `team`, `created_by`, `created_at` | One row per rally point. Points = a count; undo = delete the newest. Index (match_set, team). |

### 3.5 Changes to `PlayerEvent` and the seeded event types

- `PlayerEvent.over` (FK Over, null): the over a cricket entry was bowled in, so the bowler is known (C4).
- `PlayerEvent.incoming_batter` (FK Player, null): on a wicket, who comes in (replay of the crease).
- `PlayerEvent.out_batter_end`: on a wicket, `STRIKER` or `NON_STRIKER` (a run out can be either).

Event types (data migration, like `meet.0006`):

| Sport | Type | Effect | Player |
|---|---|---|---|
| Football | **Yellow card**, **Red card** | none | required, on the field |
| Kabaddi | **All out** | +2 to the team recorded for | none (team event) |
| Kabaddi | Raid 1–4, **Bonus 1**, **Tackle 1–2** (value ranges changed, Q22) | as now | raider required; tackler optional (Q23) |
| Cricket | **Runs** (bat, value 1–6) | +value | the striker |
| Cricket | **Wide**, **No-ball**, **Bye**, **Leg-bye** (Q29: placeholders until you decide) | +value | none |
| Cricket | **Wicket**: now recorded **for the batting side** (the batter out), +1 own wickets | | the batter out |
| Cricket | **Swap strike** | none | none |

Removed: Four, Six, Team runs, Extra, Batter's runs (Runs covers 4 and 6 as values). Production
has 0 matches, so nothing references them. The migration **refuses to run** if any event still
uses them, so no data can be lost silently.

## 4. Business rules (new numbers continue after BR-29)

**All sports**
- **BR-30 Prepare, then Update score (A2).** Picking a player, a value or an option only fills the panel. The score changes only on **Update score**. *Exception (Q13):* a rally point in a set sport is one tap, with a big Undo.
- **BR-31 Undo.** The top button undoes the newest entry of any kind (an event, a substitution, a set point, the end of a set or an over). Older events can be deleted from the timeline, with the limits in BR-37 and BR-44.
- **BR-32 Match-day squad (A3).** In team events, Start match is refused until both squads are saved with exactly the event's number of starters. Bench players are optional. Singles and doubles fill the squad from the roster automatically. Only squad players can appear in events.
- **BR-33 Not sure (Q15).** A scoring event may still be saved as "not sure who"; the score is never held up by a missing name. Exceptions where the name is the point: raid points, cards, cricket runs (the striker is known).
- **BR-34 Settings are copied at Start (Q36).** A change to `best_of`, overs, the bowler limit or half length in the admin only affects matches not yet started.
- **BR-35 Roster removal.** A player in the squad of a live or completed match can't be removed from the roster (their events would lose their meaning). Same "delete the match first" idea as BR-11.

**Clock (football, kabaddi)**
- **BR-36** Start → (Pause / Resume) → End half → **Break** (shows only "Break", no timer, Q18) → Start second half → Full time. Kabaddi counts down from `half_minutes` and **can't start without it** (Q9). At 0:00 it shows "Time up"; the raid in progress can still be recorded, then End half (§8, item 1). Football counts up with no limit; added time shows as "20+3'" and never blocks anything (Q16, Q17, Q19).
- **BR-37** An event's minute fills in from the clock and continues across halves (a goal 5 minutes into the second half of 20-minute halves is 25'). The admin can edit it before Update score (Q20). In a correction after the match, the minute is typed.

**Football**
- **BR-38 On the field.** Only a player on the field at that moment can score or get a card. A substitution is one off and one on, both from the squad; re-entry is unlimited (Q10).
- **BR-39 Cards.** A second yellow is a sending-off. The player leaves the field and can't come back, and the team plays a player short. No ban for the next match (Q12, Q13). Undoing the second yellow undoes the sending-off, because it is replayed, not stored.
- **BR-40 Extra time (Q16).** Group matches never get extra time; added time is just the clock running on. A **knockout** level at full time: the admin picks **Extra time** (two halves, counted up until the referee's whistle, no length setting) or **Penalties**. Still level after extra time: penalties. Shoot-out kicks stay a score only (Q14).
- **BR-41** Deleting a substitution is refused if either player has a later event or substitution (later history would no longer add up). Undoing it as the newest entry always works.

**Kabaddi**
- **BR-42 All out.** +2 to the team that put the whole opposing side out, recorded as a team event. The raid point and tackle point panels have a tick "caused an all out", so the points and the +2 are saved together by one Update score (Q21).

**Cricket**
- **BR-43 Toss (C2).** Start match needs the toss (winner, bat or bowl). That decides who bats first.
- **BR-44 One innings at a time (C1).** Only the batting team's batters can score; only the fielding team's players can bowl. The second innings opens after the first is over, when the admin picks the openers and the first bowler.
- **BR-45 Overs (C5, Q26 option b).** Only scoring balls and wickets are entered. **End over** asks for the next bowler; it refuses a bowler who has reached `max_overs_per_bowler`. Bowling two overs in a row is not checked (Q31).
- **BR-46 Strike (Q27).** It swaps by itself on 1 and 3 (runs, byes, leg-byes) and at the end of each over. A Swap strike button corrects it. After a wicket the admin says who is out (striker or non-striker) and who comes in.
- **BR-47 The innings is over (Q28)** at all out (starters − 1 wickets: 10 or 6), when its overs are finished, or when the chasing side passes the target. Then its controls close.
- **BR-48 Bowler figures.** Every wicket counts for the bowler of that over, run outs included (Q2: known limitation). Byes and leg-byes are not charged to the bowler; wides and no-balls are (§8, item 4).
- **BR-49** Batters' runs are the sum of their Runs entries. BR-23 (one typed total) is removed.

**Set sports (E1–E3)**
- **BR-50** A set's points are single taps. **End set** gives the set to the side with more points; a level set is refused. The target is only a hint (Q12). Tug of war has no points: End set asks who won the pull.
- **BR-51** When a side has (N + 1) / 2 sets, no new set can start and only Finish is offered. Finish is refused before that (BR-07 stays).
- **BR-52 Corrections.** A completed match's sets are corrected set by set. The result must still be one side with exactly (N + 1) / 2 sets and no set after the decider. The winner is worked out again (`_settle`), and the "winner already plays in the next round" rule still applies.

**Corrections in general**
- **BR-53** A completed match is corrected with the same panels (FR-33); the result is settled again. A completed match's squad can't change. A **walkover** has no events, squads, sets or innings.

## 5. Phone screens (375 px, one page per match)

Every match screen has the same four blocks, top to bottom:

1. **Scoreboard:** score, clock (timed sports), and the big **↶ Undo: <last entry>** button.
2. **Squads**, folded once the match starts (`<details>`).
3. **Action panels.** Each button opens inline (`<details name="panel">`: opening one closes the others, with no JavaScript). Inside: choices as big radio tiles (≥ 44 px), the minute (prefilled), and **Update score**. After saving, the page reloads at the same spot (`#scoreboard`); on an error, the same panel re-opens with the message.
4. **Timeline,** newest first, with Delete on older lines.

**A1 decision (Q4):** plain `<details>` + redirect back, no new dependency. HTMX partial updates (already in the repo) can come later as polish.

| Sport | Before Start | Live panels |
|---|---|---|
| **Football** | Tick 9 starters + bench per team → Start | Clock buttons · **Goal** (player on field · kind: goal / penalty / own goal · minute) · **Card** (player · yellow/red) · **Substitution** (off · on · minute) · More stats · at knockout full time with a level score: **Extra time / Penalties** |
| **Kabaddi** | Squads → Start (needs half length) | Countdown clock · **Raid point** (raider · 1 2 3 4 · ☐ all out) · **Bonus point** (raider) · **Tackle point** (tackler optional · 1 2 · ☐ all out) · **All out** (on its own) |
| **Cricket** | Squads → **Toss** (winner · bat/bowl) → openers + first bowler → Start | Header "COMP 45/3 (4.0 ov) · target 61". Only the batting side shows: striker ★ and non-striker with runs · **Runs** (1 2 3 4 6 for the striker) · **Extras** (wide · no-ball · bye · leg-bye, value) · **Wicket** (who is out · incoming batter) · **Swap strike** · **End over** (next bowler) · bowling card |
| **Volleyball, throwball, table tennis, carrom** | Squads (team events) → Start | "Set 2 · to 15" with two huge **+1 COMP / +1 EXTC** tiles (one tap, BR-30's exception) · **End set** · past sets "15–10, 8–15" · Finish appears only once decided |
| **Tug of war** | Squads → Start | **Pull 1 won by: COMP / EXTC** → Update · Finish once decided |
| **Chess** | — | Unchanged, apart from BR-30 (pick the result, then Update) |

**Public pages (P5-13)** keep working from the same data and gain small additions: set scores
"2–1 (15–10, 8–15, 15–12)", cricket "45/3 (4.0)", and the football minute.

## 6. Build plan (one PR each; agreed order, Q3; cut from the bottom, Q15)

Build days: Dec 5–13 (9 days). Sprint 4 hardening Dec 14–17 stays. Estimate ≈ 9 days, **no buffer**.

| # | Stage | Main effects | Tests (examples) | Est. | Migration |
|---|---|---|---|---|---|
| P5-18 | **Shared panels + Undo** for today's event types; the picker page goes; team runs and shoot-out scores need Update | console templates, views | one POST per Update; a double tap is still once (request_key); undo of every kind | 1 d | no |
| P5-19 | **Set sports**: `best_of` + copy at Start, MatchSet, SetPoint, End set, Finish rules, set correction | meet, competition, console | the 3rd set refused at 2–0; level set refused; best of 5 needs 3; admin edit after Start ignored; correction keeps (N+1)/2 | 1.5 d | yes |
| P5-20 | **Match-day squads** | competition, console, roster removal rule | Start refused without squads; non-roster player refused; events only for squad players | 1 d | yes |
| P5-21 | **Cricket**: toss, innings, Runs/extras/wicket, strike replay, End over + bowler, innings end, scorecard; event types replaced | competition, console, public match section | strike after 1/3/end of over; all out at 10 and 6; overs end; target passed; undo across End over; old types refuse if used | 2.5 d | yes |
| P5-22 | **Clock + kabaddi**: periods, pause, break, countdown, minute fill; All out; value ranges | competition, console, tiny JS | elapsed after pause; kabaddi can't start without half length; all out + raid in one Update | 1 d | yes |
| P5-23 | **Football cards** | competition, console | second yellow sends off; a sent-off player can't score or come back | 0.5 d | data |
| P5-24 | Football **extra time** (cut 2nd; built 2026-12-09) | results `_settle`, clock periods | group never; knockout level → ET or penalties | 0.5 d | no |
| P5-25 | Football and kabaddi **substitutions with re-entry** (cut 3rd; kabaddi added 2026-12-08) | competition, console | off player can't score; re-entry works; 9 on field kept; BR-41 | 1 d | yes |
| P5-26 | **Bowler over limit** (cut 1st; built 2026-12-08) | meet, cricket picker | bowler at the limit refused | 0.25 d | yes |

Each stage: ruff, the full pytest suite, `makemigrations --check`, the CSS build, a 375 px browser
check on `[::1]:8002` with the QA users, then your Neon migration (docs/runbooks/production-migration.md) for stages with migrations.
PRD v1.12 and the tracker rows go in with P5-18.

## 7. Conflicts with what was agreed before

| Agreed before | Change | Where it gets written |
|---|---|---|
| PRD "Won't: ball-by-ball cricket" | Over-by-over scoring comes in (Q2, Q26 b). Full ball-by-ball stays Won't. | PRD v1.12 |
| PRD v1.7 / BR-29 "no sport uses extra time" | Football knockouts get extra time (BR-40). | PRD v1.12 |
| FR-28a one-tap +1/−1 | Replaced by BR-30 (and the rally-point exception). | PRD, API_SPEC |
| FR-32 picker page | Replaced by inline panels; route `event_new` removed. | API_SPEC |
| BR-19 roster players may score | Now squad players, and in football only those on the field. | PRD |
| BR-22 kabaddi values 1–4 for all | Raid 1–4, bonus 1, tackle 1–2. | PRD |
| BR-23 one Runs entry per batter | Removed (BR-49). | PRD, DATABASE |
| Agreed order P5-15 → P5-14 → P5-17 → P5-16 | All four to the backlog (Q1). | Tracker, decision log |
| ADR 0003 (HTMX + Alpine) | No new dependency; ~20 lines of plain JS for the clock. | Decision log |
| P7-02 (Django admin bypasses services) | The new tables are **not registered** in the Django admin, so they can only change through the services. | P7-02 note |
| P5-10 roster lock, P5-09 standings | No conflict. Tables still read the final score; set sports' score difference is still **sets**. | — |
| ADR 0005 (computed, not stored) | Followed and extended (§2). | DATABASE |

## 8. Assumptions confirmed by Rizwan (2026-12-04)

1. **Kabaddi at 0:00:** the clock stops at "Time up", the raid in progress can still be recorded, then End half.
2. **Set sports with points:** volleyball, throwball, table tennis and carrom; tug of war records only who won each pull.
3. **Football `half_minutes`:** used only to number the second half from 21'. If empty, the second half carries on from the first half's actual length.
4. **Bowler figures:** byes and leg-byes not charged to the bowler; wides and no-balls charged (final once the extras are decided, Q29).
5. **A team short of players:** recorded as a walkover (BR-27). Starters must equal the number on the field (BR-32).
6. **Bonus point needs the raider**, like a raid point.

Still open (decided later, do not block the build): the extras list (Q29), Table Tennis best of N (Q34, editable in the Django admin), the mentor's view on cricket option (b) (Q26).
