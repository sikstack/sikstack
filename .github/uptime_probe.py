#!/usr/bin/env python3
"""The uptime probe: GET each URL, and mail one alert when any does not answer 200.

    python3 .github/uptime_probe.py https://sikstack.com/healthz https://sikstack.com/ ...

Run every 15 minutes by `.github/workflows/uptime.yml` (in the public plugin repository, generated from the
`public/` folder of sikstack's source). A URL gets a second try after a pause (``--retry-after``, 30 s) before it
counts as down, so one slow answer is not a page. When one is down, the probe sends one mail itself, through the
SMTP server the environment names: no person owns the schedule, so GitHub's own failed-run mail reaches no one.

    UPTIME_SMTP_HOST, UPTIME_SMTP_PORT (465: implicit TLS; else STARTTLS), UPTIME_SMTP_USER, UPTIME_SMTP_PASSWORD,
    UPTIME_ALERT_FROM, UPTIME_ALERT_TO (comma-separated)

Every one must be set: a missing one fails the run, with a line saying so, even when every URL is up, since a
probe that cannot alert is no probe. The password goes only over TLS (plain SMTP only to a loopback test server).
Standard library only; a plain GET, no credentials. One line per URL either way.
Exit 0: all up and alerting set; 1: something down (the alert sent, or a line saying why not); 2: alerting not set.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import smtplib
import ssl
import sys
import time
import urllib.error
import urllib.request
from email.message import EmailMessage

USER_AGENT = "sikstack-uptime-probe/1"
SETTINGS = ("UPTIME_SMTP_HOST", "UPTIME_SMTP_PORT", "UPTIME_SMTP_USER", "UPTIME_SMTP_PASSWORD",
            "UPTIME_ALERT_FROM", "UPTIME_ALERT_TO")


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


def alert_settings() -> tuple[dict[str, str], list[str]]:
    values = {name: os.environ.get(name, "").strip() for name in SETTINGS}
    missing = [name for name, value in values.items() if not value]
    if not missing and not values["UPTIME_SMTP_PORT"].isdigit():
        missing.append("UPTIME_SMTP_PORT (not a number)")
    return values, missing


def _loopback(host: str) -> bool:
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def send_alert(settings: dict[str, str], subject: str, body: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings["UPTIME_ALERT_FROM"]
    message["To"] = settings["UPTIME_ALERT_TO"]
    message.set_content(body)
    host, port = settings["UPTIME_SMTP_HOST"], int(settings["UPTIME_SMTP_PORT"])
    context = ssl.create_default_context()
    if port == 465:
        client: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=20, context=context)
    else:
        client = smtplib.SMTP(host, port, timeout=20)
    with client:
        if port != 465:
            client.ehlo()
            if client.has_extn("starttls"):
                client.starttls(context=context)
                client.ehlo()
            elif not _loopback(host):
                raise RuntimeError(f"{host}:{port} offers no STARTTLS; the password is never sent in clear")
        client.login(settings["UPTIME_SMTP_USER"], settings["UPTIME_SMTP_PASSWORD"])
        client.send_message(message)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("urls", nargs="+")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--retry-after", type=float, default=30.0)
    args = parser.parse_args(argv)

    settings, missing = alert_settings()
    lines, down = [], 0
    for url in args.urls:
        ok, detail = probe(url, args.timeout)
        if not ok:
            time.sleep(args.retry_after)
            ok, detail = probe(url, args.timeout)
        lines.append(f"{'up  ' if ok else 'DOWN'} {url}: {detail}")
        print(lines[-1], flush=True)
        down += not ok

    if missing:
        print(f"ALERTING IS NOT SET: {', '.join(missing)} missing (the repository's Actions secrets); "
              f"{'this failure' if down else 'a failure'} mails no one", file=sys.stderr)
    if not down:
        return 2 if missing else 0

    summary = f"{down} of {len(args.urls)} down"
    print(summary, file=sys.stderr)
    if missing:
        return 1
    run = ""
    if os.environ.get("GITHUB_RUN_ID"):
        run = (f"\n\nThe run: {os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/"
               f"{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{os.environ['GITHUB_RUN_ID']}")
    try:
        send_alert(settings, f"sikstack uptime: {summary}", "\n".join(lines) + run + "\n")
    except Exception as exc:  # noqa: BLE001 - an alert that did not go is said, never swallowed
        print(f"ALERT NOT SENT: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print("alert sent", flush=True)  # never the address: the public repository's logs are public
    return 1


if __name__ == "__main__":
    sys.exit(main())
