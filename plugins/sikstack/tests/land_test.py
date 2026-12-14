#!/usr/bin/env python3
"""The landing (0.51.0): a solo repo's PR whose branch moved a detected release lands at the close's `land` step (and by
`pr land <url>` for a task), numbered above current main, merged by a non-force push of a `Merge pull request` commit.
Each case is a scratch repo (sikstack init) with a local bare origin and a stub `gh` on PATH that answers from that
origin as GitHub would (a PR reads MERGED once its head reaches the base) and logs every call; nothing leaves this
machine.

- serial: three phases cut from main 0.43.0 (two at 0.44.0, one reserving 0.49.0) close one after another: each
  `step=land state=done`, landed 0.44.0, 0.45.0, 0.46.0; the second's entry text byte-unchanged under `## 0.45.0`;
  `git log --first-parent origin/main` holds three `Merge pull request #N from acme/<branch>` commits; one heading
  per number; the stub gh saw reads only;
- verify: a taken number hand-pushed to main between the push and the verify stops the close at `land` with the fix,
  never `close=done`, its pending record kept; (a) the rerun, reading the PR merged, stops again with the same fix,
  then the record's one exit (its path and `rm`);
  (a') after a follow-up push leaving one heading `pr land` on the merged PR says landed and removes the record, and
  the close then reads `land` done; with no record left `pr land` (with `--release` or not) reads `merged=`, exit 0;
- killed (b): the holder killed between its push to main and the verify (its record present): the rerun reads `land`
  done when main holds the number once, and stops (then done after the fix) when it is taken twice;
- rerun: (c) a stop after the engine pushed its settled branch reruns to `land`, not `reread` (the head re-recorded);
  (d) a lowered version's refused settle names raise, push, re-record, rerun, and doing it lands 0.44.0;
- concurrent: two `pr land` runs started together from two worktrees of one repo: one waits on the lock (it says on
  whom), both land, 0.44.0 and 0.45.0;
- clones: two clones (no shared lock) settle against one main: the second's push is refused `[rejected] (fetch
  first)`, it re-fetches, re-numbers and lands 0.45.0 above the first's 0.44.0;
- lock: a dead holder taken over with a line; a malformed lock file waited on, then a stop naming it, the file kept;
- fallback: a push to main refused for another reason (a protected branch) falls back to `gh pr merge --merge
  --match-head-commit`, said, the one GitHub write; killed after it, the record names no merge and the rerun checks
  GitHub's;
- hold and guard: a PR an active stamped phase records before its pass is refused, (x) by another spelling of its URL
  (gh's URL is the one the hold reads), (z2) its entry recorded as `.../pull/1/files`, `http://`, `www.` or
  `#fragment`, by that spelling and by gh's (the entry's URL and gh's compared by the PR they name); executors are
  denied `pr land`; a 10+ digit number names no PR (entry, record); gh's URL with no key stops;
- unchanged: a branch with a release folder that did not move its version stops at `land` with the hand text; a
  team repo's `land` reads skipped.

No pending record is left after a verified landing (serial, clones, fallback). A PR already merged, re-checked when
an engine landing of it is left unverified (hand, merged, main, record, edit), is tests/land_merged_test.py's, the roll
(0.55.0) tests/land_roll_test.py's, on these helpers (`run_cases` runs each file's cases). Each check prints PASS or
FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 66, or alone:

    python3 plugins/sikstack/tests/land_test.py [<plugin folder>] [<case>...]

`--drive <plugin> <patch> <arg> -- <engine args>` (the cases' own use) runs the engine in-process with one function
of scripts/wf_land.py wrapped: `slow` (the settle holds the lock until another landing's own lock file shows, at most
<arg> seconds), `race` (before the first push
to main, run the JSON argv <arg> to completion), `dup` (before the verify, push a second heading of the landed number
to main from the clone <arg>), `kill` / `killdup` (before the verify, exit 9 at once; `killdup` after `dup`'s push),
`prekill` (exit 9 at the first push to main, after the pending record is written), `wait` (the lock wait bounded at
<arg> seconds), `fetches` (each landing fetch printed as `fetch: origin <base>`)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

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
    print(json.dumps([{"name": "ci", "bucket": "pass"}]))
elif args[:2] == ["pr", "view"] and pr:
    head, tip = sha("refs/heads/" + pr["branch"]), sha("refs/heads/" + pr["base"])
    merged = bool(head and tip and g("merge-base", "--is-ancestor", head, tip).returncode == 0)
    mc = next((ln.split()[0] for ln in g("rev-list", "--first-parent", "--parents", tip).stdout.splitlines()
               if head in ln.split()[2:]), None) if merged else None
    view = {"state": "MERGED" if merged else "OPEN", "isDraft": False, "number": pr["number"],
            "url": pr.get("url") or args[2], "title": pr["title"],
            "headRefName": pr["branch"], "headRefOid": head, "headRepositoryOwner": {"id": "O_x", "login": "acme"},
            "baseRefName": pr["base"], "mergeCommit": {"oid": mc} if mc else None,
            "mergedAt": "2026-12-11T10:00:00Z" if merged else None, "updatedAt": "2026-12-11T09:00:00Z",
            "comments": [], "reviewDecision": None}
    view.update(pr.get("view") or {})
    fields = args[args.index("--json") + 1].split(",") if "--json" in args else list(view)
    print(json.dumps({k: view.get(k) for k in fields}))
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
    if patch == "slow":
        real = wf_land._settle
        def slow(checkout, *a, **k):  # hold the lock until another landing waits on it (its own lock file shows), at most <arg> s
            common = Path(checkout, subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=str(checkout),
                                                   capture_output=True, text=True).stdout.strip())
            try:  # only the first holder waits: the second, once it holds the lock, finds the mark
                os.close(os.open(common / "land-test-first", os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            except FileExistsError:
                return real(checkout, *a, **k)
            end = time.monotonic() + float(arg)
            while time.monotonic() < end and not [p for p in common.glob(f"{wf_land.LAND_LOCK}.*.new")
                                                  if p.name != f"{wf_land.LAND_LOCK}.{os.getpid()}.new"]:
                time.sleep(0.1)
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
        wf_land.LAND_LOCK_WAIT = float(arg)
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

from base_in_check import (  # noqa: E402
    add_entry, CHANGELOG, check, commit, ENG, entry_of, ENV, FAILS, git, make, PLUGIN, PLUGIN_JSON, set_version, sik,
)

URL = "https://github.com/acme/rel/pull/"
SPELLINGS = (f"{URL}1/files", "http://github.com/acme/rel/pull/1", "https://www.github.com/acme/rel/pull/1",
             f"{URL}1#discussion_r1")  # PR #1 as gh reads a URL, none of them the URL gh returns


def alias(env, spelled, n=1) -> None:
    """The stub gh answers `spelled` as PR `n`, its URL GitHub's (`URL<n>`)."""
    cfg = Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["prs"][spelled] = data["prs"][f"{URL}{n}"]
    cfg.write_text(json.dumps(data), encoding="utf-8")


def stub(base: Path, origin: Path, prs: dict, merge=False) -> dict:
    """The stub gh in `base/gh` for `prs` ({number: (branch, title)}): the env to run the engine with. Each PR's `url`
    is GitHub's (`URL<n>`); an entry with none (another spelling added by hand) answers the URL asked."""
    d = base / "gh"
    d.mkdir()
    (d / "gh").write_text(STUB, encoding="utf-8")
    (d / "gh").chmod(0o755)
    (d / "prs.json").write_text(json.dumps({"origin": str(origin), "merge": merge, "prs": {
        f"{URL}{n}": {"number": n, "url": f"{URL}{n}", "branch": b, "base": "main", "title": t}
        for n, (b, t) in prs.items()}}))
    return dict(ENV, PATH=f"{d}{os.pathsep}{ENV.get('PATH', '')}")


def run(cwd, env, *args, patch=None, arg=""):
    cmd = [sys.executable, str(ENG), *args] if patch is None else \
        [sys.executable, __file__, "--drive", str(PLUGIN), patch, arg, "--", *args]
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, env=env)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def gh_log(env) -> list:
    d = Path(env["PATH"].split(os.pathsep, 1)[0])
    return (d / "gh.log").read_text().splitlines() if (d / "gh.log").exists() else []


def bump(where, to, text, branch=None):
    set_version(where, PLUGIN_JSON, to)
    add_entry(where, CHANGELOG, f"{to} — 2026-12-11", text)
    commit(where, f"feat: {text}")
    git(where, "push", "-q", "-u", "origin", f"HEAD:{branch}" if branch else "HEAD")


def closable(repo, env, phase, n, url=None):
    """The phase's gate waived, its review passed, its PR recorded as `url` (default GitHub's; the stub reads its head)."""
    assert sik(repo, "gate", phase, "waive", "--note", "toy")[0] == 0
    pj = next((repo / ".sikstack/works/phases/active").glob(f"{phase}")) / "phase.json"
    data = json.loads(pj.read_text(encoding="utf-8"))
    data.update(status="done", review=dict(data.get("review") or {}, status="pass"))
    pj.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    rc, out = run(repo, env, "pr", "record", phase, "--url", url or f"{URL}{n}")
    assert rc == 0, out


def land_line(out):
    return next((ln for ln in out.splitlines() if ln.startswith("step=land ")), "")


def pending(repo):
    """The pending landing records in `repo`'s shared git dir (wf_land, step 3)."""
    return sorted((Path(repo) / ".git").glob("sikstack-land.*.pending"))


def main_version(repo):
    git(repo, "fetch", "-q", "origin")
    return json.loads(git(repo, "show", f"origin/main:{PLUGIN_JSON}"))["version"]


def main_headings(repo):
    git(repo, "fetch", "-q", "origin")
    return [ln[3:] for ln in git(repo, "show", f"origin/main:{CHANGELOG}").splitlines() if ln.startswith("## ")]


def solo(repo, env):
    assert run(repo, env, "pr", "team", "--record", "solo", "--evidence", "one owner")[0] == 0


def case_serial(base):
    repo, _other = make(base, start="0.43.0")
    env = stub(base, base / "origin.git", {1: ("feat/x", "feat: one"), 2: ("feat/y", "feat: two"), 3: ("feat/z", "feat: three")})
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    for p, b, to, text in (("P2", "feat/y", "0.44.0", "Branch two."), ("P3", "feat/z", "0.49.0", "Branch three, reserved.")):
        assert sik(repo, "phase", "new", "--phase", p, "--name", f"Phase {p}", "--objective", "toy")[0] == 0
        assert sik(repo, "pr", "branch", p, "--name", b)[0] == 0
        bump(repo, to, text)
    for p, n in (("P1", 1), ("P2", 2), ("P3", 3)):
        closable(repo, env, p, n)
    git(repo, "switch", "-q", "feat/x")
    head0, main0 = git(repo, "rev-parse", "HEAD"), git(base / "origin.git", "rev-parse", "main")
    _rc, dry = run(repo, env, "close", "P1", "--dry-run")
    check("serial: close --dry-run prints the landing as due and lands nothing (the branch and main unmoved)",
          land_line(dry) == "step=land state=due -- would land host:feat/x (its branch moved a release), numbered above its base"
          and git(repo, "rev-parse", "HEAD") == head0 and git(base / "origin.git", "rev-parse", "main") == main0, dry)
    lines, versions = [], []
    for p, b in (("P1", "feat/x"), ("P2", "feat/y"), ("P3", "feat/z")):
        git(repo, "switch", "-q", b)
        rc, out = run(repo, env, "close", p)
        lines.append(land_line(out))
        versions.append(main_version(repo))
        if p == "P2":
            two = entry_of(repo, "0.45.0 — 2026-12-11")
    check("serial: three closes back to back each print step=land state=done and land 0.44.0, 0.45.0, 0.46.0 (the "
          "reserved 0.49.0 numbered by its minor bump above 0.45.0)",
          all(ln.startswith("step=land state=done -- landed host:feat/") for ln in lines)
          and versions == ["0.44.0", "0.45.0", "0.46.0"] and "as 0.45.0" in lines[1] and "as 0.46.0" in lines[2],
          f"{lines} {versions}")
    subjects = git(repo, "log", "--first-parent", "--format=%s", "origin/main").splitlines()[:3]
    body = git(repo, "log", "-1", "--format=%b", "origin/main")
    hs = main_headings(repo)
    check("serial: the second's entry reads `## 0.45.0` with its text byte-unchanged; git log --first-parent origin/main "
          "holds three `Merge pull request #N from acme/<branch>` commits (the PR title below); one heading per number",
          two == "## 0.45.0 — 2026-12-11\n\n- Branch two.\n\n"
          and subjects == ["Merge pull request #3 from acme/feat/z", "Merge pull request #2 from acme/feat/y",
                           "Merge pull request #1 from acme/feat/x"] and body == "feat: three"
          and [h.split(" ")[0] for h in hs] == ["0.46.0", "0.45.0", "0.44.0", "0.43.0"],
          f"two={two!r} subjects={subjects} body={body!r} headings={hs}")
    log = gh_log(env)
    writes = [ln for ln in log if not ln.startswith(("pr view https://", "pr checks https://"))]
    check("serial: the close made no GitHub write -- every call the stub gh saw is a read (pr view, pr checks)",
          not writes and len(log) >= 6, f"writes={writes}")
    pj = json.loads((repo / ".sikstack/works/phases/active/P1/phase.json").read_text(encoding="utf-8"))
    entry = pj["pr"]["branches"][0]
    check("serial: the landed PR's entry records merged with GitHub's merge commit (the landing's); no pending landing "
          "record is left after the three verified landings",
          entry.get("state") == "merged" and entry.get("merge_sha") == git(repo, "rev-parse", "origin/main~2")
          and not pending(repo), f"{json.dumps(entry)} {pending(repo)}")


def case_verify(base):
    repo, other = make(base, start="0.43.0")
    env = stub(base, base / "origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    rc, out = run(repo, env, "close", "P1", patch="dup", arg=str(other))
    check("verify: a taken number hand-pushed to main between the push and the verify stops the close at land with the "
          "fix, never close=done", land_line(out) == "step=land state=stop" and "close=done" not in out
          and "stop=land do=the changelog set (rel/CHANGELOG.md) at origin/main" in out and "holds `## 0.44.0` 2 times" in out
          and "follow-up PR" in out, out)
    do = next((ln for ln in out.splitlines() if ln.startswith("stop=land do=")), "")
    kept = len(pending(repo)) == 1
    rc2, out2 = run(repo, env, "close", "P1")
    fix, at = do.rsplit("; then sikstack close P1", 1)[0], (pending(repo) or [Path("none")])[0].resolve()
    check("verify (a): the rerun reads the PR merged and stops again at land with the same fix, then the record's one "
          "exit (its path and rm), never close=done (the stopped landing's pending record kept)",
          land_line(out2) == "step=land state=stop" and do and "close=done" not in out2
          and f"{fix}; this re-check is the pending landing record {at}: " in out2.splitlines()[-1]
          and out2.splitlines()[-1].startswith(fix) and f"(rm {at}); then rerun; then sikstack close P1" in out2
          and kept and len(pending(repo)) == 1, out2)
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
    rc4, out4 = run(repo, env, "pr", "land", f"{URL}1")
    gone = not pending(repo)
    rc3, out3 = run(repo, env, "close", "P1")
    check("verify (a'): after a follow-up push to main that leaves one `## 0.44.0`, pr land on the merged PR says landed "
          "(the record's landing holds) and removes the record; the close rerun then reads land done",
          rc4 == 0 and f"landed=host:feat/x version=0.44.0 merge=" in out4 and gone
          and main_headings(repo)[:2] == ["0.44.0 — 2026-12-11", "0.43.0 — 2026-12-01"]
          and land_line(out3) == "step=land state=done", f"{out4} / {out3}")
    rc5, out5 = run(repo, env, "pr", "land", f"{URL}1", "--release", "rel/none.json:rel/CHANGELOG.md")
    check("verify: pr land on a merged PR whose landing was seen verified (no record), --release given or not: merged=, "
          "no engine landing left unverified, exit 0",
          rc5 == 0 and out5.splitlines()[-1] == f"merged=host:feat/x url={URL}1 -- merged on GitHub; no engine landing "
          "of it is left unverified here" and "stop=" not in out5, out5)


def case_killed(base):
    """(b) the holder killed between its push to main and the verify: no verify ran; the rerun runs it."""
    for name, patch in (("clean", "kill"), ("taken", "killdup")):
        repo, other = make(base / name, start="0.43.0")
        env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: one")})
        solo(repo, env)
        bump(repo, "0.44.0", "Branch one.")
        closable(repo, env, "P1", 1)
        rc, out = run(repo, env, "close", "P1", patch=patch, arg=str(other))
        pushed = main_version(repo) == "0.44.0" and rc == 9 and "step=" not in out and len(pending(repo)) == 1
        rc2, out2 = run(repo, env, "close", "P1")
        if name == "clean":
            check("killed (b): a merge pushed with no verify (the holder killed first, its pending record present) reads "
                  "land done on the rerun once main holds the number once, the record removed",
                  pushed and land_line(out2) == "step=land state=done -- host:feat/x holds 0.44.0 once on its base"
                  and not pending(repo), f"{out} / {out2}")
            continue
        hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
        rc3, out3 = run(repo, env, "close", "P1")
        check("killed (b): the same with the number taken on main before the kill: the rerun stops at land (holds "
              "`## 0.44.0` 2 times), never close=done; after the follow-up push it reads land done",
              pushed and land_line(out2) == "step=land state=stop" and "holds `## 0.44.0` 2 times" in out2
              and "close=done" not in out2
              and land_line(out3) == "step=land state=done -- host:feat/x holds 0.44.0 once on its base", f"{out2} / {out3}")


def case_rerun(base):
    """(c) a stop after the engine pushed the settled branch: the rerun reaches land, not reread; (d) a refused settle
    (a lowered version): its fix, then the rerun, lands."""
    repo, _other = make(base / "pushed", start="0.43.0")
    env = stub(base / "pushed", base / "pushed/origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    bump(repo, "0.49.0", "Reserved.")
    closable(repo, env, "P1", 1)
    hook = base / "pushed/origin.git/hooks/pre-receive"
    hook.write_text('#!/bin/sh\nwhile read o n r; do [ "$r" = refs/heads/main ] && { echo "protected branch" >&2; exit 1; }; done\nexit 0\n')
    hook.chmod(0o755)
    rc, out = run(repo, env, "close", "P1")
    rc2, out2 = run(repo, env, "close", "P1")
    pj = json.loads((repo / ".sikstack/works/phases/active/P1/phase.json").read_text(encoding="utf-8"))
    check("rerun (c): a land stop after the engine pushed its settled branch (0.49.0 renumbered 0.44.0) records that head, "
          "so the rerun reads reread done and stops at land again, not at reread",
          land_line(out) == "step=land state=stop" and "its branch feat/x is pushed at" in out
          and "step=reread state=done -- unchanged since the draft" in out2.splitlines()
          and land_line(out2) == "step=land state=stop" and "stop=reread" not in out2
          and pj["pr"]["branches"][0]["head"] == git(repo, "rev-parse", "origin/feat/x"), f"{out} / {out2}")
    repo, _other = make(base / "lower", start="0.43.0")
    env = stub(base / "lower", base / "lower/origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    bump(repo, "0.42.0", "Lowered.")
    closable(repo, env, "P1", 1)
    rc, out = run(repo, env, "close", "P1")
    v1 = main_version(repo)
    fix = (f"re-record it once pushed: sikstack pr record P1 --branch feat/x --url {URL}1; then sikstack close P1")
    set_version(repo, PLUGIN_JSON, "0.44.0")
    write_cl = (repo / CHANGELOG).read_text(encoding="utf-8").replace("## 0.42.0 — ", "## 0.44.0 — ", 1)
    (repo / CHANGELOG).write_text(write_cl, encoding="utf-8")
    commit(repo, "fix: raise the version")
    git(repo, "push", "-q", "origin", "feat/x")
    rrc, rout = run(repo, env, "pr", "record", "P1", "--branch", "feat/x", "--url", f"{URL}1")
    rc2, out2 = run(repo, env, "close", "P1")
    check("rerun (d): a lowered version's refused settle names its fix (raise it, push, re-record, rerun); doing it "
          "leads back to land done, landed 0.44.0",
          land_line(out) == "step=land state=stop" and "is not a major, minor or patch step above 0.43.0" in out
          and "raise it to one" in out and out.splitlines()[-1].endswith(fix) and v1 == "0.43.0" and main_version(repo) == "0.44.0"
          and rrc == 0 and land_line(out2).startswith("step=land state=done -- landed host:feat/x as 0.44.0"),
          f"{out} / {rout} / {out2}")


def worktrees(base, repo, env, names):
    for n, b in enumerate(names, 1):
        wt = base / f"wt-{n}"
        git(repo, "worktree", "add", "-q", "-b", b, str(wt), "origin/main")
        bump(wt, "0.44.0", f"Worktree {n}.", branch=b)
    return [base / f"wt-{n}" for n in range(1, len(names) + 1)]


def case_concurrent(base):
    repo, _other = make(base, start="0.43.0")
    env = stub(base, base / "origin.git", {1: ("feat/a", "feat: a"), 2: ("feat/b", "feat: b")})
    solo(repo, env)
    worktrees(base, repo, env, ["feat/a", "feat/b"])
    procs = [subprocess.Popen([sys.executable, __file__, "--drive", str(PLUGIN), "slow", "30", "--", "pr", "land", f"{URL}{n}"],
                              cwd=str(repo), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env) for n in (1, 2)]
    outs = [p.communicate(timeout=240)[0] for p in procs]
    waiter = [i for i, o in enumerate(outs) if "land: waited " in o]
    holder = procs[1 - waiter[0]].pid if len(waiter) == 1 else None
    landed = sorted(ln.split(" version=")[1].split(" ")[0] for o in outs for ln in o.splitlines() if ln.startswith("landed="))
    check("concurrent: two landings started together from two worktrees of one repo: one waits on the lock in the shared "
          "git dir (naming the other's pid), both land, 0.44.0 and 0.45.0, the lock gone after",
          all(p.returncode == 0 for p in procs) and len(waiter) == 1
          and f"waiting on the landing lock held by pid {holder} on " in outs[waiter[0]]
          and landed == ["0.44.0", "0.45.0"] and main_version(repo) == "0.45.0"
          and not list((repo / ".git").glob("sikstack-land.lock*")) and not pending(repo), "\n---\n".join(outs))


def case_clones(base):
    repo, _other = make(base, start="0.43.0")
    clone = base / "clone2"
    git(base, "clone", "-q", str(base / "origin.git"), str(clone))
    assert sik(clone, "init")[0] == 0
    env = stub(base, base / "origin.git", {1: ("feat/a", "feat: a"), 2: ("feat/b", "feat: b")})
    solo(repo, env)
    solo(clone, env)
    git(repo, "switch", "-q", "-c", "feat/a", "origin/main")
    bump(repo, "0.44.0", "Clone one.")
    git(clone, "switch", "-q", "-c", "feat/b", "origin/main")
    bump(clone, "0.44.0", "Clone two.")
    first = json.dumps({"argv": [sys.executable, str(ENG), "pr", "land", f"{URL}1"], "cwd": str(repo)})
    rc, out = run(clone, env, "pr", "land", f"{URL}2", patch="race", arg=first)
    check("clones: two clones (no shared lock) settle against one main: the first lands 0.44.0 while the second waits to "
          "push; the second's push is refused [rejected] (fetch first), it re-fetches, re-numbers and lands 0.45.0",
          rc == 0 and "race: landed=host:feat/a version=0.44.0" in out and "[rejected] (fetch first)" in out
          and "re-fetching and re-numbering (try 2 of 3)" in out and "version=0.44.0->0.45.0" in out
          and "landed=host:feat/b version=0.45.0" in out and main_version(repo) == "0.45.0"
          and git(repo, "log", "--first-parent", "--format=%s", "-2", "origin/main").splitlines()
          == ["Merge pull request #2 from acme/feat/b", "Merge pull request #1 from acme/feat/a"]
          and not pending(repo) and not pending(clone), f"{out} {pending(repo)} {pending(clone)}")


def case_lock(base):
    repo, _other = make(base, start="0.43.0")
    env = stub(base, base / "origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    common = repo / ".git"
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    import socket
    (common / "sikstack-land.lock").write_text(json.dumps({"pid": dead.pid, "host": socket.gethostname(), "what": "old",
                                                            "at": "2026-12-11T00:00:00+09:00"}))
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    check("lock: a dead holder on this host is taken over with a line, and the landing goes on (0.44.0)",
          rc == 0 and f"took over the landing lock {common.resolve()}/sikstack-land.lock from pid {dead.pid}" in out
          and "landed=host:feat/x version=0.44.0" in out and not (common / "sikstack-land.lock").exists(), out)
    repo2, _o2 = make(base / "bad", start="0.43.0")
    env2 = stub(base / "bad", base / "bad/origin.git", {1: ("feat/x", "feat: one")})
    solo(repo2, env2)
    bump(repo2, "0.44.0", "Branch one.")
    (repo2 / ".git/sikstack-land.lock").write_text("not a lock\n")
    rc, out = run(repo2, env2, "pr", "land", f"{URL}1", patch="wait", arg="1")
    check("lock: a file that does not read as a lock is a live holder: waited on, then a stop naming it, the file kept",
          rc == 1 and "waiting on the landing lock held by a file that does not read as a landing lock" in out
          and "stop=land do=the landing lock" in out and (repo2 / ".git/sikstack-land.lock").read_text() == "not a lock\n"
          and main_version(repo2) == "0.43.0", out)


def case_fallback(base):
    repo, _other = make(base, start="0.43.0")
    origin = base / "origin.git"
    env = stub(base, origin, {1: ("feat/x", "feat: one")}, merge=True)
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    hook = origin / "hooks/pre-receive"
    hook.write_text('#!/bin/sh\nwhile read o n r; do [ "$r" = refs/heads/main ] && { echo "protected branch" >&2; exit 1; }; done\nexit 0\n')
    hook.chmod(0o755)
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    writes = [ln for ln in gh_log(env) if not ln.startswith("pr view ")]
    check("fallback: a push to main refused for another reason (a protected branch) falls back to gh pr merge --merge "
          "--match-head-commit, said; the one GitHub write; verified 0.44.0, no pending record left",
          rc == 0 and "[remote rejected]" in out and "falling back to gh pr merge" in out
          and "landed=host:feat/x version=0.44.0" in out and len(writes) == 1
          and writes[0].startswith(f"pr merge {URL}1 --merge --match-head-commit ") and main_version(repo) == "0.44.0"
          and not pending(repo), f"{out} / {writes} / {pending(repo)}")
    repo, other = make(base / "killed", start="0.43.0")
    env = stub(base / "killed", base / "killed/origin.git", {1: ("feat/x", "feat: one")}, merge=True)
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    (base / "killed/origin.git/hooks/pre-receive").write_text(hook.read_text())
    (base / "killed/origin.git/hooks/pre-receive").chmod(0o755)
    rc, out = run(repo, env, "pr", "land", f"{URL}1", patch="kill")
    left = pending(repo)
    rec = json.loads(left[0].read_text(encoding="utf-8")) if len(left) == 1 else {}
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    check("fallback: the holder killed after gh pr merge, before its verify: its record names no merge (GitHub's); pr "
          "land on the merged PR checks it at GitHub's merge commit, landed= 0.44.0, the record removed",
          rc == 9 and rec.get("merge", "x") is None and main_version(repo) == "0.44.0" and rc2 == 0
          and out2.splitlines()[-1].startswith("landed=host:feat/x version=0.44.0 ") and not pending(repo),
          f"{out} / {rec} / {out2}")


def case_hold_guard(base):
    repo, _other = make(base, start="0.43.0")
    env = stub(base, base / "origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    pj = repo / ".sikstack/works/phases/active/P1/phase.json"
    data = json.loads(pj.read_text(encoding="utf-8"))
    data.setdefault("pass_record", True)
    data["pr"]["branches"][0]["url"] = f"{URL}1"
    pj.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    held = "stop=land do=https://github.com/acme/rel/pull/1 is P1's recorded PR and P1's review has not passed"
    check("hold: a PR recorded on an active stamped phase whose review has not passed is refused, nothing pushed",
          rc == 1 and held in out and main_version(repo) == "0.43.0", out)
    alts = ("https://github.com/ACME/rel/pull/1", f"{URL}1/")
    cfg = Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"
    cfg_data = json.loads(cfg.read_text(encoding="utf-8"))
    for alt in alts:
        cfg_data["prs"][alt] = cfg_data["prs"][f"{URL}1"]  # gh answers the other spelling as the same PR, its URL GitHub's
    cfg.write_text(json.dumps(cfg_data), encoding="utf-8")
    outs = [run(repo, env, "pr", "land", alt) for alt in alts]
    check("hold (x): the same PR typed as another spelling (a cased owner, a trailing /) is refused exactly as the recorded "
          "spelling is (gh's URL is the one the hold reads), nothing pushed",
          all(rc == 1 and held in o and "landed=" not in o for rc, o in outs) and main_version(repo) == "0.43.0"
          and not pending(repo), " / ".join(o for _rc, o in outs))
    outs = []
    for spelled in SPELLINGS:  # (z2) the entry recorded as gh accepts it, not as gh returns it
        alias(env, spelled)
        data["pr"]["branches"][0]["url"] = spelled
        pj.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        outs += [(spelled, typed, *run(repo, env, "pr", "land", typed)) for typed in (spelled, f"{URL}1")]
    check("hold (z2): an entry recorded as .../pull/1/files, http://, www. or #fragment: pr land with that spelling and "
          "with gh's own each refused with the hold line (rc 1), nothing pushed, main still 0.43.0",
          len(outs) == 8 and all(rc == 1 and held in o and "landed=" not in o for _s, _t, rc, o in outs)
          and main_version(repo) == "0.43.0" and not pending(repo), " / ".join(f"{s} {t}: {o}" for s, t, _rc, o in outs))
    hook = {"session_id": "t", "hook_event_name": "PreToolUse", "tool_name": "Bash", "agent_type": "sikstack:slice-executor",
            "tool_input": {"command": f"sikstack pr land {URL}1"}, "cwd": str(repo)}
    proc = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "guard.py")], input=json.dumps(hook), capture_output=True,
                          text=True, env=dict(ENV, CLAUDE_PROJECT_DIR=str(repo)), cwd=str(repo))
    help_hook = dict(hook, tool_input={"command": "sikstack pr land --help"})
    proc2 = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "guard.py")], input=json.dumps(help_hook), capture_output=True,
                           text=True, env=dict(ENV, CLAUDE_PROJECT_DIR=str(repo)), cwd=str(repo))
    check("guard: an executor is denied sikstack pr land (an orchestrator command), its --help passes",
          '"deny"' in proc.stdout and "sikstack pr land" in proc.stdout and '"deny"' not in proc2.stdout, proc.stdout + proc2.stdout)
    odd, huge = "https://www./acme/rel/pull/1", URL + "1" * 5000  # no key: an empty host, a number past 9 digits
    cfg_data["prs"][odd] = dict(cfg_data["prs"][f"{URL}1"], url=odd)
    cfg.write_text(json.dumps(cfg_data), encoding="utf-8")
    outs = []
    for urls, typed in (([huge, f"{URL}1"], f"{URL}1"), ([odd], odd)):
        data["pr"]["branches"] = [dict(data["pr"]["branches"][0], url=u) for u in urls]
        pj.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        outs.append(run(repo, env, "pr", "land", typed))
    check("hold: an entry whose number passes 9 digits names no PR (the next entry holds), no traceback; gh's URL with "
          "no key stops (fix gh); nothing pushed", outs[0][0] == 1 and held in outs[0][1] and outs[1][0] == 1
          and "names no URL of its PR #1" in outs[1][1] and main_version(repo) == "0.43.0", " / ".join(o for _r, o in outs))
    git(repo, "push", "-q", "origin", "feat/x:main", ok=False)  # merged (fails only where the odd URL landed it)
    at = repo / ".git/sikstack-land.1.pending"
    at.write_text(json.dumps({"number": 1, "url": huge, "base": "main", "merge": None, "pairs": []}), encoding="utf-8")
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    check("record: a merged PR's pending record whose URL's number passes 9 digits stops naming it and its rm, kept",
          rc == 1 and f"{at.name} does not read as" in out and "(rm " in out and at.exists(), out)


def case_unchanged(base):
    repo, _other = make(base, start="0.43.0")
    env = stub(base, base / "origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    write_app = repo / "app.txt"
    write_app.write_text("line1\nchanged\n", encoding="utf-8")
    commit(repo, "fix: app only")
    git(repo, "push", "-q", "-u", "origin", "HEAD")
    closable(repo, env, "P1", 1)
    rc, out = run(repo, env, "close", "P1")
    want = (f"stop=land do=land host:feat/x by its repo's custom (its CLAUDE.md, AGENTS.md or CONTRIBUTING; none stated: "
            f"gh pr merge {URL}1 with the repo's one allowed method); then sikstack close P1")
    check("unchanged: a branch that did not move its version stops at land with today's hand text, nothing pushed",
          land_line(out) == "step=land state=stop" and want in out.splitlines() and main_version(repo) == "0.43.0", out)
    assert run(repo, env, "pr", "team", "--record", "team", "--evidence", "a team")[0] == 0
    bump(repo, "0.44.0", "Team change.")
    assert run(repo, env, "pr", "record", "P1", "--url", f"{URL}1")[0] == 0
    rc, out = run(repo, env, "close", "P1")
    check("unchanged: a team repo's land reads skipped (the team merges), even for a moved release; nothing pushed",
          land_line(out) == "step=land state=skipped -- the team merges" and main_version(repo) == "0.43.0", out)


def run_cases(cases) -> int:
    """Run `cases` (`(name, fn)`; the ones named after the plugin folder in argv, else all), each in its own folder of
    one temp dir under a private git config: exit 1 when any check failed. Each land_*_test.py runs its own."""
    base = Path(tempfile.mkdtemp(prefix="land-test-"))
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1")
        only = sys.argv[2:]
        for name, fn in cases:
            if only and name not in only:
                continue
            d = base / name
            d.mkdir()
            try:
                fn(d)
            except Exception as exc:  # noqa: BLE001 - a broken setup is a failed case, never a crash
                check(f"case {name} ran", False, repr(exc))
        return 1 if FAILS else 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


CASES = (("serial", case_serial), ("verify", case_verify), ("killed", case_killed), ("rerun", case_rerun),
         ("concurrent", case_concurrent), ("clones", case_clones), ("lock", case_lock), ("fallback", case_fallback),
         ("hold", case_hold_guard), ("unchanged", case_unchanged))

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
