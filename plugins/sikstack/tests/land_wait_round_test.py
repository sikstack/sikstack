#!/usr/bin/env python3
"""A CI stop's clears-at time is never early (P155, A108-tt/cfa2). Both wait stops of wf_ci name the minute they clear:
the landing's read of main's tip (`base_tip`, a workflow not started yet on it) and a PR tip with no run yet (`_fresh`,
the close's `ci` step). Each is read in-process with gh's reads and the clock faked: a start whose seconds read :30, the
expected minute computed here from that start alone (10 min and 30 s later, a whole minute), never from the engine's
formula; then the read again with the clock at exactly the minute shown, which must not stop again. Also: `_fresh`'s
stop names the recorded fields (`updated_at` as `pr record` read it, `ready_at`), not events.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test mm4, or alone:

    python3 plugins/sikstack/tests/land_wait_round_test.py [<plugin folder>]"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()
sys.path.insert(0, str(PLUGIN / "scripts"))
SCRATCH = tempfile.TemporaryDirectory(prefix="land-wait-round-")  # removed at exit
(Path(SCRATCH.name) / ".sikstack").mkdir()
os.environ["SIKSTACK_ROOT"] = SCRATCH.name  # the engine's import finds its workspace here, never the caller's folder
import wf_ci  # noqa: E402

FAILS = []
START = 1765790430.0  # 2025-12-15T09:20:30Z: its seconds read :30
TIP, EARLIER = "a" * 40, "b" * 40
URL = "https://github.com/acme/rel/pull/1"


def check(name, ok, detail=""):
    print(("PASS: " if ok else "FAIL: ") + name + ("" if ok else f" -- {detail}"))
    if not ok:
        FAILS.append(name)


def expected_minute() -> str:
    """START + 600 s reads :30 past a minute; the first whole minute at or after it is 30 s later."""
    assert START % 60 == 30
    return datetime.fromtimestamp(START + 600 + 30).astimezone().isoformat(timespec="minutes")


def shown(text: str):
    m = re.search(r"clears at (\S+) ", text)
    return m.group(1) if m else None


def at(minute: str) -> float:
    return datetime.fromisoformat(minute).timestamp()


def fake(now: float, runs: list) -> None:
    wf_ci.time.time = lambda: now
    wf_ci._committed = lambda cwd, sha: START
    wf_ci._runs = lambda argv, cwd: ([r for r in runs if "--event" not in argv or r["event"] == argv[argv.index("--event") + 1]], None)


def main() -> int:
    want = expected_minute()
    runs = [{"databaseId": 1, "headSha": EARLIER, "status": "completed", "conclusion": "success", "event": "push",
             "workflowName": "ci"}]
    fake(START + 60, runs)
    waits, _notes = wf_ci.base_tip(None, "main", TIP, URL)
    text = " ".join(waits)
    check("base tip: a workflow not started yet on main's tip stops, naming the minute it clears rounded up (10 min after "
          f"the tip's committer date at :30 reads {want})", shown(text) == want, text)
    if shown(text):
        fake(at(shown(text)), runs)
        waits2, notes2 = wf_ci.base_tip(None, "main", TIP, URL)
        check("base tip: rerun at exactly the minute shown, it does not stop again (the workflow is not waited on)",
              not waits2 and notes2 and "not waited on" in notes2[0], f"{waits2} {notes2}")
    entry = {"url": URL, "branch": "feat/x", "head": TIP,
             "updated_at": datetime.fromtimestamp(START, timezone.utc).isoformat().replace("+00:00", "Z")}
    branch_runs = [{"databaseId": 2, "headSha": EARLIER, "status": "completed", "conclusion": "success",
                    "event": "pull_request", "workflowName": "ci"}]
    fake(START + 60, branch_runs)
    wf_ci._committed = lambda cwd, sha: START - 3600
    ci, detail = wf_ci._fresh(entry, {"headRefOid": TIP}, None)
    check(f"PR tip: a runless tip on a branch with runs reads pending, naming the minute it clears rounded up ({want}), "
          "and the recorded fields it counts from (updated_at as pr record read it, ready_at), not events",
          ci == "pending" and shown(detail) == want and "updated_at as pr record read it and ready_at" in detail
          and "recorded push" not in detail, f"{ci} {detail}")
    if shown(detail):
        fake(at(shown(detail)), branch_runs)
        wf_ci._committed = lambda cwd, sha: START - 3600
        ci2, detail2 = wf_ci._fresh(entry, {"headRefOid": TIP}, None)
        check("PR tip: rerun at exactly the minute shown, it does not stop again (none: no run started in 10 min)",
              ci2 == "none" and "no run started" in detail2, f"{ci2} {detail2}")
    print(f"land wait round: {len(FAILS)} failed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
