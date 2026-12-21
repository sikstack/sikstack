#!/usr/bin/env python3
"""The publish workflow's gate (`.github/workflows/publish-plugin.yml`, the step `id: gate`): its shell, read from the
workflow, run as GitHub runs a step (`bash --noprofile --norc -eo pipefail`) in a shallow fetch of the commit CI
passed at the checkout's own `fetch-depth` (1), against scratch local bare public repos (nothing leaves this machine):

- empty target: a target with no main branch publishes;
- higher version: plain landing, landing + changelog roll, multi-commit push whose tip is a non-bump, and landing merge
  followed by a CI-path commit all publish;
- equal / superseded version: local == published (`already published`) and local < published (`superseded`, out-of-order
  workflow_run completions) both return `publish=false` with exit 0;
- invalid target: a target main missing plugin.json or holding a non-semver version refuses (exit 1);
- workflow_dispatch publishes; a mismatched or non-hex RUN_SHA stops; `--gate` rejects credentials (`--token-env`,
  `--app-id`, `--app-key`) and never mutates the target repo.

Each check prints PASS or FAIL; the exit is 1 when any failed. Where the plugin has no `.github/` or
`scripts/publish_plugin.py` two folders up (the public tree), it prints SKIP and exits 0. Run by smoke.sh's Test 66d,
or alone:

    python3 plugins/sikstack/tests/publish_gate_test.py [<plugin folder>]"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()
WORKFLOW = PLUGIN.parents[1] / ".github/workflows/publish-plugin.yml"
PUBLISH_SCRIPT = PLUGIN.parents[1] / "scripts/publish_plugin.py"
REL = "plugins/sikstack"
PJ, CL = f"{REL}/.claude-plugin/plugin.json", f"{REL}/CHANGELOG.md"
PAIR = {"folder": REL, "version_file": PJ, "changelog": CL}
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GITHUB_"))}
ENV.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="probe", GIT_COMMITTER_NAME="probe",
           GIT_AUTHOR_EMAIL="probe@example.invalid", GIT_COMMITTER_EMAIL="probe@example.invalid", LC_ALL="C")
FAILED = []
sys.path.insert(0, str(PLUGIN / "scripts"))
from wf_caps import READ  # noqa: E402 - the roll's trigger: a scratch changelog is sized past READ.near


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + ("" if ok else f"\n  {detail}"))
    if not ok:
        FAILED.append(name)


def git(cwd, *args) -> str:
    p = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    if p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout.strip()


def gate_step() -> tuple:
    """`(shell, fetch-depth)`: the gate step's `run: |` block, de-indented, and the checkout's fetch-depth."""
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    at = next(i for i, ln in enumerate(lines) if ln.strip() == "id: gate")
    run = next(i for i in range(at, len(lines)) if lines[i].strip() == "run: |")
    indent = len(lines[run]) - len(lines[run].lstrip()) + 2
    body = []
    for ln in lines[run + 1:]:
        if ln.strip() and len(ln) - len(ln.lstrip()) < indent:
            break
        body.append(ln[indent:])
    depth = int(re.search(r"^\s*fetch-depth: (\d+)\s*$", WORKFLOW.read_text(encoding="utf-8"), re.M).group(1))
    return "\n".join(body) + "\n", depth


def gate(src: Path, rev: str, event: str = "workflow_run", run_sha: str | None = None,
         target: Path | str | None = None) -> tuple:
    """`(rc, publish, output)`: the gate's shell in a fresh shallow fetch of `rev` from `src`, as actions/checkout
    makes it (fetch-depth from the workflow); `publish` is what it wrote to GITHUB_OUTPUT."""
    shell, depth = gate_step()
    sha = git(src, "rev-parse", rev)
    git(src, "update-ref", "refs/gate/tip", sha)
    d = Path(tempfile.mkdtemp(dir=str(src.parent)))
    git(d, "init", "-q")
    git(d, "fetch", "-q", "--no-tags", f"--depth={depth}", f"file://{src}", "refs/gate/tip")
    git(d, "checkout", "-q", "--detach", "FETCH_HEAD")
    script_dst = d / "scripts" / "publish_plugin.py"
    if not script_dst.is_file():
        script_dst.parent.mkdir(parents=True, exist_ok=True)
        script_dst.write_text(PUBLISH_SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
    if target is None:
        target = d.parent / f"{d.name}-public.git"
        git(d.parent, "init", "-q", "--bare", "-b", "main", str(target))
    (d.parent / f"{d.name}.sh").write_text(shell, encoding="utf-8")
    out = d.parent / f"{d.name}.out"
    out.write_text("")
    env = dict(ENV, EVENT_NAME=event, RUN_SHA=sha if run_sha is None else run_sha, GITHUB_OUTPUT=str(out),
               PUBLISH_TARGET=str(target))
    p = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", str(d.parent / f"{d.name}.sh")], cwd=str(d),
                       capture_output=True, text=True, env=env)
    got = re.findall(r"^publish=(\w+)$", out.read_text(), re.M)
    return p.returncode, (got[-1] if got else None), (p.stdout + p.stderr).strip()


def write(repo: Path, rel: str, text: str) -> None:
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    (repo / rel).write_text(text, encoding="utf-8")


def bump(repo: Path, version: str) -> None:
    write(repo, PJ, json.dumps({"name": "sikstack", "version": version}, indent=2) + "\n")
    cl = (repo / CL).read_text(encoding="utf-8")
    at = cl.index("\n## ") + 1
    write(repo, CL, cl[:at] + f"## {version} — 2026-12-14\n\n- {version}.\n\n" + cl[at:])


def land(repo: Path, branch: str, change, title: str) -> str:
    """A branch off main with `change` applied, merged into main by a merge commit (as the engine's landing): the
    merge's sha."""
    git(repo, "switch", "-q", "-c", branch, "main")
    change(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", title)
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", f"Merge pull request from acme/{branch}", branch)
    return git(repo, "rev-parse", "HEAD")


def releases(versions: list, day: str, word: str, above: int) -> str:
    """Changelog entries, one per version (newest first) dated `day`, together more than `above` bytes: the roll's
    trigger is read from the caps table (READ.near), never typed here."""
    unit, each = f"{word} text. ", above // len(versions) + 1
    return "".join(f"## {v} — {day}\n\n- " + unit * (each // len(unit) + 1) + "\n\n" for v in versions)


def roll_on(repo: Path, merge: str) -> str:
    """wf_release.roll_commit on `merge` (the engine's roll), main moved to it: the roll's sha."""
    sys.path.insert(0, str(PLUGIN / "scripts"))
    import wf_release
    saved = dict(os.environ)
    os.environ.clear()
    os.environ.update(ENV)
    try:
        tip, notes = wf_release.roll_commit(repo, merge, [PAIR])
    finally:
        os.environ.clear()
        os.environ.update(saved)
    assert tip != merge and notes, "the scratch changelog did not roll"
    git(repo, "update-ref", "refs/heads/main", tip)
    git(repo, "reset", "-q", "--hard", "main")
    return tip


def make_bare_target(base: Path, name: str, files: dict[str, str] | None = None) -> Path:
    """A scratch bare repo on `main`; `files=None` leaves it empty (no refs/heads/main)."""
    bare = base / f"{name}.git"
    git(base, "init", "-q", "--bare", "-b", "main", str(bare))
    if files is not None:
        seed = base / f"{name}-seed"
        seed.mkdir()
        git(seed, "init", "-q", "-b", "main")
        for rel, text in files.items():
            write(seed, rel, text)
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", f"seed {name}")
        git(seed, "push", "-q", str(bare), "HEAD:refs/heads/main")
    return bare


def set_published_version(base: Path, bare: Path, version: str) -> str:
    """Advance `bare`'s main to hold `version` in `plugin.json`; returns main's new sha."""
    work = Path(tempfile.mkdtemp(dir=str(base), prefix="pub-advance-"))
    git(work, "init", "-q", "-b", "main")
    git(work, "remote", "add", "origin", str(bare))
    if git(work, "ls-remote", "origin", "refs/heads/main"):
        git(work, "fetch", "-q", "origin", "main")
        git(work, "checkout", "-q", "-B", "main", "FETCH_HEAD")
    write(work, PJ, json.dumps({"name": "sikstack", "version": version}, indent=2) + "\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", f"sikstack {version}")
    git(work, "push", "-q", "origin", "HEAD:refs/heads/main")
    return git(bare, "rev-parse", "refs/heads/main")


def run_gate_cli(src: Path, target: Path | str, *extra: str) -> tuple[int, str]:
    p = subprocess.run(
        [sys.executable, str(PUBLISH_SCRIPT), "--gate", "--source", str(src), "--target", str(target), *extra],
        capture_output=True, text=True, env=ENV,
    )
    return p.returncode, (p.stdout + p.stderr).strip()


def main() -> int:
    if not WORKFLOW.is_file() or not PUBLISH_SCRIPT.is_file():
        print(f"SKIP: no {WORKFLOW} or {PUBLISH_SCRIPT} (the public tree carries no workflow)")
        return 0
    _shell, depth = gate_step()
    check("workflow checkout uses fetch-depth: 1", depth == 1, f"fetch-depth={depth}")

    with tempfile.TemporaryDirectory(prefix="sikstack-gate-") as tmp:
        base = Path(tmp).resolve()
        repo = base / "src"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        write(repo, PJ, json.dumps({"name": "sikstack", "version": "0.54.0"}, indent=2) + "\n")
        write(repo, CL, "# Changelog\n\n" + releases([f"0.{k}.0" for k in range(54, 14, -1)], "2026-11-01",
                                                     "Release", READ.near))
        write(repo, f"{REL}/changelog/01.md", "## v1 — 2026-01-01\n\n- One.\n")
        write(repo, f"{REL}/scripts/x.py", "x = 1\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "start")

        # 1. Empty target repo (no refs/heads/main) -> publish=true, target untouched
        empty_pub = make_bare_target(base, "public-empty")
        rc, pub, out = gate(repo, "HEAD", target=empty_pub)
        check("empty target: no refs/heads/main publishes (publish=true)",
              rc == 0 and pub == "true" and not git(empty_pub, "for-each-ref"), out)

        # 2. Seed public target at 0.54.0; plain landing to 0.55.0 -> publish=true
        pub_repo = make_bare_target(base, "public")
        pub_sha = set_published_version(base, pub_repo, "0.54.0")
        merge_055 = land(repo, "feat/a", lambda r: bump(r, "0.55.0"), "feat: a")
        rc, pub, out = gate(repo, merge_055, target=pub_repo)
        check("plain landing: 0.55.0 > published 0.54.0 publishes (publish=true)",
              rc == 0 and pub == "true" and git(pub_repo, "rev-parse", "refs/heads/main") == pub_sha, out)

        # 3. Landing + changelog roll on top of merge -> publish=true
        roll_055 = roll_on(repo, merge_055)
        rc, pub, out = gate(repo, roll_055, target=pub_repo)
        check("landing + changelog roll: 0.55.0 > published 0.54.0 publishes (publish=true)",
              rc == 0 and pub == "true", out)

        # 4. Multi-commit push whose tip is a non-bump (0.55.0 -> 0.56.0, then docs commit) -> publish=true
        pub_sha = set_published_version(base, pub_repo, "0.55.0")
        bump(repo, "0.56.0")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "feat: bump to 0.56.0")
        write(repo, "README.md", "# updated readme\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "docs: non-bump tip after version bump")
        rc, pub, out = gate(repo, "HEAD", target=pub_repo)
        check("multi-commit push with non-bump tip: 0.56.0 > published 0.55.0 publishes (publish=true)",
              rc == 0 and pub == "true", out)

        # 5. Landing merge + CI-path commit on top -> publish=true
        pub_sha = set_published_version(base, pub_repo, "0.56.0")
        land(repo, "feat/b", lambda r: bump(r, "0.57.0"), "feat: b")
        write(repo, ".github/workflows/sikstack-ci.yml", "name: sikstack\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "ci: follow-up workflow edit")
        tip_057 = git(repo, "rev-parse", "HEAD")
        rc, pub, out = gate(repo, tip_057, target=pub_repo)
        check("landing merge + CI-path commit: 0.57.0 > published 0.56.0 publishes (publish=true)",
              rc == 0 and pub == "true", out)

        # 6. Equal version -> publish=false (exit 0), distinguished as already published
        pub_sha = set_published_version(base, pub_repo, "0.57.0")
        rc, pub, out = gate(repo, tip_057, target=pub_repo)
        check("equal version: 0.57.0 == published 0.57.0 skips cleanly (publish=false, already published)",
              rc == 0 and pub == "false" and "already published" in out and "superseded" not in out, out)

        # 7. Lower/superseded version (out-of-order workflow_run) -> publish=false (exit 0), superseded
        rc, pub, out = gate(repo, roll_055, target=pub_repo)
        check("superseded version: 0.55.0 < published 0.57.0 skips cleanly (publish=false, superseded)",
              rc == 0 and pub == "false" and "superseded" in out and "already published" not in out, out)

        # 8. Non-plugin target repo missing plugin.json -> exit 1; non-semver version -> exit 1
        non_plugin = make_bare_target(base, "non-plugin", {"README.md": "not a plugin repo\n"})
        rc, pub, out = gate(repo, tip_057, target=non_plugin)
        check("non-plugin target missing plugin.json refuses (exit 1, nothing written)",
              rc == 1 and pub is None and "REFUSED" in out and "not the plugin's public repository" in out, out)

        bad_semver = make_bare_target(base, "bad-semver", {PJ: json.dumps({"name": "sikstack", "version": "nope"})})
        rc, pub, out = gate(repo, tip_057, target=bad_semver)
        check("target with non-semver plugin.json refuses (exit 1, nothing written)",
              rc == 1 and pub is None and "REFUSED" in out and "not semver" in out, out)

        # 9. workflow_dispatch -> publish=true
        rc, pub, out = gate(repo, tip_057, event="workflow_dispatch", run_sha="", target=pub_repo)
        check("workflow_dispatch publishes (publish=true)", rc == 0 and pub == "true", out)

        # 10. RUN_SHA mismatch and non-hex RUN_SHA -> exit 1
        rc, pub, out = gate(repo, tip_057, run_sha=git(repo, "rev-parse", "HEAD~1"), target=pub_repo)
        check("RUN_SHA mismatch stops (exit 1, nothing published)", rc == 1 and pub is None, out)
        rc, pub, out = gate(repo, tip_057, run_sha="not-a-sha", target=pub_repo)
        check("non-hex RUN_SHA stops (exit 1, nothing published)", rc == 1 and pub is None, out)

        # 11. --gate rejects --token-env / --app-id / --app-key and embedded URL credentials
        for label, extra in (
            ("--token-env", ("--token-env", "PUBLIC_PLUGIN_TOKEN")),
            ("--app-id + --app-key", ("--app-id", "123", "--app-key", str(base / "fake.pem"))),
            ("--app-id alone", ("--app-id", "123")),
            ("--app-key alone", ("--app-key", str(base / "fake.pem"))),
        ):
            rc, out = run_gate_cli(repo, pub_repo, *extra)
            check(f"--gate rejects {label} (exit non-zero, refused)", rc == 1 and "REFUSED" in out, out)

        rc, out = run_gate_cli(repo, "https://user:secret@github.com/sikstack/sikstack.git")
        check("--gate rejects embedded URL credentials (exit 1, secret scrubbed)",
              rc == 1 and "REFUSED" in out and "secret" not in out, out)

        check("target repo main stayed untouched across all gate checks",
              git(pub_repo, "rev-parse", "refs/heads/main") == pub_sha,
              f"expected {pub_sha}")

    print(f"publish gate: {len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
