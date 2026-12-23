#!/usr/bin/env python3
"""R0 keeps a base-in tip (scripts/wf_record_own.py): a review record at the phase's tip H still holds after `pr
base-in` when the phase's own diff over main is unchanged, or changed only in the number base-in picks at the same bump
level (the version file's `version`, the changelog's `## <semver>` heading). Each case is a scratch repo with a local bare origin
and a sikstack workspace (tests/base_in_check.py's `make`; nothing leaves this machine), read by `check --record P1`
and by the guard hook's own read (`hooks/guard_hold.py` `_read_refusals`):

- clean: main moves another file, base-in merges: holds, no R0 line in either read;
- renumbered-merge: main lands a release (same date as the phase's entry), base-in renumbers 0.2.0 -> 0.3.0 with main's
  entry right below the phase's: holds; renumber-commit: a reserved 0.3.0 over an unmoved main gets one
  `chore(release): 0.2.0` commit (result=renumbered): holds;
- real changes refused with R0's "the phase's own diff changed since" in both reads: phase-commit (a product file),
  entry-text (the phase's own changelog entry, after a renumbered merge), version-file-other-key, merge-own-edit (a
  merge commit editing a product file, and one editing an older changelog entry), context (a main change inside a
  non-release hunk's context lines: 0.56.0's rule kept);
- the release changed after the review, refused likewise: hand-renumber (the same level, another number than base-in
  picks: 0.2.0 -> 0.9.0 and 0.1.1 -> 0.1.7 with main unmoved, 0.3.0 -> 0.9.0 after a renumbered merge), bump-level
  (minor -> major, minor -> patch, and -> major after a renumbered merge), bump-added-removed (a version alone, a
  version with its entry, a version put back with its entry kept), version-file-moved-line (a dependency moved
  between sections), changelog-moved-bullet (a bullet moved into the older entry, before and after a renumbered
  merge; the whole entry moved below the older one); kept: version-file-own-line (the phase's own dependency line
  across a renumbered merge holds);
- fail-closed: a non-hex rev never reaches git, a git error and an unknown sha read as different, a record head that is
  no commit is refused; the record's keys (`TOP_KEYS`, `RULING_KEYS`) are unchanged;
- light: a clean interpreter importing wf_record_own loads the standard library, wf_release and wf_caps only, so the guard's
  import stays light.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test mm1, or alone:

    python3 plugins/sikstack/tests/record_own_diff_test.py [<plugin folder>] [<case>...]
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # base_in_check leaves no tests/__pycache__ behind
sys.path.insert(0, str(Path(__file__).resolve().parent))
from base_in_check import (  # noqa: E402
    add_entry, CHANGELOG, check, commit, git, make, PLUGIN, PLUGIN_JSON, push_base, read, set_version, sik, version, write,
)
from base_in_test import run_cases  # noqa: E402

SRC = "".join(f"s{i}\n" for i in range(1, 13))  # src.txt: s1..s12; the phase edits s6
STALE = "and the phase's own diff changed since"


def phase(base, version_to="0.2.0", entry="0.2.0 — 2026-12-10", manifest=None):
    """A recorded PR branch feat/x whose phase edits src.txt (s6) and moves the release (0.1.0 -> `version_to`; None:
    no bump and no entry), with a review record at its tip H; `manifest`: keys main's version file gains first.
    Returns (repo, other, pdir, H)."""
    repo, other = make(base)
    write(other, "src.txt", SRC)
    if manifest:
        write(other, PLUGIN_JSON, json.dumps({**json.loads(read(other, PLUGIN_JSON)), **manifest}, indent=2) + "\n")
    push_base(other, "chore: src")
    git(repo, "fetch", "-q", "origin")
    git(repo, "merge", "-q", "--ff-only", "origin/main")
    write(repo, "src.txt", SRC.replace("s6\n", "s6 the phase\n"))
    if version_to:
        set_version(repo, PLUGIN_JSON, version_to)
        add_entry(repo, CHANGELOG, entry, "Branch feature.")
    commit(repo, "feat: the phase")
    pdir = next((repo / ".sikstack/works/phases/active").glob("P1*"))
    return repo, other, pdir, record(repo, pdir)


def record(repo, pdir):
    """The last review's record at the checkout's HEAD, that review running; returns that head."""
    for sid, status in (("P1.DECOMP", "done"), ("P1.REVIEW", "in_progress")):
        sik(repo, "slice", "status", sid, status)
    head = git(repo, "rev-parse", "HEAD")
    (pdir / "topics").mkdir(exist_ok=True)
    (pdir / "topics/review-record.json").write_text(json.dumps({"kind": "review", "heads": {"host": head}, "rulings": []},
                                                               indent=2) + "\n", encoding="utf-8")
    return head


def guard_read(repo, pdir):
    """The guard's own read of the phase's record at the checkout's HEAD: its refusal lines ([] when it holds; None:
    the record does not apply, never a hold)."""
    sys.path.insert(0, str(PLUGIN / "hooks"))
    import guard_hold  # noqa: PLC0415
    held = next(h for h in guard_hold._held_phases(os.path.realpath(repo / ".sikstack")) if h.pdir == os.path.realpath(pdir))
    return guard_hold._read_refusals(held, os.path.realpath(repo), git(repo, "rev-parse", "HEAD"))


def holds(name, repo, pdir, extra=True, detail=""):
    rc, out = sik(repo, "check", "--no-rebuild", "--record", "P1")
    refusals = guard_read(repo, pdir)
    check(f"{name}: check --record holds (no R0 line) and the guard's read returns no refusal",
          extra and rc == 0 and "record: holds for P1" in out and "R0:" not in out and refusals == [],
          f"rc={rc} out={out} guard={refusals} {detail}")


def refused(name, repo, pdir):
    rc, out = sik(repo, "check", "--no-rebuild", "--record", "P1")
    refusals = guard_read(repo, pdir)
    check(f"{name}: check --record and the guard's read both refuse with R0's '{STALE}'",
          rc == 1 and STALE in out and any(r.startswith("R0:") and STALE in r for r in refusals or []),
          f"rc={rc} out={out} guard={refusals}")


def base_in(repo):
    rc, out = sik(repo, "pr", "base-in", "P1")
    return rc, out


def main_releases(other, date="2026-12-10"):
    """main lands 0.2.0 (the phase's number, with the same date as the phase's entry) and a src.txt change far from s6."""
    set_version(other, PLUGIN_JSON, "0.2.0")
    add_entry(other, CHANGELOG, f"0.2.0 — {date}", "Base feature.")
    write(other, "src.txt", read(other, "src.txt").replace("s12\n", "s12 main\n"))
    push_base(other, "feat: main releases 0.2.0")


def case_clean(base):
    repo, other, pdir, _h = phase(base)
    write(other, "base.txt", "from main\n")
    push_base(other, "fix: main moves another file")
    rc, out = base_in(repo)
    holds("clean", repo, pdir, rc == 0 and "result=merged" in out, out)


def case_renumbered_merge(base):
    for date in ("2026-12-10", "2026-12-11"):  # main's entry dated as the phase's (headings alike but for the number), and not
        repo, other, pdir, _h = phase(base / date)
        main_releases(other, date)
        rc, out = base_in(repo)
        heads = [ln for ln in read(repo, CHANGELOG).splitlines() if ln.startswith("## ")]
        holds(f"renumbered-merge (0.2.0 -> 0.3.0, main's entry right below the phase's, dated {date})", repo, pdir,
              rc == 0 and "result=merged" in out and "version=0.2.0->0.3.0" in out and version(repo) == "0.3.0"
              and heads[:3] == ["## 0.3.0 — 2026-12-10", f"## 0.2.0 — {date}", "## 0.1.0 — 2026-12-01"],
              f"{out} {heads}")


def case_renumber_commit(base):
    repo, _other, pdir, _h = phase(base, "0.3.0", "0.3.0 — 2026-12-10")
    rc, out = base_in(repo)
    subject = git(repo, "log", "-1", "--format=%s")
    holds("renumber-commit (a reserved 0.3.0 numbered 0.2.0 by chore(release), result=renumbered)", repo, pdir,
          rc == 0 and "result=renumbered" in out and subject == "chore(release): 0.2.0" and version(repo) == "0.2.0", out)


def case_phase_commit(base):
    repo, other, pdir, _h = phase(base)
    write(other, "base.txt", "from main\n")
    push_base(other, "fix: main moves another file")
    base_in(repo)
    write(repo, "src.txt", read(repo, "src.txt").replace("s9\n", "s9 later\n"))
    commit(repo, "feat: after the record")
    refused("phase-commit (a product file after a clean base-in)", repo, pdir)


def case_entry_text(base):
    repo, other, pdir, _h = phase(base)
    main_releases(other)
    base_in(repo)
    write(repo, CHANGELOG, read(repo, CHANGELOG).replace("- Branch feature.", "- Branch feature, reworded."))
    commit(repo, "docs: reword the entry")
    refused("entry-text (the phase's own changelog entry after a renumbered merge)", repo, pdir)


def case_version_file_other_key(base):
    repo, _other, pdir, _h = phase(base)
    data = json.loads(read(repo, PLUGIN_JSON))
    data["keywords"] = ["a", "b"]
    write(repo, PLUGIN_JSON, json.dumps(data, indent=2) + "\n")
    commit(repo, "chore: a keyword")
    refused("version-file-other-key (keywords)", repo, pdir)


def case_merge_own_edit(base):
    for label, rel, old, new in (("a product file", "src.txt", "s2\n", "s2 sneaked\n"),
                                 ("an older changelog entry", CHANGELOG, "- Older bullet.", "- Older bullet, sneaked.")):
        repo, other, pdir, _h = phase(base / rel.replace("/", "-"))
        write(other, "base.txt", "from main\n")
        push_base(other, "fix: main moves another file")
        git(repo, "fetch", "-q", "origin")
        git(repo, "merge", "-q", "--no-ff", "--no-commit", "origin/main")
        write(repo, rel, read(repo, rel).replace(old, new))
        git(repo, "add", rel)
        git(repo, "commit", "-qm", "Merge remote-tracking branch 'origin/main' into feat/x")
        refused(f"merge-own-edit ({label} in the merge commit)", repo, pdir)


def case_context(base):
    repo, other, pdir, _h = phase(base)
    write(other, "src.txt", read(other, "src.txt").replace("s4\n", "s4 main\n"))
    push_base(other, "fix: s4, in the phase hunk's context")
    rc, out = base_in(repo)
    check("context: base-in merged main's change two lines above the phase's", rc == 0 and "result=merged" in out
          and "s4 main\ns5\ns6 the phase\n" in read(repo, "src.txt"), out)
    refused("context (a main change inside a non-release hunk's context lines)", repo, pdir)


def renumber_to(repo, new, old="0.2.0"):
    """The phase's release moved by hand to `new`: the version file and its entry's heading."""
    set_version(repo, PLUGIN_JSON, new)
    write(repo, CHANGELOG, read(repo, CHANGELOG).replace(f"## {old} — 2026-12-10", f"## {new} — 2026-12-10"))
    commit(repo, f"chore: make it {new}")


def case_bump_level(base):
    for label, new, merged in (("minor -> major", "1.0.0", False), ("minor -> patch", "0.1.1", False),
                               ("minor -> major after a renumbered merge", "1.0.0", True)):
        repo, other, pdir, _h = phase(base / label.replace(" ", "-").replace(">", ""))
        old = "0.2.0"
        if merged:
            main_releases(other)
            rc, out = base_in(repo)
            check(f"bump-level ({label}): base-in renumbered 0.2.0 -> 0.3.0", rc == 0 and version(repo) == "0.3.0", out)
            old = "0.3.0"
        renumber_to(repo, new, old)
        refused(f"bump-level ({label}, version and heading, after the review)", repo, pdir)


def case_hand_renumber(base):
    for label, to, entry, old, new, merged in (
            ("minor 0.2.0 -> 0.9.0, main unmoved", "0.2.0", "0.2.0 — 2026-12-10", "0.2.0", "0.9.0", False),
            ("patch 0.1.1 -> 0.1.7, main unmoved", "0.1.1", "0.1.1 — 2026-12-10", "0.1.1", "0.1.7", False),
            ("minor 0.3.0 -> 0.9.0 after a renumbered merge", "0.2.0", "0.2.0 — 2026-12-10", "0.3.0", "0.9.0", True)):
        repo, other, pdir, _h = phase(base / label.split(",")[0].replace(" ", "-").replace(">", ""), to, entry)
        if merged:
            main_releases(other)
            rc, out = base_in(repo)
            check(f"hand-renumber ({label}): base-in renumbered 0.2.0 -> 0.3.0", rc == 0 and version(repo) == "0.3.0", out)
        renumber_to(repo, new, old)
        refused(f"hand-renumber ({label}: the same level, not the number base-in picks)", repo, pdir)


def case_bump_added_removed(base):
    repo, _other, pdir, _h = phase(base / "added", version_to=None)
    set_version(repo, PLUGIN_JSON, "5.0.0")
    commit(repo, "chore: a bump alone")
    refused("bump-added (a version alone, where the reviewed head had no bump)", repo, pdir)
    repo, _other, pdir, _h = phase(base / "added-entry", version_to=None)
    set_version(repo, PLUGIN_JSON, "0.2.0")
    add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    commit(repo, "chore: a release")
    refused("bump-added (a version and its entry, where the reviewed head had no bump)", repo, pdir)
    repo, _other, pdir, _h = phase(base / "removed")
    set_version(repo, PLUGIN_JSON, "0.1.0")
    commit(repo, "chore: drop the bump, keep the entry")
    refused("bump-removed (the version back to its base's, the entry kept)", repo, pdir)


DEPS = {"dependencies": {"a": "1", "z": "1"}, "devDependencies": {"b": "1", "y": "1"}}


def dep_in(repo, section, msg):
    """The version file with `left-pad` in `section` only (DEPS's other section as main has it), committed."""
    data = json.loads(read(repo, PLUGIN_JSON))
    for sec, (k1, k2) in (("dependencies", ("a", "z")), ("devDependencies", ("b", "y"))):
        data[sec] = {k1: "1", **({"left-pad": "^1.0.0"} if sec == section else {}), k2: "1"}
    write(repo, PLUGIN_JSON, json.dumps(data, indent=2) + "\n")
    commit(repo, msg)


def case_version_file_moved_line(base):
    repo, _other, pdir, _h = phase(base / "moved", manifest=DEPS)
    dep_in(repo, "devDependencies", "chore: a dev tool")
    record(repo, pdir)
    dep_in(repo, "dependencies", "chore: make it a runtime dependency")
    refused("version-file-moved-line (a dependency moved from devDependencies to dependencies)", repo, pdir)
    repo, other, pdir, _h = phase(base / "kept", manifest=DEPS)
    dep_in(repo, "devDependencies", "chore: a dev tool")
    record(repo, pdir)
    main_releases(other)
    rc, out = base_in(repo)
    holds("version-file-own-line (the phase's own dependency line across a renumbered merge)", repo, pdir,
          rc == 0 and "version=0.2.0->0.3.0" in out and '"left-pad"' in read(repo, PLUGIN_JSON), out)


def case_changelog_moved_bullet(base):
    for merged in (False, True):
        repo, other, pdir, _h = phase(base / str(merged))
        if merged:
            main_releases(other)
            base_in(repo)
        text = read(repo, CHANGELOG)
        write(repo, CHANGELOG, text.replace("- Branch feature.\n", "", 1).replace("- Older bullet.\n",
                                                                                  "- Older bullet.\n- Branch feature.\n"))
        commit(repo, "docs: the bullet belongs to the older release")
        refused("changelog-moved-bullet (from the phase's entry into an older entry"
                + (", after a renumbered merge)" if merged else ")"), repo, pdir)
    repo, _other, pdir, _h = phase(base / "entry")
    entry = "## 0.2.0 — 2026-12-10\n\n- Branch feature.\n\n"
    write(repo, CHANGELOG, read(repo, CHANGELOG).replace(entry, "").rstrip("\n") + "\n\n" + entry.rstrip("\n") + "\n")
    commit(repo, "docs: the entry below the older one")
    refused("changelog-moved-entry (the phase's whole entry moved below the older one)", repo, pdir)


def case_fail_closed(base):
    repo, other, pdir, h = phase(base)
    write(other, "base.txt", "from main\n")
    push_base(other, "fix: main moves another file")
    base_in(repo)
    sys.path.insert(0, str(PLUGIN / "scripts"))
    import wf_record  # noqa: PLC0415
    import wf_record_git as wg  # noqa: PLC0415
    import wf_record_own as wo  # noqa: PLC0415
    tip = git(repo, "rev-parse", "HEAD")
    tip_base = git(repo, "rev-parse", "origin/main")
    mb = git(repo, "merge-base", tip_base, h)
    out_file = base / "injected"
    rng = {"name": "host", "cwd": str(repo), "base": tip_base, "head": tip}
    check("fail-closed: the identity holds for this clean base-in (the control)", wo.same_own_diff(repo, mb, h, tip_base, tip)
          and wg.own_diff_at(rng, h) == h)
    check("fail-closed: a rev that is no hex sha never reaches git (nothing written) and reads as different",
          not wo.same_own_diff(repo, mb, f"--output={out_file}", tip_base, tip) and wg.own_diff_at(rng, f"--output={out_file}") is None
          and not out_file.exists())
    check("fail-closed: a git error (no repo there) and an unknown sha read as different",
          not wo.same_own_diff(base, mb, h, tip_base, tip) and not wo.same_own_diff(repo, mb, "0" * 40, tip_base, tip))
    (pdir / "topics/review-record.json").write_text(json.dumps({"kind": "review", "heads": {"host": "deadbeef" * 5},
                                                                "rulings": []}) + "\n", encoding="utf-8")
    rc, out = sik(repo, "check", "--no-rebuild", "--record", "P1")
    check("fail-closed: a record head that is no commit is refused by R0", rc == 1 and STALE in out, out)
    check("nothing new stored: the record's keys are unchanged",
          wf_record.TOP_KEYS == ("kind", "heads", "code_reader", "rulings", "surfaces", "unchanged", "claims")
          and wf_record.RULING_KEYS == ("file", "id", "ruling", "why", "lines", "outcome", "by", "words", "change", "run",
                                        "class", "model"), f"{wf_record.TOP_KEYS} {wf_record.RULING_KEYS}")


LIGHT = """import json, os, sys, sysconfig
sys.path.insert(0, sys.argv[1])
before = set(sys.modules)
import wf_record_own
std = os.path.realpath(sysconfig.get_paths()["stdlib"])
def outside(m):
    f = getattr(sys.modules[m], "__file__", None)  # a built-in or frozen module has none
    return f is not None and not os.path.realpath(f).startswith(std + os.sep)
extra = sorted(m for m in set(sys.modules) - before if outside(m) or "site-packages" in str(getattr(sys.modules[m], "__file__", "")))
print(json.dumps(extra))
"""


def case_light(_base):
    """A clean interpreter (-I, -S: no site-packages) imports wf_record_own: every module it loads beside the standard
    library's is wf_record_own, wf_release or wf_caps (stdlib only: the size-cap table wf_release reads). -B: -I ignores
    the suite's PYTHONPYCACHEPREFIX, so without it the import writes bytecode beside the plugin's sources."""
    proc = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", LIGHT, str(PLUGIN / "scripts")], capture_output=True,
                          text=True)
    extra = json.loads(proc.stdout) if proc.returncode == 0 and proc.stdout.strip() else None
    check("light: importing wf_record_own loads the standard library, wf_release and wf_caps only",
          extra == ["wf_caps", "wf_record_own", "wf_release"], f"rc={proc.returncode} {proc.stdout} {proc.stderr}")


CASES = (("clean", case_clean), ("renumbered-merge", case_renumbered_merge), ("renumber-commit", case_renumber_commit),
         ("phase-commit", case_phase_commit), ("entry-text", case_entry_text),
         ("version-file-other-key", case_version_file_other_key), ("merge-own-edit", case_merge_own_edit),
         ("context", case_context), ("hand-renumber", case_hand_renumber), ("bump-level", case_bump_level),
         ("bump-added-removed", case_bump_added_removed),
         ("version-file-moved-line", case_version_file_moved_line), ("changelog-moved-bullet", case_changelog_moved_bullet),
         ("fail-closed", case_fail_closed), ("light", case_light))

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES, prefix="record-own-diff-test-"))
