# Security review (P7-03)

> **Status, 2026-12-14:** findings 1 to 10 and the header part of 11 are fixed and live (pull
> request 55). The rest of 11, and 12 to 14, are accepted in the tracker's decision log. The
> line numbers below are from before the fixes.

**Date:** 2026-12-14. **Code reviewed:** `main` at `33df4be` (PR #54).
**Reviewer:** an independent session that did not write the code.

## Result in short

- **No High findings.** Nobody without a password can change or read anything private.
- **4 Medium:** two ways around the login limit, harmless-looking requests that flood the
  error tracker, and anyone being able to lock an admin out.
- **10 Low:** small gaps and extra protection worth knowing about.
- Permissions, script injection, SQL injection, CSRF and public-page privacy all held up.

## How it was tested

Everything was attacked on the laptop, with throwaway tests and a separate test database.
The live site only got plain GET requests to public pages, to read its response headers.

| Area | What was done |
|---|---|
| Permissions | All console routes called with GET and POST as a visitor and as another event's Sport Admin, comparing the database before and after. All 39 service functions that take `actor` called directly with the wrong admin, a disabled College Admin and nobody (116 calls). |
| Object ids | A Chess Sport Admin sent Football's team, player, group, roster and match ids to their own Chess pages (23 requests). |
| Login | Look-alike emails, 20 guesses at the same moment with the real password hasher, odd input, open redirects, session and cookie behaviour. |
| Script injection | `<script>` and attribute-breaking text in every text field, then 149 pages read back; the riskiest ones also opened in a real browser. |
| Odd input | About 4,100 requests with broken numbers, NUL characters, huge values and SQL fragments. |
| Races | Six copies of the same request sent at the same moment to ten actions. |
| Privacy and caching | Every type of public page searched for roll numbers, emails and admin names; signed-in and anonymous copies compared byte for byte. |
| Production setup | Settings, live headers, workflows, branch rules, and all installed packages checked against the OSV vulnerability database. |

## Findings

### Medium

#### 1. The per-email login limit can be sidestepped

- **Where:** `apps/accounts/throttle.py:26` (`normalise_email`)
- **How:** Django's login form converts look-alike Unicode letters to ordinary ones (NFKC)
  before finding the account. The limiter only trims and lower-cases. So the same email
  typed with one full-width letter is the same account to the login but a new one to the
  limiter. Reproduced: with the account locked, a look-alike spelling and the right
  password signed in.
- **Impact:** the "5 wrong passwords per email" rule does nothing against someone who
  knows this. One address still gets 20 guesses per 15 minutes (reproduced: 20 on one
  account), and many addresses get no limit at all (60 of 60 got through). A strong
  password still protects the account.
- **Fix:** normalise the email exactly as the login form and database lookup do (NFKC,
  trimmed, case folded) before counting.

#### 2. Guesses sent at the same moment are not limited

- **Where:** `apps/accounts/views.py:34` (check) and `:47` (record)
- **How:** the limiter looks at the count, then the slow password check runs, and only
  then is the failure saved. Requests arriving together all see "0 failures".
  Reproduced: 20 at once, all 20 reached the password check instead of 5.
- **Impact:** the limit becomes "5, or as many as you can send at once". Vercel runs
  requests in parallel, so this is easier there than on a laptop. It also beats the
  20-per-address limit.
- **Fix:** save the attempt **before** checking the password, then count including it. A
  success clears the rows. However many arrive together, at most 5 pass. No migration.

#### 3. Anyone can cause server errors at will, which can blind the error tracker

- **Where, without a login:** `apps/web/views.py:65` (`?event=` on the live fragment),
  `apps/accounts/throttle.py:45` (a NUL character in the email) and `:53` (an email longer
  than 254 characters)
- **Where, signed in only:** `apps/console/views_competition.py:158, 654, 812, 848, 1112,
  1121, 1133, 1150, 1195`; `apps/console/views.py:361` (roster search);
  `apps/console/forms.py:163` (a corrected score of 99999)
- **How:** `"²".isdigit()` is true in Python but `int("²")` fails, and numbers over 4,300
  digits fail too. Each gives a 500 instead of a 404 or a message.
- **Impact:** no data is exposed or changed. But each 500 becomes a Sentry event, and the
  free plan holds 5,000 a month. A simple loop could use them up, so real errors during
  the meet would go unseen.
- **Fix:** one small helper that accepts only ordinary digits of a sensible length, used in
  every place above; refuse NUL and over-long emails as a wrong login; a maximum on the
  score fields.

#### 4. Anyone who knows an admin's email can keep them locked out

- **Where:** `apps/accounts/throttle.py:19` (`EMAIL_LIMIT`), and the per-address limit
- **How:** five wrong passwords for an email lock it for 15 minutes, even for the right
  password, and this can be repeated. On the college Wi-Fi, 20 wrong tries by one student
  lock **every** admin on that network out of signing in.
- **Impact:** a real nuisance on a match morning. Admins who are already signed in are not
  affected (sessions last 14 days).
- **Fix:** this is the price of any limit, so don't remove it. Add a way out: let a
  signed-in College Admin see and delete failed logins in the Django admin, and put "sign
  in on your phone the day before" in the runbook.

### Low

| # | Where | What happens | Proposed fix |
|---|---|---|---|
| 5 | `config/monitoring.py:18`; `apps/meet/services.py:183, 220` | Two admins adding the same player or department at the same moment: the second gets a 500. PostgreSQL's error text includes the value, so **a student's roll number reaches Sentry**, against our own rule. Reproduced. | Turn the clash into the normal "already exists" message, as `create_team` does, and strip the `DETAIL:` line from database errors before they are sent. |
| 6 | `apps/meet/admin.py:185` | In the Django admin, a College Admin can change the department or gender of a player who is already on a roster. The console refuses this (BR-02, BR-03). | Apply the same check in the admin. |
| 7 | `apps/accounts/admin.py:32`; `apps/meet/models.py:661` | Deleting a user blanks who made a late roster change, though that record is meant to be permanent (BR-16). Reproduced with the bulk "Delete selected". | No deleting users in the admin; untick "active" instead, as the help text already says. |
| 8 | `apps/accounts/views.py:51` | A Sport Admin who opens `/django-admin/` bounces between two pages until the browser gives up. No access is gained. | Show the normal "not allowed" page. |
| 9 | `apps/competition/results.py:187` | A double tap on Update score counts twice in Chess and in penalty or five-raid scores: those forms have no one-time key, unlike the others. Reproduced: 2 instead of 1. Reliability rather than security. | Send the score the form was showing and refuse a stale one. No migration. |
| 10 | All `/console/` pages | No `Cache-Control` of their own, so Vercel labels the response `public, max-age=0, must-revalidate`. The edge doesn't store it, but pages with roll numbers should say so themselves. Pressing Back after logging out showed the login page, not the data. | `Cache-Control: private, no-store` on the console. |
| 11 | `config/settings/prod.py` | No Content-Security-Policy. Nothing needs it today (no injection found); it is a second lock. A full policy means rewriting eight inline confirm handlers, one inline script and the HTMX polling filter. | Add the safe half now (`base-uri`, `object-src`, `form-action`, `frame-ancestors`). Accept the rest for after the meet. |
| 12 | `templates/base.html:19-21` | Fonts come from Google, so every visitor's IP address reaches Google. | Accept for now, or host the same font files ourselves later; the look stays the same. |
| 13 | `config/views.py:11`; any public URL with a made-up query string | `/health/` and uncached addresses wake the database. One request every few minutes could use up Neon's free 100 hours a month. | Accept. Removing `/health/` wouldn't help, as other pages do the same. Watch Neon's usage page in the meet month. |
| 14 | `.github/workflows/*.yml` | GitHub's own actions and the `postgres:18` image are pinned by version, not by exact fingerprint. The backup job hands that image the read-only database address. | Accept: they come from GitHub and the official PostgreSQL image, and the role can't write. |

**Not worth fixing:** a one-time key from another event's record returns that record's
description (`apps/competition/events.py:219`). It needs a random 122-bit key that is never shown to
anyone else.

## The `<script>` check, field by field

All stayed plain text on public, console and Django admin pages.

| Who fills it in | Fields |
|---|---|
| Visitor | Login email (normal and locked page), `next`, every filter and search in the address |
| Any admin | Player name; player and roster searches; match venue (new and edit); group name; reason for a late roster change |
| College Admin | Department name; meet name, venue, rules, prizes, contacts; admin's name; sport name and score label; event type label |
| Refused outright | Roll number, department code and email accept no `<` or `>` |

In a real browser, a venue and a player name built to escape their quotes ran nothing: not
on the live page, after an HTMX refresh, on the match page, or in the "Delete …?" pop-up.

## Checked and found sound

- **Permissions:** every other-event request was refused and changed nothing; ids from
  another event never worked; disabled admins are refused everywhere. A Sport Admin can't
  be made staff (the database refuses) or open any Django admin page.
- **Sessions:** new session at login, cookie is HttpOnly, Secure and SameSite=Lax; changing
  a password signs out other devices; disabling an account ends its session; logout is
  POST only.
- **Open redirects:** eight tricky `next` values, none left the site.
- **CSRF:** login and console posts without a token get 403, HTMX ones too.
- **SQL injection:** only Django's query builder; SQL fragments did nothing.
- **Public privacy:** no roll number, email or admin name on any public page.
- **Caching:** public pages are identical for signed-in and anonymous visitors, set no
  cookie and never read the session, so nothing personal can be cached. Error pages aren't
  shared.
- **Races:** nine of ten actions stayed correct under six simultaneous requests (the
  tenth is finding 9; two gave the 500 in finding 5 but still saved only one row).
- **Newest code (PR #53):** `marks.py`, `match_context` and `_mark.html` only read data,
  escape every name and show no private field.
- **Django admin matches:** can't be added, edited or deleted in bulk.
- **Production:** `check --deploy` is clean; HTTPS, HSTS, nosniff, frame and referrer
  headers are live; debug is off.
- **Supply chain:** no known vulnerability in any installed package; `htmx.min.js` matches
  the official 2.0.11 file. Fork pull requests get no secrets, workflow tokens are
  read-only, and `main` requires a pull request with both checks passing.

## Not checked

- **Vercel, Neon and Sentry settings**, which need the owner's login: the real
  `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`, and whether previews share
  production's `DJANGO_SECRET_KEY`. Preview links, whose database is a copy of real student
  data, do need a Vercel sign-in (the developer confirmed the setting on 2026-12-14).
- **That Vercel replaces a faked client-address header.** Its documentation says so; trying
  it would have been an attack on the live site.
- **How strong the admins' passwords are**, and two-step sign-in on GitHub, Vercel and Neon.
- **Heavy traffic.** That is a load test, not part of this review.
