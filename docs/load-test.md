# Load test: match day (NFR-05)

Three runs on 2026-12-18: 300 and then 800 phones on the live site with no matches being
played, then 800 phones on the Preview site while three matches were scored live. From the
second run on, each simulated phone reuses its connection, as a browser does.

**Run:** 2026-12-18, against the live site (https://sportec-mauve.vercel.app), from the
developer's home connection in India, with [`scripts/load_test.py`](../scripts/load_test.py).
Production had no teams or matches yet, so nobody was affected.

## What was simulated

The PRD's own estimate (NFR-05): 300 phones polling every 15 s, about 20 requests/s.

| Phase | Load | Time |
|---|---|---|
| Ramp | 0 to 300 phones | 60 s |
| Hold | 300 phones, each polling the live section every 15 s | 180 s |
| Spike | 60 extra page loads a second (everyone opening the site after a goal) | 30 s |

Each phone opened one public page (Live 60%, Home 25%, Football (Men) 15%), read the
live section's polling URL from it, then asked that URL every 15 s, as HTMX does.
Public GET requests only: no logins, nothing saved.

## Results

6,545 requests in 293 s (22.3 a second on average).

| Kind | Requests | Median | 95th percentile | 99th percentile | Worst | Failed | From the edge cache |
|---|---:|---:|---:|---:|---:|---:|---:|
| Page loads | 300 | 414 ms | 1,349 ms | 20,246 ms | 35,090 ms | 2 | 92% |
| Polls | 4,445 | 392 ms | 1,337 ms | 20,211 ms | 35,210 ms | 39 | 92% |
| Spike page loads | 1,800 | 1,024 ms | 1,898 ms | 20,087 ms | 21,258 ms | 15 | 92% |
| **All** | **6,545** | **477 ms** | **1,390 ms** | **20,198 ms** | **35,210 ms** | **56 (0.86%)** | **92%** |

Status codes: 6,489 × 200, 56 × no answer within 20 s. **No server errors (no 5xx).**

## What it means

- **NFR-05 holds:** at the expected match-day load, 99.1% of requests succeeded, and the
  site never returned an error.
- **The edge cache does its job:** 92% of answers came from Vercel's cache, so only about 1
  request in 12 reached the server and the database.
- **NFR-04 (under 2 s):** 95% of requests finished in 1.4 s or less, including the trip from
  India to Vercel and back, and during the spike 95% in 1.9 s.
- **Open question, the slowest 1%:** 56 requests (0.86%) got no answer within 20 s. The
  server never answered with an error, so these were connections that stalled. The test
  ran every simulated phone from one home connection and one laptop (300 threads, plus up
  to 60 new connections a second in the spike), which can stall connections itself. It
  may also be Vercel's protection slowing one IP address that sends this much traffic,
  something real visitors (each on their own phone) would not meet. Not yet told apart.

## Next checks

1. In Vercel, Observability or Logs for 2026-12-18, the test window: any 5xx or slow
   function runs. None would point at the client side.
2. Re-run from a cloud machine (or split across two networks) to see whether the
   stalled 1% follows the client.

## Second run: 800 phones, reused connections

**Change to the script first:** the first run opened a new secure connection for every
request, which a real phone doesn't do (a browser keeps its connection open). Each simulated
phone now keeps one connection and reuses it; spike visitors still open a new one each.
A repeat poll dropped from about 0.4 s to about 0.1 s.

| Phase | Load | Time |
|---|---|---|
| Ramp | 0 to 800 phones | 120 s |
| Hold | 800 phones polling every 15 s (about 53 requests a second) | 240 s |
| Spike | planned 120 new visitors a second | 30 s |

18,810 requests in 405 s (46.4 a second on average).

| Kind | Requests | Median | 95th percentile | 99th percentile | Worst | Failed | From the edge cache |
|---|---:|---:|---:|---:|---:|---:|---:|
| First page load | 800 | 310 ms | 20,350 ms | 20,430 ms | 20,529 ms | 0 | 95% |
| Polls | 17,050 | **82 ms** | **197 ms** | **239 ms** | 632 ms | 1 | 94% |
| Spike page loads | 960 | 428 ms | 595 ms | 710 ms | 15,467 ms | 0 | 95% |
| **All** | **18,810** | **90 ms** | **402 ms** | 20,268 ms | 20,529 ms | **1 (0.005%)** | **94%** |

Status codes: 18,809 × 200, 1 × no answer. **No server errors.**

### What it means

- **800 phones watching live scores is comfortable:** 17,050 polls, the slowest 1% within
  0.24 s, one failure. That is 2.7 times the PRD's estimate (NFR-05).
- **The stalls from the first run were the test, not the site:** with connections reused,
  failures fell from 0.86% to 0.005%.
- **First page loads, still open:** most took 0.3 s, but over 5% took about 20 s before
  succeeding. Those are new connections being set up (a slow first connection, then a
  retry). It may be the single test laptop, or Vercel's protection slowing one address that
  opens 800 connections, which real visitors (each on their own phone and network) would not
  meet. Same check as before: Vercel's logs for the test window.
- **The spike was smaller than planned:** the laptop started only 960 of the 3,600 planned
  new visitors (about 32 a second, not 120), so the spike figure is a lower bound, not a
  test of 120 a second.
- **Matches being played:** covered by the third run below.

## Third run: 800 phones while three matches are scored (Preview site)

The live site has no matches, and test data must not go on it, so this ran on the Preview
site with its own database (the Neon `preview` branch, reset afterwards).
[`scripts/loadtest_matches.py`](../scripts/loadtest_matches.py) set up three live men's
football group matches (AIDS v COMP, ELEC v EXTC, IT v MCT: 54 test players, in groups
LT1 to LT3 of their own), then scored a goal every 6 to 10 s for 8 minutes through the real
scoring code, while the load test ran with the same settings as the second run. The Preview
site is behind Vercel's login; the test passed with a "Protection Bypass for Automation"
key kept in the tester's own terminal.

18,834 requests in 405 s (46.5 a second on average); about 40 goals scored meanwhile (one every 11 s or so).

| Kind | Requests | Median | 95th percentile | 99th percentile | Worst | Failed | From the edge cache |
|---|---:|---:|---:|---:|---:|---:|---:|
| First page load | 800 | 292 ms | 20,331 ms | 20,406 ms | 21,332 ms | 0 | 94% |
| Polls | 17,074 | **78 ms** | **202 ms** | **270 ms** | 20,008 ms | 1 | 89% |
| Spike page loads | 960 | 392 ms | 550 ms | 666 ms | 15,564 ms | 0 | 96% |
| **All** | **18,834** | **81 ms** | **373 ms** | 20,249 ms | 21,332 ms | **1 (0.005%)** | **89%** |

Status codes: 18,833 × 200, 1 × no answer. **No server errors.**

### What it means

- **Live scoring doesn't slow the site down:** with goals every few seconds, polls stayed
  within 0.27 s for 99%, as fast as with no matches (0.24 s).
- **The cache works as designed under changes:** cache hits fell from 94% to 89%, because
  every goal makes the cached pages stale; the extra requests reached the server and
  database without a single error.
- **First page loads:** the same pattern as on the live site (most in 0.3 s, over 5% about
  20 s while new connections are set up). Seen on both sites, it follows the test
  set-up (one laptop opening 800 connections, or Vercel's per-address protection), not
  the matches. Still to be checked in Vercel's logs.
- **Spike:** again capped by the laptop at about 32 new visitors a second.

## Conclusion

Sportec meets NFR-05 with room to spare: 800 phones, 2.7 times the expected match-day
crowd, with matches being scored, lost one request in 18,834 and never returned a server
error. The one open item is slow first connections from a single test machine.

