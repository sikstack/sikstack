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
from datetime import datetime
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
if args[:2] == ["pr", "checks"]:
    print(json.dumps(a["checks"])); sys.exit(8 if any(c["bucket"] == "pending" for c in a["checks"]) else 0)
elif args[:2] == ["run", "list"] and a.get("runs") == "fail":
    print("HTTP 502: Bad Gateway", file=sys.stderr); sys.exit(1)
elif args[:2] == ["run", "list"]:
    runs = [r for r in a.get("runs", []) if opt("--commit") in (None, r["headSha"])]
    print(json.dumps([{k: r.get(k) for k in opt("--json").split(",")} for r in runs]))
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
        doc = wf_ci.__doc__ or ""
        check("doc: wf_ci's module docstring names both Ready-flip reads (gh run list --commit <tip> with createdAt and "
              "ReadyForReviewEvent via gh api graphql)",
              "gh run list --commit <tip>" in doc and "createdAt" in doc
              and "ReadyForReviewEvent" in doc and "gh api graphql" in doc, doc)
    print(f"ready_flip_ci_test: {'PASS' if not FAILED else 'FAIL'} ({len(FAILED)} failed)")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
