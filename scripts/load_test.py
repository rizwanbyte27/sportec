"""
Match-day load test for Sportec's public pages (NFR-05). Standard library only.

Each simulated phone does what a real visitor's browser does: it opens one public
page, reads the live section's polling URL from it (hx-get, with its `since`), then
asks that URL every 15 seconds, as HTMX does. Phones join over a ramp, all stay for
the hold, then a spike adds a burst of fresh page loads (everyone opening the site
after a goal). Only GET requests to public pages: no logins, nothing saved.

It stops itself if more than 5% of requests fail, so it can never hammer the site.

    python scripts/load_test.py https://sportec-mauve.vercel.app --phones 300
    python scripts/load_test.py https://sportec-mauve.vercel.app --phones 5 --hold 30 --spike 0

A Preview site needs VERCEL_AUTOMATION_BYPASS_SECRET set in the environment first.

Prints a summary: response times (median, 95th and 99th percentile), errors, and how
many answers came from Vercel's edge cache (x-vercel-cache: HIT).
"""

import argparse
import html
import http.client
import os
import random
import re
import statistics
import threading
import time
import urllib.parse

PAGES = [("/live/", 0.6), ("/", 0.25), ("/events/football/men/", 0.15)]
POLL_SECONDS = 15
AGENT = "sportec-load-test"
# A Vercel Preview is behind Vercel's login. Its "Protection Bypass for Automation" key, set
# in this environment variable, lets the test through; it is sent, never printed or saved.
BYPASS = os.environ.get("VERCEL_AUTOMATION_BYPASS_SECRET", "")
HX_GET = re.compile(r'hx-get="(/live/fragment/[^"]*)"')


class Results:
    def __init__(self):
        self.lock = threading.Lock()
        self.rows = []  # (kind, status, ms, cache)
        self.failed = 0
        self.stop = threading.Event()

    def add(self, kind, status, ms, cache):
        with self.lock:
            self.rows.append((kind, status, ms, cache))
            self.failed += status == 0 or status >= 400
            if len(self.rows) >= 100 and self.failed / len(self.rows) > 0.05:
                self.stop.set()


class Browser:
    """One phone's connection, kept open and reused (keep-alive), as a real browser does."""

    def __init__(self, base):
        parts = urllib.parse.urlsplit(base)
        self.host, self.tls = parts.netloc, parts.scheme == "https"
        self.conn = None

    def get(self, path):
        for attempt in (1, 2):  # an idle connection the server closed: open a new one once
            if self.conn is None:
                make = http.client.HTTPSConnection if self.tls else http.client.HTTPConnection
                self.conn = make(self.host, timeout=20)
            try:
                headers = {"User-Agent": AGENT}
                if BYPASS:
                    headers["x-vercel-protection-bypass"] = BYPASS
                self.conn.request("GET", path, headers=headers)
                response = self.conn.getresponse()
                return response.status, response.getheader("x-vercel-cache", "-"), response.read()
            except http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError:
                self.conn.close()
                self.conn = None
                if attempt == 2:
                    raise
        raise RuntimeError("unreachable")


def fetch(browser, path, kind, results):
    start = time.perf_counter()
    try:
        status, cache, body = browser.get(path)
    except Exception:  # timeout, connection refused: counted as a failure
        if browser.conn is not None:
            browser.conn.close()
            browser.conn = None
        status, cache, body = 0, "-", b""
    results.add(kind, status, (time.perf_counter() - start) * 1000, cache)
    return body.decode("utf-8", "replace")


def pick_page():
    roll, total = random.random(), 0.0
    for path, share in PAGES:
        total += share
        if roll <= total:
            return path
    return PAGES[0][0]


def phone(base, until, results):
    browser = Browser(base)
    page = fetch(browser, pick_page(), "page", results)
    found = HX_GET.search(page)
    poll = html.unescape(found.group(1)) if found else "/live/fragment/"
    time.sleep(random.uniform(0, POLL_SECONDS))  # phones don't poll in step
    while time.monotonic() < until and not results.stop.is_set():
        fetch(browser, poll, "poll", results)
        time.sleep(POLL_SECONDS)


def spike(base, seconds, per_second, results):
    """New visitors: each opens a fresh connection (no reuse) and loads one page."""
    end = time.monotonic() + seconds

    def visitor():
        fetch(Browser(base), pick_page(), "spike", results)

    while time.monotonic() < end and not results.stop.is_set():
        for _ in range(per_second):
            threading.Thread(target=visitor, daemon=True).start()
        time.sleep(1)


def percentile(values, share):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * share))] if values else 0


def report(results, started):
    rows = results.rows
    seconds = time.monotonic() - started
    print(f"\n{len(rows)} requests in {seconds:.0f} s ({len(rows) / seconds:.1f}/s)")
    if results.stop.is_set():
        print("STOPPED EARLY: more than 5% of requests failed.")
    print(
        f"{'kind':6} {'count':>6} {'median':>8} {'p95':>8} {'p99':>8} "
        f"{'worst':>8} {'fail':>5} {'cache HIT':>10}"
    )
    for kind in ("page", "poll", "spike", "all"):
        part = rows if kind == "all" else [r for r in rows if r[0] == kind]
        if not part:
            continue
        ms = [r[2] for r in part]
        failed = sum(1 for r in part if r[1] == 0 or r[1] >= 400)
        hits = sum(1 for r in part if r[3] == "HIT")
        print(
            f"{kind:6} {len(part):6} {statistics.median(ms):7.0f}ms {percentile(ms, 0.95):7.0f}ms "
            f"{percentile(ms, 0.99):7.0f}ms {max(ms):7.0f}ms {failed:5} {hits / len(part):9.0%}"
        )
    codes = {}
    for r in rows:
        codes[r[1]] = codes.get(r[1], 0) + 1
    print("status codes:", dict(sorted(codes.items())))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("base", help="site root, e.g. https://sportec-mauve.vercel.app")
    parser.add_argument("--phones", type=int, default=300)
    parser.add_argument("--ramp", type=int, default=60, help="seconds to add all phones")
    parser.add_argument("--hold", type=int, default=180, help="seconds all phones stay")
    parser.add_argument("--spike", type=int, default=30, help="seconds of extra page loads")
    parser.add_argument("--spike-rate", type=int, default=60, help="extra page loads per second")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    results, started = Results(), time.monotonic()
    until = started + args.ramp + args.hold + args.spike
    print(
        f"{args.phones} phones over {args.ramp} s, hold {args.hold} s, "
        f"spike {args.spike} s at {args.spike_rate}/s"
    )
    phones = []
    for _ in range(args.phones):
        if results.stop.is_set():
            break
        t = threading.Thread(target=phone, args=(base, until, results), daemon=True)
        t.start()
        phones.append(t)
        time.sleep(args.ramp / max(args.phones, 1))
    time.sleep(max(0, started + args.ramp + args.hold - time.monotonic()))
    if args.spike and not results.stop.is_set():
        spike(base, args.spike, args.spike_rate, results)
    for t in phones:
        t.join(timeout=POLL_SECONDS + 25)
    report(results, started)


if __name__ == "__main__":
    main()
