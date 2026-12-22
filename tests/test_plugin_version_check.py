"""The plugin version check (``scripts/plugin_version_check.py``), run by sikstack CI's ``version`` job.

Every case builds a scratch git repo in ``tmp_path`` with a local bare repository standing in
for ``origin``, then runs the script as CI does (cwd = the checkout, event fields by env):

* a PR: version equal to current ``origin/main`` fails, lower fails, above passes; a number main
  took after the PR's base fails although the base is lower;
* a PR changing ``plugins/sikstack/**`` with the base's version fails with the bump message;
* a PR touching nothing under ``plugins/sikstack/`` with the version kept passes;
* no ``plugin.json`` at the compared ref: "nothing to compare", exit 0;
* a PR run after its own landing (its head on main, by ``HEAD_SHA`` or GitHub's test-merge shape)
  passes as landed; another branch's landing at the number, and the taken / equal / lower /
  no-bump cases with ``HEAD_SHA`` set, still fail; a ``HEAD_SHA`` that is not hex fails;
* a push to main: a version that did not rise fails; risen with one heading passes; a duplicate
  heading (``CHANGELOG.md`` + ``changelog/NN.md``, or twice in one file) fails;
* semver precedence: pre-release below release, build metadata ignored.

The two "unchanged" cases also run through the inline shell step the script replaced.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "plugin_version_check.py"
_SPEC = importlib.util.spec_from_file_location("plugin_version_check", SCRIPT)
pvc = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pvc)

PJ = "plugins/sikstack/.claude-plugin/plugin.json"

# The `version` job's step before this script (pre-P134 sikstack-ci.yml), verbatim.
OLD_INLINE_STEP = r"""
f=plugins/sikstack/.claude-plugin/plugin.json
ver() { python3 -c 'import json,sys; print(json.loads(sys.stdin.read())["version"])'; }
if ! git cat-file -e "$BASE:$f" 2>/dev/null; then
  echo "no plugin.json at the base ($BASE): a new plugin, nothing to compare"; exit 0
fi
old=$(git show "$BASE:$f" | ver); new=$(ver < "$f")
echo "plugin.json version: base $old, head $new"
if [ "$old" = "$new" ]; then
  echo "plugins/sikstack/** changed but plugin.json's version is still $old: bump it (semver) and add its CHANGELOG.md entry" >&2
  exit 1
fi
"""


@pytest.fixture
def git_env(tmp_path, monkeypatch):
    empty = tmp_path / "gitconfig"
    empty.write_text("")
    env = {
        "GIT_CONFIG_GLOBAL": str(empty),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return env


class Repo:
    def __init__(self, root: Path):
        self.origin = root / "origin.git"
        self.work = root / "work"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.work)], check=True)
        self.git("remote", "add", "origin", str(self.origin))

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.work), *args], check=True, capture_output=True, text=True
        ).stdout.strip()

    def write(self, rel: str, text: str) -> None:
        path = self.work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def set_version(self, version: str, *, heading: bool = True) -> None:
        self.write(PJ, json.dumps({"name": "sikstack", "version": version}) + "\n")
        if heading:
            log = self.work / "plugins/sikstack/CHANGELOG.md"
            old = log.read_text() if log.exists() else "# Changelog\n"
            head, _, rest = old.partition("\n")
            log.write_text(f"{head}\n\n## {version} — 2026-12-11\n\n- a change\n{rest}")

    def commit(self, msg: str = "c") -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", msg)
        return self.git("rev-parse", "HEAD")

    def push_main(self) -> None:
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")

    def run(self, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT)], cwd=self.work, capture_output=True, text=True,
            env={**os.environ, **env},
        )

    def run_old(self, base: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "-c", OLD_INLINE_STEP], cwd=self.work, capture_output=True, text=True,
            env={**os.environ, "BASE": base},
        )


@pytest.fixture
def repo(tmp_path, git_env) -> Repo:
    r = Repo(tmp_path)
    r.set_version("0.43.0")
    r.write("plugins/sikstack/skills/a.md", "a\n")
    r.write("README.md", "r\n")
    r.commit("base")
    r.push_main()
    return r


def branch_from_main(repo: Repo) -> str:
    base = repo.git("rev-parse", "HEAD")
    repo.git("checkout", "-q", "-b", "feat")
    return base


def pr(repo: Repo, base: str) -> subprocess.CompletedProcess:
    return repo.run(EVENT_NAME="pull_request", BASE_SHA=base, BEFORE_SHA="")


def move_main(repo: Repo, version: str) -> None:
    """Land another branch on origin/main at ``version`` behind the PR's back."""
    feat = repo.git("rev-parse", "HEAD")
    repo.git("checkout", "-q", "main")
    repo.write("plugins/sikstack/skills/other.md", "o\n")
    repo.set_version(version)
    repo.commit("other")
    repo.push_main()
    repo.git("checkout", "-q", "feat")
    assert repo.git("rev-parse", "HEAD") == feat


# --- pull_request ---------------------------------------------------------------------------


def test_pr_above_main_passes(repo):
    base = branch_from_main(repo)
    repo.write("plugins/sikstack/skills/a.md", "b\n")
    repo.set_version("0.44.0")
    repo.commit()
    out = pr(repo, base)
    assert out.returncode == 0, out.stderr
    assert "above main's 0.43.0" in out.stdout


def test_pr_equal_to_main_fails(repo):
    base = branch_from_main(repo)
    repo.write("plugins/sikstack/skills/a.md", "b\n")
    repo.set_version("0.44.0")
    repo.commit()
    move_main(repo, "0.44.0")
    out = pr(repo, base)
    assert out.returncode == 1
    assert "main is now 0.44.0" in out.stderr
    assert "land step renumbers at landing" in out.stderr
    assert "bump above 0.44.0 and move the CHANGELOG heading" in out.stderr
    assert len(out.stderr.strip().splitlines()) == 1


def test_pr_taken_number_fails_although_base_is_lower(repo):
    """Main moved past the PR's base to the PR's number: the base (0.43.0) is lower, still a fail."""
    base = branch_from_main(repo)
    repo.write("plugins/sikstack/skills/a.md", "b\n")
    repo.set_version("0.45.0")
    repo.commit()
    move_main(repo, "0.45.0")
    old = repo.run_old(base)
    assert old.returncode == 0  # the base-only rule let it through
    out = pr(repo, base)
    assert out.returncode == 1
    assert "main is now 0.45.0" in out.stderr


def test_pr_lower_than_main_fails(repo):
    base = branch_from_main(repo)
    repo.write("plugins/sikstack/skills/a.md", "b\n")
    repo.set_version("0.44.0")
    repo.commit()
    move_main(repo, "0.46.0")
    out = pr(repo, base)
    assert out.returncode == 1
    assert "main is now 0.46.0" in out.stderr


def test_pr_plugin_change_without_bump_fails(repo):
    base = branch_from_main(repo)
    repo.write("plugins/sikstack/skills/a.md", "b\n")
    repo.commit()
    out = pr(repo, base)
    assert out.returncode == 1
    assert "plugins/sikstack/** changed but plugin.json's version is still 0.43.0" in out.stderr
    assert "bump it (semver) and add its CHANGELOG.md entry" in out.stderr


def test_pr_without_plugin_change_passes_base_and_head(repo):
    base = branch_from_main(repo)
    repo.write("README.md", "changed\n")
    repo.commit()
    out = pr(repo, base)
    assert out.returncode == 0, out.stderr
    assert "nothing under plugins/sikstack/ changed" in out.stdout
    # Base: the workflow's paths filter skips such a PR; the old step itself never looked at
    # the diff, so run directly it fails on the unchanged version (the filter was the rule).
    assert repo.run_old(base).returncode == 1


def test_pr_no_plugin_json_on_main_nothing_to_compare(tmp_path, git_env):
    r = Repo(tmp_path)
    r.write("README.md", "r\n")
    base = r.commit("base")
    r.push_main()
    r.git("checkout", "-q", "-b", "feat")
    r.write("plugins/sikstack/skills/a.md", "a\n")
    r.set_version("0.1.0")
    r.commit()
    old = r.run_old(base)
    assert old.returncode == 0 and "nothing to compare" in old.stdout
    out = pr(r, base)
    assert out.returncode == 0, out.stderr
    assert "nothing to compare" in out.stdout


# --- a PR run after its own landing ---------------------------------------------------------


def bumped_branch(repo: Repo, version: str = "0.44.0") -> tuple[str, str]:
    base = branch_from_main(repo)
    repo.write("plugins/sikstack/skills/a.md", "b\n")
    repo.set_version(version)
    return base, repo.commit("bump")


def make_test_merge(repo: Repo, base: str) -> str:
    """GitHub's refs/pull/N/merge at the synchronize event: the branch merged into the base, detached."""
    repo.git("checkout", "-q", "--detach", base)
    repo.git("merge", "-q", "--no-ff", "-m", "test merge", "feat")
    return repo.git("rev-parse", "HEAD")


def land(repo: Repo, base: str) -> None:
    """The landing's main push: a merge commit of the branch's tree onto the base, pushed to origin/main."""
    tree = repo.git("rev-parse", "feat^{tree}")
    m = repo.git("commit-tree", tree, "-p", base, "-p", "feat", "-m", "Merge pull request #1 from acme/feat")
    repo.git("push", "-q", "origin", f"{m}:refs/heads/main")


LANDED = "the PR's head is on main: landed; the push-to-main run checks it"


def test_pr_landed_head_sha_passes(repo):
    """The PR job runs after the landing's main push: main holds the same number, the head is on main."""
    base, head = bumped_branch(repo)
    make_test_merge(repo, base)
    land(repo, base)
    out = repo.run(EVENT_NAME="pull_request", BASE_SHA=base, HEAD_SHA=head)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == LANDED
    # Base behaviour (no head known, HEAD not a test merge): the false red the review reproduced.
    repo.git("checkout", "-q", "feat")
    repo.git("checkout", "-q", "--detach", "HEAD")
    repo.git("commit", "-q", "--allow-empty", "-m", "not the head")
    no_head = repo.run(EVENT_NAME="pull_request", BASE_SHA=base, HEAD_SHA="")
    assert no_head.returncode == 1
    assert "main is now 0.44.0" in no_head.stderr


def test_pr_landed_test_merge_without_head_sha_passes(repo):
    """No HEAD_SHA: the test merge's second parent is the head (the review probe's shape)."""
    base, _ = bumped_branch(repo)
    make_test_merge(repo, base)
    land(repo, base)
    out = repo.run(EVENT_NAME="pull_request", BASE_SHA=base)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == LANDED


def test_pr_test_merge_main_taken_by_another_still_fails(repo):
    """The test-merge fallback names the PR's own head: another branch's landing at the number still fails."""
    base, _ = bumped_branch(repo)
    move_main(repo, "0.44.0")
    make_test_merge(repo, base)
    out = repo.run(EVENT_NAME="pull_request", BASE_SHA=base)
    assert out.returncode == 1
    assert "main is now 0.44.0" in out.stderr


@pytest.mark.parametrize("case", ["taken", "equal", "lower", "no-bump"])
def test_pr_refusals_hold_with_head_sha(repo, case):
    base = branch_from_main(repo)
    repo.write("plugins/sikstack/skills/a.md", "b\n")
    if case != "no-bump":
        repo.set_version("0.45.0" if case == "taken" else "0.44.0")
    head = repo.commit()
    if case == "taken":
        move_main(repo, "0.45.0")
    elif case == "equal":
        move_main(repo, "0.44.0")
    elif case == "lower":
        move_main(repo, "0.46.0")
    out = repo.run(EVENT_NAME="pull_request", BASE_SHA=base, HEAD_SHA=head)
    assert out.returncode == 1
    if case == "no-bump":
        assert "version is still 0.43.0" in out.stderr
    else:
        assert "not above main's" in out.stderr
    assert LANDED not in out.stdout


@pytest.mark.parametrize("bad", ["HEAD", "main", "$(touch x)", "abc123", "A" * 40])
def test_pr_head_sha_not_hex_fails(repo, bad):
    base, _ = bumped_branch(repo)
    out = repo.run(EVENT_NAME="pull_request", BASE_SHA=base, HEAD_SHA=bad)
    assert out.returncode == 1
    assert "is not a hex commit id" in out.stderr
    assert not (repo.work / "x").exists()


# --- push to main ---------------------------------------------------------------------------


def push_event(repo: Repo, before: str) -> subprocess.CompletedProcess:
    return repo.run(EVENT_NAME="push", BEFORE_SHA=before, BASE_SHA="")


def test_push_risen_once_passes(repo):
    before = repo.git("rev-parse", "HEAD")
    repo.write("plugins/sikstack/skills/a.md", "b\n")
    repo.set_version("0.44.0")
    repo.commit()
    out = push_event(repo, before)
    assert out.returncode == 0, out.stderr
    assert "rose 0.43.0 -> 0.44.0" in out.stdout


def test_push_not_risen_fails(repo):
    before = repo.git("rev-parse", "HEAD")
    repo.write("plugins/sikstack/skills/a.md", "b\n")
    repo.commit()
    out = push_event(repo, before)
    assert out.returncode == 1
    assert "did not rise above 0.43.0" in out.stderr


def test_push_lower_fails(repo):
    before = repo.git("rev-parse", "HEAD")
    repo.write("plugins/sikstack/skills/a.md", "b\n")
    repo.set_version("0.42.9", heading=False)
    repo.commit()
    out = push_event(repo, before)
    assert out.returncode == 1
    assert "did not rise above 0.43.0" in out.stderr


def test_push_duplicate_heading_across_files_fails(repo):
    before = repo.git("rev-parse", "HEAD")
    repo.write("plugins/sikstack/changelog/01.md", "# Older\n\n## [0.44.0] — 2026-12-10\n\n- x\n")
    repo.set_version("0.44.0")
    repo.commit()
    out = push_event(repo, before)
    assert out.returncode == 1
    assert "0.44.0 heading 2 times" in out.stderr


def test_push_duplicate_heading_in_one_file_fails(repo):
    before = repo.git("rev-parse", "HEAD")
    repo.set_version("0.44.0")
    repo.set_version("0.44.0")
    repo.commit()
    out = push_event(repo, before)
    assert out.returncode == 1
    assert "0.44.0 heading 2 times" in out.stderr


def test_push_missing_heading_fails(repo):
    before = repo.git("rev-parse", "HEAD")
    repo.set_version("0.44.0", heading=False)
    repo.commit()
    out = push_event(repo, before)
    assert out.returncode == 1
    assert "0 times" in out.stderr and "add its entry" in out.stderr


def test_push_heading_prefix_is_not_a_match(repo):
    """``## 0.44.0`` is not counted for ``0.4.0``-style prefixes, nor ``## 0.44.01``."""
    before = repo.git("rev-parse", "HEAD")
    repo.write("plugins/sikstack/changelog/01.md", "## 0.44.01 — x\n## 0.44.0-rc.1 — y\n")
    repo.set_version("0.44.0")
    repo.commit()
    out = push_event(repo, before)
    assert out.returncode == 0, out.stderr


@pytest.mark.parametrize("before", ["0" * 40, ""])
def test_push_no_before_nothing_to_compare(repo, before):
    out = push_event(repo, before)
    assert out.returncode == 0, out.stderr
    assert "nothing to compare" in out.stdout


def test_push_no_plugin_json_before_nothing_to_compare(tmp_path, git_env):
    r = Repo(tmp_path)
    r.write("README.md", "r\n")
    before = r.commit("base")
    r.set_version("0.1.0")
    r.commit()
    old = r.run_old(before)
    assert old.returncode == 0 and "nothing to compare" in old.stdout
    out = push_event(r, before)
    assert out.returncode == 0, out.stderr
    assert "nothing to compare" in out.stdout


def test_unknown_event_fails(repo):
    out = repo.run(EVENT_NAME="issue_comment")
    assert out.returncode == 1


# --- semver precedence ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "lower, higher",
    [
        ("0.43.0", "0.44.0"),
        ("0.9.0", "0.10.0"),
        ("0.44.0-rc.1", "0.44.0"),
        ("0.44.0-alpha", "0.44.0-alpha.1"),
        ("0.44.0-alpha.1", "0.44.0-alpha.beta"),
        ("0.44.0-beta.2", "0.44.0-beta.11"),
        ("0.44.0-beta.11", "0.44.0-rc.1"),
        ("1.9.9", "2.0.0"),
    ],
)
def test_semver_precedence(lower, higher):
    assert pvc.above(higher, lower)
    assert not pvc.above(lower, higher)


def test_semver_build_metadata_ignored():
    assert not pvc.above("0.44.0+build.2", "0.44.0+build.1")
    assert not pvc.above("0.44.0", "0.44.0+x")


def test_semver_rejects_garbage():
    with pytest.raises(pvc.CheckFailed):
        pvc.semver_key("0.44")
    with pytest.raises(pvc.CheckFailed):
        pvc.semver_key("$(rm -rf /)")
