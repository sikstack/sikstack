#!/usr/bin/env python3
"""The landing's merged side (0.51.0): a PR already merged, re-checked only when an engine landing of it is left
unverified, the one with a pending record in the repo's shared git dir (wf_land.verify_merged). The scratch repos, the
stub `gh` and the helpers are land_test's; nothing leaves this machine. A "stopped" landing below is an engine landing
of 0.44.0 whose verify found a duplicate `## 0.44.0` injected on main (land_test's `dup`): its record kept.

- hand: a pre-release, and a branch adding two changelog entries (releases the rule cannot number), stop at `land`
  with the same hand text, nothing pushed; `pr base-in` takes main in as before 0.51.0 (up to date; merged, kept);
  (h) merged by hand as that text says (no record), `pr land` on the merged PR exits 0 with no `stop=` and the close
  reads `land` done;
- merged: (e) a merge that itself holds its number twice stops close #1 and its rerun, then reads `land` done after
  the follow-up (the record removed); (f) a stopped landing whose main then holds a heading above its version stops
  until main's version is raised to it; (g) a PR merged by hand into a stacked base since deleted: no record, nothing
  fetched, `land` done;
- main: (i) a stray heading byte-identical to the branch's own stops every rerun until a follow-up leaves one; (j) a
  stale origin/HEAD changes nothing; (k) a failed fetch stops `pr land`; (l) main moving the recorded version file
  later: the number check only, `landed=` naming the record's merge (gh names none); (m) a follow-up raising only the
  version file stops until its heading is there; (retarget) a PR recorded on feat/a, landed by `pr land` on GitHub's
  base main: the close reads the record's base, so it and `pr land` agree;
- record: (n) a `changelog/` archive holding `## 2.1.0` never stops the rerun; (r) a release folder with a second
  JSON file still stops on a version raised with no heading; a stale record of a landing killed before its push (the
  PR open) is replaced and the landing verified; a malformed record stops naming its file, kept;
- norecord: (o) a package the PR never touched, (p) a live stacked base, (q) a rewritten stacked base, (r') two JSON
  files and a later raise, (s) two version files bumped together: merged with no engine landing left unverified,
  `land` done and `pr land` `merged=` (exit 0);
- exit: every stop while a record is pending names the record and its `rm` (the one exit), and after the `rm` the
  rerun reads done: (t) a stacked base merged and deleted on origin, (u) a release folder main moved; (v) a try whose
  push to main was refused leaves no record, so a hand merge after a later stop reads done; (w) `pr land` with another
  spelling of the PR's URL finds its record (the PR number and gh's URL) and stops while main holds the number twice;
  (y) another repo's merged PR with the same number, and (y') one differing only in its owner, read as no record
  (`merged=`, exit 0), the record kept;
- spelled: (z1) an entry recorded as `.../pull/1/files`, `http://`, `www.` or `#fragment` (gh reads each as PR #1):
  the close's rerun after a stopped landing finds the record by the PR the URL names (host, owner, repo, number), so
  it stops naming the record and its `rm` while main holds the number twice, then reads `land` done, the record gone;
- edit: a branch adding one entry and editing an older heading is the hand's (one count of added entries): `land`
  stops with the hand text, nothing pushed; `pr base-in` aborts on the changelog as before.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 66b, or alone:

    python3 plugins/sikstack/tests/land_merged_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from land_test import (  # noqa: E402
    alias, bump, closable, hand_push, land_line, main_headings, main_version, pending, run, run_cases, solo,
    SPELLINGS, stub, URL,
)
from base_in_check import (  # noqa: E402
    add_entry, CHANGELOG, check, commit, git, make, PLUGIN_JSON, set_version, sik, write,
)

HAND = ("stop=land do=land host:feat/x by its repo's custom (its CLAUDE.md, AGENTS.md or CONTRIBUTING; none stated: gh "
        f"pr merge {URL}1 with the repo's one allowed method); then sikstack close P1")
FIX = "in a follow-up PR make origin/main's version the highest heading, held once"
NONE = f"merged=host:feat/x url={URL}1 -- merged on GitHub; no engine landing of it is left unverified here"


def gh_says(env, n, **view) -> None:
    """The stub gh answers PR `n`'s `pr view` with these fields over what it reads from the origin."""
    cfg = Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["prs"][f"{URL}{n}"]["view"] = view
    cfg.write_text(json.dumps(data), encoding="utf-8")


def stop_line(out):
    return next((ln for ln in out.splitlines() if ln.startswith("stop=")), "")


def hand_merge(other):
    git(other, "fetch", "-q", "origin")
    git(other, "merge", "-q", "--no-ff", "-m", "Merge pull request #1 from acme/feat/x", "origin/feat/x")
    git(other, "push", "-q", "origin", "HEAD:main")


def on_main(repo, other, files: dict, msg: str):
    """Put `files` on main before the branch's bump (feat/x still holds main there)."""
    for rel, text in files.items():
        write(repo, rel, text)
    commit(repo, msg)
    git(repo, "push", "-q", "origin", "HEAD:main")
    git(other, "pull", "-q", "--ff-only", "origin", "main")


def follow_up(other, msg, version=None, heading=None):
    """A follow-up on main: the version file raised and/or a heading added."""
    if version:
        set_version(other, PLUGIN_JSON, version)
    if heading:
        add_entry(other, CHANGELOG, f"{heading} — 2026-12-12", "A follow-up.")
    commit(other, msg)
    git(other, "push", "-q", "origin", "main")


def stopped(base, name, files=None):
    """An engine landing of 0.44.0 (`files` put on main first) stopped at its verify by a duplicate `## 0.44.0` pushed
    to main from `other`: `(repo, other, env, out)`, its pending record kept."""
    repo, other = make(base / name, start="0.43.0")
    env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: one")})
    if files:
        on_main(repo, other, files, "chore: on main")
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    _rc, out = run(repo, env, "close", "P1", patch="dup", arg=str(other))
    assert land_line(out) == "step=land state=stop", out
    return repo, other, env, out


def case_hand(base):
    """A moved release the rule cannot number (a pre-release, two new changelog entries) is the repo's custom's: the
    close stops at land with today's hand text, nothing pushed; `pr base-in` takes main in as before 0.51.0 (main
    unmoved: up to date; moved without a release: merged, the version kept)."""
    for name in ("pre", "two"):
        repo, other = make(base / name, start="0.43.0")
        env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: one")})
        solo(repo, env)
        if name == "pre":
            bump(repo, "0.44.0-rc.1", "A release candidate.")
        else:
            set_version(repo, PLUGIN_JSON, "0.44.0")
            add_entry(repo, CHANGELOG, "0.44.0 — 2026-12-10", "First release on the branch.")
            commit(repo, "feat: first")
            bump(repo, "0.45.0", "Second release on the branch.")
        closable(repo, env, "P1", 1)
        head0 = git(repo, "rev-parse", "HEAD")
        rc, out = run(repo, env, "close", "P1")
        check(f"hand ({name}): a {'pre-release' if name == 'pre' else 'branch adding two changelog entries'} is left to the "
              "repo's custom: land stops with today's hand text, the branch and main unmoved",
              land_line(out) == "step=land state=stop" and HAND in out.splitlines() and main_version(repo) == "0.43.0"
              and git(repo, "rev-parse", "HEAD") == head0 == git(repo, "rev-parse", "origin/feat/x"), out)
        mine = json.loads((repo / PLUGIN_JSON).read_text(encoding="utf-8"))["version"]
        rc, out = sik(repo, "pr", "base-in", "P1")
        (other / "app.txt").write_text("line1\nline2 on main\nline3\n", encoding="utf-8")
        commit(other, "fix: main moved")
        git(other, "push", "-q", "origin", "main")
        rc2, out2 = sik(repo, "pr", "base-in", "P1")
        check(f"hand ({name}): pr base-in takes main in as before 0.51.0: main unmoved, up to date; main moved without a "
              f"release, merged with {mine} kept",
              rc == 0 and out.splitlines()[-1] == "result=up-to-date -- feat/x already holds origin/main"
              and rc2 == 0 and f"release=rel version_file={PLUGIN_JSON} version={mine} (kept)" in out2.splitlines()
              and "result=merged" in out2 and git(repo, "rev-parse", "HEAD^1") == head0
              and json.loads((repo / PLUGIN_JSON).read_text(encoding="utf-8"))["version"] == mine, f"{out} / {out2}")
        hand_merge(other)
        rc3, out3 = run(repo, env, "pr", "land", f"{URL}1")
        rc4, out4 = run(repo, env, "close", "P1")
        check(f"hand ({name}) (h): landed by hand as the stop says (no record), pr land on the merged PR exits 0 with no "
              "stop= (merged=, no engine landing left unverified); the close rerun reads land done",
              rc3 == 0 and "stop=" not in out3 and out3.splitlines()[-1] == NONE and not pending(repo)
              and land_line(out4) == "step=land state=done", f"{out3} / {out4}")


def case_merged(base):
    """(e), (f), (g) of the module text."""
    repo, other = make(base / "stray", start="0.43.0")
    env = stub(base / "stray", base / "stray/origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    hand_push(other, "main", CHANGELOG, "0.44.0")  # a stray `## 0.44.0` on main, its plugin.json still 0.43.0
    _rc, out = run(repo, env, "close", "P1")
    _rc, out2 = run(repo, env, "close", "P1")
    kept = len(pending(repo)) == 1
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
    _rc, out3 = run(repo, env, "close", "P1")
    check("merged (e): a landing merge that itself holds `## 0.44.0` twice stops close #1 (at the landing merge) and its "
          "rerun (at origin/main), the record kept; after the follow-up leaving one, close #2 reads land done, the record "
          "removed",
          land_line(out) == "step=land state=stop" and "at the landing merge" in out and "holds `## 0.44.0` 2 times" in out
          and land_line(out2) == "step=land state=stop" and "holds `## 0.44.0` 2 times" in out2 and FIX in out2 and kept
          and land_line(out3) == "step=land state=done -- host:feat/x holds 0.44.0 once on its base" and not pending(repo),
          f"{out} / {out2} / {out3}")
    repo, other, env, _out = stopped(base, "above")
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
    follow_up(other, "docs: main's next heading", heading="0.45.0")
    _rc, out = run(repo, env, "close", "P1")
    follow_up(other, "chore: raise the version to it", version="0.45.0")
    _rc, out2 = run(repo, env, "close", "P1")
    check("merged (f): a stopped landing whose main then holds `## 0.45.0` above its version 0.44.0 stops the rerun (the "
          "follow-up PR the stop names); after main's version is raised to 0.45.0, the rerun reads land done",
          land_line(out) == "step=land state=stop"
          and "the changelog rel/CHANGELOG.md at origin/main" in out and "holds `## 0.45.0` above its version 0.44.0" in out
          and FIX in out and land_line(out2) == "step=land state=done -- host:feat/x holds 0.44.0 once on its base",
          f"{out} / {out2}")
    repo, other = make(base / "stacked", start="0.43.0")
    env = stub(base / "stacked", base / "stacked/origin.git", {1: ("feat/x", "feat: upper")})
    solo(repo, env)
    git(repo, "switch", "-q", "-c", "feat/a")
    bump(repo, "0.44.0", "Lower.")
    git(repo, "switch", "-q", "feat/x")
    git(repo, "merge", "-q", "--ff-only", "feat/a")
    bump(repo, "0.45.0", "Upper.")
    closable(repo, env, "P1", 1)
    _base(repo, "feat/a")
    git(repo, "switch", "-q", "feat/a")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge pull request #1 from acme/feat/x", "feat/x")
    merge = git(repo, "rev-parse", "HEAD")
    git(repo, "push", "-q", "origin", "feat/a", "feat/a:main")
    git(repo, "push", "-q", "origin", "--delete", "feat/a")  # the lower landed, its branch deleted on origin
    git(repo, "switch", "-q", "feat/x")
    gh_says(env, 1, state="MERGED", baseRefName="feat/a", mergeCommit={"oid": merge})  # GitHub keeps a merged PR's base
    _rc, out = run(repo, env, "close", "P1", patch="fetches")
    check("merged (g): a PR merged by hand into its stacked base feat/a, since deleted on origin: no record, nothing "
          "fetched, land reads done",
          land_line(out) == "step=land state=done" and "fetch: origin" not in out and "stop=land" not in out, out)


def _base(repo, base):
    """Record the phase's PR against `base` (the upper PR of a stack)."""
    pj = repo / ".sikstack/works/phases/active/P1/phase.json"
    data = json.loads(pj.read_text(encoding="utf-8"))
    data["pr"]["branches"][0]["base"] = base
    pj.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def case_main(base):
    """(i)-(m) and the retarget case of the module text."""
    repo, other = make(base / "identical", start="0.43.0")
    env = stub(base / "identical", base / "identical/origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    same = "0.44.0 — 2026-12-11"  # the branch's own heading line, byte for byte
    hand_push(other, "main", CHANGELOG, "0.44.0", heading=same)
    _rc, out = run(repo, env, "close", "P1")
    _rc, out2 = run(repo, env, "close", "P1")
    rc3, out3 = run(repo, env, "pr", "land", f"{URL}1")
    twice = main_headings(repo)[:2] == [same, same]
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True, heading=same)
    _rc, out4 = run(repo, env, "close", "P1")
    check("main (i): a stray heading byte-identical to the branch's own stops close #1, its rerun and pr land (rc=1, holds "
          "`## 0.44.0` 2 times); after a follow-up leaving one, close reads land done",
          land_line(out) == "step=land state=stop" and land_line(out2) == "step=land state=stop"
          and "holds `## 0.44.0` 2 times" in out2 and rc3 == 1 and "holds `## 0.44.0` 2 times" in stop_line(out3) and twice
          and land_line(out4) == "step=land state=done -- host:feat/x holds 0.44.0 once on its base",
          f"{out2} / {out3} / {out4}")
    repo, other = make(base / "stalehead", start="0.43.0")
    env = stub(base / "stalehead", base / "stalehead/origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    hand_push(other, "main", CHANGELOG, "0.44.0")
    run(repo, env, "close", "P1")
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master")  # a renamed default, not refreshed
    _rc, out = run(repo, env, "close", "P1")
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    check("main (j): with origin/HEAD naming a stale origin/master, the close rerun and pr land still stop (holds "
          "`## 0.44.0` 2 times)",
          land_line(out) == "step=land state=stop" and "holds `## 0.44.0` 2 times" in out
          and rc2 == 1 and "holds `## 0.44.0` 2 times" in stop_line(out2), f"{out} / {out2}")
    repo, other, env, _out = stopped(base, "fetchfail")
    git(repo, "remote", "set-url", "origin", str(base / "fetchfail/gone.git"))
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    check("main (k): a stopped landing whose rerun cannot fetch its base: pr land stops with the fetch line (rc=1), never "
          "merged=, the record kept",
          rc == 1 and stop_line(out).startswith("stop=land do=the fetch to verify the landing failed (")
          and "merged=" not in out and len(pending(repo)) == 1, out)
    repo, other, env, _out = stopped(base, "vfmoved")
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
    git(other, "mv", PLUGIN_JSON, "rel/plugin.json")
    commit(other, "refactor: move the manifest")
    git(other, "push", "-q", "origin", "main")
    gh_says(env, 1, mergeCommit=None)
    m = json.loads(pending(repo)[0].read_text())["merge"][:7]
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    check("main (l): a stopped landing, then a follow-up leaving one heading and moving the version file (main's own "
          "change): the number check only; gh naming no merge commit, pr land reads landed= 0.44.0 merge=<the record's>",
          rc2 == 0 and out2.splitlines()[-1].startswith(f"landed=host:feat/x version=0.44.0 merge={m} ")
          and not pending(repo), out2)
    repo, other, env, _out = stopped(base, "versiononly")
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
    follow_up(other, "chore: raise the version", version="0.45.0")  # the version file only: no `## 0.45.0` yet
    _rc, out2 = run(repo, env, "close", "P1")
    follow_up(other, "docs: its heading", heading="0.45.0")
    _rc, out3 = run(repo, env, "close", "P1")
    check("main (m): a follow-up raising only the version file to 0.45.0 still stops (holds `## 0.45.0` 0 times); after "
          "a follow-up adding `## 0.45.0`, the rerun reads land done",
          land_line(out2) == "step=land state=stop" and "holds `## 0.45.0` 0 times" in out2 and FIX in out2
          and land_line(out3) == "step=land state=done -- host:feat/x holds 0.44.0 once on its base", f"{out2} / {out3}")
    repo, other = make(base / "retarget", start="0.43.0")
    env = stub(base / "retarget", base / "retarget/origin.git", {1: ("feat/x", "feat: one")})
    git(repo, "push", "-q", "origin", "main:feat/a")  # the lower branch, alive on origin
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    _base(repo, "feat/a")  # recorded on feat/a; GitHub retargeted it to main (the stub), where pr land lands it
    rc0, out0 = run(repo, env, "pr", "land", f"{URL}1", patch="dup", arg=str(other))
    _rc, out = run(repo, env, "close", "P1")
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    check("main (retarget): a PR recorded on feat/a, landed by pr land on GitHub's base main and stopped (main holding "
          "`## 0.44.0` twice): the close reads the record's base, so it and pr land agree, both stop at origin/main",
          rc0 == 1 and land_line(out) == "step=land state=stop" and "at origin/main" in stop_line(out)
          and "holds `## 0.44.0` 2 times" in out and rc2 == 1 and "holds `## 0.44.0` 2 times" in stop_line(out2),
          f"{out0} / {out} / {out2}")


ARCHIVE = "# Older releases\n\n## 2.1.0 — 2026-01-01\n\n- Before the 0.x numbering.\n\n## 2.0.0 — 2025-12-01\n\n- Older.\n"
SCHEMA = json.dumps({"version": "1.0.0", "type": "object"}, indent=2) + "\n"


def case_record(base):
    """(n), (r), the stale record and the malformed one."""
    repo, other, env, _out = stopped(base, "archive", {"rel/changelog/01.md": ARCHIVE})
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
    _rc, out = run(repo, env, "close", "P1")
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    check("record (n): a release whose changelog/ archive holds `## 2.1.0` above its 0.44.0: its stopped landing's rerun, "
          "after the follow-up, reads land done (the archive never stops it), the record removed; pr land then merged=",
          land_line(out) == "step=land state=done -- host:feat/x holds 0.44.0 once on its base" and not pending(repo)
          and rc2 == 0 and out2.splitlines()[-1] == NONE, f"{out} / {out2}")
    repo, other, env, _out = stopped(base, "twojson", {"rel/schema.json": SCHEMA})
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
    follow_up(other, "chore: raise the version, no heading", version="0.45.0")
    _rc, out = run(repo, env, "close", "P1")
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    follow_up(other, "docs: its heading", heading="0.45.0")
    _rc, out3 = run(repo, env, "close", "P1")
    check("record (r): a release folder with a second JSON file (schema.json 1.0.0): its stopped landing, then a follow-up "
          "raising the version to 0.45.0 with no heading: the close rerun and pr land stop (holds `## 0.45.0` 0 times); "
          "after the heading, land done",
          land_line(out) == "step=land state=stop" and "holds `## 0.45.0` 0 times" in out
          and rc2 == 1 and "holds `## 0.45.0` 0 times" in stop_line(out2)
          and land_line(out3) == "step=land state=done -- host:feat/x holds 0.44.0 once on its base", f"{out} / {out2} / {out3}")
    repo, other = make(base / "stale", start="0.43.0")
    env = stub(base / "stale", base / "stale/origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    rc, out = run(repo, env, "close", "P1", patch="prekill")
    left, unmoved = pending(repo), main_version(repo) == "0.43.0"
    rec = json.loads(left[0].read_text(encoding="utf-8")) if len(left) == 1 else {}
    _rc, out2 = run(repo, env, "close", "P1")
    check("record (stale): a holder killed after writing its record, before its push to main, leaves the record (main "
          "unmoved, the PR open); the next close replaces it (said), lands 0.44.0, verified, no record left",
          rc == 9 and rec.get("url") == f"{URL}1" and rec.get("base") == "main" and unmoved and main_version(repo) == "0.44.0"
          and rec.get("pairs") == [{"version_file": PLUGIN_JSON, "changelog": CHANGELOG, "new": "0.44.0"}]
          and f"land: the pending record {left[0].resolve()} of an earlier landing of {URL}1 (the PR still open)" in out2
          and land_line(out2).startswith("step=land state=done -- landed host:feat/x as 0.44.0") and not pending(repo),
          f"{out} / {out2} / {rec}")
    repo, other, env, _out = stopped(base, "malformed")
    at = (pending(repo) or [repo / ".git/sikstack-land.none.pending"])[0]
    at.write_text("{not a record\n", encoding="utf-8")
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    check("record (malformed): a pending record that does not read as one stops pr land naming its file (rc=1), never "
          "deleted",
          rc == 1 and stop_line(out).startswith(f"stop=land do=the pending landing record {at.resolve()} does not read as "
                                                f"{URL}1's (not JSON)")
          and at.read_text(encoding="utf-8") == "{not a record\n", out)


def case_norecord(base):
    """(o), (p), (q), (r'), (s): merged with no engine landing left unverified."""
    repo, other = make(base / "unrelated", two=True, start="0.43.0")
    env = stub(base / "unrelated", base / "unrelated/origin.git", {1: ("feat/x", "feat: one")})
    git(other, "pull", "-q", "origin", "main")
    set_version(other, "rel2/package.json", "1.0.1")  # a package the PR never touches: 1.0.1, no heading
    commit(other, "chore: rel2 patch")
    git(other, "push", "-q", "origin", "main")
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    hand_merge(other)
    _rc, out = run(repo, env, "close", "P1")
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    check("norecord (o): main's other package out of step (rel2 1.0.1, no heading), the PR merged by hand: close land "
          "done, pr land merged= rc=0",
          land_line(out) == "step=land state=done" and rc2 == 0 and out2.splitlines()[-1] == NONE, f"{out} / {out2}")
    for name in ("alive", "rewritten"):
        repo, other = make(base / name, start="0.43.0")
        env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: upper")})
        solo(repo, env)
        git(repo, "switch", "-q", "-c", "feat/a")
        bump(repo, "0.44.0", "Lower.")
        git(repo, "switch", "-q", "feat/x")
        git(repo, "merge", "-q", "--ff-only", "feat/a")
        if name == "alive":
            bump(repo, "0.45.0", "Upper.")
        else:
            (repo / "app.txt").write_text("line1\nupper\nline3\n", encoding="utf-8")
            commit(repo, "fix: upper, no release")
            git(repo, "push", "-q", "-u", "origin", "HEAD")
        closable(repo, env, "P1", 1)
        _base(repo, "feat/a")
        git(other, "fetch", "-q", "origin")
        git(other, "switch", "-q", "-c", "feat/a", "origin/feat/a")
        git(other, "merge", "-q", "--no-ff", "-m", "Merge pull request #1 from acme/feat/x", "origin/feat/x")
        merge = git(other, "rev-parse", "HEAD")
        if name == "alive":  # the lower phase's work in progress: its version raised, no heading yet
            set_version(other, PLUGIN_JSON, "0.46.0")
            commit(other, "wip: lower raises its version")
            git(other, "push", "-q", "origin", "feat/a")
        else:  # pushed, then rewritten and force-pushed: this checkout never fetched the merge
            git(other, "push", "-q", "origin", "feat/a")
            git(other, "reset", "-q", "--hard", "HEAD^1")
            write(other, "notes2.txt", "rewritten\n")
            commit(other, "chore: lower rewritten")
            git(other, "push", "-q", "--force", "origin", "feat/a")
        gh_says(env, 1, state="MERGED", baseRefName="feat/a", mergeCommit={"oid": merge})
        _rc, out = run(repo, env, "close", "P1")
        rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
        check(f"norecord ({'p' if name == 'alive' else 'q'}): an upper PR merged by hand into feat/a, "
              f"{'alive on origin with a version raised and no heading' if name == 'alive' else 'since rewritten and force-pushed'}"
              ": close land done, pr land merged= rc=0, no record",
              land_line(out) == "step=land state=done" and rc2 == 0 and out2.splitlines()[-1] == NONE and not pending(repo),
              f"{out} / {out2}")
    repo, other = make(base / "twofiles2", start="0.43.0")
    env = stub(base / "twofiles2", base / "twofiles2/origin.git", {1: ("feat/x", "feat: one")})
    on_main(repo, other, {"rel/schema.json": SCHEMA}, "chore: schema")
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    hand_merge(other)
    follow_up(other, "chore: raise the version, no heading", version="0.45.0")
    _rc, out = run(repo, env, "close", "P1")
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    check("norecord (r'): two JSON files, the PR merged by hand, main then raising its version with no heading: no "
          "engine landing left unverified (main's push CI owns it): land done, pr land merged= rc=0",
          land_line(out) == "step=land state=done" and rc2 == 0 and out2.splitlines()[-1] == NONE, f"{out} / {out2}")
    repo, other = make(base / "twofiles", start="0.43.0")
    env = stub(base / "twofiles", base / "twofiles/origin.git", {1: ("feat/x", "feat: one")})
    on_main(repo, other, {"rel/package.json": json.dumps({"name": "rel", "version": "0.43.0"}, indent=2) + "\n"},
            "chore: package.json")
    solo(repo, env)
    set_version(repo, "rel/package.json", "0.44.0")
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    hand_merge(other)
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    check("norecord (s): two version files bumped together, merged by hand: pr land says merged= with the no-record "
          "reason (no claim about what the merge moved), rc=0",
          rc == 0 and out.splitlines()[-1] == NONE and "moved no version file" not in out, out)


def names_exit(out, at, base="main") -> bool:
    """`out`'s stop names the pending record's one exit: its path and its `rm`."""
    at = at.resolve()
    return (f"; this re-check is the pending landing record {at}: once origin/{base} holds the release as it should "
            f"(read it), or no push of this landing reached it, remove it (rm {at}); then rerun" in stop_line(out))


RACE = """#!/bin/sh
set -e
cd "$1"
git pull -q --ff-only origin main
echo more >> app.txt
git commit -qam 'fix: main moved'
git push -q origin HEAD:main
git fetch -q origin
git switch -q -c fx origin/feat/x
echo side > side.txt
git add side.txt
git commit -qm 'a teammate on the PR branch'
git push -q origin HEAD:feat/x
git switch -q main
"""


def case_exit(base):
    """(t) a gone stacked base, (u) a moved release folder, (v) a try refused because main moved, (w) another spelling
    of the PR's URL, (y) another repo's PR of the same number: every stop while a record is pending names the record
    and its rm, a record names only a push that may have reached the base, and only its own PR reads it."""
    repo, other = make(base / "stackgone", start="0.43.0")
    env = stub(base / "stackgone", base / "stackgone/origin.git", {1: ("feat/x", "feat: one")})
    git(repo, "push", "-q", "origin", "main:feat/a")  # the lower branch, alive on origin
    cfg = Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["prs"][f"{URL}1"]["base"] = "feat/a"
    cfg.write_text(json.dumps(data), encoding="utf-8")
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    _base(repo, "feat/a")
    rc0, _out = run(repo, env, "close", "P1", patch="kill")  # pushed to feat/a, killed before its verify
    at = (pending(repo) or [repo / ".git/none"])[0]
    merge = git(base / "stackgone/origin.git", "rev-parse", "feat/a")
    git(other, "fetch", "-q", "origin")
    git(other, "merge", "-q", "--no-ff", "-m", "Merge pull request #0 from acme/feat/a", "origin/feat/a")
    git(other, "push", "-q", "origin", "HEAD:main")
    git(other, "push", "-q", "origin", "--delete", "feat/a")  # the lower landed, its branch deleted on origin
    gh_says(env, 1, state="MERGED", baseRefName="feat/a", mergeCommit={"oid": merge})
    outs = [run(repo, env, "close", "P1")[1] for _ in range(2)]
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    kept = at.exists()
    at.unlink(missing_ok=True)
    _rc, out3 = run(repo, env, "close", "P1")
    rc4, out4 = run(repo, env, "pr", "land", f"{URL}1")
    check("exit (t): a landing into feat/a killed before its verify, feat/a then merged and deleted on origin: close "
          "rerun x2 and pr land stop on the failed fetch, each naming the record and its rm, the record kept; after the "
          "rm, close reads land done and pr land merged= (rc 0)",
          rc0 == 9 and all(land_line(o) == "step=land state=stop" and names_exit(o, at, "feat/a") for o in outs)
          and rc2 == 1 and names_exit(out2, at, "feat/a") and "the fetch to verify the landing failed" in stop_line(out2)
          and kept and land_line(out3) == "step=land state=done" and rc4 == 0 and out4.splitlines()[-1] == NONE,
          f"{outs} / {out2} / {out3} / {out4}")
    repo, other, env, _out = stopped(base, "folder")
    at = pending(repo)[0]
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
    git(other, "mv", "rel", "pkg")
    commit(other, "refactor: move the release folder")
    git(other, "push", "-q", "origin", "main")
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    _rc, out2 = run(repo, env, "close", "P1")
    kept = at.exists()
    at.unlink(missing_ok=True)
    _rc, out3 = run(repo, env, "close", "P1")
    check("exit (u): a stopped landing, then main moving its release folder rel -> pkg: pr land (rc 1) and the close stop, "
          "naming the record and its rm; after the rm, the close reads land done",
          rc == 1 and names_exit(out, at) and land_line(out2) == "step=land state=stop" and names_exit(out2, at) and kept
          and land_line(out3) == "step=land state=done", f"{out} / {out2} / {out3}")
    repo, other = make(base / "retry", start="0.43.0")
    env = stub(base / "retry", base / "retry/origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    script = base / "retry/race.sh"
    script.write_text(RACE, encoding="utf-8")
    script.chmod(0o755)
    spec = json.dumps({"argv": [str(script), str(other)], "cwd": str(base / "retry")})
    _rc, out = run(repo, env, "close", "P1", patch="race", arg=spec)
    left = pending(repo)
    hand_merge(other)
    _rc, out2 = run(repo, env, "close", "P1")
    check("exit (v): try 1's push to main refused (fetch first) and try 2's branch push refused: no record of the refused "
          "try survives; after a hand merge, the close reads land done (no false `the base was rewritten`)",
          "[rejected] (fetch first)" in out and "someone pushed to the PR branch" in stop_line(out) and not left
          and land_line(out2) == "step=land state=done" and "rewritten" not in out2, f"{out} / {left} / {out2}")
    repo, other, env, _out = stopped(base, "urlform")
    at = pending(repo)[0]
    alt = "https://github.com/ACME/rel/pull/1"
    cfg = Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["prs"][alt] = data["prs"][f"{URL}1"]  # the stub answers the other spelling as the same PR
    cfg.write_text(json.dumps(data), encoding="utf-8")
    rc, out = run(repo, env, "pr", "land", alt)
    kept = at.exists()
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
    rc2, out2 = run(repo, env, "pr", "land", alt)
    check("exit (w): pr land given another spelling of the PR's URL finds its record (the PR number and gh's URL): it stops "
          "while main holds `## 0.44.0` twice (rc 1, the record named and kept); after the follow-up it reads landed= and "
          "removes the record",
          rc == 1 and "holds `## 0.44.0` 2 times" in stop_line(out) and names_exit(out, at) and kept
          and rc2 == 0 and out2.splitlines()[-1].startswith("landed=host:feat/x version=0.44.0 ") and not pending(repo),
          f"{out} / {out2}")
    repo, other, env, _out = stopped(base, "xrepo")
    at = pending(repo)[0]
    foreign = "https://github.com/someone/elsewhere/pull/1"
    cfg = Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["prs"][foreign] = {"number": 1, "branch": "feat/x", "base": "main", "title": "unrelated",  # gh's URL: the one asked
                            "view": {"state": "MERGED", "headRefName": "their-branch", "baseRefName": "trunk",
                                     "mergeCommit": {"oid": "f" * 40}}}
    owner = "https://github.com/someone/rel/pull/1"  # (y') only the owner differs
    data["prs"][owner] = dict(data["prs"][foreign], view=dict(data["prs"][foreign]["view"]))
    cfg.write_text(json.dumps(data), encoding="utf-8")
    rco, outo = run(repo, env, "pr", "land", owner)
    kepto = at.exists()
    rc, out = run(repo, env, "pr", "land", foreign)
    rc1, out1 = run(repo, env, "pr", "land", f"{URL}1")
    hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
    rc2, out2 = run(repo, env, "pr", "land", foreign)
    kept = at.exists()
    rc3, out3 = run(repo, env, "pr", "land", f"{URL}1")
    none = f"merged=host:their-branch url={foreign} -- merged on GitHub; no engine landing of it is left unverified here"
    check("exit (y): another repo's merged PR #1 meeting this repo's pending record of #1 reads as no record: pr land on "
          "it prints merged= (rc 0) while main holds `## 0.44.0` twice and after the follow-up, never landed=, the record "
          "kept; the recorded URL still stops (rc 1, the record named), then reads landed= and removes the record",
          rc == 0 and out.splitlines()[-1] == none and rc2 == 0 and out2.splitlines()[-1] == none
          and "landed=" not in out + out2 and "stop=" not in out + out2 and kept
          and rc1 == 1 and "holds `## 0.44.0` 2 times" in stop_line(out1) and names_exit(out1, at)
          and rc3 == 0 and out3.splitlines()[-1].startswith("landed=host:feat/x version=0.44.0 ") and not pending(repo),
          f"{out} / {out1} / {out2} / {out3}")
    check("exit (y'): a merged PR #1 of a repo differing only in its owner (someone/rel) reads as no record: merged= "
          "(rc 0), never landed= or stop=, the record kept",
          rco == 0 and outo.splitlines()[-1] == none.replace(foreign, owner) and "landed=" not in outo
          and "stop=" not in outo and kepto, outo)


def case_spelled(base):
    """(z1) the entry recorded as gh accepts a URL, not as gh returns it: the close's rerun finds the record by the PR
    the entry's URL names, so it stops while main holds the number twice, then reads done once main holds it."""
    for i, spelled in enumerate(SPELLINGS):
        repo, other = make(base / f"s{i}", start="0.43.0")
        env = stub(base / f"s{i}", base / f"s{i}/origin.git", {1: ("feat/x", "feat: one")})
        alias(env, spelled)
        solo(repo, env)
        bump(repo, "0.44.0", "Branch one.")
        closable(repo, env, "P1", 1, url=spelled)
        _rc, out = run(repo, env, "close", "P1", patch="dup", arg=str(other))
        at = (pending(repo) or [repo / ".git/none"])[0]
        rec = json.loads(at.read_text(encoding="utf-8")) if at.exists() else {}
        _rc, out2 = run(repo, env, "close", "P1")
        twice = [h.split(" ")[0] for h in main_headings(repo)][:2] == ["0.44.0", "0.44.0"]
        kept = at.exists()
        hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
        _rc, out3 = run(repo, env, "close", "P1")
        check(f"spelled (z1) {spelled}: the entry so recorded, a stopped landing's close rerun stops at land naming the "
              "record and its rm while main holds `## 0.44.0` twice (never land done); after the follow-up it reads land "
              "done and the record is removed",
              land_line(out) == "step=land state=stop" and rec.get("url") == f"{URL}1"
              and land_line(out2) == "step=land state=stop" and "holds `## 0.44.0` 2 times" in stop_line(out2)
              and names_exit(out2, at) and "close=done" not in out2 and twice and kept
              and land_line(out3).startswith("step=land state=done -- host:feat/x holds 0.44.0 once") and not pending(repo),
              f"{out} / {rec} / {out2} / {out3}")


def case_edit(base):
    """One count of added entries: a branch that bumps once and also edits an older heading (its date) is the repo's
    custom's: the close stops at land with today's hand text, nothing pushed; `pr base-in` aborts as before."""
    repo, other = make(base, start="0.43.0")
    env = stub(base, base / "origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    set_version(repo, PLUGIN_JSON, "0.44.0")
    add_entry(repo, CHANGELOG, "0.44.0 — 2026-12-11", "Branch one.")
    (repo / CHANGELOG).write_text((repo / CHANGELOG).read_text(encoding="utf-8").replace("## 0.43.0 — 2026-12-01",
                                                                                         "## 0.43.0 — 2026-12-02"),
                                  encoding="utf-8")
    commit(repo, "feat: one, and a date fixed")
    git(repo, "push", "-q", "-u", "origin", "HEAD")
    closable(repo, env, "P1", 1)
    set_version(other, PLUGIN_JSON, "0.44.0")
    add_entry(other, CHANGELOG, "0.44.0 — 2026-12-10", "Main's release.")
    commit(other, "feat: main's release")
    git(other, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    head0, main0 = git(repo, "rev-parse", "HEAD"), git(base / "origin.git", "rev-parse", "main")
    rc, out = run(repo, env, "close", "P1")
    rc2, out2 = sik(repo, "pr", "base-in", "P1")
    check("edit: a branch adding one entry and editing an older heading (two heading lines main lacks) stops at land with "
          "today's hand text, nothing pushed; pr base-in aborts on the changelog as before 0.51.0, HEAD unmoved",
          land_line(out) == "step=land state=stop" and HAND in out.splitlines()
          and git(base / "origin.git", "rev-parse", "main") == main0 and git(repo, "rev-parse", "origin/feat/x") == head0
          and rc2 == 1 and "conflict=rel/CHANGELOG.md" in out2.splitlines()
          and "result=aborted -- the branch adds 2 changelog entries, 1 of them at 0.44.0" in out2
          and git(repo, "rev-parse", "HEAD") == head0, f"{out} / {out2}")


CASES = (("hand", case_hand), ("merged", case_merged), ("main", case_main), ("record", case_record),
         ("norecord", case_norecord), ("exit", case_exit), ("spelled", case_spelled), ("edit", case_edit))

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
