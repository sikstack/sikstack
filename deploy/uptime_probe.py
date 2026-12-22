#!/usr/bin/env python3
"""The uptime probe: GET each URL and fail unless every one answers 200.

    python3 deploy/uptime_probe.py https://sikstack.com/healthz https://sikstack.com/ ...

Run every hour by `.github/workflows/uptime.yml`; a failed run is GitHub's mail to the
operator. A URL gets a second try after a pause (``--retry-after``, 30 s) before it counts as
down, so one slow answer is not a page. Standard library only; a plain GET, no credentials.
Exit 0 when all answered 200, 1 otherwise; one line per URL either way.
"""

from __future__ import annotations

import argparse
import sys
import time
import urllib.error
import urllib.request

USER_AGENT = "sikstack-uptime-probe/1"


def probe(url: str, timeout: float) -> tuple[bool, str]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read(64 * 1024)
            status = response.status
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 - every failure is one line
        return False, f"{type(exc).__name__}: {exc}"
    took = time.monotonic() - started
    return status == 200, f"HTTP {status} in {took:.1f}s"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("urls", nargs="+")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--retry-after", type=float, default=30.0)
    args = parser.parse_args(argv)

    down = 0
    for url in args.urls:
        ok, detail = probe(url, args.timeout)
        if not ok:
            time.sleep(args.retry_after)
            ok, detail = probe(url, args.timeout)
        print(f"{'up  ' if ok else 'DOWN'} {url}: {detail}", flush=True)
        down += not ok
    if down:
        print(f"{down} of {len(args.urls)} down", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
