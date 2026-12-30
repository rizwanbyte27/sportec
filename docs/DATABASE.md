# Sportec — Database Design

| | |
|---|---|
| **Status** | **Approved** (2026-12-02) |
| **Phase** | 3 — Database & API design |
| **Based on** | [PRD v1.3](PRD.md), [Architecture](ARCHITECTURE.md) |
| **DBMS** | PostgreSQL (Neon) |

---

## 1. Entities

| Entity | Django app | What one row means |
|---|---|---|
| `User` | accounts | An admin login (College Admin or Sport Admin) |
| `EventAssignment` | accounts | "This Sport Admin manages this event" |
| `LoginFailure` | accounts | One failed login, counted by email and IP for the rate limit (P7-01) |
| `Sport` | meet | One of the 9 sports, with its scoring rules |
| `Department` | meet | A college department, e.g. Computer |
| `Event` | meet | A sport × gender competition, e.g. Cricket (Women) |
| `Team` | meet | One department's entry in one event |
| `Player` | meet | A student |
| `RosterEntry` | meet | "This player plays for this team" |
| `MeetInfo` | meet | Single row: public meet details + championship points (winner / runner-up by category) |
| `Group` | competition | A pool in an event's group stage, e.g. Group A |
| `Match` | competition | A fixture between two teams, with live/final score |
| `StatType` | meet | A kind of player event for one sport, e.g. Football "Goal" (scoring) or "Tackle" (not scoring) |
| `PlayerEvent` | competition | "This player did this, in this match, at this minute/over", e.g. a goal or a six |

**Not stored (computed — [ADR 0005](adr/0005-derived-standings.md)):** group tables, event placements, championship leaderboard, **player medals and the Mr./Ms. Sportec leaderboards**, **player stat leaderboards** (top scorer etc.).

### Score vs player events (BR-20)

For **Football, Kabaddi and Cricket**, `match.home_score` / `away_score` (and cricket's `*_wickets`) are a **deliberately cached total** of the match's `PlayerEvent` effects. Each stat type declares its effect (field, amount, which side); an event's effect is `effect_amount × value` on that field. Every insert or delete of an event with an effect updates the cached columns in the same transaction (`F()` expression, row lock on the match). The cache exists so the live poll reads a few integers instead of summing events on every request. A test (and a management command for production checks) asserts cache = recount. Volleyball sets and Chess/Carrom/Tug of War results are still edited directly.

| Example event | Type's effect | value | Change |
|---|---|---|---|
| Goal for COMP | SCORE +1, own side | 1 | COMP score +1 |
| Own goal by a MECH player | SCORE +1, **opponent** side | 1 | COMP score +1 |
| Six by Zaid (AIDS) | SCORE +6, own side | 1 | AIDS runs +6 |
| Wicket by Karan (CIVIL, bowling) | WICKETS +1, **opponent** side | 1 | AIDS wickets +1 |
| Team runs, AIDS | SCORE +1, own side | 2 | AIDS runs +2 |
| Raid ×3 by Priya (COMP) | SCORE +1, own side | 3 | COMP score +3 |
| Tackle (football), Runs entry 38 | none | 1 / 38 | no change |

### How medals are derived (BR-14, BR-15)

```text
completed event ──► winner and runner-up entries          [championship.py, already needed]
                      │
                      ▼
roster entries of those teams ──► one medal per player per event
                      │
                      ▼
group by player, split by gender ──► count gold/silver/total + events played
                      │
                      ▼
sort: total ↓, gold ↓, silver ↓, events played ↓  ──► Mr. Sportec / Ms. Sportec
```

`events played` = number of roster entries the player has. No new table is needed; the only cost is one query over `rosterentry` joined to the placed teams.

## 2. ER diagram

```mermaid
erDiagram
    USER ||--o{ EVENT_ASSIGNMENT : "is assigned"
    EVENT ||--o{ EVENT_ASSIGNMENT : "managed via"
    SPORT ||--|{ EVENT : "has (men/women)"
    EVENT ||--o{ TEAM : "has entries"
    DEPARTMENT ||--o{ TEAM : "fields"
    DEPARTMENT ||--o{ PLAYER : "enrols"
    TEAM ||--o{ ROSTER_ENTRY : "lists"
    PLAYER ||--o{ ROSTER_ENTRY : "plays in"
    EVENT ||--o{ ROSTER_ENTRY : "scopes (denormalised)"
    EVENT ||--o{ GROUP : "has pools"
    GROUP ||--o{ GROUP_ENTRY : "contains"
    TEAM ||--o| GROUP_ENTRY : "placed in"
    EVENT ||--o{ MATCH : "has fixtures"
    GROUP |o--o{ MATCH : "group-stage matches"
    TEAM ||--o{ MATCH : "home team"
    TEAM ||--o{ MATCH : "away team"
    TEAM |o--o{ MATCH : "winner"
    USER |o--o{ MATCH : "last updated by"
    USER |o--o{ ROSTER_ENTRY : "added by"
    SPORT ||--o{ STAT_TYPE : "defines"
    MATCH ||--o{ PLAYER_EVENT : "has"
    STAT_TYPE ||--o{ PLAYER_EVENT : "kind"
    PLAYER |o--o{ PLAYER_EVENT : "did"
    TEAM ||--o{ PLAYER_EVENT : "for team"
    USER |o--o{ PLAYER_EVENT : "entered by"

    STAT_TYPE {
        bigint id PK
        bigint sport_id FK
        varchar code "GOAL, OWN_GOAL, SAVE, SIX, RAID_POINT..."
        varchar label
        varchar effect_field "NONE | SCORE | WICKETS"
        smallint effect_amount "0, 1, 4, 6"
        varchar effect_side "OWN | OPPONENT"
        varchar player_rule "REQUIRED | OPTIONAL | NONE"
        smallint value_min
        smallint value_max
        smallint display_order
    }
    PLAYER_EVENT {
        bigint id PK
        bigint match_id FK
        bigint stat_type_id FK
        bigint team_id FK "player's team"
        bigint player_id FK "nullable (see player_rule)"
        smallint value "1; kabaddi 1-4; team runs 1-3; batter runs"
        smallint minute "nullable"
        smallint added_minute "0; the 2 of 15+2"
        smallint over_number "nullable, cricket"
        bigint created_by_id FK "nullable"
        timestamptz created_at
    }

    USER {
        bigint id PK
        varchar email UK
        varchar full_name
        varchar role "COLLEGE_ADMIN | SPORT_ADMIN"
        varchar password "hashed"
        bool is_active
        bool is_staff
    }
    EVENT_ASSIGNMENT {
        bigint id PK
        bigint user_id FK
        bigint event_id FK
    }
    SPORT {
        bigint id PK
        varchar code UK "football, cricket, ..."
        varchar name
        varchar category "OUTDOOR | INDOOR"
        varchar score_label "Goals, Points, Sets, Runs"
        bool allows_draw
        smallint win_points
        smallint draw_points
        smallint loss_points
        bool uses_wickets
        smallint display_order
    }
    DEPARTMENT {
        bigint id PK
        varchar name UK
        varchar short_code UK "COMP, MECH"
    }
    EVENT {
        bigint id PK
        bigint sport_id FK
        varchar gender "M | F"
        varchar discipline "blank, Singles, Doubles"
        varchar entry_kind "TEAM | SINGLES | DOUBLES"
        varchar format "GROUPS_KNOCKOUT | LEAGUE | KNOCKOUT"
        smallint squad_min
        smallint squad_max
        smallint max_entries_per_department
        bool is_active
        smallint qualifiers_per_group "1 | 2"
    }
    TEAM {
        bigint id PK
        bigint event_id FK
        bigint department_id FK
        smallint entry_number "1..event limit"
        bigint group_id FK "nullable"
    }
    PLAYER {
        bigint id PK
        varchar roll_number UK
        varchar full_name
        bigint department_id FK
        varchar gender "M | F"
        varchar year "FE | SE | TE | BE"
        bool eligibility_confirmed
        bigint eligibility_confirmed_by_id FK "nullable"
        timestamptz eligibility_confirmed_at "nullable"
    }
    ROSTER_ENTRY {
        bigint id PK
        bigint team_id FK
        bigint player_id FK
        bigint event_id FK "copy of team.event_id"
        smallint jersey_number "nullable"
        bool is_captain
        bigint added_by_id FK "nullable"
        timestamptz added_at
    }
    GROUP {
        bigint id PK
        bigint event_id FK
        varchar name "A, B, C"
    }
    MATCH {
        bigint id PK
        bigint event_id FK
        varchar stage "GROUP | LEAGUE | R16 | QF | SF | FINAL"
        bigint group_id FK "nullable"
        bigint home_team_id FK
        bigint away_team_id FK
        timestamptz scheduled_at "nullable"
        varchar venue
        varchar status "SCHEDULED | LIVE | COMPLETED"
        smallint home_score
        smallint away_score
        smallint home_wickets "nullable, cricket"
        smallint away_wickets "nullable, cricket"
        smallint home_tiebreak "nullable, decider score"
        smallint away_tiebreak "nullable, decider score"
        bigint winner_id FK "nullable"
        bigint updated_by_id FK "nullable"
        timestamptz updated_at
        timestamptz created_at
    }
    MEET_INFO {
        bigint id PK
        varchar name
        date start_date
        date end_date
        varchar venue
        text rules
        text prizes
        text contacts
        smallint outdoor_winner_points
        smallint outdoor_runner_up_points
        smallint indoor_winner_points
        smallint indoor_runner_up_points
    }
```

## 3. Tables, keys and constraints

Every table has a surrogate `id BIGINT` primary key (Django default). Natural keys (roll number, email, sport code) are enforced as `UNIQUE` instead of being primary keys, because they can change (a typo in a roll number must be fixable without rewriting foreign keys).

### accounts_user
| Column | Type | Constraints |
|---|---|---|
| email | varchar(254) | NOT NULL, UNIQUE (case-insensitive: unique index on `LOWER(email)`) |
| full_name | varchar(120) | NOT NULL |
| role | varchar(20) | NOT NULL, CHECK in (`COLLEGE_ADMIN`, `SPORT_ADMIN`) |
| password, last_login, is_active, is_staff, is_superuser | Django defaults | |

### accounts_eventassignment
| Column | Constraints |
|---|---|
| user_id | FK → user, ON DELETE CASCADE |
| event_id | FK → event, ON DELETE CASCADE |
| — | UNIQUE (user_id, event_id) |

### accounts_loginfailure (P7-01)
| Column | Constraints |
|---|---|
| email | varchar(254), may be blank; lower-cased; need not be a real account (no FK, so guessing unknown emails is counted too) |
| ip | varchar(64); Vercel's client-IP header in production, else the connection address |
| created_at | timestamptz, indexed |

Rows older than a day are deleted whenever a new failure is saved; a successful login deletes that email's rows.

### meet_sport
| Column | Constraints |
|---|---|
| code | UNIQUE |
| category | CHECK in (`OUTDOOR`, `INDOOR`) |
| win_points, draw_points, loss_points | NOT NULL, CHECK ≥ 0; CHECK (win ≥ draw ≥ loss) |
| — | CHECK (allows_draw OR draw_points = 0) |
| scoring | CHECK in (`EVENTS`, `SET_POINTS`, `SETS`, `RESULT`) (P5-19): which live screen the sport gets; seeded, read-only in the Django admin |
| clock | CHECK in (`NONE`, `UP`, `DOWN`) (P5-22): football counts up, kabaddi counts down; seeded, read-only |

Seeded by a **data migration** with the 9 sports and PRD BR-08 defaults; there is no "add sport" screen (the sport list is fixed by the PRD).

### meet_department
`name` UNIQUE, `short_code` UNIQUE.

### meet_event
| Column | Constraints |
|---|---|
| sport_id | FK → sport, ON DELETE PROTECT |
| gender | CHECK in (`M`, `F`) |
| discipline | blank, or e.g. `Singles` / `Doubles` when a sport has several |
| entry_kind | CHECK in (`TEAM`, `SINGLES`, `DOUBLES`) |
| format | CHECK in (`GROUPS_KNOCKOUT`, `LEAGUE`, `KNOCKOUT`) |
| squad_min, squad_max | CHECK: SINGLES 1/1, DOUBLES 2/2, TEAM min ≥ 2 and max ≥ min (BR-24) |
| max_entries_per_department | CHECK ≥ 1, and = 1 for TEAM events (BR-01) |
| qualifiers_per_group | CHECK in (1, 2), default 2 |
| best_of | nullable; CHECK NULL or in (1, 3, 5, 7) (P5-19, BR-51); required for set sports and empty for the others (`Event.clean`, which the Django admin runs); seeded 3 |
| set_target | nullable; CHECK NULL or 1–99; a hint only ("to 15"), set sports with points |
| overs_per_innings | nullable; CHECK NULL or 1–50 (P5-21); cricket only (`Event.clean`); never seeded: a cricket match can't start until it is set |
| max_overs_per_bowler | nullable = no limit; CHECK NULL or 1–50 (P5-26, BR-45); cricket only, at most the overs per innings, and enough for the players on the field to bowl an innings (`Event.clean`) |
| half_minutes | nullable; CHECK NULL or 1–60 (P5-22); sports with a clock only; never seeded: kabaddi can't start until it is set, football uses it to number second-half minutes and to begin added time (BR-58) |
| — | **UNIQUE (sport_id, gender, discipline)** |

Seeded by a data migration (18 rows, `is_active = true`) with rulebook squad sizes and formats; the College Admin can edit them or deactivate events not being held.

### meet_team
| Column | Constraints |
|---|---|
| event_id | FK → event, ON DELETE PROTECT |
| department_id | FK → department, ON DELETE PROTECT |
| entry_number | CHECK ≥ 1; 1 for team events, 1..`event.max_entries_per_department` for singles/doubles (rules, P5-03) |
| — | **UNIQUE (event_id, department_id, entry_number)** → BR-01 backstop |

Display label is derived: `COMP` in team events, `COMP 2` when a department has several entries.

*Implementation note (P5-03):* group membership is **not** a column on the team. `meet` must not depend on `competition` (ARCHITECTURE §3), so Sprint 3 adds `competition_groupentry (group_id, team_id UNIQUE)` instead of `team.group_id`.

### meet_player
| Column | Constraints |
|---|---|
| roll_number | **UNIQUE** → BR-13; stored in capitals (CHECK `^[A-Z0-9/-]{3,20}$`), so case-only duplicates are impossible |
| eligibility_confirmed, _by, _at | BR-25; CHECK (NOT confirmed OR confirmed_at IS NOT NULL); confirmed via `services.confirm_eligibility()` |
| department_id | FK → department, ON DELETE PROTECT |
| gender | CHECK in (`M`, `F`) |
| year | CHECK in (`FE`, `SE`, `TE`, `BE`) |

### meet_rosterentry
| Column | Constraints |
|---|---|
| team_id | FK → team, ON DELETE CASCADE |
| player_id | FK → player, ON DELETE PROTECT |
| event_id | FK → event; must equal `team.event_id` (set by the service, never by user input) |
| jersey_number | nullable, CHECK 0–999 |
| added_by_id | FK → user, nullable, ON DELETE SET NULL (who added the player) |
| added_at | timestamptz, NOT NULL |
| — | **UNIQUE (event_id, player_id)** → BR-04 |
| — | **UNIQUE (team_id, jersey_number)** → BR-05 (NULLs allowed to repeat) |
| — | **Partial UNIQUE (team_id) WHERE is_captain** → one captain per team |

**Roster lock (BR-16):** "locked" is not a stored flag. A roster is locked when its event is completed: its `FINAL` is completed, or its league table has a settled winner and runner-up (`competition.standings.event_is_completed`, the same rule as placements). `meet` can't import `competition`, so `meet.rules` asks through a hook that `competition` registers at startup (`CompetitionConfig.ready`); without it nothing locks. The roster service refuses changes on a locked roster unless the user is a College Admin, who must give a reason; each override is written to `meet_rosteroverride`, not the application log (Vercel keeps runtime logs only briefly, and a removal leaves no roster row behind).

### meet_rosteroverride (P5-10)
`team_id` FK → team (PROTECT); `player_id` FK → player (PROTECT: a player named in a recorded change is kept); `action` CHECK in (`ADDED`, `REMOVED`); `reason` varchar(200), CHECK not empty; `made_by_id` FK → user (SET NULL); `made_at`. Read-only in the Django admin, where a completed event's roster inline is read-only too, so every late change goes through the console and is recorded.

> **Deliberate denormalisation.** `event_id` is a copy of `team.event_id`, which breaks third normal form. We accept it because it lets PostgreSQL enforce BR-04 ("one team per player per event") with a plain `UNIQUE` constraint. Without the copy, the rule could only be checked in Python, where two simultaneous requests could both pass the check (a race condition).

### competition_group
`event_id` FK → event (CASCADE); `name` varchar(10); **UNIQUE (event_id, name)**.

### competition_groupentry
`group_id` FK → group (CASCADE); `team_id` FK → team (CASCADE); **UNIQUE (team_id)**: a team is in at most one group. That the team's event equals the group's event is checked in `competition.services` (two tables). A separate table, not `team.group_id`, so the `meet` app never depends on `competition`.

### competition_tabledecider (P5-09)
`team_id` FK → team (CASCADE), **UNIQUE**; `rank_in_tie` smallint, CHECK ≥ 1 (1 = placed highest among the level entries); `recorded_by_id` FK → user (SET NULL); `recorded_at`. The one standings fact that exists nowhere else: who won a decider between entries level on points and score difference (BR-28). The table uses it only while those entries are still level, so a correction that separates them makes it harmless, with nothing to clean up. A separate table, not a column on `meet_team` (dependency direction) or `competition_groupentry` (a league has no groups).

### competition_match
| Column | Constraints |
|---|---|
| event_id | FK → event, ON DELETE PROTECT |
| group_id | FK → group, nullable, ON DELETE PROTECT |
| home_team_id, away_team_id | FK → team, ON DELETE PROTECT |
| winner_id | FK → team, nullable, ON DELETE PROTECT |
| updated_by_id | FK → user, nullable, ON DELETE SET NULL |
| stage | CHECK in (`GROUP`, `LEAGUE`, `R16`, `QF`, `SF`, `FINAL`) |
| result_type | CHECK in (`PLAYED`, `WALKOVER`, `DISQUALIFIED`), default `PLAYED` (BR-27) |
| decided_by | blank, or `PENALTIES`, `FIVE_RAIDS`, `SUPER_OVER`, `ARMAGEDDON` (BR-29; which sport uses which: `competition/results.py` `DECIDERS`) |
| status | CHECK in (`SCHEDULED`, `LIVE`, `COMPLETED`), default `SCHEDULED` |
| scores | NOT NULL default 0, CHECK ≥ 0; wickets 0–10 when not null; tiebreak (penalty shoot-out or five raids) ≥ 0 when not null, both sides or neither |
| — | CHECK (home_team_id <> away_team_id) → BR-06 |
| — | CHECK ((stage = 'GROUP') = (group_id IS NOT NULL)) → group matches belong to a group, knockouts don't |
| — | CHECK (status <> 'COMPLETED' OR stage = 'GROUP' OR winner_id IS NOT NULL) → BR-07 knockout needs a winner |
| — | CHECK (winner_id IS NULL OR winner_id IN (home_team_id, away_team_id)) |
| best_of | nullable; CHECK NULL or in (1, 3, 5, 7); the event's value **copied when a set match starts** (BR-34), so a later admin change doesn't touch it |
| toss_winner_id, toss_choice | cricket (P5-21, BR-43): both or neither (CHECK); the winner is one of the two teams (CHECK); choice `BAT` / `BOWL` |
| overs_per_innings | nullable, CHECK 1–50; copied from the event at Start |
| max_overs_per_bowler | nullable = no limit, CHECK 1–50; copied from the event at Start (P5-26, BR-34); End over refuses a bowler who has started that many overs in the innings |
| clock_period, clock_running_since, clock_banked_seconds, clock_first_half_seconds, half_minutes | P5-22 (BR-36): the clock as facts, never a running timer. Time played in the period = banked + (now − running_since); CHECK the period is a known one, and the clock runs only in a half. `half_minutes` is copied at Start. **P5-24 (BR-40):** extra time adds periods `ET_FIRST`, `ET_BREAK`, `ET_SECOND`, `ET_END` (CHECK widened) and `clock_normal_seconds` (both halves, saved when extra time starts) and `clock_et_first_seconds` (saved when its second half starts), so minutes run on and "Back to" restores the time played |

Rules that span several rows (both teams in the same event and same group; draw allowed for this sport; winner consistent with the score) are enforced in `competition.services` — PostgreSQL `CHECK` constraints can only see one row.

### meet_meetinfo
Single row (enforced with a `CHECK (id = 1)`), edited by the College Admin. Championship points (BR-09): outdoor winner 5 / runner-up 3, indoor winner 3 / runner-up 1; CHECK winner ≥ runner-up in each category.

### meet_stattype
| Column | Constraints |
|---|---|
| sport_id | FK → sport, ON DELETE PROTECT |
| code | varchar(20); **UNIQUE (sport_id, code)** |
| effect_field | CHECK in (`NONE`, `SCORE`, `WICKETS`) |
| effect_amount | CHECK 0–6; CHECK ((effect_field = 'NONE') = (effect_amount = 0)) |
| effect_side | CHECK in (`OWN`, `OPPONENT`) |
| player_rule | CHECK in (`REQUIRED`, `OPTIONAL`, `NONE`) |
| value_min, value_max | CHECK (0 ≤ value_min ≤ value_max ≤ 999) |

Seeded by the same data migration as the sports (BR-18):

| Sport | Code | Effect | Player | Value |
|---|---|---|---|---|
| Football | GOAL | SCORE +1, own | optional | 1 |
| | PENALTY_GOAL (v1.10, migration `meet.0006`) | SCORE +1, own | optional | 1 |
| | OWN_GOAL | SCORE +1, **opponent** | optional | 1 |
| | ASSIST, SAVE, TACKLE | none | required | 1 |
| Cricket | FOUR | SCORE +4, own | optional | 1 |
| | SIX | SCORE +6, own | optional | 1 |
| | WICKET (bowler) | WICKETS +1, **opponent** | optional | 1 |
| | TEAM_RUNS | SCORE +1, own | none | 1–3 |
| | EXTRA | SCORE +1, own | none | 1 |
| | RUNS (batter's innings) | none | required | 0–999 |
| Kabaddi | RAID_POINT, BONUS_POINT, TACKLE_POINT | SCORE +1, own | optional | 1–4 (multiplier) |
| Volleyball | SPIKE, ACE, BLOCK | none | required | 1 |
| Throwball | POINT | none | required | 1 |

### competition_matchset (P5-19)
One set (game, board or pull) of a set sport's match.

| Column | Constraints |
|---|---|
| match_id | FK → match, ON DELETE CASCADE |
| number | CHECK 1–7; **UNIQUE (match_id, number)** |
| winner_id | FK → team, nullable (while being played), ON DELETE PROTECT |
| ended_at | nullable |
| — | CHECK (winner_id IS NULL) = (ended_at IS NULL): a set has a winner exactly when it has ended |

The match's `home_score` / `away_score` count the sets each side has won, moved in the same transaction as End set (`competition/sets.py`). A new set is opened only while nobody has won (best_of + 1) / 2 (BR-51).

### competition_setpoint (P5-19)
One rally point. A set's points are a count of these, so Undo deletes the newest.

| Column | Constraints |
|---|---|
| match_set_id | FK → matchset, ON DELETE CASCADE |
| team_id | FK → team, ON DELETE PROTECT (one of the match's two teams: service) |
| request_key | UUID, nullable, UNIQUE: a double tap counts once |
| created_by_id | FK → user, nullable, ON DELETE SET NULL |
| — | INDEX (match_set_id, team_id): the per-team count |

### competition_squadmember (P5-20)
A roster player picked for one match: a starter or on the bench (BR-32).

| Column | Constraints |
|---|---|
| match_id | FK → match, ON DELETE CASCADE (a match is deleted only before it starts) |
| roster_entry_id | FK → rosterentry, **ON DELETE PROTECT**: a player in a squad can't leave the roster (BR-35); the team is `roster_entry.team` |
| is_starter | starter or bench |
| — | **UNIQUE (match_id, roster_entry_id)** |

Start needs both squads of a team event with exactly `event.squad_min` starters (`competition/squads.py`); singles and doubles take their roster at Start. Player events need a squad player; a match live or finished before P5-20 has no squad and uses the roster.

### competition_substitution (P5-25)
One player off and one on, at a minute, in football or kabaddi (BR-38). Who is on the field is replayed from the starters and these rows; nothing else is stored.

| Column | Constraints |
|---|---|
| match_id | FK → match, ON DELETE CASCADE |
| team_id | FK → team, ON DELETE PROTECT |
| player_off_id, player_on_id | FK → rosterentry, **ON DELETE PROTECT**; **CHECK player_off ≠ player_on** |
| minute | required, **CHECK 0–200** |
| added_minute | default 0, **CHECK 0–60** (P5-43, BR-58) |
| request_key | UUID, nullable, UNIQUE (a double tap counts once) |
| created_by_id, created_at | who and when; ordering (match, minute, added_minute, created_at, id) |

`competition/subs.py` checks the rest: the player going off is on the field at the minute, the one coming on is a squad player off it and not sent off, and the minute doesn't rewrite later history. BR-41 (delete only with nothing later for either player) is also there.

### competition_innings (P5-21)
One side's innings. Who is on strike, the runs and whether it is over are replayed from its overs and balls (`competition/cricket.py`), never stored.

| Column | Constraints |
|---|---|
| match_id | FK → match, ON DELETE CASCADE |
| number | CHECK in (1, 2); **UNIQUE (match_id, number)** |
| batting_team_id | FK → team, PROTECT |
| opener_striker_id, opener_non_striker_id | FK → rosterentry, PROTECT; CHECK they differ |

### competition_over (P5-21)
| Column | Constraints |
|---|---|
| innings_id | FK → innings, ON DELETE CASCADE |
| number | CHECK 1–50; **UNIQUE (innings_id, number)** |
| bowler_id | FK → rosterentry, PROTECT |
| ended_at | nullable; partial **UNIQUE (innings_id) WHERE ended_at IS NULL**: one over bowled at a time |

### competition_playerevent
| Column | Constraints |
|---|---|
| match_id | FK → match, ON DELETE CASCADE (a match can only be deleted while SCHEDULED, when it has no events) |
| stat_type_id | FK → stattype, ON DELETE PROTECT |
| team_id | FK → team, ON DELETE PROTECT; must be the match's home or away team (service) |
| player_id | FK → player, nullable, ON DELETE PROTECT; on `team`'s roster (service, BR-19) |
| value | NOT NULL default 1, CHECK 0–999; within the type's `value_min`–`value_max` (service) |
| minute | nullable, CHECK 0–200 |
| added_minute | default 0 (also in the database, so code from before it can insert); CHECK 0, or up to 60 with a minute (P5-43, BR-58) |
| over_number | nullable, CHECK 0–50 |
| created_by_id | FK → user, nullable, ON DELETE SET NULL |
| created_at | NOT NULL |
| request_key | UUID, nullable, **UNIQUE**: one per rendered form, so a double tap or resubmit records once (P5-11b) |
| over_id | FK → over, nullable, ON DELETE RESTRICT (P5-21, P7-05): the over a cricket ball was in, so its bowler is known |
| linked_to_id | FK → playerevent (self), nullable, ON DELETE CASCADE (P5-22): an event saved with another by the same Update score (kabaddi's All out with its raid; P5-23's assist with its goal); one Undo removes both, and `events.delete_event` reverses both effects |
| out_end, incoming_batter_id | on a cricket wicket: `STRIKER` / `NON_STRIKER`, and the roster entry who came in (FK → rosterentry, PROTECT; empty on the last wicket) |

*(P5-21 removed `is_runs` and its partial UNIQUE: BR-23's one runs total per batter became BR-49, runs as the sum of each ball's Runs.)*

*Implemented in P5-11a* (`apps/competition/events.py`): recording or deleting an event moves the match's cached score in the same transaction, with the match row locked. Events change only while the match is LIVE, or as a correction once COMPLETED (a scoring correction re-settles the result; one that levels a knockout reopens the match). A walkover or disqualification has no score, so its events are frozen. `python manage.py check_scores` lists any event-scored match whose stored score differs from a recount (changes nothing; exits with an error).

BR-23 ("one Runs entry per batter per match") is a **partial unique index**: `UNIQUE (match_id, player_id) WHERE stat_type is RUNS`. Because a partial index can't reference another table, the RUNS rows are marked with a denormalised boolean `is_runs` on `playerevent` (copied from the stat type by the service), and the index is `UNIQUE (match_id, player_id) WHERE is_runs`.

Rules the database can't see (one row only) live in `competition.services.record_player_event()`: stat type belongs to the match's sport; team is in the match; player present/absent as the type's `player_rule` says, and on that team's roster; value within the type's range; match LIVE, or a correction by an admin of that event (BR-21); then apply `effect_amount × value` to `effect_field` on the own or opposing side, in the same transaction (BR-20).

## 4. Where each business rule is enforced

| Rule | Service check | Database constraint |
|---|---|---|
| BR-01 one team per department per event | ✔ friendly error | UNIQUE (event, department) |
| BR-02 player's own department | ✔ | — (cross-table) |
| BR-03 gender matches event | ✔ | — (cross-table) |
| BR-04 one team per player per event | ✔ friendly error | UNIQUE (event, player) on roster |
| BR-05 unique jersey in team | ✔ friendly error | UNIQUE (team, jersey) |
| BR-06 two different teams, same event | ✔ | CHECK home ≠ away |
| BR-07 draws / knockout winner / penalties | ✔ (needs sport rules) | CHECK knockout completed ⇒ winner |
| BR-08 per-sport points & tie-breakers | `standings.py` `build_table` (computed) | sport points CHECK ≥ 0 |
| BR-09 winner/runner-up points by category | `standings.py` `rank_championship` (computed) | CHECK winner ≥ runner-up |
| BR-10 corrections recompute | by design (ADR 0005) | — |
| BR-11 only top N per group advance | ✔ every knockout fixture, once the event has groups; a later correction or decider can't push out an entry already drawn | CHECK qualifiers in (1, 2) |
| BR-12 (removed: no 3rd place) | — | — |
| BR-13 unique roll number | ✔ friendly error | UNIQUE (roll_number) |
| BR-14 medals from placements | `awards.py` (computed) | — |
| BR-15 Mr./Ms. Sportec ranking | `awards.py` (computed) | — |
| BR-16 roster lock | ✔ roster service: Sport Admin 403; College Admin override with a reason, recorded in `meet_rosteroverride` | override: CHECK action, CHECK reason not empty |
| BR-17 player created once, reused | Player pool + roster picker | UNIQUE (roll_number); UNIQUE (event, player) |
| BR-24 squad size | `rules.check_roster_entry` (team row locked in `services.add_player`) | Event squad CHECKs |
| BR-25 eligibility before joining a roster | `rules.check_roster_entry` | CHECK eligibility dated |
| BR-18 event types per sport | seeded list; type's sport = match's sport (service) | UNIQUE (sport, code) |
| BR-19 player on a roster in the match | ✔ | — (cross-table) |
| BR-20 score/wickets = sum of event effects (Football, Kabaddi, Cricket) | ✔ one transaction + recount test | score CHECK ≥ 0; stat type effect CHECKs |
| BR-21 events while LIVE / corrections | ✔ | — |
| BR-22 stat leaderboards (sum of `value`) | `stats.py` (computed) | value CHECK 0–999 |
| BR-28 table decider for level entries | ✔ only the entries level on a qualifying line, once the table is played out | `competition_tabledecider` UNIQUE (team), CHECK rank ≥ 1 |
| BR-23 one Runs entry per batter per match | ✔ friendly error | partial UNIQUE (match, player) WHERE is_runs |
| FR-12 Sport Admin scope | `can_manage_event()` | — |

**Two layers on purpose:** the service gives a clear message ("Mechanical can't field two teams in Cricket (Women)"); the constraint guarantees the rule even if a service has a bug or two requests race.

## 5. Delete behaviour

| Deleting… | Effect | Why |
|---|---|---|
| A department with teams/players | **Blocked** (PROTECT) | Would silently erase results |
| A team with matches | **Blocked** | Results are history |
| A team without matches | Its roster entries go too (CASCADE) | Roster has no meaning without the team |
| A player on a roster | **Blocked**; remove from rosters first | Prevents accidental data loss |
| An admin user | Assignments go; matches and player events keep `updated_by` / `created_by = NULL` | Results must survive staff changes |
| A player with player events | **Blocked** | Their goals and sixes are part of match history |
| A roster entry in a substitution | **Blocked** (PROTECT); the service also keeps them in the match squad | The substitution is match history |
| An over with balls | **Blocked** on its own (RESTRICT); goes with its match when the match is deleted (P7-05) | A ball needs its bowler; clearing a test match must be possible |

## 6. Indexes

PostgreSQL indexes primary keys and `UNIQUE` constraints automatically. Django adds an index on every foreign key. Additional indexes, each tied to a real query:

| Index | Serves |
|---|---|
| `match (status, updated_at)` | Live poll: "live matches changed since T" (FR-09) |
| `match (event_id, stage)` | Event page: group fixtures vs knockout rounds |
| `match (scheduled_at)` | Home page: upcoming matches |
| `player (full_name)` with `varchar_pattern_ops` | Admin player search by name prefix |
| `playerevent (match_id, created_at)` | Match timeline, newest first, and the live poll |
| `playerevent (stat_type_id, player_id)` | Stat leaderboards: count events of a type per player |
| `loginfailure (email, created_at)`, `loginfailure (ip, created_at)` | Login rate limit: failures for this email / IP in the last 15 minutes (P7-01) |

The medal query uses `rosterentry (team_id)` and `rosterentry (player_id)`, which already exist as foreign-key indexes.

No other indexes until a measured slow query justifies one (Phase 8).

## 7. Scoring model (per sport)

One generic score pair covers most sports; nullable columns handle the exceptions.

| Sport | `home_score` / `away_score` mean | Extra columns |
|---|---|---|
| Football | Goals | `*_tiebreak` holds a penalty shoot-out (kabaddi: five raids each) |
| Kabaddi | Points | — |
| Volleyball, Throwball, Table Tennis, Carrom | **Sets won** (P5-19) | `competition_matchset` + `competition_setpoint` hold each set's points |
| Tug of War | **Pulls won** (P5-19) | `competition_matchset` (a winner per pull, no points) |
| Cricket | Runs | `*_wickets` |
| Chess | Points (1–0 for a win) | — |

The `Sport.score_label` drives the UI wording ("Goals", "Sets", "Runs").

**Known MVP limitation:** cricket doesn't store overs yet (P5-21). *(The set sports' points inside a set, once a limitation here, are stored since P5-19.)* Both can be added later as nullable columns without breaking existing data.

## 8. Migrations plan

| # | Migration | Type |
|---|---|---|
| 1 | `accounts.0001_initial` — custom User (must exist before the first `migrate`) | Schema |
| 2 | `meet.0001_initial` — sport, department, event, team, player, roster, meet info | Schema |
| 3 | `meet.0002_seed_sports_events` — 9 sports with default rules, their stat types (BR-18), 18 events (rulebook squad sizes and formats), the 8 departments, the MeetInfo row | Data |
| 4 | `accounts.0002_eventassignment` — after `meet` exists | Schema |
| 5 | `competition.0001_initial` — group, match | Schema |
| 6 | `competition.0002_playerevent` — player events (stat types are in `meet.0001` / seeded in `meet.0002`) | Schema |
| … | (later migrations are listed in each PR) | |
| P5-19 | `meet.0007_sport_scoring_event_sets` — `Sport.scoring`, `Event.best_of` / `set_target`, then a data step: each sport's scoring and best of 3 for set sports | Schema + data |
| P5-19 | `competition.0006_match_sets` — `Match.best_of`, `competition_matchset` (one open set per match), `competition_setpoint` | Schema |
| P5-20 | `competition.0007_squad` — `competition_squadmember` | Schema |
| P5-21a | `meet.0008_event_overs` — `Event.overs_per_innings` | Schema |
| P5-22 | `meet.0009_sport_clock_event_half` — `Sport.clock` (seeded), `Event.half_minutes` | Schema + data |
| P5-23 | `meet.0010_football_cards` — football Yellow card and Red card types (no score effect, player named); display order. Data only, additions only | Data |
| P5-22 | `competition.0009_clock_and_links` — the match clock fields, `PlayerEvent.linked_to`; kabaddi rules (raid and bonus name the raider, bonus 1, tackle 1–2) and the All out type. **Adds only**: nothing removed or renamed | Schema + data |
| P5-24 | `competition.0012_extra_time` — two nullable clock columns; the clock-period CHECK dropped and re-added with `ET_END` (wider; nothing removed) | Schema |
| P5-26 | `meet.0011_event_max_overs_per_bowler`, `competition.0011_match_max_overs_per_bowler` — one nullable column and its CHECK each. **Adds only** | Schema |
| P5-25 | `competition.0010_substitutions` — `competition_substitution`. **Adds only** | Schema |
| P5-43 | `competition.0015_added_time` — `added_minute` on `playerevent` and `substitution`, one CHECK each. **Adds only** | Schema |
| P7-05 | `competition.0014_delete_match_with_balls` — the delete rule on `PlayerEvent.over`. **No SQL**: Django enforces it, the tables don't change | State only |
| P5-21a | `competition.0008_cricket` — the toss and overs on `match`, `competition_innings`, `competition_over`, the ball fields on `playerevent`, `is_runs` removed; then a data step replacing the old cricket types (it **refuses to run** if any cricket event exists) | Schema + data |

Rules: migrations are committed to Git, never edited after they're applied to a shared database, and run as an explicit deploy step (ADR 0008).

## 9. Normalisation summary

(Third exception added in v1.4: `playerevent.is_runs`, a copy of the stat type's code, so PostgreSQL can enforce BR-23 with a partial unique index.)

The schema is in **third normal form**, with two deliberate exceptions:

1. `rosterentry.event_id` — duplicated so the database can enforce BR-04 (§3).
2. `match.event_id` — derivable from the teams, but stored so that the event page and the permission check (`can_manage_event(user, match.event)`) need no join, and so the database can index `(event_id, stage)`.

Both copies are written only by services, never from user input, and are covered by tests that assert they match.
