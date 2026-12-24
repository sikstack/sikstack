#!/usr/bin/env python3
"""The landing tests' stub `gh` (`STUB`: it answers from a scratch repo's local bare origin as GitHub would, a PR reading
MERGED once its head reaches the base (its merge commit the first-parent merge holding it, or the head itself when the
base reached it by a fast-forward, as a batch's carrier does), `mergeable` MERGEABLE unless a PR's `view` says, its head
served as origin's `refs/pull/<n>/head` once viewed (a head only a bare repo beside origin holds, a fork, fetched into
origin first); a PR's `checks: none` reads as
gh's "no checks reported", `"fail"` as a gh error, a list as those checks (exit 8 with one pending), else one passing;
`gh run list` answers prs.json's `runs`, none by default (`"fail"`: a gh error), and also its `late` runs from the
second `gh run list --branch` read of a PR's branch on; a PR's `stale` {head, views} answers that old head for so many
views once origin's moved; with an `api` key, `gh api` answers the workflow files as origin holds them and `api.rules`
for the base's rules; it logs every call, and an unknown call exits 9) and their in-process engine driver, split from tests/land_test.py (whose `stub`
and `run` use them, as do land_merged_test.py, land_roll_test.py and land_ci_test.py through it).

`--drive <plugin> <patch> <arg> -- <engine args>` (the cases' own use) runs the engine in-process with one function
of scripts/wf_land.py (or a name of wf_land_lock.py, the lock's) wrapped: `slow` (the settle holds the lock until
another landing's own lock file shows, at most <arg> seconds, then marks `land-test-overlap` in the shared git dir when
it did), `race` (before the first push to main, run the JSON argv <arg> to completion), `between` (when the
n-th confirm of main's tip returns, before its settle, run each argv of the JSON <arg>'s list under key "<n>"), `dup` (before the verify, push a
second heading of the landed number to main from the clone <arg>), `kill` / `killdup` (before the verify, exit 9 at
once; `killdup` after `dup`'s push), `prekill` (exit 9 at the first push to main, after the pending record is written),
`wait` (the lock wait bounded at <arg> seconds), `fetches` (each landing fetch printed as `fetch: origin <base>`)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

# The engine's bounded poll (wf_ci.Look) runs on the suite's clock in a landing test run alone too.
os.environ.setdefault("SIKSTACK_TEST_TIME_SCALE", "0.1")

DRIVER = str(Path(__file__).resolve())  # `python3 <DRIVER> --drive ...`

STUB = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
D = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
with open(os.path.join(D, "gh.log"), "a") as f:
    f.write(" ".join(args) + "\n")
cfg = json.load(open(os.path.join(D, "prs.json")))
def g(*a):
    return subprocess.run(["git", "--git-dir", cfg["origin"], *a], capture_output=True, text=True)
def sha(ref):
    p = g("rev-parse", "-q", "--verify", ref + "^{commit}")
    return p.stdout.strip() if p.returncode == 0 else None
pr = cfg["prs"].get(args[2]) if len(args) > 2 else None
if args[:2] == ["pr", "checks"] and pr:
    if pr.get("checks") == "none":
        print("no checks reported on the '%s' branch" % pr["branch"], file=sys.stderr); sys.exit(1)
    if pr.get("checks") == "fail":
        print("HTTP 502: Bad Gateway", file=sys.stderr); sys.exit(1)
    checks = pr["checks"] if isinstance(pr.get("checks"), list) else [{"name": "ci", "bucket": "pass"}]
    print(json.dumps(checks)); sys.exit(8 if any(c.get("bucket") == "pending" for c in checks) else 0)
elif args[:2] == ["run", "list"] and cfg.get("runs") == "fail":
    print("HTTP 502: Bad Gateway", file=sys.stderr); sys.exit(1)
elif args[:2] == ["run", "list"]:  # cfg "runs" (default none): a headSha "refs/..." reads that ref of origin now
    opt = lambda k: args[args.index(k) + 1] if k in args else None
    late = opt("--branch") and "late" in cfg and \
        open(os.path.join(D, "gh.log")).read().count("run list --branch %s " % opt("--branch")) > 1
    runs = [dict(r, headSha=sha(r["headSha"]) if r["headSha"].startswith("refs/") else r["headSha"])
            for r in cfg.get("runs", []) + (cfg["late"] if late else [])]
    runs = [r for r in runs if opt("--branch") in (None, r.get("headBranch")) and opt("--event") in (None, r.get("event"))
            and opt("--commit") in (None, r["headSha"])][:int(opt("--limit") or 20)]
    print(json.dumps([{k: r.get(k) for k in opt("--json").split(",")} for r in runs]))
elif args[:2] == ["pr", "view"] and pr:
    head, tip = sha("refs/heads/" + pr["branch"]), sha("refs/heads/" + pr["base"])
    merged = bool(head and tip and g("merge-base", "--is-ancestor", head, tip).returncode == 0)
    fp = g("rev-list", "--first-parent", "--parents", tip).stdout.splitlines() if merged else []
    mc = head if any(ln.split()[0] == head for ln in fp) else \
        next((ln.split()[0] for ln in fp if head in ln.split()[2:]), None)  # a head the base reached by a fast-forward: itself
    view = {"state": "MERGED" if merged else "OPEN", "isDraft": False, "number": pr["number"],
            "url": pr.get("url") or args[2], "title": pr["title"],
            "headRefName": pr["branch"], "headRefOid": head, "headRepositoryOwner": {"id": "O_x", "login": "acme"},
            "baseRefName": pr["base"], "mergeCommit": {"oid": mc} if mc else None,
            "mergedAt": "2026-12-11T10:00:00Z" if merged else None, "updatedAt": "2026-12-11T09:00:00Z",
            "comments": [], "reviewDecision": None, "mergeable": "MERGEABLE"}
    view.update(pr.get("view") or {})
    old = pr.get("stale")
    if old and old["views"] > 0 and head != old["head"]:
        view["headRefOid"], old["views"] = old["head"], old["views"] - 1
        json.dump(cfg, open(os.path.join(D, "prs.json"), "w"))
    h = view.get("headRefOid")  # GitHub serves the head as refs/pull/<n>/head, a fork's too (its objects shared)
    if isinstance(h, str) and not sha(h):
        for fork in sorted(os.path.join(os.path.dirname(cfg["origin"]), x) for x in os.listdir(os.path.dirname(cfg["origin"]))):
            if fork.endswith(".git") and fork != cfg["origin"] and not sha(h):
                g("fetch", "-q", fork, "+refs/heads/*:refs/stub-fork/*")
                for ref in g("for-each-ref", "--format=%(refname)", "refs/stub-fork").stdout.split():
                    g("update-ref", "-d", ref)
    if isinstance(h, str) and sha(h):
        g("update-ref", "refs/pull/%d/head" % pr["number"], h)
    fields = args[args.index("--json") + 1].split(",") if "--json" in args else list(view)
    print(json.dumps({k: view.get(k) for k in fields}))
elif args[:1] == ["api"] and "api" in cfg and args[1] != "graphql":
    print(json.dumps(cfg["api"].get("rules", [])))
elif args[:1] == ["api"] and "api" in cfg:
    var, got = dict(a.split("=", 1) for a in args if "=" in a), {}
    for k, ref in (("tip", var["tip"]), ("base", var["base"]), ("head", "HEAD")):
        got[k] = {"oid": sha(ref)} if sha(ref) else None
        names = g("ls-tree", "--name-only", ref, ".github/workflows/").stdout.split()
        got[k + "w"] = {"entries": [{"name": os.path.basename(n), "object": {
            "text": g("show", ref + ":" + n).stdout, "isTruncated": False}} for n in names]} if names else None
    print(json.dumps({"data": {"repository": got}}))
elif args[:2] == ["pr", "merge"] and pr and cfg.get("merge"):
    head, tip = sha("refs/heads/" + pr["branch"]), sha("refs/heads/" + pr["base"])
    if "--match-head-commit" not in args or args[args.index("--match-head-commit") + 1] != head:
        print("Head branch was modified", file=sys.stderr); sys.exit(1)
    if g("merge-base", "--is-ancestor", tip, head).returncode != 0:
        print("Pull request is not mergeable", file=sys.stderr); sys.exit(1)
    msg = "Merge pull request #%d from acme/%s\n\n%s\n" % (pr["number"], pr["branch"], pr["title"])
    new = subprocess.run(["git", "--git-dir", cfg["origin"], "commit-tree", head + "^{tree}", "-p", tip, "-p", head,
                          "-m", msg], capture_output=True, text=True).stdout.strip()
    g("update-ref", "refs/heads/" + pr["base"], new, tip)
    print("merged")
else:
    print("stub: refused " + " ".join(args), file=sys.stderr); sys.exit(9)
'''


def hand_push(other: Path, base: str, changelog: str, v: str, drop=False, heading=None) -> None:
    """From the clone `other`: push to `base` a second `## <v> — by hand` heading, or the heading line `## <heading>`
    when given (or, `drop`, remove it again)."""
    subprocess.run(["git", "-C", str(other), "pull", "-q", "--ff-only", "origin", base], check=True)
    cl = other / changelog
    text = cl.read_text(encoding="utf-8")
    entry = f"## {heading or v + ' — by hand'}\n\n- Taken by a hand push.\n\n"
    at = text.index("\n## ") + 1
    cl.write_text(text.replace(entry, "", 1) if drop else text[:at] + entry + text[at:], encoding="utf-8")
    subprocess.run(["git", "-C", str(other), "commit", "-qam", "docs: a hand fix" if drop else "docs: a hand push"], check=True)
    subprocess.run(["git", "-C", str(other), "push", "-q", "origin", f"HEAD:{base}"], check=True)


def drive(argv: list) -> int:
    """`--drive <plugin> <patch> <arg> -- <engine args>`: the engine in-process with one wf_land function wrapped."""
    plugin, patch, arg = Path(argv[0]), argv[1], argv[2]
    engine_args = argv[argv.index("--") + 1:]
    sys.path.insert(0, str(plugin / "scripts"))
    import workflow  # noqa: E402 -- finds the workspace from the cwd, binds the seams
    import wf_land  # noqa: E402
    import wf_land_lock  # noqa: E402 -- the lock's names are patched where the lock reads them
    if patch == "slow":
        real = wf_land._settle
        def slow(checkout, *a, **k):  # hold the lock until another landing waits on it (its own lock file shows), at most <arg> s
            common = Path(checkout, subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=str(checkout),
                                                   capture_output=True, text=True).stdout.strip())
            try:  # only the first holder waits: the second, once it holds the lock, finds the mark
                os.close(os.open(common / "land-test-first", os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            except FileExistsError:
                return real(checkout, *a, **k)
            end, other = time.monotonic() + float(arg), []
            while time.monotonic() < end and not other:
                other = [p for p in common.glob(f"{wf_land_lock.LAND_LOCK}.*.new")
                         if p.name != f"{wf_land_lock.LAND_LOCK}.{os.getpid()}.new"]
                time.sleep(0.1)
            if other:  # the case reads this mark: the other landing came while this one held the lock
                (common / "land-test-overlap").write_text(other[0].name, encoding="utf-8")
            time.sleep(1)
            return real(checkout, *a, **k)
        wf_land._settle = slow
    elif patch == "race":
        real, ran = wf_land._push_main, []
        def race(*a, **k):
            if not ran:
                spec = json.loads(arg)
                ran.append(subprocess.run(spec["argv"], cwd=spec["cwd"], capture_output=True, text=True))
                print("race: " + " / ".join(ran[0].stdout.strip().splitlines()[-1:]))
            return real(*a, **k)
        wf_land._push_main = race
    elif patch == "between":
        real, n = wf_land._base_confirmed, []
        def between(*a, **k):
            real(*a, **k)
            n.append(1)
            for argv in json.loads(arg).get(str(len(n)), []):
                subprocess.run(argv, capture_output=True, text=True, check=True)
                print(f"between: after confirm {len(n)}: {' '.join(argv[-3:])}")
        wf_land._base_confirmed = between
    elif patch == "prekill":
        def prekill(*a, **k):  # the holder killed after its record is written, before its push to the base
            os._exit(9)
        wf_land._push_main = prekill
    elif patch in ("dup", "kill", "killdup"):
        real = wf_land._verify
        def dup(checkout, base, merge, plans, *rest):
            if patch != "kill":
                hand_push(Path(arg), base, plans[0]["changelog"], plans[0]["new"])
            if patch != "dup":  # the holder killed between its push to main and the verify
                os._exit(9)
            return real(checkout, base, merge, plans, *rest)
        wf_land._verify = dup
    elif patch == "wait":
        wf_land_lock.LAND_LOCK_WAIT = float(arg)
    elif patch == "fetches":
        real = wf_land._c_fetch
        def logged(path, base):
            print(f"fetch: origin {base}")
            return real(path, base)
        wf_land._c_fetch = logged
    sys.argv = [str(plugin / "scripts" / "workflow.py"), *engine_args]
    return workflow.with_offer(workflow.main, engine_args)


if __name__ == "__main__" and sys.argv[1:2] == ["--drive"]:
    raise SystemExit(drive(sys.argv[2:]))
