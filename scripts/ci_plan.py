#!/usr/bin/env python3
"""What the `sikstack` workflow runs for one event — ROOT-ONLY; run by the `plan` and `smoke (words)` jobs of
`.github/workflows/sikstack-ci.yml`. Stdlib only, like `scripts/plugin_version_check.py`; event fields reach it by env.

`plan` prints one line saying why and writes the job's outputs (`mode`, `since`, `step`, `depth`, `runner`) to
GITHUB_OUTPUT:

* a push to main: `skip` (the four smoke shards are skipped and the run still concludes success) only when the tip is a
  merge whose second parent had a completed, green **full** `sikstack` pull_request run (`full_run`) and the tip's
  tree equals that parent's under the runner's KEY_PATHS (read from `plugins/sikstack/tests/run_smoke.py`, never
  copied). Every other shape is `full`: a tip with no second parent (a squash, a rebase, a landing's roll on top of
  its merge, a plain push), a different key-path tree, no such run, a red, cancelled or selected-only run, and any
  error reading git or GitHub;
* a pull_request on a Ready head (opened Ready, a push to a Ready PR, the Ready flip): `full`, every unit on the four
  shards: the one whole-suite run a landing rests on;
* a pull_request on a draft head: `diff_kind` over the key paths since the merge base with the PR base. `code` is
  `select` (`run_smoke.py --since <base> --shard i/4`); `words`, `release` or `none` is `words` (one job:
  `ci_plan.py words`) only when that selection's seed weight (the runner's WEIGHTS, DEFAULT_WEIGHT for a unit it
  does not name) is at most a 1/SHARDS share of the whole suite's (`one_job`), else `select` with the shards running
  `ci_plan.py words --since <base> --shard i/4` (the same selection, dealt like a code diff's; every unit, when it
  selects every unit); a diff that cannot be read (the PR may break what reads it) runs every unit on the shards,
  never as full, and never fails the plan;
* workflow_dispatch: `full`.

A run is full when each of its four `smoke (i)` jobs concluded success with a step named `FULL_STEP (shard i/4)`
that concluded success: the step's name comes from this plan's `step` output, which is FULL_STEP only for `full`, so
a draft head's run never passes for full, and neither does a run from before this plan (its step was `smoke suite`).
The PR jobs check out the PR head itself, never GitHub's test merge, so a full run's tree is its head_sha's tree.

`diff_kind` is release-aware: `plugin.json` whose only change is its `version` value, and a `CHANGELOG.md` whose only
change is one new release entry (the engine's own rule, `wf_release.added_blocks`: a `## <semver>` section the base
lacks) as its first `## ` section, read `release`; every other key-path file is judged by the engine's
`wf_diffkind.classify_file` (both imported from plugins/sikstack/scripts/, never edited). Merges in the PR's
history do not count: only the tree diff from the merge base does.

`words` runs the runner (`run_smoke.py --since <base>`) with the release files read as the units that name
`plugin.json` or the changelog (blocks and the test files they use), in place of the every-unit class the runner
gives them; prose gets the runner's own prose readers, found at head, and the text units always run.

  python3 scripts/ci_plan.py plan          (env: EVENT_NAME, DRAFT, BASE_SHA, GITHUB_REPOSITORY, GH_TOKEN)
  python3 scripts/ci_plan.py words [--since <base>] [runner options]   (else env BASE_SHA; --list-units lists it)
  python3 scripts/ci_plan.py kind <base>   (the release-aware kind of the diff since <base>'s merge base, per file)
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import subprocess
import sys

TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = "plugins/sikstack"
RUNNER = f"{PLUGIN}/tests/run_smoke.py"
WORKFLOW = ".github/workflows/sikstack-ci.yml"
PLUGIN_JSON = f"{PLUGIN}/.claude-plugin/plugin.json"
CHANGELOG = f"{PLUGIN}/CHANGELOG.md"
SHARDS = 4
FULL_STEP = "smoke: every unit"
# The shard jobs' command (`runner` output): the runner itself, or the words selection dealt over the shards.
RUN_SMOKE, RUN_WORDS = RUNNER, "scripts/ci_plan.py words"
# A unit reads the release when its blocks or the test files they use name plugin.json or the changelog.
RELEASE_READ = re.compile(r"plugin\.json|CHANGELOG|changelog")


class Refused(Exception):
    pass


def git(top, *args, check=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    p = subprocess.run(["git", "-C", top, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    if check and p.returncode != 0:
        raise Refused(f"git {' '.join(args[:3])} failed: {p.stderr.strip()[:200]}")
    return p


def key_paths(top):
    """The runner's KEY_PATHS, read from the tree's own runner without running it."""
    with open(os.path.join(top, RUNNER), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    for n in tree.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "KEY_PATHS":
            return tuple(ast.literal_eval(n.value))
    raise Refused(f"{RUNNER} holds no KEY_PATHS")


def gh_api(path):
    """One read-only `gh api <path>`, as JSON; Refused on any failure."""
    try:
        p = subprocess.run(["gh", "api", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused(f"gh api {path}: {e}")
    if p.returncode != 0:
        raise Refused(f"gh api {path}: exit {p.returncode}: {p.stderr.strip()[:200]}")
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise Refused(f"gh api {path}: no JSON")


# ---- main's push: was this tree already checked in full? ------------------------------------------------------------

def is_full(jobs):
    """True when each of the four shard jobs concluded success with its FULL_STEP step concluded success."""
    for i in range(1, SHARDS + 1):
        if not any(isinstance(j, dict) and j.get("name") == f"smoke ({i})" and j.get("conclusion") == "success"
                   and any(isinstance(s, dict) and s.get("name") == f"{FULL_STEP} (shard {i}/{SHARDS})"
                           and s.get("conclusion") == "success" for s in j.get("steps") or [])
                   for j in jobs):
            return False
    return True


def full_run(repo, sha, api=gh_api):
    """(run id, why) of a completed, green, full `sikstack` pull_request run on `sha` from this repo; (None, why)
    when there is none or GitHub cannot be read."""
    try:
        got = api(f"repos/{repo}/actions/workflows/{os.path.basename(WORKFLOW)}/runs"
                  f"?head_sha={sha}&event=pull_request&status=completed&per_page=100")
        runs = got.get("workflow_runs") if isinstance(got, dict) else None
        if not isinstance(runs, list):
            return None, "GitHub's run list answered no list"
        seen = []
        for r in runs:
            if not isinstance(r, dict):
                continue
            head = r.get("head_repository") if isinstance(r.get("head_repository"), dict) else {}
            if (r.get("head_sha") != sha or r.get("event") != "pull_request" or r.get("status") != "completed"
                    or r.get("path") != WORKFLOW or head.get("full_name") != repo):
                continue
            if r.get("conclusion") != "success":
                seen.append(f"run {r.get('id')} {r.get('conclusion')}")
                continue
            jobs = api(f"repos/{repo}/actions/runs/{r.get('id')}/jobs?per_page=100")
            jobs = jobs.get("jobs") if isinstance(jobs, dict) else None
            if isinstance(jobs, list) and is_full(jobs):
                return r.get("id"), f"run {r.get('id')} ran every unit on {sha[:12]} and passed"
            seen.append(f"run {r.get('id')} green but not full")
    except Refused as e:
        return None, f"GitHub could not be read ({e})"
    return None, f"no green full pull_request run on {sha[:12]}" + (f" ({'; '.join(seen)})" if seen else "")


def main_plan(top, repo, api=gh_api, tip="HEAD"):
    """(mode, why) for a push to main whose tip is `tip`: `skip` or `full`."""
    try:
        parents = git(top, "rev-list", "--parents", "-n", "1", tip).stdout.split()
        if len(parents) != 3:
            return "full", f"the tip {parents[0][:12]} has no second parent (a squash, a rebase, a roll or a plain push)"
        tip, head = parents[0], parents[2]
        kp = key_paths(top)
        same = git(top, "diff", "--quiet", "--no-renames", tip, head, "--", *kp, check=False).returncode
        if same != 0:
            return "full", (f"the tip's key-path tree differs from its second parent {head[:12]}'s" if same == 1
                            else "git diff failed")
    except Exception as e:
        return "full", f"git could not be read ({e})"
    try:
        rid, why = full_run(repo, head, api)
    except Exception as e:  # an answer of a shape the lookup did not expect
        rid, why = None, f"GitHub's answer could not be read ({e!r})"
    return ("skip", f"{why}; the tip's key-path tree is {head[:12]}'s") if rid else ("full", why)


# ---- a draft head: the release-aware kind of its diff --------------------------------------------------------------

def _engine(top, name="wf_diffkind"):
    """The engine module `name`, imported from `top`'s plugin."""
    sys.dont_write_bytecode = True
    path = os.path.join(top, PLUGIN, "scripts")
    if path not in sys.path:
        sys.path.insert(0, path)
    return importlib.import_module(name)


def _blob(top, sha):
    p = git(top, "cat-file", "blob", sha, check=False)
    return p.stdout if p.returncode == 0 else None


def release_change(path, old, new, top=TOP):
    """True when `old` -> `new` of a release file is the release alone: plugin.json's `version` value, or one new
    CHANGELOG release entry, as the engine's landing counts them (`wf_release.added_blocks`), that is the first `## `
    section, with every other byte kept."""
    if old is None or new is None:
        return False
    if path == PLUGIN_JSON:
        try:
            a, b = json.loads(old), json.loads(new)
        except ValueError:
            return False
        if not (isinstance(a, dict) and isinstance(b, dict)) or a.get("version") == b.get("version"):
            return False
        return {k: v for k, v in a.items() if k != "version"} == {k: v for k, v in b.items() if k != "version"}
    if path == CHANGELOG:
        lines = new.splitlines(True)
        added = _engine(top, "wf_release").added_blocks(old, lines)
        if len(added) != 1:
            return False
        s, e = added[0]
        first = next(i for i, ln in enumerate(lines) if ln.startswith("## "))
        return s == first and "".join(lines[:s] + lines[e:]) == old and lines[e - 1].endswith("\n")
    return False


def diff_kind(top, base, head="HEAD"):
    """(kind, [(path, kind, why)]) of the key-path diff from merge-base(base, head) to head: `code`, `words`,
    `release` (the release files' release lines only) or `none`."""
    mb = git(top, "merge-base", base, head, check=False).stdout.strip()
    if not mb:
        raise Refused(f"no merge base of {base} and {head} (fetch the history first)")
    raw = git(top, "diff", "--raw", "-z", "--no-renames", "--no-abbrev", mb, head, "--", *key_paths(top)).stdout
    parts, files, engine = raw.split("\0"), [], None
    for meta, path in zip(parts[0::2], parts[1::2]):
        fields = meta.lstrip(":").split()
        if len(fields) < 5:
            continue
        old_mode, new_mode, old_sha, new_sha = fields[:4]
        if path in (PLUGIN_JSON, CHANGELOG) and old_mode == new_mode == "100644" \
                and release_change(path, _blob(top, old_sha), _blob(top, new_sha), top):
            files.append((path, "release", "the release lines only"))
            continue
        engine = engine or _engine(top)
        kind, why = engine.classify_file(top, path, old_mode, new_mode, old_sha, new_sha, base=mb, head=head, keyed={})
        files.append((path, kind, why))
    kinds = {k for _, k, _ in files}
    kind = next((k for k in ("code", "words", "release") if k in kinds), "none")
    return kind, files


# ---- the words job: the runner, with the release files read by their readers -----------------------------------

def runner(top):
    """The tree's run_smoke.py as a module, its classify() reading a release file as the units that name it."""
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("run_smoke_for_ci_plan", os.path.join(top, RUNNER))
    rs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rs)
    plain = rs.classify

    def classify(path, src):
        if path in (PLUGIN_JSON, CHANGELOG):
            return "the release (plugin.json's version, a new CHANGELOG entry): its readers", [
                u for u in src.units
                if any(RELEASE_READ.search(b) for b in src.closure[rs.uname(u)][0])
                or any(RELEASE_READ.search(src.code[f]) for f in src.closure[rs.uname(u)][1] if f.startswith("tests/"))]
        return plain(path, src)

    rs.classify = classify
    return rs


def words_selection(top, base):
    """(selected units, every unit) for a words or release diff since base."""
    rs = runner(top)
    units = rs.make_units(rs.read_list(os.path.join(top, PLUGIN, "tests", "smoke.sh")))
    return rs.select(top, os.path.join(top, PLUGIN), units, base), units


def one_job(sel, units, weight):
    """True when the selection's seed weight is at most a 1/SHARDS share of every unit's: one job is then no slower
    than the shards would be."""
    return sum(weight(u) for u in sel) <= sum(weight(u) for u in units) / SHARDS


def words(top, base, extra=()):
    """Run the words selection, as the runner runs it (the runner's exit code); `extra` goes to the runner."""
    kind, files = diff_kind(top, base)
    if kind == "code":
        raise Refused(f"the diff since {base} is code ({', '.join(p for p, k, _ in files if k == 'code')}): "
                      "the shards run it, not the words job")
    rs = runner(top)
    sys.argv = [os.path.join(top, RUNNER), "--since", base, *extra]
    return rs.main()


# ---- the plan ------------------------------------------------------------------------------------------------------

def plan(top, env, api=gh_api):
    """{mode, since, step, depth, why} for the event `env` names."""
    event = env.get("EVENT_NAME", "")
    out = {"mode": "full", "since": "", "step": FULL_STEP, "depth": "1", "runner": RUN_SMOKE}
    if event == "push":
        out["mode"], out["why"] = main_plan(top, env.get("GITHUB_REPOSITORY", ""), api)
    elif event == "pull_request" and env.get("DRAFT") == "true":
        # A draft head's step is never FULL_STEP, so its run never passes for full, even when it runs every unit.
        base = env.get("BASE_SHA", "")
        out.update(since=base, step=f"smoke: draft head, units since {base[:12]}", depth="0", mode="select")
        try:
            if not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", base):
                raise Refused(f"BASE_SHA is not a hex commit id: {base!r}")
            kind, files = diff_kind(top, base)
            for p, k, why in files:
                print(f"  {p}: {k} ({why})")
            if kind == "code":
                out["why"] = f"a draft head; its diff is code: the units it can affect, on {SHARDS} shards"
            else:
                sel, units = words_selection(top, base)
                weight = runner(top).weight
                load = f"{sum(weight(u) for u in sel):.0f} of {sum(weight(u) for u in units):.0f} seed-seconds"
                if len(sel) == len(units):
                    out["why"] = f"a draft head; its diff is {kind}, and that selects every unit: on {SHARDS} shards"
                elif one_job(sel, units, weight):
                    out["mode"] = "words"
                    out["why"] = f"a draft head; its diff is {kind}: {len(sel)} of {len(units)} units ({load}), one job"
                else:
                    out["runner"] = RUN_WORDS
                    out["why"] = (f"a draft head; its diff is {kind}: {len(sel)} of {len(units)} units ({load}), over "
                                  f"a 1/{SHARDS} share, dealt over {SHARDS} shards")
        except (Exception, SystemExit) as e:  # the PR may break what reads it: never a red plan
            out.update(since="", step="smoke: draft head, every unit", depth="1", runner=RUN_SMOKE)
            out["why"] = f"a draft head whose diff could not be read ({e}): every unit on {SHARDS} shards"
    elif event == "pull_request":
        out["why"] = f"a Ready head: every unit on {SHARDS} shards (the one whole-suite run)"
    else:
        out["why"] = f"{event or 'no event'}: every unit on {SHARDS} shards"
    if out["mode"] == "skip":
        out["step"] = "smoke: skipped"
    return out


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    try:
        if cmd == "plan":
            out = plan(TOP, os.environ)
            print(f"ci_plan: {out['mode']}: {out['why']}")
            if os.environ.get("GITHUB_OUTPUT"):
                with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                    for k in ("mode", "since", "step", "depth", "runner"):
                        f.write(f"{k}={out[k]}\n")
            return 0
        if cmd == "words":
            extra, base = list(argv[2:]), os.environ.get("BASE_SHA", "")
            if "--since" in extra:
                k = extra.index("--since")
                if k + 1 >= len(extra):
                    raise Refused("words: --since needs a base")
                base = extra.pop(k + 1)
                extra.pop(k)
            return words(TOP, base, extra)
        if cmd == "kind" and len(argv) == 3:
            kind, files = diff_kind(TOP, argv[2])
            for p, k, why in files:
                print(f"  {p}: {k} ({why})")
            print(f"kind={kind}")
            return 0
    except Refused as e:
        print(f"ci_plan: {e}", file=sys.stderr)
        return 2
    print(__doc__.split("\n\n")[-1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
