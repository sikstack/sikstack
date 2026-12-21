#!/usr/bin/env python3
"""The landing's two warning lines, on land_test's scratch repos and stub `gh` (nothing leaves this machine):

- size: a landing whose pushed tip's changelog is above the near line (wf_caps: 49,152 B, 80% of the 61,440 B read cap) prints one `land: warning:` line
  naming its size, the base and the tip, and why no roll moved it (no `changelog/` archive; an archive with a gap);
  a 30 KB one prints none; the close's land step prints it too;
- engine: a base whose `.claude-plugin/plugin.json` names the running plugin (its own plugin.json's `name`) at a version
  above the running engine's prints one `land: warning: this engine ...` line, once per landing, and lands; an equal
  or lower version, or a plugin.json naming another plugin, prints none; the close's land step prints it too.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 66, or alone:

    python3 plugins/sikstack/tests/land_lines_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from land_test import bump, closable, land_line, run, run_cases, solo, stub, URL  # noqa: E402
from base_in_check import CHANGELOG, check, commit, ENV, git, make, PLUGIN, PLUGIN_JSON  # noqa: E402

WARN = "land: warning: "
ENGINE = WARN + "this engine (sikstack "

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from wf_caps import READ  # noqa: E402

LINE = READ.near  # wf_release.WARN_LINE
OVER = LINE + 540


def size_at(repo, rev) -> int:
    return len(subprocess.run(["git", "show", f"{rev}:{CHANGELOG}"], cwd=str(repo), capture_output=True, env=ENV).stdout)


def pad(other, to: int, archive=()) -> None:
    """From the clone `other`: main's changelog padded with old releases to about `to` B, `rel/changelog/` holding
    `archive`, pushed."""
    git(other, "pull", "-q", "--ff-only", "origin", "main")
    cl = other / CHANGELOG
    text, k = cl.read_text(encoding="utf-8"), 42
    while len(text.encode("utf-8")) < to:
        text += f"\n## 0.{k}.0 — 2026-11-01\n\n- " + f"Release {k} text. " * 120 + "\n"
        k -= 1
    cl.write_text(text, encoding="utf-8")
    for i, name in enumerate(archive, 1):
        (other / "rel/changelog").mkdir(exist_ok=True)
        (other / "rel/changelog" / name).write_text(f"## v{i} — 2026-01-0{i}\n\n- Old {i}.\n", encoding="utf-8")
    commit(other, "docs: older releases")
    git(other, "push", "-q", "origin", "main")


def warned(out, prefix=WARN) -> list:
    return [ln for ln in out.splitlines() if ln.startswith(prefix)]


def case_size(base):
    for name, to, archive, why in (("big", OVER, (), "rel/changelog/ is no archive: start it (rel/changelog/01.md"),
                                   ("gap", OVER, ("01.md", "03.md"), "rel/changelog/ does not read 01..N (a gap)"),
                                   ("small", 30000, (), None)):
        repo, other = make(base / name, start="0.43.0")
        env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: one")})
        solo(repo, env)
        pad(other, to, archive)
        bump(repo, "0.44.0", "Branch one.")
        rc, out = run(repo, env, "pr", "land", f"{URL}1")
        git(repo, "fetch", "-q", "origin")
        tip, n, lines = git(repo, "rev-parse", "origin/main"), size_at(repo, "origin/main"), warned(out)
        if why is None:
            check("size (small): a landing whose changelog is 30 KB prints no warning line",
                  rc == 0 and "landed=host:feat/x version=0.44.0" in out and n < LINE and not lines, out)
            continue
        want = (f"{WARN}{CHANGELOG} is {n} B at main {tip[:7]}, above the {LINE:,} B near line: no roll moves its "
                f"oldest releases: {why}")
        check(f"size ({name}): a landing whose pushed changelog is {n} B (above {LINE:,}) prints exactly one warning line "
              f"naming its size, main's tip and why no roll moved it, and lands",
              rc == 0 and "landed=host:feat/x version=0.44.0" in out and n > LINE and len(lines) == 1
              and lines[0].startswith(want) and lines[0].endswith(" in a follow-up PR"), f"{n} {tip[:7]} {out}")
    repo, other = make(base / "close", start="0.43.0")
    env = stub(base / "close", base / "close" / "origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    pad(other, OVER)
    bump(repo, "0.44.0", "Branch one.")
    closable(repo, env, "P1", 1)
    rc, out = run(repo, env, "close", "P1")
    lines = warned(out)
    check("size (close): the close's land step prints the same one warning line and lands",
          land_line(out).startswith("step=land state=done -- landed host:feat/x") and len(lines) == 1
          and f"{CHANGELOG} is {size_at(repo, 'origin/main')} B at main " in lines[0], out)


def running() -> tuple:
    data = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    return data["name"], data["version"]


def named(base, name, version, plugin_name, close=False):
    """A repo whose main's rel/.claude-plugin/plugin.json names `plugin_name` at `version`, feat/x one minor above it,
    landed by `pr land` (or the close): `(rc, out)`."""
    repo, other = make(base / name, start=version)
    git(other, "pull", "-q", "--ff-only", "origin", "main")
    pj = other / PLUGIN_JSON
    pj.write_text(json.dumps(dict(json.loads(pj.read_text(encoding="utf-8")), name=plugin_name), indent=2) + "\n",
                  encoding="utf-8")
    commit(other, "chore: the plugin's name")
    git(other, "push", "-q", "origin", "main")
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "feat/x"
    git(repo, "fetch", "-q", "origin")
    git(repo, "reset", "-q", "--hard", "origin/main")
    env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    major, minor, _patch = (int(x) for x in version.split("-")[0].split("+")[0].split("."))
    bump(repo, f"{major}.{minor + 1}.0", "Branch one.")
    if close:
        closable(repo, env, "P1", 1)
        return run(repo, env, "close", "P1")
    return run(repo, env, "pr", "land", f"{URL}1")


def case_engine(base):
    me, version = running()
    major, minor, _patch = (int(x) for x in version.split("-")[0].split("+")[0].split("."))
    higher = f"{major}.{minor + 1}.0"
    rc, out = named(base, "higher", higher, me)
    lines = warned(out, ENGINE)
    want = (f"{ENGINE}{version}) is older than {PLUGIN_JSON} on main ({higher}): this landing runs under {version}'s "
            f"rules (such as its changelog roll threshold) and may miss newer landing rules on main; update it (Claude "
            f"Code: `claude plugin update sikstack@sikstack`; Antigravity: `agy plugin install` its newer sikstack "
            f"bundle) and restart the app it runs in before the next landing")
    check(f"engine (higher): main's {PLUGIN_JSON} names the running plugin ({me}) at {higher}, above this engine's "
          f"{version}: exactly one warning line agreeing with action (never 'then land'), and it lands",
          rc == 0 and lines == [want] and "then land" not in lines[0] and "landed=host:feat/x" in out, out)
    for name, v, who in (("equal", version, me), ("lower", "0.0.1", me), ("other", higher, me + "-other")):
        rc, out = named(base, name, v, who)
        check(f"engine ({name}): main's plugin.json naming {who} at {v} (this engine {version}) prints no engine line",
              rc == 0 and not warned(out, ENGINE) and "landed=host:feat/x" in out, out)
    rc, out = named(base, "close", higher, me, close=True)
    check("engine (close): the close's land step prints the same one engine line and lands",
          land_line(out).startswith("step=land state=done -- landed host:feat/x") and warned(out, ENGINE) == [want], out)


CASES = (("size", case_size), ("engine", case_engine))

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
