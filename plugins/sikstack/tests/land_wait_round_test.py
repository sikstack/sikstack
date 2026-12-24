#!/usr/bin/env python3
"""A CI stop's clears-at time is never early (P155, A108-tt/cfa2). Both wait stops of wf_ci name the minute they clear:
the landing's read of main's tip (`base_tip`, a workflow not started yet on it) and a PR tip with no run yet (`_fresh`,
the close's `ci` step). Each is read in-process with gh's reads and the clock faked: a start whose seconds read :30, the
expected minute computed here from that start alone (10 min and 30 s later, a whole minute), never from the engine's
formula; then the read again with the clock at exactly the minute shown, which must not stop again. Also: `_fresh`'s
stop names the recorded fields (`updated_at` as `pr record` read it, `ready_at`), not events.

And the landing's read of the head it just pushed (wf_land_batch._carrier_read), GitHub's answers and the clock faked: an
old head is looked at again until it reads the pushed tip, whose run then decides; the head and the run share one minute
from the push and one line; still old after it: the same stop as before, word for word; a rerun minutes later looks once;
after such a lag, checks that read green count only with the tip's own runs green (they may be the old head's).

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test mm4, or alone:

    python3 plugins/sikstack/tests/land_wait_round_test.py [<plugin folder>]"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import types
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()
sys.path.insert(0, str(PLUGIN / "scripts"))
SCRATCH = tempfile.TemporaryDirectory(prefix="land-wait-round-")  # removed at exit
(Path(SCRATCH.name) / ".sikstack").mkdir()
os.environ["SIKSTACK_ROOT"] = SCRATCH.name  # the engine's import finds its workspace here, never the caller's folder
os.environ.pop("SIKSTACK_TEST_TIME_SCALE", None)  # the shipped clock's seconds: no case sleeps for real
import workflow  # noqa: E402,F401 -- binds the engine's seams
import wf_ci  # noqa: E402
import wf_land  # noqa: E402
import wf_land_batch  # noqa: E402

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


def carrier(ago: float, old_views: int, listed_after: int, green=False, status="in_progress", conclusion=None):
    """`(_carrier_read's stop, its printed lines, the seconds slept)` `ago` seconds after the push: GitHub answers the old
    head `old_views` times, then the pushed tip, and lists its run (in `status`) after `listed_after` run reads; `green`:
    `gh pr checks` lists a passed check all along."""
    clock, slept, views, reads = {"now": START + ago}, [], [], []

    def sleep(s):
        slept.append(s)
        clock["now"] += s

    def view(_url, _path):
        views.append(1)
        return {"headRefOid": EARLIER if len(views) <= old_views else TIP, "baseRefName": "main"}

    def runs(argv, cwd):
        if "--event" in argv:
            return [{"event": "pull_request", "headSha": "c" * 40, "status": "completed"}], None
        reads.append(1)
        return ([] if len(reads) <= listed_after else
                [{"databaseId": 9, "headSha": TIP, "status": status, "conclusion": conclusion,
                  "workflowName": "ci"}]), None
    wf_ci.time = types.SimpleNamespace(time=lambda: clock["now"], monotonic=lambda: clock["now"], sleep=sleep)
    wf_ci._committed, wf_ci._runs = (lambda cwd, sha: START), runs
    wf_ci._gh = lambda argv, cwd=None, ok=(0,): (
        ('[{"name": "ci", "bucket": "pass"}]', None) if green and argv[1] == "checks" else
        (None, "no checks reported" if argv[1] == "checks" else "HTTP 502"))
    wf_land._view = view
    out, stop = StringIO(), ""
    with redirect_stdout(out):
        try:
            wf_land_batch._carrier_read(None, "main", {"url": URL, "branch": "feat/x"}, TIP, [{"url": URL}],
                                        datetime.fromtimestamp(START, timezone.utc).isoformat())
        except wf_land.LandStop as exc:
            stop = exc.do
    return stop, out.getvalue().splitlines(), sum(slept)


def pushed_head() -> None:
    line = [f"land: GitHub does not read {URL}'s head at the pushed {TIP[:7]} yet: looking again, for at most a minute"]
    old = (f"the batch ({URL}) waits on {URL}: GitHub reads its head at {EARLIER[:7]}, not the combined tip {TIP[:7]} "
           f"pushed to it; nothing was pushed to main; rerun once it does (a head pushed by hand leaves it out and the batch rebuilds)")
    stop, out, slept = carrier(2, 1, 1)
    check("pushed head: the old head, then no run listed, then the run: one read of the landing gets to the run and stops "
          "naming its watch; one line", "gh run watch 9 --exit-status" in stop and out == line and slept == 10,
          f"{stop} {out} {slept}")
    stop, out, slept = carrier(2, 99, 0)
    check("pushed head: still old a minute after the push: the stop as before, word for word", stop == old and out == line
          and slept == 58, f"{stop} {out} {slept}")
    stop, out, slept = carrier(2, 6, 99)
    check("pushed head: the head and the run share one minute from the push: then the runless stop, never a pass",
          "waits on its carrier" in stop and "no run on its tip" in stop and out == line and slept == 58,
          f"{stop} {out} {slept}")
    stop, _out, slept = carrier(2, 1, 2, green=True)
    check("pushed head: after the lag, green checks with no run on the tip are not its own: looked at again until its run "
          "is listed, then the stop naming its watch", "gh run watch 9 --exit-status" in stop and slept == 15, f"{stop} {slept}")
    stop, _out, slept = carrier(2, 1, 1, green=True, status="completed", conclusion="success")
    check("pushed head: after the lag, green checks and a green run on the tip: it goes on", stop == "" and slept == 10,
          f"{stop} {slept}")
    stop, _out, slept = carrier(2, 1, 0, green=True, status="completed", conclusion="failure")
    check("pushed head: after the lag, green checks but a failed run on the tip: a stop", "a run on it does not" in stop, stop)
    stop, _out, slept = carrier(2, 1, 99, green=True)
    check("pushed head: after the lag, green checks and no run on the tip for a minute: a stop, never a pass",
          "may be the old head's" in stop and slept == 58, f"{stop} {slept}")
    stop, out, slept = carrier(300, 0, 99, green=True)
    check("pushed head: no lag seen, green checks: it goes on, as before", stop == "" and not out and not slept, stop)
    stop, out, slept = carrier(300, 99, 0)
    check("pushed head: a rerun minutes later stops at once", stop == old and not out and not slept, f"{stop} {out} {slept}")


def main() -> int:
    wf_ci._gh = lambda argv, cwd=None, ok=(0,): (None, "HTTP 502")  # the workflow files never read: the wait as it was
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
    pushed_head()
    print(f"land wait round: {len(FAILS)} failed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
