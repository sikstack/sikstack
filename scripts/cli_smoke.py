#!/usr/bin/env python3
"""End-to-end smoke for the Library's terminal command, ``sikstack library``.

The sibling of ``scripts/onboarding_smoke.py``: where that drives the raw HTTP surface, this drives
``sikstack library`` as a user's agent would, one ``subprocess`` per command, under a throwaway
``XDG_CONFIG_HOME`` (so the key file is ``<tmp>/sikstack/library-keys.json``, never the operator's) and a
throwaway plugin data folder. The engine is this checkout's ``plugins/sikstack/bin/sikstack`` unless
``--sikstack-bin`` names another.

What it drives and asserts, against a running local stack (``--base-url http://localhost:8766``, tenant
mode, sign-ups not on the waitlist):

  0. setup (HTTP)  — ``POST /auth/signup``, then ``POST /app/credentials``: an org-level full ``vk_`` key,
                     made the way the web's Keys page makes one (the connect page's sign-in needs a browser,
                     so the smoke takes ``--paste-key``, the other sign-in).
  1. ``login --paste-key`` — the key on stdin, checked with one Library read, kept in
                     ``library-keys.json`` (mode 0600) and never printed.
  2. ``whoami`` / ``config`` — the server, and the key only as its shape.
  3. ``projects``  — empty-state BEFORE the first save.
  4. ``save``      — a document, 2 tags; capture its id.
  5. ``list``      — the saved id is listed.
  6. ``search``    — a unique token finds the document.
  7. ``read``      — the body round-trips (frontmatter excluded).
  8. ``projects``  — the project is present now that it has a document.
  9. ``usage``     — the org's usage on the full key (``GET /api/usage``), no session needed.
 10. ``logout``    — forgets the key here; ``search`` then fails with exit 1 (no key).

The key never appears in any command's output. Email and password sign-in, and so the old ``knowledge
login`` throttle check, is gone from the terminal; ``/auth`` throttling is the server's suite's.

Assumes the caller has already brought up and migrated the stack (``.claude/skills/sikstack-verify/run.sh
up`` does both). ``--dry-run`` checks only that the engine runs (``sikstack library --help``) and prints
the plan, with no request.

Style mirrors ``scripts/onboarding_smoke.py``: argparse, collect ALL failures, exit non-zero with the
list or print PASS.

Usage:
    python3 scripts/cli_smoke.py --base-url http://localhost:8766
    python3 scripts/cli_smoke.py --sikstack-bin /path/to/sikstack --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_BIN = REPO / "plugins" / "sikstack" / "bin" / "sikstack"
# Every name that could point the command at another server or key: the smoke rides its own key only.
SCRUB = ("SIKSTACK_LIBRARY_KEY", "SIKSTACK_SERVER", "KB_API_TOKEN", "KB_API_BASE_URL", "CLAUDE_PLUGIN_DATA")
STEPS = (
    "signup + org key (HTTP)", "login --paste-key", "whoami", "config", "projects (empty)", "save", "list",
    "search", "read", "projects (present)", "usage", "logout", "search after logout (exit 1)",
)


def _resolve_bin(explicit: str | None) -> str:
    candidate = explicit or str(DEFAULT_BIN)
    if not (os.path.isfile(candidate) and os.access(candidate, os.X_OK)):
        raise SystemExit(f"sikstack not found/executable at {candidate!r}: pass --sikstack-bin")
    return candidate


def _http(method: str, url: str, body: dict, token: str | None = None) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json", "User-Agent": "cli-smoke"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except ValueError:
            return exc.code, {}


def run(base_url: str, sikstack_bin: str, failures: list[str]) -> str:
    """Run the smoke; append failures. Returns a one-line summary."""

    base_url = base_url.rstrip("/")
    token_hex = secrets.token_hex(6)
    email = f"cli-smoke+{token_hex}@example.com"
    password = f"cli-smoke-pw-{token_hex}"
    project = "cli-smoke"
    unique_word = f"clismoketoken{token_hex}"

    # --- 0. an account and an org key, as the web's Keys page makes one ----------
    status, body = _http("POST", f"{base_url}/auth/signup", {"email": email, "password": password})
    if status != 201 or not body.get("token"):
        failures.append(f"signup: expected 201 with a session token, got {status} {body}")
        return "aborted at signup"
    status, body = _http("POST", f"{base_url}/app/credentials", {"name": "cli smoke"}, token=body["token"])
    key = body.get("key") or ""
    if status != 201 or not key.startswith("vk_"):
        failures.append(f"org key: expected 201 with a vk_ key, got {status}")
        return "aborted at the org key"

    cfg_home = tempfile.mkdtemp(prefix="sikstack-library-smoke-cfg-")
    data_dir = tempfile.mkdtemp(prefix="sikstack-library-smoke-data-")
    work = tempfile.mkdtemp(prefix="sikstack-library-smoke-work-")

    def lib(args: list[str], *, stdin: str | None = None) -> tuple[int, str, str]:
        """One `sikstack library` run under the throwaway config home, in a non-repo folder."""

        env = os.environ.copy()
        for var in SCRUB:
            env.pop(var, None)
        env["XDG_CONFIG_HOME"] = cfg_home
        proc = subprocess.run(
            [sikstack_bin, "library", args[0], "--server", base_url, "--data-dir", data_dir, *args[1:]],
            cwd=work, env=env, input=stdin, capture_output=True, text=True, timeout=60,
        )
        if key in proc.stdout or key in proc.stderr:
            failures.append(f"{args[0]}: the key appeared in the output")
        return proc.returncode, proc.stdout, proc.stderr

    doc_id = None
    try:
        # --- 1. login --paste-key ------------------------------------------------
        rc, out, err = lib(["login", "--paste-key"], stdin=key + "\n")
        if rc != 0:
            failures.append(f"login --paste-key: expected exit 0, got {rc}\nstdout:\n{out}\nstderr:\n{err}")
            return "aborted at login"
        key_file = os.path.join(cfg_home, "sikstack", "library-keys.json")
        if not os.path.isfile(key_file):
            failures.append(f"login: no key file at {key_file}")
        else:
            mode = stat.S_IMODE(os.stat(key_file).st_mode)
            if mode != 0o600:
                failures.append(f"login: key file mode is {oct(mode)}, expected 0o600")
            entry = json.loads(Path(key_file).read_text(encoding="utf-8")).get(base_url) or {}
            if entry.get("key") != key:
                failures.append(f"login: the key file holds no key for {base_url}")

        # --- 2. whoami / config ---------------------------------------------------
        rc, out, err = lib(["whoami"])
        if rc != 0:
            failures.append(f"whoami: expected exit 0, got {rc}\n{out}{err}")
        rc, out, err = lib(["config"])
        if rc != 0 or base_url not in out:
            failures.append(f"config: expected exit 0 naming {base_url}, got {rc}\n{out}{err}")

        # --- 3. projects empty-state ---------------------------------------------
        rc, out, err = lib(["projects"])
        if rc != 0 or "no documents yet" not in out:
            failures.append(f"projects (empty): expected exit 0 + 'no documents yet', got {rc}\n{out}{err}")

        # --- 4. save -------------------------------------------------------------
        doc_path = os.path.join(work, "note.md")
        body_md = f"# CLI smoke {unique_word}\n\nA {unique_word} round-trip probe.\n"
        Path(doc_path).write_text(body_md, encoding="utf-8")
        rc, out, err = lib(["save", doc_path, "--project", project, "--tag", "smoke", "--tag", "clitest"])
        if rc != 0:
            failures.append(f"save: expected exit 0, got {rc}\nstdout:\n{out}\nstderr:\n{err}")
            return "aborted at save"
        match = re.search(r"id:\s*(\d+)", out)
        doc_id = match.group(1) if match else None
        if not doc_id:
            failures.append(f"save: no document id in output:\n{out}")

        # --- 5. list -------------------------------------------------------------
        rc, out, err = lib(["list", "--project", project])
        if rc != 0 or (doc_id and doc_id not in out):
            failures.append(f"list: expected exit 0 listing id {doc_id}, got {rc}\n{out}{err}")

        # --- 6. search -----------------------------------------------------------
        rc, out, err = lib(["search", unique_word, "--project", project])
        if rc != 0 or "result(s)" not in out or (doc_id and doc_id not in out):
            failures.append(f"search {unique_word!r}: expected exit 0 finding id {doc_id}, got {rc}\n{out}{err}")

        # --- 7. read round-trips -------------------------------------------------
        if doc_id:
            rc, out, err = lib(["read", doc_id])
            if rc != 0:
                failures.append(f"read {doc_id}: expected exit 0, got {rc}\n{err}")
            elif out.rstrip("\n") != body_md.rstrip("\n"):
                failures.append(f"read {doc_id}: body did not round-trip\n--- got ---\n{out!r}\n--- want ---\n{body_md!r}")

        # --- 8. projects present -------------------------------------------------
        rc, out, err = lib(["projects"])
        if rc != 0 or project not in out:
            failures.append(f"projects (present): expected exit 0 listing {project!r}, got {rc}\n{out}{err}")

        # --- 9. usage on the full key ----------------------------------------------
        rc, out, err = lib(["usage"])
        if rc != 0 or "documents saved" not in out:
            failures.append(f"usage: expected exit 0 totals, got {rc}\n{out}{err}")

        # --- 10. logout, then no key ---------------------------------------------
        rc, out, err = lib(["logout"])
        if rc != 0:
            failures.append(f"logout: expected exit 0, got {rc}\n{out}{err}")
        rc, out, err = lib(["search", unique_word])
        if rc != 1:
            failures.append(f"search after logout: expected exit 1 (no key), got {rc}\n{out}{err}")
    finally:
        for folder in (cfg_home, data_dir, work):
            shutil.rmtree(folder, ignore_errors=True)

    return f"sikstack library signed in {email} (project {project}, doc {doc_id}); lifecycle + logout verified"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://localhost:8766", help="running local stack base URL")
    parser.add_argument("--sikstack-bin", default=None,
                        help=f"the sikstack command to drive (default: this checkout's {DEFAULT_BIN.relative_to(REPO)})")
    parser.add_argument("--dry-run", action="store_true",
                        help="check that `sikstack library --help` runs and print the steps; no request")
    args = parser.parse_args()

    sikstack_bin = _resolve_bin(args.sikstack_bin)

    if args.dry_run:
        proc = subprocess.run([sikstack_bin, "library", "--help"], capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or "sikstack library" not in proc.stdout:
            print(f"FAIL — `{sikstack_bin} library --help` exited {proc.returncode}:\n{proc.stdout}{proc.stderr}")
            return 1
        print(f"DRY RUN — {sikstack_bin} library runs; against {args.base_url} the smoke would run:")
        for step in STEPS:
            print(f"  - {step}")
        return 0

    failures: list[str] = []
    try:
        summary = run(args.base_url, sikstack_bin, failures)
    except subprocess.TimeoutExpired as exc:
        failures.append(f"a command timed out: {exc}")
        summary = "aborted (timeout)"

    if failures:
        print(f"FAIL — {len(failures)} invariant(s) violated ({args.base_url}):")
        for failure in failures:
            print(f"  - {failure}")
        return 1

    print(f"PASS — {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
