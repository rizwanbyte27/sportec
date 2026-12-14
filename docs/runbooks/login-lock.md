# Runbook: an admin is locked out of signing in (P7-01, P7-03)

The login page says **"Too many sign-in attempts. Try again in a few minutes."**

## Why

Five wrong passwords for one email, or 20 from one network address, within 15 minutes.
While that lasts, even the right password is refused. Everyone on the college Wi-Fi shares
one address, so one person's 20 wrong tries stop everybody there from signing in. Admins
who are **already signed in are not affected**: a sign-in lasts 14 days.

## Before a match day

Every admin signs in on the phone they will score with, **the day before**. Then a lock
can't stop anyone.

## Getting someone back in

1. **Change network:** if everyone on the Wi-Fi is locked, sign in over mobile data.
2. **Wait:** the lock lifts 15 minutes after the wrong tries stop.
3. **Unlock now:** a signed-in College Admin opens `/django-admin/` → **Accounts → Login
   failures**, searches for the email (or the address), ticks the rows → **Delete
   selected**. The person can sign in at once.

If the same email is locked again and again, someone else is trying it. The lock is doing
its job: check that the password is strong, and use step 1 or 3 when needed.
