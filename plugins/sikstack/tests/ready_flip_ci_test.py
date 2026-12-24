#!/usr/bin/env python3
"""The close's CI read right after a Ready flip (wf_ci.pr_ci, its `_since_flip`), in-process against a stub `gh` on
PATH (nothing leaves this machine; it logs every call). A draft head's run may run only the units its diff selected,
under the same check names a whole-suite run uses, so with a recorded flip (`ready_at`) green checks are read against
the runs on the tip:

- flip: only the draft run's checks listed, every run on the tip created before the flip: pending, naming the flip,
  the time the stop clears and its 10 min clock (GitHub's flip, from the view's updatedAt or the PR's timeline);
- registered: the Ready run listed but not completed (its plan job done, its shards not queued, so the newest check
  per name is the draft run's green one): pending, naming the run and `gh run watch`;
- done: the Ready run completed: green (by the view's updatedAt, with no timeline read; or, with a comment after the
  run, by the timeline's flip);
- bound: a tip none of whose workflows that ran on it names `ready_for_review` (none does, or only one a `paths:`
  filter kept off it): no run comes on the flip, so green at once; one that ran and names it, or a tree not readable
  here: pending within 10 min of the flip, then green with a detail saying no run started after it;
- cancel: the Ready run cancelled the draft run on the same sha: pending while it runs, never red; a cancelled run
  with no newer run on the tip, and a failed check, read red as before;
- before: no recorded `ready_at` and a PR recorded Ready (`ready_at` and `opened_at` from one `pr record`), each green
  and cancelled, read as before with no read beyond `gh pr checks`; so do a PR with no flip in its timeline and a tip
  with no Actions run (a third-party check);
- unread: a gh error on the run list and a timeline answer that is none read unknown, with the why.

And a tip gh reads no checks on (its `_fresh`), where a run was expected from the repo's or the branch's past runs:

- events: which hand-made `on:` forms name an event that runs on the tip, which name none, and which cannot be told;
- starts: files that start only by hand or on a schedule, in the tip's, the base's and the default branch's trees: none
  at once; one file of many naming `push`, a file in one tree alone, a required workflow, a `dynamic` run, whatever
  cannot be told and every failed read: pending, as before the read; a conflicting PR keeps its own stop;
- ready: the Ready flip leaves the clock only when no file names `ready_for_review` and the entry has an `updated_at`;
- poll: a run listed seconds after the flip is found by the one read, its watch named; none within a minute of it: the
  same stop as without the poll; minutes later, with no Look (a dry run) or for an old flip: no wait at all.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 102, or alone:

    python3 plugins/sikstack/tests/ready_flip_ci_test.py [<plugin folder>]"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import time
import types
from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()
URL, HEAD = "https://github.com/o/r/pull/7", "a" * 40
NAMES = ["version", "plan", "smoke (1)", "smoke (2)", "smoke (3)", "smoke (4)"]
FAILED = []

STUB = r'''#!/usr/bin/env python3
import json, os, sys
D, args = os.path.dirname(os.path.abspath(__file__)), sys.argv[1:]
open(os.path.join(D, "gh.log"), "a").write(" ".join(args) + "\n")
a = json.load(open(os.path.join(D, "answers.json")))
opt = lambda k: args[args.index(k) + 1] if k in args else None
if args[:2] == ["pr", "checks"] and a["checks"] == "none":
    print("no checks reported on the 'feat/x' branch", file=sys.stderr); sys.exit(1)
elif args[:2] == ["pr", "checks"]:
    print(json.dumps(a["checks"])); sys.exit(8 if any(c["bucket"] == "pending" for c in a["checks"]) else 0)
elif args[:2] == ["run", "list"] and a.get("runs") == "fail":
    print("HTTP 502: Bad Gateway", file=sys.stderr); sys.exit(1)
elif args[:2] == ["run", "list"] and "--event" in args:
    print(json.dumps(a.get("past", [])))
elif args[:2] == ["run", "list"]:
    runs = [r for r in a.get("runs", []) if opt("--commit") in (None, r["headSha"])]
    print(json.dumps([{k: r.get(k) for k in opt("--json").split(",")} for r in runs]))
elif args[0] == "api" and any(x.startswith("tipw=") for x in args) and isinstance(a.get("trees"), dict):
    print(json.dumps({"data": {"repository": a["trees"]}}))
elif args[0] == "api" and args[1].startswith("repos/o/r/rules/branches/") and isinstance(a.get("rules", []), list):
    print(json.dumps(a.get("rules", [])))
elif args[0] == "api" and (args[1] != "graphql" or any(x.startswith("tipw=") for x in args)):
    print(a.get("rules") if args[1] != "graphql" else a.get("trees") or "HTTP 502: Bad Gateway", file=sys.stderr); sys.exit(1)
elif args[:2] == ["api", "graphql"]:
    f = a.get("flip")
    print(json.dumps({"data": {}} if f == "junk" else {"data": {"repository": {"pullRequest": {"timelineItems": {
        "nodes": [{"createdAt": f}] if f else []}}}}}))
else:
    print("stub: refused " + " ".join(args), file=sys.stderr); sys.exit(9)
'''


def check(name: str, ok: bool, detail="") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + ("" if ok else f"\n  {detail}"))
    if not ok:
        FAILED.append(name)


# One clock read for the whole run: the stub's answers, the entry, the view and the minute clears() expects all count
# back from it, so a minute boundary between two reads cannot put the flip and its expected clear time a minute apart.
NOW = time.time()


def iso(ago: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - ago))


def clears(ago: float) -> str:
    """The minute a flip `ago` seconds back stops waiting (CI_BOUND after it, rounded up), local, as the line shows it."""
    t = datetime.fromisoformat(iso(ago).replace("Z", "+00:00")).timestamp()
    return datetime.fromtimestamp(math.ceil((t + 600) / 60) * 60).astimezone().isoformat(timespec="minutes")


def run(rid, ago, status="completed", conclusion="success", sha=HEAD) -> dict:
    return {"databaseId": rid, "headSha": sha, "status": status, "conclusion": None if status != "completed" else conclusion,
            "event": "pull_request", "workflowName": "sikstack", "createdAt": iso(ago)}


def checks(bucket="pass") -> list:
    return [{"name": n, "bucket": bucket if n.startswith("smoke") else "pass"} for n in NAMES]


HAND = "name: deploy\non:\n  workflow_dispatch:\n  schedule:\n    - cron: '*/5 0 */2 * *'\njobs:\n  a:\n    runs-on: x\n"
PR = "name: ci\non:\n  pull_request:\n    paths: [src/**]\njobs:\n  a:\n    runs-on: x\n"
READY = PR.replace("paths: [src/**]", "types: [opened, synchronize, reopened, ready_for_review]")
FORMS = (  # (the file's text, whether an event of its on: runs on a PR's tip; None: cannot tell, so it waits)
    ("a string", "on: push\njobs:\n", True), ("a string", "on: workflow_dispatch\njobs:\n", False),
    ("a flow list", "on: [workflow_dispatch, pull_request]\n", True), ("a flow list", "on: [schedule]\n", False),
    ("a block list", "on:\n  - workflow_call\n  - pull_request_target\n", True),
    ("a block list at column 0", "on:\n- workflow_dispatch\n- push\njobs:\n", True),
    ("a block list at column 0", "on:\n- workflow_dispatch\n- schedule\njobs:\n", False),
    ("a map", PR, True), ("a map, its cron full of stars", HAND, False),
    ("double-quoted \"on\"", '"on":\n  push:\n    branches: [main]\n', True), ("single-quoted 'on'", "'on': schedule\n", False),
    ("create", "on: create\n", True), ("deployment_status", "on: deployment_status\n", True),
    ("CRLF line ends", "name: x\r\non:\r\n  push:\r\njobs:\r\n", True),
    ("a comment that names push", "on:  # not push\n  # push:\n  workflow_dispatch:  # nor pull_request\njobs:\n", False),
    ("push below another key", "on: schedule\njobs:\n  push:\n    runs-on: x\n", False),
    ("a flow list closed lines later", "on: [workflow_dispatch,\n  push]\njobs:\n", True),
    ("a flow list whose items sit at column 0", "on: [\nworkflow_dispatch,\npush\n]\njobs:\n", True),
    ("a flow list cut by a column-0 key", "on: [\nname: x\npush ]\n", None),
    ("an unclosed flow list", "on: [workflow_dispatch\njobs:\n", None), ("a flow map", "on: {workflow_dispatch: }\n", None),
    ("no on:", "name: x\njobs:\n", None), ("on: indented", "  on: schedule\n", None),
    ("two on: lines", "on: schedule\non: workflow_dispatch\n", None), ("on and \"on\"", "on: schedule\n\"on\": schedule\n", None),
    ("an empty on:", "on:\njobs:\n", None), ("an on: of comments", "on:  # push\n  # push\njobs:\n", None),
    ("an alias", "x: &e push\non: *e\n", None), ("an alias in a list", "on: [schedule, *e]\n", None),
    ("a merge key", "on:\n  <<: *e\n  schedule:\n", None), ("an escape", 'on: "p\\x75sh"\n', None),
    ("an empty file", "", None), ("no text", None, None))


def trees(tip=HAND, base=HAND, head=HAND) -> dict:
    """GitHub's answer to WORKFLOWS_QUERY; each tree one file's text, a `{name: blob}` map, or None (no such folder)."""
    got = {}
    for k, files in (("tip", tip), ("base", base), ("head", head)):
        files = {"a.yml": files} if isinstance(files, str) else files
        got[k] = {"oid": HEAD}
        got[f"{k}w"] = None if files is None else {"entries": [
            {"name": n, "object": {"text": t, "isTruncated": False} if isinstance(t, str) else t} for n, t in files.items()]}
    return got


def runless(wf_ci, gh: Path) -> None:
    """The cases of a tip gh reads no checks on: events, starts, ready and poll (the module text)."""
    past, other = [run(3, 9000)], run(4, 9000, sha="b" * 40)
    clock, real = {"now": NOW}, wf_ci.time

    def read(look=False, updated=120, ready_at=None, seen=None, mergeable="MERGEABLE", after=None, dry=False, **answers):
        """`(the answer, the gh calls, what it printed, the seconds slept)`, pr_ci's; after `after[0]` sleeps the stub
        answers with `after[1]` as well. Nothing sleeps for real: the clock is this test's."""
        a = dict({"checks": "none", "runs": [], "past": past, "trees": trees(), "rules": []}, **answers)
        (gh / "answers.json").write_text(json.dumps(a), encoding="utf-8")
        (gh / "gh.log").write_text("", encoding="utf-8")
        slept, out = [], StringIO()

        def sleep(s):
            slept.append(s)
            clock["now"] += s
            if after and len(slept) == after[0]:
                (gh / "answers.json").write_text(json.dumps(dict(a, **after[1])), encoding="utf-8")
        wf_ci.time = types.SimpleNamespace(time=lambda: clock["now"], monotonic=lambda: clock["now"], sleep=sleep)
        entry = {"url": URL, "branch": "feat/x", "head": HEAD, "state": "ready", "opened_at": iso(7200)}
        entry.update({k: iso(v) for k, v in (("updated_at", updated), ("ready_at", ready_at)) if v is not None})
        view = {"headRefOid": HEAD, "baseRefName": "main", "mergeable": mergeable}
        if seen is not None:
            view["updatedAt"] = iso(seen)
        clock["now"] = NOW
        try:
            with redirect_stdout(out):
                got = wf_ci.pr_ci(entry, {}, view, wf_ci.Look("ci") if look else None)
        finally:
            wf_ci.time = real
        return got, (gh / "gh.log").read_text(encoding="utf-8").splitlines(), out.getvalue().splitlines(), sum(slept)

    wrong = [(name, want, wf_ci._events(text)) for name, text, want in FORMS if wf_ci._events(text) is not want]
    check(f"events: {len(FORMS)} hand-made on: forms, each told as it is or not told at all", not wrong, wrong)
    waits = lambda got: got[0] == "pending" and got[1].startswith(f"no run on its tip {HEAD[:7]} yet (the repo has pull_request "
                                                                  f"runs): this stop clears at {clears(120)} (10 min after")
    got, calls, _o, _s = read()
    check("starts: a repo with past pull_request runs whose three trees' files start only by hand or on a schedule: none "
          "at once, saying no workflow starts on a pull request; every added call a read",
          got[0] == "none" and got[1].startswith("no workflow starts on a pull request")
          and [c.split(" ")[0:2] for c in calls] == [["pr", "checks"], ["run", "list"], ["run", "list"], ["api", "graphql"],
                                                     ["api", "repos/o/r/rules/branches/main?per_page=100"]], f"{got} {calls}")
    got, *_ = read(runs=[other])
    check("starts: the same on a branch whose earlier tips had runs", got[0] == "none" and "no workflow starts" in got[1], got)
    got, *_ = read(trees=trees(None, None, None))
    check("starts: no workflow folder in any of the three trees: none", got[0] == "none", got)
    got, *_ = read(trees=trees({"a.yml": HAND, "README.md": "on: push"}))
    check("starts: a file that is no .yml or .yaml is not a workflow: none", got[0] == "none", got)
    upgrade = "gh: Upgrade to GitHub Pro or make this repository public to enable this feature. (HTTP 403)"
    got, *_ = read(rules=upgrade)
    check("starts: the 403 of a plan with no rulesets is an answer: none", got[0] == "none", got)
    dynamic = dict(other, event="dynamic")
    gone = dict(trees(), base=None, basew=None)
    for name, answers in (
            ("one file of many that names push", {"trees": trees({"a.yml": HAND, "b.yaml": "on: push\n", "c.yml": HAND})}),
            ("a pull_request file in the tip's tree alone", {"trees": trees(tip=PR)}),
            ("a pull_request file in the base's tree alone", {"trees": trees(base=PR)}),
            ("a pull_request_target file on the default branch alone", {"trees": trees(head="on: pull_request_target\n")}),
            ("a file that cannot be told", {"trees": trees(tip="on: {workflow_dispatch: }\n")}),
            ("a file GitHub cut", {"trees": trees({"a.yml": {"text": HAND, "isTruncated": True}})}),
            ("a file with no text", {"trees": trees({"a.yml": {"text": None, "isTruncated": False}})}),
            ("a file entry with no object", {"trees": trees({"a.yml": None})}),
            ("a base that does not resolve", {"trees": gone}), ("an answer with no trees", {"trees": {}}),
            ("the workflow read failing", {"trees": "HTTP 502: Bad Gateway"}),
            ("a ruleset's required workflow", {"rules": [{"type": "deletion"}, {"type": "workflows"}]}),
            ("the rules read failing", {"rules": "HTTP 502: Bad Gateway"}),
            ("a 403 that is no plan's", {"rules": "gh: Resource not accessible by personal access token (HTTP 403)"}),
            ("a full page of rules", {"rules": [{"type": "deletion"}] * 100})):
        got, *_ = read(**answers)
        check(f"starts: {name}: pending, naming when it clears, as before the read", waits(got), got)
    got, calls, *_ = read(runs=[dynamic])
    check("starts: a dynamic run of GitHub's own on the branch: pending, no file read",
          got[0] == "pending" and not any(c.startswith("api") for c in calls), f"{got} {calls}")
    got, calls, *_ = read(mergeable="CONFLICTING")
    check("starts: a conflicting PR keeps its own stop, no file read",
          got == ("pending", wf_ci.CONFLICT) and not any(c.startswith("api") for c in calls), f"{got} {calls}")
    got, calls, *_ = read(updated=700)
    check("starts: past the 10 min bound: none as before, no file read",
          got == ("none", "no run started in 10 min") and not any(c.startswith("api") for c in calls), f"{got} {calls}")

    got, *_ = read(updated=700, ready_at=30, trees=trees(tip=PR))
    check("ready: a PR runless 10 min before its flip, no workflow naming ready_for_review: none at once",
          got == ("none", "no run started in 10 min"), got)
    got, *_ = read(updated=180, ready_at=30, trees=trees(tip=PR))
    check("ready: opened 3 min ago, it still waits the other 7, the flip not in its clock",
          got[0] == "pending" and f"clears at {clears(180)} (10 min after the latest of its committer date and updated_at as pr "
          "record read it; its Ready flip starts no run" in got[1], got)
    for name, keys in (("one in the base's tree names it", {"updated": 700, "trees": trees(tip=PR, base=READY)}),
                       ("the entry has no updated_at", {"updated": None, "trees": trees(tip=PR)}),
                       ("one file cannot be told", {"updated": 700, "trees": trees(tip=PR, base="on: {push: }\n")}),
                       ("the files do not read", {"updated": 700, "trees": "HTTP 502: Bad Gateway"}),
                       ("a required workflow", {"updated": 700, "trees": trees(tip=PR), "rules": [{"type": "workflows"}]})):
        got, *_ = read(ready_at=30, **keys)
        check(f"ready: {name}: the flip counts, as before", got[0] == "pending"
              and f"clears at {clears(30)} (10 min after the latest of its committer date, updated_at as pr record read it and "
              "ready_at)" in got[1], got)

    flip = dict(updated=700, ready_at=1, seen=4, trees=trees(tip=READY))
    line = [f"ci: GitHub lists no run yet on {URL}'s tip {HEAD[:7]}: looking again, for at most a minute"]
    fresh = run(9, 2, "in_progress")
    got, calls, out, slept = read(look=True, after=(1, {"runs": [fresh]}), **flip)
    check("poll: a run listed seconds after the flip is found by the same read, one line saying it looks again; it is still a "
          "stop, naming that run's watch; the files are read once",
          got == ("pending", f"sikstack in_progress on its tip {HEAD[:7]} (run 9): gh run watch 9 --exit-status") and out == line
          and slept == 5 and sum("tipw=" in c for c in calls) == 1, f"{got} {out} {slept} {calls}")
    got, _c, out, slept = read(look=True, after=(2, {"checks": checks("pending")}), **flip)
    check("poll: its checks listed: pending, naming them", got[0] == "pending" and "smoke (1)" in got[1] and slept == 10, got)
    stop = read(**flip)
    got, _c, out, slept = read(look=True, **flip)
    check("poll: none listed within a minute of the flip: the stop the read gives without it, never a pass; one line",
          got == stop[0] and got[0] == "pending" and out == line and 55 <= slept <= 56, f"{got} {out} {slept}")
    check("poll: no Look (a dry run): no wait, no line", stop[2:] == ([], 0), stop)
    for name, keys in (("a rerun minutes later", {"ready_at": 200, "seen": 200}),
                       ("a flip 5 min ago that this close is the first to read", {"seen": 300})):
        got, _c, out, slept = read(look=True, **dict(flip, **keys))
        check(f"poll: {name}: the stop at once", got[0] == "pending" and not out and not slept, f"{got} {out} {slept}")
    got, _c, out, slept = read(look=True, updated=-3600, trees=trees(tip=PR))
    check("poll: a recorded push an hour ahead of this clock: a minute at most", got[0] == "pending" and slept == 60, slept)
    draft = [run(1, 900)]
    got, _c, out, slept = read(look=True, checks=checks(), runs=draft, flip=iso(4), updated=700, ready_at=1, seen=4,
                               after=(1, {"runs": draft + [fresh]}))
    check("poll: the draft run's checks listed, the Ready run seconds later: found, its watch named",
          got[0] == "pending" and "gh run watch 9 --exit-status" in got[1] and out == line and slept == 5, f"{got} {out} {slept}")
    got, _c, out, slept = read(look=True, checks=checks(), runs=draft, flip=iso(4), updated=700, ready_at=1, seen=4)
    check("poll: the draft run's checks only, for a minute: the flip's own stop, never green",
          got[0] == "pending" and "since its Ready flip at" in got[1] and 55 <= slept <= 56, f"{got} {slept}")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        ws, gh = Path(tmp, "ws"), Path(tmp, "gh")
        (ws / ".sikstack").mkdir(parents=True)
        (ws / ".sikstack/.agentic-nested.json").write_text('{"host_root": ".."}\n', encoding="utf-8")  # the PR's checkout: ws
        gh.mkdir()
        subprocess.run(["git", "init", "-q", str(ws)], check=True)
        (gh / "gh").write_text(STUB, encoding="utf-8")
        (gh / "gh").chmod(0o755)
        for k in [k for k in os.environ if k.startswith(("SIKSTACK", "GIT_"))]:
            del os.environ[k]
        os.environ.update(PATH=f"{gh}{os.pathsep}{os.environ.get('PATH', '')}", SIKSTACK_ROOT=str(ws))
        os.chdir(ws)
        sys.path.insert(0, str(PLUGIN / "scripts"))
        import wf_ci  # noqa: E402 -- the workspace and PATH above first

        def read(answers: dict, ready_at=None, updated=None, opened=7200, head=HEAD) -> tuple:
            """`(pr_ci's answer, the gh calls it made)` for `answers` (the stub's), the entry's ready_at and opened_at
            (pr record's stamp: by default two hours back, a draft then) and the view's updatedAt (seconds ago; None:
            absent)."""
            (gh / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
            (gh / "gh.log").write_text("", encoding="utf-8")
            entry = {"url": URL, "branch": "feat/x", "head": head, "state": "ready", "updated_at": iso(7200),
                     "opened_at": iso(opened), "ready_at": None if ready_at is None else iso(ready_at)}
            view = {"headRefOid": head, "isDraft": False, "state": "OPEN", "mergeable": "MERGEABLE"}
            if updated is not None:
                view["updatedAt"] = iso(updated)
            got = wf_ci.pr_ci(entry, {}, view)
            return got, (gh / "gh.log").read_text(encoding="utf-8").splitlines()

        draft = run(1, 900)
        tip_read = f"run list --commit {HEAD} --repo o/r --json databaseId,headSha,status,conclusion,event,workflowName,createdAt"
        for name, updated in (("the view's updatedAt", 60), ("no updatedAt in the view (the timeline's flip)", None)):
            got, calls = read({"checks": checks(), "runs": [draft], "flip": iso(60)}, ready_at=30, updated=updated)
            check(f"flip ({name}): only the draft run's checks, every run on the tip created before the flip: pending, "
                  "naming the flip, when the stop clears and its 10 min clock",
                  got[0] == "pending" and got[1].startswith(f"no run on its tip {HEAD[:7]} since its Ready flip at ")
                  and f"this stop clears at {clears(60)} (10 min after the Ready flip GitHub recorded)" in got[1]
                  and tip_read in calls and any(c.startswith("api graphql ") for c in calls), f"{got} {calls}")
        got, _ = read({"checks": checks(), "runs": [draft, run(2, 50, "in_progress")], "flip": iso(60)}, 30, 60)
        check("registered: the Ready run listed but not completed while the newest check per name is the draft run's "
              "green one: pending, naming the run and gh run watch",
              got == ("pending", f"sikstack in_progress on its tip {HEAD[:7]} (run 2): gh run watch 2 --exit-status"), got)
        got, calls = read({"checks": checks(), "runs": [draft, run(2, 50)], "flip": iso(60)}, 30, 60)
        check("done: the Ready run completed and green, created after the view's updatedAt: green, with no timeline read",
              got == ("green", "") and not any(c.startswith("api ") for c in calls), f"{got} {calls}")
        got, calls = read({"checks": checks(), "runs": [draft, run(2, 50)], "flip": iso(60)}, 30, 10)
        check("done: a comment after the Ready run moved the view's updatedAt: the timeline's flip finds the run, green",
              got == ("green", "") and any(c.startswith("api graphql ") for c in calls), f"{got} {calls}")
        got, _ = read({"checks": checks(), "runs": [draft], "flip": iso(300)}, 280, 300)
        check("bound: no run after the flip within 10 min of it (its workflow files not readable here): pending, naming "
              "when it clears", got[0] == "pending" and f"this stop clears at {clears(300)} (10 min after" in got[1], got)
        got, _ = read({"checks": checks(), "runs": [draft], "flip": iso(660)}, 640, 660)
        check("bound: 10 min past the flip with no run after it: green, as before, saying no run started after the flip",
              got == ("green", f"no run started on its tip {HEAD[:7]} in 10 min after its Ready flip: its checks are "
                               "from runs created before it"), got)
        tips, wf = {}, ws / ".github/workflows"
        wf.mkdir(parents=True)
        bare, ready = "opened, synchronize, reopened", "opened, synchronize, reopened, ready_for_review"
        for name, files in (("none", {"ci.yml": ("sikstack", bare)}),
                            ("ran", {"ci.yml": ("'sikstack'  # the plugin's", ready)}),
                            ("filtered", {"ci.yml": ("sikstack", bare), "web.yml": ("web", ready)})):
            for f in wf.iterdir():
                f.unlink()
            for f, (title, types) in files.items():
                (wf / f).write_text(f"name: {title}\non:\n  pull_request:\n    types: [{types}]\njobs:\n  a:\n    name: x\n",
                                    encoding="utf-8")
            for argv in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", name]):
                subprocess.run(["git", "-C", str(ws), *argv], check=True, capture_output=True)
            tips[name] = subprocess.run(["git", "-C", str(ws), "rev-parse", "HEAD"], check=True, capture_output=True,
                                        text=True).stdout.strip()
        for name, says in (("none", "a tip whose workflow files name no ready_for_review"),
                           ("filtered", "a tip whose only workflow naming ready_for_review did not run on it (a paths: "
                                        "filter: it does not run on the flip either)")):
            got, calls = read({"checks": checks(), "runs": [run(1, 900, sha=tips[name])], "flip": iso(60)}, 30, 60,
                              head=tips[name])
            check(f"bound: {says}: no run comes on the flip, so green at once, as before, with no timeline read",
                  got == ("green", "") and not any(c.startswith("api ") for c in calls), f"{got} {calls}")
        got, _ = read({"checks": checks(), "runs": [run(1, 900, sha=tips["ran"])], "flip": iso(60)}, 30, 60,
                      head=tips["ran"])
        check("bound: a tip whose workflow that ran on it names ready_for_review (its name quoted, a comment after): "
              "pending until the run after the flip",
              got[0] == "pending" and got[1].startswith(f"no run on its tip {tips['ran'][:7]} since its Ready flip"), got)
        cancelled = run(1, 900, conclusion="cancelled")
        got, _ = read({"checks": checks("cancel"), "runs": [cancelled, run(2, 50, "in_progress")], "flip": iso(60)}, 30, 60)
        check("cancel: the Ready run cancelled the draft run on the same sha: pending while it runs, never red",
              got[0] == "pending" and got[1].startswith("sikstack in_progress on its tip"), got)
        got, _ = read({"checks": checks("cancel"), "runs": [cancelled], "flip": iso(60)}, 30, 60)
        check("cancel: a cancelled run with no newer run on the tip reads red, as before",
              got == ("red", "smoke (1), smoke (2), smoke (3), smoke (4)"), got)
        got, calls = read({"checks": checks("fail"), "runs": [draft, run(2, 50, "in_progress")]}, 30, 60)
        check("cancel: a failed check reads red at once, as before, with no run read",
              got == ("red", "smoke (1), smoke (2), smoke (3), smoke (4)") and len(calls) == 1, f"{got} {calls}")
        for name, bucket, want in (("green", "pass", ("green", "")),
                                   ("cancelled", "cancel", ("red", "smoke (1), smoke (2), smoke (3), smoke (4)"))):
            got, calls = read({"checks": checks(bucket), "runs": [draft], "flip": iso(60)}, None, 60)
            check(f"before: no recorded ready_at ({name}): read as before, with no read beyond gh pr checks",
                  got == want and calls == [f"pr checks {URL} --json name,bucket"], f"{got} {calls}")
        for name, bucket, want in (("green", "pass", ("green", "")),
                                   ("cancelled", "cancel", ("red", "smoke (1), smoke (2), smoke (3), smoke (4)"))):
            got, calls = read({"checks": checks(bucket), "runs": [draft], "flip": iso(60)}, 30, 60, opened=30)
            check(f"before: a PR recorded Ready (its ready_at and opened_at from one pr record; {name}): read as "
                  "before, with no read beyond gh pr checks",
                  got == want and calls == [f"pr checks {URL} --json name,bucket"], f"{got} {calls}")
        got, _ = read({"checks": checks(), "runs": [draft], "flip": None}, 30, 10)
        check("before: GitHub's timeline holds no Ready flip (the PR opened Ready, and pr record did not read its "
              "state): green, as before", got == ("green", ""), got)
        got, calls = read({"checks": checks(), "runs": [run(1, 900, sha="b" * 40)], "flip": iso(60)}, 30, 60)
        check("before: no Actions run on the tip (a third-party check): green, as before, with no timeline read",
              got == ("green", "") and not any(c.startswith("api ") for c in calls), f"{got} {calls}")
        got, _ = read({"checks": checks(), "runs": "fail", "flip": iso(60)}, 30, 60)
        check("unread: a gh error on the tip's run list reads unknown, with gh's why",
              got == ("unknown", "gh run failed: HTTP 502: Bad Gateway"), got)
        got, _ = read({"checks": checks(), "runs": [draft], "flip": "junk"}, 30, None)
        check("unread: a timeline answer that holds none reads unknown, never green",
              got == ("unknown", "gh api graphql answered no Ready-flip timeline"), got)
        runless(wf_ci, gh)
        doc = wf_ci.__doc__ or ""
        check("doc: wf_ci's module docstring names both Ready-flip reads (gh run list --commit <tip> with createdAt and "
              "ReadyForReviewEvent via gh api graphql)",
              "gh run list --commit <tip>" in doc and "createdAt" in doc
              and "ReadyForReviewEvent" in doc and "gh api graphql" in doc, doc)
    print(f"ready_flip_ci_test: {'PASS' if not FAILED else 'FAIL'} ({len(FAILED)} failed)")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
