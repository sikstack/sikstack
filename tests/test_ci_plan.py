"""The sikstack workflow's plan (``scripts/ci_plan.py``), and what every workflow file holds.

Stdlib only (``unittest``), so the ``ci_plan test`` job runs it as ``python3 tests/test_ci_plan.py`` and the root
pytest suite collects it too. ``CI_PLAN=<path>`` tests another copy of the script (the mutants).

* Main's skip, on a scratch repo of the landing's real shapes (``wf_land.py``: ``commit-tree <settled>^{tree} -p main
  -p settled``; the roll: one commit on top of the merge; a squash: the head's tree on main alone) with GitHub's
  answers faked: only a merge whose second parent had a completed, green, full run from this repo, with an equal
  key-path tree, skips; a different tree (in the plugin, or in ``sikstack-ci.yml``), no run, a red, cancelled,
  selected-only or partial run, another sha's or a fork's run, a gh error or a wrong shape, a roll and a squash run
  every unit. Once through the command itself, with a fake ``gh`` on PATH.
* The release-aware kind: the version value and one new top CHANGELOG entry read ``release``, prose beside them
  ``words``; another plugin.json field, an older entry, an entry below the top, two entries, a non-semver top entry
  (``## Unreleased``), engine code read ``code``; the plan's entry rule agrees with the landing's
  (``wf_release.added_entries``) heading by heading; a base-in merge in the head's history does not make it code.
* The plan per event, on a copy of the real plugin: a draft head's words or release diff selects the text units and
  the readers, never every unit, in one job when its seed weight is at most a quarter of the suite's (a README edit),
  else dealt over the shards by ``ci_plan.py words`` (the release, a skill); the boundary itself on ``one_job``; code
  or a words diff the runner reads as every unit, the shards; a draft head's step is never the full one, on either
  path; a Ready head, a dispatch: every unit, the full step.
* The workflows: the paths hold every KEY_PATHS entry; only a PR's runs cancel; the shard jobs' names and steps; no
  ``${{ }}`` in a run body; ``API tests`` runs 3.12 on a pull request and 3.14 on a weekly schedule, with no push
  trigger (no landing waits on it).
* Every workflow file: GitHub's standard runner only; no ``pull_request_target``; a read-only token everywhere but the
  bundle's one job; no secret where a pull request can start the run.
* The Antigravity bundle's shell, read from its workflow and run on a clone of a scratch bare repo, with the real
  builder: in step, no commit; behind, one commit of that folder alone; main moved between the build and the push, one
  commit on the new tip, never forced; main moved on to other plugin code, nothing; a push refused twice, red. On its
  commit the version check and the plan pass it, and a pull request that edits the folder by hand is refused.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REAL = Path(__file__).resolve().parent.parent
SCRIPT = Path(os.environ.get("CI_PLAN") or REAL / "scripts" / "ci_plan.py")
REPO = "sikstack/sikstack"


def load(path):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(f"ci_plan_{abs(hash(str(path)))}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cp = load(SCRIPT)
KEY_PATHS = cp.key_paths(str(REAL))


def git(top, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", GIT_AUTHOR_DATE="2026-12-15T00:00:00Z",
               GIT_COMMITTER_DATE="2026-12-15T00:00:00Z")
    p = subprocess.run(["git", "-C", str(top), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                       env=env)
    if p.returncode != 0:
        raise RuntimeError(f"git {args}: {p.stderr}")
    return p.stdout.strip()


def write(top, rel, text):
    p = Path(top) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def commit(top, msg, files=None):
    for rel, text in (files or {}).items():
        write(top, rel, text)
    git(top, "add", "-A")
    git(top, "commit", "-q", "--allow-empty", "-m", msg)
    return git(top, "rev-parse", "HEAD")


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


# ---- GitHub's answers ----------------------------------------------------------------------------------------------

def a_run(rid, sha, conclusion="success", **over):
    r = {"id": rid, "head_sha": sha, "event": "pull_request", "status": "completed", "conclusion": conclusion,
         "path": ".github/workflows/sikstack-ci.yml", "head_repository": {"full_name": REPO}, "name": "sikstack"}
    r.update(over)
    return r


def jobs(step=lambda i: f"{cp.FULL_STEP} (shard {i}/4)", shards=(1, 2, 3, 4), conclusion="success"):
    out = [{"name": "plan", "conclusion": "success", "steps": []}, {"name": "version", "conclusion": "success"}]
    for i in shards:
        out.append({"name": f"smoke ({i})", "conclusion": conclusion, "status": "completed",
                    "steps": [{"name": "Set up job", "conclusion": "success"},
                              {"name": step(i), "conclusion": conclusion, "status": "completed"}]})
    return {"total_count": len(out), "jobs": out}


SELECTED = lambda i: f"smoke: draft head, units since 0123456789ab (shard {i}/4)"
OLD_STEP = lambda i: f"smoke suite (shard {i}/4)"  # a run from before the plan


class Fake:
    """GitHub's API for the lookup: `runs` per head sha, `jobs` per run id; every call recorded."""

    def __init__(self, runs=None, jobs_by_id=None, error=False, garbage=False):
        self.runs, self.jobs, self.error, self.garbage, self.calls = runs or {}, jobs_by_id or {}, error, garbage, []

    def __call__(self, path):
        self.calls.append(path)
        if self.error:
            raise cp.Refused("gh api: exit 1: HTTP 502")
        if self.garbage:
            return ["not", "a", "dict"]
        m = re.match(rf"repos/{REPO}/actions/workflows/sikstack-ci\.yml/runs\?head_sha=([0-9a-f]+)&event=pull_request"
                     r"&status=completed&per_page=100$", path)
        if m:
            return {"total_count": 1, "workflow_runs": self.runs.get(m.group(1), [])}
        m = re.match(rf"repos/{REPO}/actions/runs/(\d+)/jobs\?per_page=100$", path)
        if m:
            return self.jobs.get(int(m.group(1)), {"jobs": []})
        raise cp.Refused(f"gh api {path}: 404")


# ---- main's push ---------------------------------------------------------------------------------------------------

class TestMainSkip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ci-plan-main-")
        top = cls.top = os.path.join(cls.tmp, "repo")
        os.makedirs(top)
        git(top, "init", "-q", "-b", "main")
        runner = f"KEY_PATHS = {KEY_PATHS!r}\n"
        main0 = commit(top, "main", {
            "plugins/sikstack/tests/run_smoke.py": runner, "plugins/sikstack/a.txt": "a\n",
            "plugins/sikstack/CHANGELOG.md": "# Changelog\n\n## 0.2.0 — x\n\nnew\n\n## 0.1.0 — x\n\nold\n",
            ".github/workflows/sikstack-ci.yml": "name: p\n", "server/x.py": "x = 1\n", "README.md": "r\n"})
        git(top, "checkout", "-q", "-b", "pr")
        settled = commit(top, "the PR head (its base taken in)", {"plugins/sikstack/a.txt": "a2\n"})
        merge = lambda tree: git(top, "commit-tree", tree, "-p", main0, "-p", settled, "-m", "Merge pull request #1")
        cls.settled = settled
        cls.merge = merge(f"{settled}^{{tree}}")
        for name, files in (("other_plugin", {"plugins/sikstack/b.txt": "b\n"}),
                            ("other_workflow", {".github/workflows/sikstack-ci.yml": "name: q\n"}),
                            ("other_server", {"server/x.py": "x = 2\n"})):
            git(top, "checkout", "-q", "--detach", settled)
            setattr(cls, name, merge(f"{commit(top, name, files)}^{{tree}}"))
        git(top, "checkout", "-q", "--detach", cls.merge)
        # the landing's roll: one commit on top of its merge moving the oldest release to changelog/01.md
        cls.roll = commit(top, "chore: roll", {"plugins/sikstack/CHANGELOG.md": "# Changelog\n\n## 0.2.0 — x\n\nnew\n",
                                               "plugins/sikstack/changelog/01.md": "## 0.1.0 — x\n\nold\n"})
        cls.squash = git(top, "commit-tree", f"{settled}^{{tree}}", "-p", main0, "-m", "squash")
        for name in ("merge", "other_plugin", "other_workflow", "other_server", "roll", "squash"):
            git(top, "tag", name, getattr(cls, name))  # so a clone holds them

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def plan(self, tip, fake):
        return cp.main_plan(self.top, REPO, fake, tip=tip)

    def full(self, rid=7):
        return Fake({self.settled: [a_run(rid, self.settled)]}, {rid: jobs()})

    def test_the_landing_merge_after_a_full_run_skips(self):
        mode, why = self.plan(self.merge, self.full())
        self.assertEqual(mode, "skip", why)
        self.assertIn("run 7", why)

    def test_a_tree_outside_the_key_paths_still_skips(self):
        self.assertEqual(self.plan(self.other_server, self.full())[0], "skip")

    def test_another_plugin_tree_runs(self):
        fake = self.full()
        mode, why = self.plan(self.other_plugin, fake)
        self.assertEqual(mode, "full", why)
        self.assertIn("tree differs", why)
        self.assertEqual(fake.calls, [])

    def test_another_sikstack_workflow_runs(self):
        self.assertEqual(self.plan(self.other_workflow, self.full())[0], "full")

    def generous(self):
        """A green full run on every commit of the repo: the shape alone must refuse."""
        shas = git(self.top, "rev-list", "--all").split()
        return Fake({s: [a_run(k, s)] for k, s in enumerate(shas, 1)}, {k: jobs() for k in range(1, len(shas) + 1)})

    def test_a_roll_on_top_of_the_merge_runs(self):
        fake = self.generous()
        mode, why = self.plan(self.roll, fake)
        self.assertEqual(mode, "full", why)
        self.assertIn("no second parent", why)
        self.assertEqual(fake.calls, [])

    def test_a_squash_runs(self):
        mode, why = self.plan(self.squash, self.generous())
        self.assertEqual(mode, "full", why)
        self.assertIn("no second parent", why)

    def test_no_run_runs(self):
        self.assertEqual(self.plan(self.merge, Fake())[0], "full")

    def test_a_red_run_runs(self):
        """Red by its version job: every shard passed in full."""
        red = jobs()
        red["jobs"][1]["conclusion"] = "failure"
        fake = Fake({self.settled: [a_run(7, self.settled, "failure")]}, {7: red})
        mode, why = self.plan(self.merge, fake)
        self.assertEqual(mode, "full", why)
        self.assertIn("failure", why)

    def test_a_cancelled_run_runs(self):
        fake = Fake({self.settled: [a_run(7, self.settled, "cancelled")]}, {7: jobs()})
        self.assertEqual(self.plan(self.merge, fake)[0], "full")

    def test_a_selected_only_green_run_runs(self):
        fake = Fake({self.settled: [a_run(7, self.settled)]}, {7: jobs(step=SELECTED)})
        mode, why = self.plan(self.merge, fake)
        self.assertEqual(mode, "full", why)
        self.assertIn("not full", why)

    def test_a_run_from_before_the_plan_runs(self):
        fake = Fake({self.settled: [a_run(7, self.settled)]}, {7: jobs(step=OLD_STEP)})
        self.assertEqual(self.plan(self.merge, fake)[0], "full")

    def test_a_run_missing_a_shard_runs(self):
        fake = Fake({self.settled: [a_run(7, self.settled)]}, {7: jobs(shards=(1, 2, 3))})
        self.assertEqual(self.plan(self.merge, fake)[0], "full")

    def test_a_run_whose_full_step_did_not_pass_runs(self):
        def js():
            j = jobs()
            j["jobs"][-1]["steps"][-1]["conclusion"] = "skipped"
            return j
        fake = Fake({self.settled: [a_run(7, self.settled)]}, {7: js()})
        self.assertEqual(self.plan(self.merge, fake)[0], "full")

    def test_a_forks_run_runs(self):
        fake = Fake({self.settled: [a_run(7, self.settled, head_repository={"full_name": "someone/sikstack"})]},
                    {7: jobs()})
        self.assertEqual(self.plan(self.merge, fake)[0], "full")

    def test_another_shas_run_runs(self):
        fake = Fake({self.settled: [a_run(7, "f" * 40)]}, {7: jobs()})
        self.assertEqual(self.plan(self.merge, fake)[0], "full")

    def test_a_push_run_runs(self):
        fake = Fake({self.settled: [a_run(7, self.settled, event="push")]}, {7: jobs()})
        self.assertEqual(self.plan(self.merge, fake)[0], "full")

    def test_a_gh_error_runs(self):
        mode, why = self.plan(self.merge, Fake(error=True))
        self.assertEqual(mode, "full", why)
        self.assertIn("could not be read", why)

    def test_a_wrong_shape_runs(self):
        self.assertEqual(self.plan(self.merge, Fake(garbage=True))[0], "full")

    def test_a_full_run_beside_a_selected_one_skips(self):
        fake = Fake({self.settled: [a_run(8, self.settled), a_run(7, self.settled)]},
                    {8: jobs(step=SELECTED), 7: jobs()})
        self.assertEqual(self.plan(self.merge, fake)[0], "skip")

    def test_the_command_with_a_fake_gh(self):
        """`ci_plan.py plan` on a push, through gh on PATH: skip on the merge, full on the roll and on a gh error."""
        top = os.path.join(self.tmp, "cli")
        shutil.rmtree(top, ignore_errors=True)
        git(self.tmp, "clone", "-q", self.top, top)
        write(top, "scripts/ci_plan.py", SCRIPT.read_text(encoding="utf-8"))
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        answers = os.path.join(self.tmp, "answers.json")
        gh = os.path.join(bin_dir, "gh")
        write(bin_dir, "gh", "#!/usr/bin/env python3\nimport json, sys\n"
                             f"a = json.load(open({answers!r}))\n"
                             "if sys.argv[1:2] != ['api'] or sys.argv[2] not in a:\n"
                             "    print('HTTP 404', file=sys.stderr); sys.exit(1)\n"
                             "print(json.dumps(a[sys.argv[2]]))\n")
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        runs = f"repos/{REPO}/actions/workflows/sikstack-ci.yml/runs?head_sha={self.settled}&event=pull_request" \
               "&status=completed&per_page=100"
        with open(answers, "w") as f:
            json.dump({runs: {"workflow_runs": [a_run(7, self.settled)]},
                       f"repos/{REPO}/actions/runs/7/jobs?per_page=100": jobs()}, f)

        def run(tip, extra_path=bin_dir):
            git(top, "checkout", "-q", "--detach", tip)
            out = os.path.join(self.tmp, "out.txt")
            open(out, "w").close()
            env = dict(os.environ, EVENT_NAME="push", GITHUB_REPOSITORY=REPO, GITHUB_OUTPUT=out,
                       PATH=extra_path + os.pathsep + os.environ["PATH"])
            p = subprocess.run([sys.executable, "scripts/ci_plan.py", "plan"], cwd=top, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.assertEqual(p.returncode, 0, p.stdout)
            return dict(ln.split("=", 1) for ln in Path(out).read_text().splitlines()), p.stdout

        got, said = run(self.merge)
        self.assertEqual(got["mode"], "skip", said)
        got, said = run(self.roll)
        self.assertEqual((got["mode"], got["step"]), ("full", cp.FULL_STEP), said)
        with open(answers, "w") as f:
            json.dump({}, f)
        got, said = run(self.merge)
        self.assertEqual(got["mode"], "full", said)
        self.assertIn("HTTP 404", said)


# ---- the release-aware kind ----------------------------------------------------------------------------------------

PJ = {"name": "sikstack", "version": "0.1.0", "description": "d"}
CL = ("# Changelog\n\nIntro.\n\n## 0.1.0 — 2026-12-01\n\n- **One.** First.\n\n## 0.0.9 — 2026-11-01\n\n"
      "- **Old.** Older.\n")
SKILL = "---\nname: x\n---\n\n# x\n\nA paragraph of prose.\n"


class TestKind(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ci-plan-kind-")
        top = cls.top = os.path.join(cls.tmp, "repo")
        os.makedirs(top)
        git(top, "init", "-q", "-b", "main")
        files = {"plugins/sikstack/tests/run_smoke.py": f"KEY_PATHS = {KEY_PATHS!r}\n",
                 "plugins/sikstack/.claude-plugin/plugin.json": json.dumps(PJ, indent=2) + "\n",
                 "plugins/sikstack/CHANGELOG.md": CL, "plugins/sikstack/skills/x/SKILL.md": SKILL,
                 "plugins/sikstack/scripts/wf_x.py": "X = 1\n", "server/y.py": "y = 1\n"}
        for name in ("wf_diffkind.py", "wf_diffkind_js.py", "wf_release.py", "wf_caps.py"):
            files[f"plugins/sikstack/scripts/{name}"] = (REAL / "plugins/sikstack/scripts" / name).read_text("utf-8")
        cls.base = commit(top, "base", files)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def head(self, files, *, base_in=False):
        git(self.top, "checkout", "-q", "--detach", self.base)
        if base_in:  # the branch takes main in: a merge in its history
            commit(self.top, "branch work", {"plugins/sikstack/skills/x/SKILL.md": SKILL.replace("prose", "words")})
            branch = git(self.top, "rev-parse", "HEAD")
            git(self.top, "checkout", "-q", "--detach", self.base)
            main1 = commit(self.top, "main moved", {"server/y.py": "y = 2\n"})
            git(self.top, "checkout", "-q", "--detach", branch)
            git(self.top, "merge", "-q", "--no-ff", "--no-edit", main1)
        return commit(self.top, "head", files)

    def kind(self, files, **kw):
        head = self.head(files, **kw)
        return cp.diff_kind(self.top, self.base, head)

    @staticmethod
    def bump(**fields):
        return json.dumps(dict(PJ, version="0.2.0", **fields), indent=2) + "\n"

    @staticmethod
    def entry(text=CL):
        return text.replace("## 0.1.0", "## 0.2.0 — 2026-12-15\n\n- **Two.** Second.\n\n## 0.1.0", 1)

    def release(self, **extra):
        return {"plugins/sikstack/.claude-plugin/plugin.json": self.bump(),
                "plugins/sikstack/CHANGELOG.md": self.entry(), **extra}

    def test_the_version_and_a_new_top_entry_read_release(self):
        kind, files = self.kind(self.release())
        self.assertEqual(kind, "release", files)
        self.assertEqual({k for _, k, _ in files}, {"release"})

    def test_prose_beside_the_release_reads_words(self):
        kind, files = self.kind(self.release(**{"plugins/sikstack/skills/x/SKILL.md": SKILL.replace("prose", "text")}))
        self.assertEqual(kind, "words", files)

    def test_another_plugin_json_field_reads_code(self):
        kind, files = self.kind(self.release(**{"plugins/sikstack/.claude-plugin/plugin.json":
                                                self.bump(description="e")}))
        self.assertEqual(kind, "code", files)

    def test_an_older_entry_edited_reads_code(self):
        kind, files = self.kind(self.release(**{"plugins/sikstack/CHANGELOG.md":
                                                self.entry(CL.replace("Older.", "Elder."))}))
        self.assertEqual(kind, "code", files)  # the same length: only the kept tail tells it

    def test_an_entry_below_the_top_reads_code(self):
        below = CL.replace("## 0.0.9", "## 0.0.10 — 2026-11-15\n\n- **Mid.** Middle.\n\n## 0.0.9", 1)
        kind, _ = self.kind(self.release(**{"plugins/sikstack/CHANGELOG.md": below}))
        self.assertEqual(kind, "code")

    def test_a_non_semver_top_entry_reads_code(self):
        # the engine's landing counts no added entry here (wf_release.added_entries), so neither does the plan
        unreleased = CL.replace("## 0.1.0", "## Unreleased\n\n- **Two.** Second.\n\n## 0.1.0", 1)
        kind, files = self.kind(self.release(**{"plugins/sikstack/CHANGELOG.md": unreleased}))
        self.assertEqual(kind, "code", files)

    def test_the_plan_and_the_landing_count_entries_alike(self):
        sys.path.insert(0, str(REAL / "plugins/sikstack/scripts"))
        try:
            import wf_release
        finally:
            sys.path.remove(str(REAL / "plugins/sikstack/scripts"))
        top_entry = CL.replace("## 0.1.0", "## {h}\n\n- **Two.** Second.\n\n## 0.1.0", 1)
        for heading in ("0.2.0 — 2026-12-15", "[0.2.0] — 2026-12-15", "Unreleased", "v0.2.0", "0.2", "0.2.0-rc.1"):
            new = top_entry.format(h=heading)
            with self.subTest(heading=heading):
                self.assertEqual(cp.release_change(cp.CHANGELOG, CL, new), len(wf_release.added_entries(CL, new)) == 1)

    def test_two_new_entries_read_code(self):
        two = self.entry().replace("## 0.2.0", "## 0.3.0 — 2026-12-16\n\n- **Three.** Third.\n\n## 0.2.0", 1)
        kind, _ = self.kind(self.release(**{"plugins/sikstack/CHANGELOG.md": two}))
        self.assertEqual(kind, "code")

    def test_the_intro_edited_reads_code(self):
        kind, _ = self.kind(self.release(**{"plugins/sikstack/CHANGELOG.md": self.entry().replace("Intro.", "Intra.")}))
        self.assertEqual(kind, "code")

    def test_a_version_kept_reads_code(self):
        kind, _ = self.kind({"plugins/sikstack/.claude-plugin/plugin.json":
                             json.dumps(dict(PJ, description="e"), indent=2) + "\n"})
        self.assertEqual(kind, "code")

    def test_plugin_json_reformatted_reads_code(self):
        kind, _ = self.kind({"plugins/sikstack/.claude-plugin/plugin.json": json.dumps(PJ, indent=4) + "\n"})
        self.assertEqual(kind, "code")

    def test_engine_code_reads_code(self):
        kind, _ = self.kind(self.release(**{"plugins/sikstack/scripts/wf_x.py": "X = 2\n"}))
        self.assertEqual(kind, "code")

    def test_a_base_in_merge_does_not_make_it_code(self):
        kind, files = self.kind(self.release(), base_in=True)
        self.assertEqual(kind, "words", files)

    def test_outside_the_key_paths_reads_none(self):
        self.assertEqual(self.kind({"server/y.py": "y = 3\n"})[0], "none")


# ---- the plan per event, on a copy of the real plugin -----------------------------------------------------------

class TestPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ci-plan-plan-")
        top = cls.top = os.path.join(cls.tmp, "repo")
        shutil.copytree(REAL / "plugins/sikstack", os.path.join(top, "plugins/sikstack"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        write(top, "scripts/ci_plan.py", SCRIPT.read_text(encoding="utf-8"))
        write(top, "README.md", "# A toy\n\nIts readme.\n")
        git(top, "init", "-q", "-b", "main")
        cls.base = commit(top, "base")
        cls.rs = cp.runner(top)
        units = cls.rs.make_units(cls.rs.read_list(os.path.join(top, "plugins/sikstack/tests/smoke.sh")))
        cls.all = len(units)
        src = cls.rs.Sources(os.path.join(top, "plugins/sikstack"), units)
        cls.prose = {cls.rs.uname(u) for u in src.prose_readers()}
        pj = Path(top, cp.PLUGIN_JSON).read_text("utf-8")
        cls.version = json.loads(pj)["version"]
        cls.bumped = pj.replace(f'"version": "{cls.version}"', '"version": "99.0.0"', 1)
        cl = Path(top, cp.CHANGELOG).read_text("utf-8")
        at = re.search(r"^## ", cl, re.M).start()
        cls.entry = cl[:at] + "## 99.0.0 — 2026-12-15\n\nA release.\n\n" + cl[at:]
        cls.skill = next(p for p in sorted(Path(top, "plugins/sikstack/skills").glob("*/SKILL.md")))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def head(self, files):
        git(self.top, "checkout", "-q", "--detach", self.base)
        return commit(self.top, "head", files)

    def plan(self, files=None, **env):
        if files is not None:
            self.head(files)
        env = dict({"EVENT_NAME": "pull_request", "DRAFT": "true", "BASE_SHA": self.base}, **env)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = cp.plan(self.top, env, api=Fake())
        return got, out.getvalue()

    def selected(self, said):
        line = next(ln for ln in said.splitlines() if ln.startswith("smoke: selected "))
        return int(line.split()[2])

    def prose_edit(self):
        text = self.skill.read_text("utf-8")
        para = next(ln for ln in text.splitlines() if re.match(r"[A-Z][a-z]+ [a-z]", ln))
        return {str(self.skill.relative_to(self.top)): text.replace(para, "Also, " + para[0].lower() + para[1:], 1)}

    def engine_edit(self, tail):
        rel = "plugins/sikstack/scripts/wf_ci.py"
        return {rel: Path(self.top, rel).read_text("utf-8") + tail}

    def release(self):
        return {cp.PLUGIN_JSON: self.bumped, cp.CHANGELOG: self.entry}

    def weights(self, why):
        """The plan's `(<sel> of <all> seed-seconds)` pair."""
        m = re.search(r"\((\d+) of (\d+) seed-seconds\)", why)
        self.assertTrue(m, why)
        return int(m.group(1)), int(m.group(2))

    def assert_dealt(self, got, said):
        """A words selection over a quarter of the suite: `select` on the shards, run by `ci_plan.py words`."""
        self.assertEqual((got["mode"], got["since"], got["depth"], got["runner"]),
                         ("select", self.base, "0", cp.RUN_WORDS), said)
        sel, every = self.weights(got["why"])
        self.assertGreater(sel * 4, every, said)
        self.assertFalse(cp.is_full(jobs(step=lambda i: f"{got['step']} (shard {i}/4)")["jobs"]))

    def test_a_small_words_selection_is_one_job(self):
        got, said = self.plan({"README.md": "# A toy\n\nIts readme, reworded.\n"})
        self.assertEqual((got["mode"], got["runner"]), ("words", cp.RUN_SMOKE), said)
        self.assertNotEqual(got["step"], cp.FULL_STEP)
        sel, every = self.weights(got["why"])
        self.assertLessEqual(sel * 4, every, said)
        self.assertRegex(said, r"README\.md: a key path the units name -> (?:\S+ )*42\b")
        self.assertLess(self.selected(said), self.all)
        # the words job's own step never passes for full either
        self.assertFalse(cp.is_full([{"name": "smoke (words)", "conclusion": "success",
                                      "steps": [{"name": "the words and release units", "conclusion": "success"}]}]))

    def test_a_large_release_selection_is_dealt_over_the_shards(self):
        got, said = self.plan(self.release())
        self.assert_dealt(got, said)
        n = self.selected(said)
        self.assertTrue(0 < n < self.all, said)
        for t in ("0", "0b", "0u"):
            self.assertRegex(said, rf"CHANGELOG\.md: the release[^\n]*-> (?:\S+ )*{t}\b")
        self.assertIn("plugins/sikstack/.claude-plugin/plugin.json: the release", said)

    def test_a_draft_words_diff_runs_the_prose_readers(self):
        files = dict(self.release(), **self.prose_edit())
        got, said = self.plan(files)
        self.assert_dealt(got, said)
        line = next(ln for ln in said.splitlines() if "SKILL.md: prose ->" in ln)
        self.assertEqual(set(line.split("-> ")[1].split()) - {"0", "0b", "0u"} - self.prose, set())
        self.assertTrue(self.prose <= set(line.split("-> ")[1].split()), line)
        self.assertLess(self.selected(said), self.all)

    def test_one_job_holds_a_quarter_of_the_seed_weight(self):
        """The boundary: exactly a quarter is one job, a tenth of a second more is the shards; a unit WEIGHTS does
        not name weighs DEFAULT_WEIGHT."""
        w = {"a": 10.0, "b": 10.0, "c": 10.0, "d": 10.0, "e": 0.1}.get
        weight = lambda u: sum(w(t) for t in u)
        units = [["a"], ["b"], ["c"], ["d"]]
        self.assertTrue(cp.one_job([["a"]], units, weight))
        self.assertFalse(cp.one_job([["a", "e"]], units + [["e"]], lambda u: weight(u) if u != ["e"] else 0.0))
        self.assertFalse(cp.one_job([["a"], ["e"]], units, weight))
        self.assertTrue(cp.one_job([], units, weight))
        rs = self.rs
        missing = [["zz-not-a-test-1"], ["zz-not-a-test-2"], ["zz-not-a-test-3"], ["zz-not-a-test-4"]]
        self.assertEqual(rs.weight(missing[0]), rs.DEFAULT_WEIGHT)
        self.assertTrue(cp.one_job(missing[:1], missing, rs.weight))
        self.assertFalse(cp.one_job(missing[:2], missing, rs.weight))

    def test_a_draft_code_diff_selects_on_the_shards(self):
        got, said = self.plan(self.engine_edit("X_FOR_TEST = 1\n"))
        self.assertEqual((got["mode"], got["since"], got["depth"], got["runner"]),
                         ("select", self.base, "0", cp.RUN_SMOKE), said)
        self.assertNotEqual(got["step"], cp.FULL_STEP)

    def test_a_draft_words_diff_the_runner_reads_as_every_unit_uses_the_shards(self):
        got, said = self.plan(self.engine_edit("# a comment\n"))
        self.assertIn("wf_ci.py: words", said)
        self.assertEqual(got["mode"], "select", said)
        self.assertNotEqual(got["step"], cp.FULL_STEP)

    def test_a_draft_head_whose_diff_cannot_be_read_runs_every_unit_not_as_full(self):
        got, said = self.plan(None, BASE_SHA="not-a-sha")
        self.assertEqual((got["mode"], got["since"], got["runner"]), ("select", "", cp.RUN_SMOKE), said)
        self.assertNotEqual(got["step"], cp.FULL_STEP)

    def test_a_ready_head_runs_every_unit_as_full(self):
        got, _ = self.plan(self.release(), DRAFT="false")
        self.assertEqual((got["mode"], got["since"], got["step"], got["depth"]), ("full", "", cp.FULL_STEP, "1"))

    def test_a_dispatch_runs_every_unit_as_full(self):
        got, _ = self.plan(None, EVENT_NAME="workflow_dispatch", DRAFT="", BASE_SHA="")
        self.assertEqual((got["mode"], got["step"]), ("full", cp.FULL_STEP))

    def test_the_words_command(self):
        """`ci_plan.py words --list-units` lists the release readers' selection; on a code diff it refuses."""
        self.head(self.release())
        env = dict(os.environ, BASE_SHA=self.base)
        p = subprocess.run([sys.executable, "scripts/ci_plan.py", "words", "--list-units"], cwd=self.top, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("the release", p.stdout)
        self.assertRegex(p.stdout, r"smoke: selected \d+ of \d+ units")
        # the shards' form, `ci_plan.py words --since <base> --shard i/4` with no BASE_SHA: its parts are the selection
        env.pop("BASE_SHA")
        parts = []
        for i in range(1, 5):
            q = subprocess.run([sys.executable, "scripts/ci_plan.py", "words", "--since", self.base, "--list-units",
                                "--shard", f"{i}/4"], cwd=self.top, env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
            self.assertEqual(q.returncode, 0, q.stdout)
            parts += [ln.split()[0] for ln in q.stdout.splitlines() if re.match(r"  \S+  \(", ln)]
        whole = [ln.split()[0] for ln in p.stdout.splitlines() if re.match(r"  \S+  \(", ln)]
        self.assertTrue(whole)
        self.assertEqual(sorted(parts), sorted(whole))
        env["BASE_SHA"] = self.base
        self.head(self.engine_edit("X_FOR_TEST = 1\n"))
        p = subprocess.run([sys.executable, "scripts/ci_plan.py", "words", "--list-units"], cwd=self.top, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("is code", p.stdout)


# ---- the workflows -------------------------------------------------------------------------------------------------

CI = (REAL / ".github/workflows/sikstack-ci.yml").read_text("utf-8")
API = (REAL / ".github/workflows/api-ci.yml").read_text("utf-8")
BUNDLE = (REAL / ".github/workflows/antigravity-bundle.yml").read_text("utf-8")
# Every workflow file, its comment lines dropped.
WORKFLOWS = {p.name: "".join(ln for ln in p.read_text("utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
             for p in sorted((REAL / ".github/workflows").iterdir())}


def trigger_paths(text, event):
    """The `paths:` items of `on.<event>`, read from the block lists the two workflows use."""
    lines, out, inside, paths = text.splitlines(), [], False, False
    for ln in lines:
        if re.match(r"\S", ln):
            inside = False
        if re.match(rf"  {event}:\s*$", ln):
            inside, paths = True, False
            continue
        if inside and re.match(r"  \S", ln):
            inside = False
        if inside and re.match(r"    paths:\s*$", ln):
            paths = True
            continue
        if inside and paths:
            m = re.match(r"      - '([^']+)'\s*$", ln)
            if m:
                out.append(m.group(1))
            elif re.match(r"    \S", ln):
                paths = False
    return out


def job(text, name):
    m = re.search(rf"^  {re.escape(name)}:\n((?:    .*\n|\s*\n)*)", text, re.M)
    return m.group(1) if m else ""


class TestWorkflows(unittest.TestCase):
    def test_the_paths_cover_the_key(self):
        for event in ("push", "pull_request"):
            got = trigger_paths(CI, event)
            for k in KEY_PATHS:
                self.assertTrue(k in got or f"{k}/**" in got, f"{event}: {k} not in {got}")

    def test_only_a_prs_runs_cancel(self):
        for text, prefix in ((CI, "sikstack"), (API, "api-ci")):
            self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", text)
            group = re.search(r"concurrency:\n  group: >-\n((?:    .*\n)+)", text).group(1)
            self.assertIn(f"format('{prefix}-pr-{{0}}', github.event.pull_request.number)", group)
            self.assertIn(f"format('{prefix}-{{0}}-{{1}}', github.event_name, github.run_id)", group)
            self.assertEqual(text.count("cancel-in-progress:"), 1)

    def test_ready_for_review_starts_a_run(self):
        self.assertRegex(CI, r"pull_request:\n    types: \[[^\]]*\bready_for_review\b")

    def test_the_shard_jobs(self):
        for i in range(1, 5):
            body = job(CI, f"smoke-{i}")
            self.assertIn(f"name: smoke ({i})\n", body)
            self.assertIn("needs: plan", body)
            self.assertIn(f"- name: ${{{{ needs.plan.outputs.step }}}} (shard {i}/4)\n", body)
            self.assertIn("RUNNER: ${{ needs.plan.outputs.runner }}\n", body)
            self.assertIn(f'run: read -ra cmd <<< "$RUNNER" && python3 "${{cmd[@]}}" ${{SINCE:+--since "$SINCE"}} '
                          f'--shard {i}/4\n', body)
            self.assertIn("ref: ${{ github.event.pull_request.head.sha || github.sha }}", body)
            self.assertIn("if: needs.plan.outputs.mode == 'full' || needs.plan.outputs.mode == 'select'", body)
            # the same shard again on Python 3.8, the oldest the READMEs promise, first on PATH as python3
            again = body[body.index(f"- name: the same units on Python 3.8 (shard {i}/4)\n"):]
            self.assertIn('export PATH="$RUNNER_TEMP/py38/bin:$PATH"\n', again)
            self.assertIn(f'python3 "${{cmd[@]}}" ${{SINCE:+--since "$SINCE"}} --shard {i}/4\n', again)
        self.assertNotIn("matrix", job(CI, "smoke-1"))
        words = job(CI, "words")
        self.assertIn("if: needs.plan.outputs.mode == 'words'", words)
        self.assertIn("run: python3 scripts/ci_plan.py words", words)
        self.assertIn("run: python3 scripts/ci_plan.py plan", job(CI, "plan"))
        self.assertIn("runner: ${{ steps.plan.outputs.runner }}", job(CI, "plan"))
        self.assertEqual((cp.RUN_SMOKE, cp.RUN_WORDS),
                         ("plugins/sikstack/tests/run_smoke.py", "scripts/ci_plan.py words"))
        self.assertIn("ref: ${{ github.event.pull_request.head.sha || github.sha }}", job(CI, "plan"))
        self.assertIn("run: python3 tests/test_ci_plan.py", job(CI, "plan-test"))

    def test_event_fields_reach_run_bodies_by_env_only(self):
        for text in (CI, API, BUNDLE):
            lines = text.splitlines()
            for k, ln in enumerate(lines):
                m = re.match(r"(\s*)(?:- )?run:\s*(.*)$", ln)
                if not m:
                    continue
                body = [m.group(2)]
                if m.group(2) in ("|", ">", "|-", ">-"):
                    body = [x for x in lines[k + 1:] if x.startswith(m.group(1) + "  ") or not x.strip()]
                    body = body[:next((j for j, x in enumerate(body) if not x.strip()), len(body))]
                self.assertFalse(any("${{" in x for x in body), ln)

    def test_every_job_runs_on_the_standard_runner(self):
        """`ubuntu-latest` as written, no expression and no other label: anyone's pull request can start a job here, so
        none may reach a machine of ours, and a larger runner is billed."""
        for name, text in WORKFLOWS.items():
            with self.subTest(workflow=name):
                self.assertEqual(set(re.findall(r"runs-on:\s*(.+)", text)), {"ubuntu-latest"})

    def test_a_pull_request_gets_no_secret_and_no_write_token(self):
        for name, text in WORKFLOWS.items():
            with self.subTest(workflow=name):
                on = re.search(r"^on:\n((?:[ ].*\n|\n)+)", text, re.M).group(1)
                events = set(re.findall(r"^  (\w+):", on, re.M))
                self.assertNotIn("pull_request_target", text)
                if name == "antigravity-bundle.yml":
                    self.assertEqual(events, {"workflow_run", "workflow_dispatch"})
                else:
                    self.assertNotIn("workflow_run", events)
                if "secrets." in text or "secrets[" in text or "environment:" in text:
                    self.assertEqual(events, {"workflow_dispatch"})
                top = re.search(r"^permissions:\n((?:  .+\n)+)", text, re.M)
                self.assertTrue(top, "no top-level permissions block")
                self.assertEqual({ln.split(":")[1].strip() for ln in top.group(1).splitlines()}, {"read"})
                writes = re.findall(r"\b[\w-]+: write\b|write-all", text)
                self.assertEqual(writes, ["contents: write"] if name == "antigravity-bundle.yml" else [])

    def test_the_bundle_follows_a_green_push_to_this_repositorys_main(self):
        guard = re.search(r"^    if: >-\n((?:      .+\n)+)", BUNDLE, re.M).group(1)
        self.assertEqual(" ".join(guard.split()), (
            "github.repository == 'sikstack/sikstack' && github.ref == 'refs/heads/main' && "
            "(github.event_name == 'workflow_dispatch' || (github.event_name == 'workflow_run' && "
            "github.event.workflow_run.conclusion == 'success' && github.event.workflow_run.event == 'push' && "
            "github.event.workflow_run.head_branch == 'main' && "
            "github.event.workflow_run.head_repository.full_name == github.repository))"))
        self.assertIn("    workflows: [sikstack]\n", BUNDLE)
        self.assertIn("name: sikstack\n", CI)
        self.assertIn("          ref: main\n", BUNDLE)

    def test_api_tests_run_one_python_on_a_pull_request(self):
        """3.12 on a pull request, 3.14 weekly and by hand; no push trigger, so no landing waits on API tests
        (wf_ci.base_tip reads main's push and workflow_run runs only)."""
        on = API[API.index("\non:\n"):API.index("\npermissions:")]
        self.assertEqual(re.findall(r"^  (\w+):", on, re.M), ["pull_request", "schedule", "workflow_dispatch"])
        self.assertRegex(on, r"  schedule:\n    - cron: '[0-9]+ [0-9]+ \* \* [0-6]'\n")
        self.assertIn("github.event_name == 'pull_request' && '[\"3.12\"]'", API)
        self.assertIn("github.event_name == 'schedule' && '[\"3.14\"]' || '[\"3.12\", \"3.14\"]'", API)
        self.assertNotIn("'push'", API)

    def test_a_deploy_change_starts_api_tests(self):
        """Only the root suite checks that a deploy's public run shows nothing private (tests/test_deploy_output.py)."""
        self.assertLessEqual({"deploy/**", "compose.prod.yml"}, set(trigger_paths(API, "pull_request")))


# ---- the Antigravity bundle ----------------------------------------------------------------------------------------

FOLDER = "plugins/sikstack-antigravity"


def bundle_shell():
    """The bundle job's `run: |` block, de-indented: the one shell step of its workflow."""
    blocks = re.findall(r"^        run: \|\n((?:          .*\n|\n)+)", BUNDLE, re.M)
    assert len(blocks) == 1, blocks
    return re.sub(r"^ {10}", "", blocks[0], flags=re.M)


class TestBundle(unittest.TestCase):
    """The job's shell in a clone of a scratch bare repo holding the real plugin and builder. A `git` first on PATH
    logs every push and, before the first one, runs `$BEFORE_PUSH` (what moves main under the job)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ci-plan-bundle-")
        seed = cls.seed = os.path.join(cls.tmp, "seed")
        shutil.copytree(REAL / "plugins/sikstack", os.path.join(seed, "plugins/sikstack"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for rel in (".gitignore", "scripts/build_antigravity_plugin.py", "scripts/plugin_version_check.py"):
            write(seed, rel, (REAL / rel).read_text("utf-8"))
        write(seed, "README.md", "r\n")
        write(seed, f"{FOLDER}/old.txt", "the last release\n")
        git(seed, "init", "-q", "-b", "main")
        cls.first = commit(seed, "main, its bundle one release behind")
        cls.version = json.loads(Path(seed, cp.PLUGIN_JSON).read_text("utf-8"))["version"]
        bin_dir = os.path.join(cls.tmp, "bin")
        write(bin_dir, "git", f"""#!/bin/sh
if [ "$1" = push ]; then
  echo "$*" >> "$PUSHES"
  [ "$(wc -l < "$PUSHES")" -gt 1 ] || sh -c "${{BEFORE_PUSH:-:}}"
fi
exec "{shutil.which("git")}" "$@"
""")
        os.chmod(os.path.join(bin_dir, "git"), 0o755)
        write(cls.tmp, "step.sh", bundle_shell())
        cls.path = bin_dir + os.pathsep + os.environ["PATH"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=self.tmp)
        self.origin = os.path.join(self.dir, "origin.git")
        git(self.dir, "clone", "-q", "--bare", self.seed, self.origin)
        self.other = os.path.join(self.dir, "other")  # who moves main meanwhile
        git(self.dir, "clone", "-q", self.origin, self.other)

    def main(self):
        return git(self.origin, "rev-parse", "main")

    def advance(self, files):
        """main with one more commit, by someone else."""
        git(self.other, "pull", "-q", "origin", "main")
        sha = commit(self.other, "someone's", files)
        git(self.other, "push", "-q", "origin", "main")
        return sha

    def job(self, passed=None, **env):
        """The step on a fresh clone, as GitHub runs it; (exit code, its output, the pushes it tried)."""
        work = tempfile.mkdtemp(dir=self.dir)
        git(self.dir, "clone", "-q", self.origin, work)
        pushes = os.path.join(self.dir, "pushes")
        open(pushes, "w").close()
        clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        p = subprocess.run(["bash", "-e", os.path.join(self.tmp, "step.sh")], cwd=work, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True,
                           env=dict(clean, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", PATH=self.path,
                                    PUSHES=pushes, PASSED_SHA=self.main() if passed is None else passed, **env))
        tried = Path(pushes).read_text().splitlines()
        self.assertEqual(set(tried) - {"push origin HEAD:refs/heads/main"}, set())  # never forced, nowhere else
        return p.returncode, p.stdout, len(tried)

    def assert_one_commit_on(self, parent, said):
        self.assertEqual(git(self.origin, "rev-list", "--parents", "-n", "1", "main").split()[1:], [parent], said)
        changed = git(self.origin, "diff", "--name-only", "--no-renames", parent, "main").splitlines()
        self.assertEqual([p for p in changed if not p.startswith(FOLDER + "/")], [])
        self.assertEqual(json.loads(git(self.origin, "show", f"main:{FOLDER}/plugin.json"))["version"], self.version)
        self.assertEqual(git(self.origin, "log", "-1", "--format=%an <%ae>|%cn <%ce>", "main").split("|"),
                         ["github-actions[bot] <41898282+github-actions[bot]@users.noreply.github.com>"] * 2)

    def test_behind_makes_one_commit_and_in_step_makes_none(self):
        rc, said, pushes = self.job()
        self.assertEqual((rc, pushes), (0, 1), said)
        self.assert_one_commit_on(self.first, said)
        tip = self.main()
        # the folder is the builder's output, byte and mode, with nothing the ignore file dropped and nothing left over
        out = os.path.join(self.dir, "built", "bundle")
        subprocess.run([sys.executable, str(REAL / "scripts/build_antigravity_plugin.py"), "--out", out], check=True,
                       stdout=subprocess.PIPE)
        git(self.dir, "init", "-q", "built")
        commit(os.path.join(self.dir, "built"), "built")
        self.assertEqual(git(os.path.join(self.dir, "built"), "rev-parse", "HEAD:bundle"),
                         git(self.origin, "rev-parse", f"main:{FOLDER}"))
        for passed in (None, self.first, ""):  # its own tip, the commit that started it, by hand
            rc, said, pushes = self.job(passed=passed)
            self.assertEqual((rc, pushes, self.main()), (0, 0, tip), said)
            self.assertIn("in step", said)

    def test_by_hand_makes_the_commit_too(self):
        rc, said, pushes = self.job(passed="")
        self.assertEqual((rc, pushes), (0, 1), said)
        self.assert_one_commit_on(self.first, said)

    def test_main_moved_meanwhile_makes_one_commit_on_the_new_tip(self):
        moved = commit(self.other, "someone's", {"server/x.py": "x = 1\n"})
        rc, said, pushes = self.job(BEFORE_PUSH=f"git -C '{self.other}' push -q origin main")
        self.assertEqual((rc, pushes), (0, 2), said)
        self.assert_one_commit_on(moved, said)
        self.assertEqual(git(self.origin, "show", "main:server/x.py"), "x = 1")

    def test_main_moved_on_to_other_plugin_code_waits_for_its_own_run(self):
        """Before the job, and between its build and its push."""
        new = {"plugins/sikstack/scripts/wf_x.py": "X = 1\n"}
        tip = self.advance(new)
        rc, said, pushes = self.job(passed=self.first)
        self.assertEqual((rc, pushes, self.main()), (0, 0, tip), said)
        self.assertIn("its own run brings the bundle", said)
        git(self.origin, "update-ref", "refs/heads/main", self.first)
        rc, said, pushes = self.job(BEFORE_PUSH=f"git -C '{self.other}' push -q origin main")
        self.assertEqual((rc, pushes, self.main()), (0, 1, tip), said)

    def test_a_push_refused_twice_is_red_and_pushes_nothing(self):
        write(self.origin, "hooks/pre-receive", "#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(self.origin, "hooks/pre-receive"), 0o755)
        rc, said, pushes = self.job()
        self.assertEqual((rc, pushes, self.main()), (1, 2, self.first), said)
        self.assertIn("run this workflow again", said)

    def test_a_commit_ci_never_saw_is_red(self):
        rc, said, pushes = self.job(passed="f" * 40)
        self.assertNotEqual(rc, 0, said)
        self.assertEqual((pushes, self.main()), (0, self.first))

    def check(self, **env):
        """`plugin_version_check.py` in the other clone, as the `version` job runs it."""
        p = subprocess.run([sys.executable, "scripts/plugin_version_check.py"], cwd=self.other, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(os.environ, HEAD_SHA="", **env))
        return p.returncode, p.stdout

    def test_the_other_checks_on_its_commit(self):
        """GitHub starts no workflow for it; run by hand on it, the version check asks no bump and the plan runs every
        unit. The folder is no key path, so it moves no smoke result and no landing's skip."""
        self.assertEqual(self.job()[0], 0)
        git(self.other, "pull", "-q", "origin", "main")
        rc, said = self.check(EVENT_NAME="push", BEFORE_SHA=self.first)
        self.assertEqual(rc, 0, said)
        self.assertIn("nothing under plugins/sikstack/ changed", said)
        self.assertEqual(cp.main_plan(self.other, REPO, Fake())[0], "full")
        self.assertFalse([k for k in KEY_PATHS if FOLDER.startswith(k + "/")])
        self.assertFalse([p for p in trigger_paths(CI, "push") if p.startswith(FOLDER)])

    def test_a_hand_edit_of_the_folder_in_a_pull_request_is_refused(self):
        self.assertIn(f"{FOLDER}/**", trigger_paths(CI, "pull_request"))
        git(self.other, "checkout", "-q", "-b", "pr")
        commit(self.other, "an edit elsewhere", {"server/x.py": "x = 1\n"})
        self.assertEqual(self.job()[0], 0)
        git(self.other, "fetch", "-q", "origin")
        git(self.other, "merge", "-q", "--no-edit", "origin/main")
        # main's own bundle commit, taken in by the pull request, whose event still names the older base
        rc, said = self.check(EVENT_NAME="pull_request", BASE_SHA=self.first)
        self.assertEqual(rc, 0, said)
        commit(self.other, "a hand edit", {f"{FOLDER}/contract.md": "mine\n"})
        rc, said = self.check(EVENT_NAME="pull_request", BASE_SHA=self.first)
        self.assertEqual(rc, 1, said)
        self.assertEqual(len(said.splitlines()), 1, said)
        self.assertIn("written by the Antigravity bundle workflow", said)
        git(self.other, *re.search(r"\(git (restore .*)\)", said).group(1).split())
        commit(self.other, "the message's own fix")
        self.assertEqual(self.check(EVENT_NAME="pull_request", BASE_SHA=self.first)[0], 0)


if __name__ == "__main__":
    unittest.main()
