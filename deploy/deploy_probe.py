#!/usr/bin/env python3
"""The deploy probe: keep asking every public surface while a deploy runs, count what fails.

    python3 deploy/deploy_probe.py --stop-file /tmp/stop --summary /tmp/probe.md \\
        --surface /=https://sikstack.com/=200 --surface "/api read=https://sikstack.com/api/search?q=x=401" ...

Run in the background by `.github/workflows/deploy-production.yml` through the whole deploy step:
it sends `--rate` requests a second in all, round-robin over the surfaces, until the stop file
appears (or `--duration` seconds pass, or SIGTERM), then waits for the requests in flight and
reports per surface.

Each surface is `NAME=URL=STATUS`: the status that surface's own service gives a signed-out GET
(several as `200,308`). The URL may hold `=`; the status is what follows the last one. A request
**fails** unless it gets exactly that status: no HTTP answer (refused, reset, timed out, TLS
error), a 5xx (the edge's 502/504, Cloudflare's 52x), and any other status too, since it means
someone else answered: another service's 404 or 405 where the edge routed the path wrong,
Cloudflare's 403 or 429, a redirect (never followed) where the surface serves. The `/api` read's
401 and `/mcp`'s 406 to a bare GET are those surfaces' own answers, so they are written as such.
Each request opens a new connection, as the edge does to its upstreams.

Exit 0 when nothing failed and every surface was asked at least once, 1 otherwise. The summary
(`--summary`, Markdown, for `$GITHUB_STEP_SUMMARY`) and stdout carry the counts; each failure is
printed as it happens. Standard library only.
"""

from __future__ import annotations

import argparse
import itertools
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

USER_AGENT = "sikstack-deploy-probe/1"
SLOW_S = 1.0


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a 3xx is an answer: never follow it
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


@dataclass
class Tally:
    sent: int = 0
    failed: int = 0
    slow: int = 0
    max_s: float = 0.0
    statuses: dict[str, int] = field(default_factory=dict)


def ask(url: str, timeout: float, expected: frozenset[int]) -> tuple[str, bool]:
    """One request. Returns (what came back, whether it failed: anything but an expected status)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            response.read(64 * 1024)
            status = response.status
    except urllib.error.HTTPError as exc:
        status = exc.code
    except Exception as exc:  # noqa: BLE001 - no HTTP answer at all
        return type(exc).__name__, True
    return str(status), status not in expected


@dataclass(frozen=True)
class Surface:
    name: str
    url: str
    expected: frozenset[int]


def parse_surface(text: str) -> Surface:
    """`NAME=URL=STATUS[,STATUS...]`; the name ends at the first `=`, the statuses follow the last."""
    usage = f"surface must be NAME=http(s)://...=STATUS[,STATUS...]: {text!r}"
    name, sep, rest = text.partition("=")
    url, sep2, codes = rest.rpartition("=")
    if not sep or not sep2 or not name or not url.startswith(("http://", "https://")):
        raise argparse.ArgumentTypeError(usage)
    try:
        expected = frozenset(int(c) for c in codes.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError(usage) from None
    if not all(100 <= c <= 599 for c in expected):
        raise argparse.ArgumentTypeError(usage)
    return Surface(name, url, expected)


def summary_markdown(tallies: dict[str, Tally], surfaces: dict[str, Surface], elapsed: float, rate: float) -> str:
    lines = [
        "### Deploy probe",
        "",
        f"{sum(t.sent for t in tallies.values())} requests over {elapsed:.0f} s at {rate:g}/s in all. "
        "A request fails unless it gets the surface's own status (Expected): no HTTP answer, a 5xx, "
        "and any other status count.",
        "",
        "| Surface | URL | Expected | Sent | Failed | Over 1 s | Slowest | Answers |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, t in tallies.items():
        answers = ", ".join(f"{k}×{v}" for k, v in sorted(t.statuses.items()))
        surface = surfaces[name]
        expected = ", ".join(str(c) for c in sorted(surface.expected))
        lines.append(
            f"| `{name}` | {surface.url} | {expected} | {t.sent} | **{t.failed}** | {t.slow} | {t.max_s:.2f} s "
            f"| {answers} |"
        )
    failed = sum(t.failed for t in tallies.values())
    unasked = [n for n, t in tallies.items() if t.sent == 0]
    lines.append("")
    if failed or unasked:
        verdict = f"**FAILED**: {failed} failed request(s)"
        if unasked:
            verdict += f"; never asked: {', '.join(unasked)}"
        lines.append(verdict + ".")
    else:
        lines.append("**0 failed requests.**")
    return "\n".join(lines) + "\n"


def run(
    surfaces: list[Surface],
    rate: float,
    timeout: float,
    stop_file: str | None,
    duration: float | None,
) -> tuple[dict[str, Tally], float]:
    tallies = {s.name: Tally() for s in surfaces}
    lock = threading.Lock()
    stop = threading.Event()

    def on_signal(signum, _frame):
        stop.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, on_signal)

    def one(surface: Surface) -> None:
        name, url = surface.name, surface.url
        started = time.monotonic()
        what, failed = ask(url, timeout, surface.expected)
        took = time.monotonic() - started
        with lock:
            t = tallies[name]
            t.statuses[what] = t.statuses.get(what, 0) + 1
            t.max_s = max(t.max_s, took)
            t.slow += took > SLOW_S
            t.failed += failed
        if failed:
            stamp = time.strftime("%H:%M:%S", time.gmtime())
            print(f"{stamp} FAIL {name} {url}: {what} after {took:.2f}s", flush=True)

    period = 1.0 / rate
    began = time.monotonic()
    workers = max(8, min(512, int(rate * (timeout + 1))))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, surface in enumerate(itertools.cycle(surfaces)):
            now = time.monotonic()
            if stop.is_set() or (duration is not None and now - began >= duration):
                break
            if stop_file and i % max(1, int(rate)) == 0 and os.path.exists(stop_file):
                break
            with lock:
                tallies[surface.name].sent += 1
            pool.submit(one, surface)
            next_at = began + (i + 1) * period
            delay = next_at - time.monotonic()
            if delay > 0:
                stop.wait(delay)
        # Leaving the block waits for every request in flight.
    return tallies, time.monotonic() - began


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--surface", action="append", type=parse_surface, required=True,
                        help="NAME=URL=STATUS[,STATUS...], repeated; asked round-robin; any other status fails")
    parser.add_argument("--rate", type=float, default=6.0, help="requests per second, all surfaces together")
    parser.add_argument("--timeout", type=float, default=100.0,
                        help="seconds before a request counts as failed (Cloudflare's own origin cap is ~100 s)")
    parser.add_argument("--stop-file", help="stop once this file exists")
    parser.add_argument("--duration", type=float, help="stop after this many seconds")
    parser.add_argument("--summary", help="write the Markdown summary here")
    args = parser.parse_args(argv)
    if args.rate <= 0:
        parser.error("--rate must be positive")
    if not args.stop_file and args.duration is None:
        parser.error("give --stop-file or --duration (or both)")

    surfaces = {s.name: s for s in args.surface}
    if len(surfaces) != len(args.surface):
        parser.error("each surface needs its own NAME")
    print(f"deploy probe: {len(surfaces)} surfaces at {args.rate:g}/s", flush=True)
    tallies, elapsed = run(args.surface, args.rate, args.timeout, args.stop_file, args.duration)
    text = summary_markdown(tallies, surfaces, elapsed, args.rate)
    print(text, end="", flush=True)
    if args.summary:
        with open(args.summary, "w", encoding="utf-8") as fh:
            fh.write(text)
    bad = any(t.failed or t.sent == 0 for t in tallies.values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
