#!/usr/bin/env python3
"""Tests for Antigravity harness support: adapter (route, meter), hooks (session_start, guard),
dual-manifest engine helpers, and the Antigravity plugin builder.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 110, or alone:

    python3 plugins/sikstack/tests/antigravity_test.py [<plugin folder>]"""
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
REPO_ROOT = PLUGIN.parents[1]
BUILDER = REPO_ROOT / "scripts" / "build_antigravity_plugin.py"
FAILED: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + ("" if ok else f"\n  {detail}"))
    if not ok:
        FAILED.append(name)


def _run(cmd: list[str], cwd: Path, stdin: str = "", env: dict | None = None) -> subprocess.CompletedProcess:
    full_env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    if env:
        full_env.update(env)
    return subprocess.run(cmd, cwd=str(cwd), input=stdin, capture_output=True, text=True, env=full_env)


def _make_git_repo(base: Path) -> Path:
    repo = base / "repo"
    repo.mkdir()
    _run(["git", "init", "-q", "-b", "main"], repo)
    _run(["git", "config", "user.name", "Test"], repo)
    _run(["git", "config", "user.email", "test@example.invalid"], repo)
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    _run(["git", "add", "README.md"], repo)
    _run(["git", "commit", "-q", "-m", "chore: init"], repo)
    return repo


def test_hooks_and_scratchpad(tmp: Path) -> None:
    repo = _make_git_repo(tmp)
    _run([sys.executable, str(PLUGIN / "scripts" / "workflow.py"), "init"], repo)
    hook_env = {"PLUGIN_DATA": str(tmp / "pdata")}
    (tmp / "pdata").mkdir()

    # 1. SessionStart: main vs subagent inside .sikstack/
    p_main = _run(
        [sys.executable, str(PLUGIN / "hooks" / "agy_session_start.py")],
        PLUGIN,
        stdin=json.dumps({
            "hookEventName": "SessionStart",
            "conversationId": "root-1",
            "rootConversationId": "root-1",
            "cwd": str(repo),
            "workspacePaths": [str(repo)],
        }),
        env=hook_env,
    )
    out_main = json.loads(p_main.stdout)
    msg_main = out_main["injectSteps"][0]["systemMessage"]["systemMessage"]
    check("session_start main injects contract + start line",
          p_main.returncode == 0 and "Agent Contract" in msg_main and "sik-mode" in msg_main,
          p_main.stdout)

    p_sub = _run(
        [sys.executable, str(PLUGIN / "hooks" / "agy_session_start.py")],
        PLUGIN,
        stdin=json.dumps({
            "hookEventName": "SessionStart",
            "conversationId": "child-1",
            "rootConversationId": "root-1",
            "cwd": str(repo),
            "workspacePaths": [str(repo)],
        }),
        env=hook_env,
    )
    out_sub = json.loads(p_sub.stdout)
    msg_sub = out_sub["injectSteps"][0]["systemMessage"]["systemMessage"]
    check("session_start subagent injects contract only (no START_LINE)",
          p_sub.returncode == 0 and "Agent Contract" in msg_sub and "start or continue with" not in msg_sub,
          p_sub.stdout)

    # 2. PreToolUse global guards + Antigravity scratchpad allowance (use a non-temp path so TEMP_ROOTS does not mask it)
    artifact_dir = Path("/nonexistent-home/brain/root-1")

    def run_guard(payload: dict) -> dict:
        p = _run([sys.executable, str(PLUGIN / "hooks" / "agy_guard.py")], PLUGIN, stdin=json.dumps(payload), env=hook_env)
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout or "{}")

    r_fp = run_guard({
        "hookEventName": "PreToolUse",
        "conversationId": "root-1",
        "rootConversationId": "root-1",
        "cwd": str(repo),
        "workspacePaths": [str(repo)],
        "artifactDirectoryPath": str(artifact_dir),
        "toolCall": {"id": "1", "name": "run_command", "args": {"CommandLine": "git push --force origin main"}},
    })
    check("guard denies force push", r_fp.get("decision") == "deny", str(r_fp))

    r_scratch_ok = run_guard({
        "hookEventName": "PreToolUse",
        "conversationId": "root-1",
        "rootConversationId": "root-1",
        "cwd": str(repo),
        "workspacePaths": [str(repo)],
        "artifactDirectoryPath": str(artifact_dir),
        "toolCall": {"id": "2", "name": "run_command", "args": {"CommandLine": f"rm -rf {artifact_dir}/scratch/sub"}},
    })
    check("guard allows rm -rf inside artifactDirectoryPath/scratch", r_scratch_ok == {}, str(r_scratch_ok))

    r_scratch_root = run_guard({
        "hookEventName": "PreToolUse",
        "conversationId": "root-1",
        "rootConversationId": "root-1",
        "cwd": str(repo),
        "workspacePaths": [str(repo)],
        "artifactDirectoryPath": str(artifact_dir),
        "toolCall": {"id": "3", "name": "run_command", "args": {"CommandLine": f"rm -rf {artifact_dir}/scratch"}},
    })
    check("guard denies rm -rf on scratch dir itself", r_scratch_root.get("decision") == "deny", str(r_scratch_root))

    # 2b. The scratchpad allowance stays narrow (invariant 3): a home outside every temp root, so nothing is masked
    home = "/nonexistent-home"
    brain_conv = f"{home}/.gemini/antigravity/brain/root-1"
    narrow_env = dict(hook_env, HOME=home)

    def rm_verdict(target: str, artifact=str(artifact_dir)) -> dict:
        payload = {
            "hookEventName": "PreToolUse",
            "conversationId": "root-1",
            "rootConversationId": "root-1",
            "cwd": str(repo),
            "workspacePaths": [str(repo)],
            "toolCall": {"id": "rm", "name": "run_command", "args": {"CommandLine": f"rm -rf {target}"}},
        }
        if artifact is not None:
            payload["artifactDirectoryPath"] = artifact
        p = _run([sys.executable, str(PLUGIN / "hooks" / "agy_guard.py")], PLUGIN, stdin=json.dumps(payload),
                 env=narrow_env)
        return json.loads(p.stdout or "{}")

    for target in (home, f"{home}/projects/repo", f"{home}/.gemini", f"{home}/.gemini/antigravity",
                   f"{home}/.gemini/antigravity/brain", brain_conv, f"{brain_conv}/scratch",
                   f"{brain_conv}/notes/sub", str(artifact_dir), f"{artifact_dir}/other",
                   f"{artifact_dir}/scratch/../../x", f"{brain_conv}/scratch/../../x", "/"):
        verdict = rm_verdict(target)
        check(f"guard denies rm -rf {target}", verdict.get("decision") == "deny", str(verdict))
    check("guard allows rm -rf inside ~/.gemini/antigravity/brain/<id>/scratch",
          rm_verdict(f"{brain_conv}/scratch/sub") == {})
    # a relative artifact folder would resolve against the hook's own folder (here the plugin, outside every temp root)
    if not str(PLUGIN.resolve()).startswith(("/tmp/", "/var/", "/private/")):
        rel_artifact = rm_verdict(f"{PLUGIN}/relative-artifacts/scratch/sub", artifact="relative-artifacts")
        check("guard denies a relative artifactDirectoryPath's scratch", rel_artifact.get("decision") == "deny",
              str(rel_artifact))

    # 3. Parent transcript correlation for parallel code-reader + slice-executor subagents
    brain = tmp / "brain"
    for cid in ("root-2", "child-reader", "child-exec"):
        (brain / cid / ".system_generated" / "logs").mkdir(parents=True, exist_ok=True)
    parent_log = brain / "root-2" / ".system_generated" / "logs" / "transcript_full.jsonl"
    parent_steps = [
        {
            "step_index": 2,
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "invoke_subagent", "args": {"TypeName": '"code-reader"', "Prompt": '"Read diff"'}},
                {"name": "invoke_subagent", "args": {"TypeName": '"slice-executor"', "Prompt": '"Run slice"'}},
            ],
        },
        {"step_index": 3, "type": "GENERIC", "content": 'Created the following subagent:\n{"conversationId": "child-reader"}'},
        {"step_index": 4, "type": "GENERIC", "content": 'Created the following subagent:\n{"conversationId": "child-exec"}'},
    ]
    parent_log.write_text("\n".join(json.dumps(s) for s in parent_steps) + "\n", encoding="utf-8")

    reader_tpath = str(brain / "child-reader" / ".system_generated" / "logs" / "transcript_full.jsonl")
    exec_tpath = str(brain / "child-exec" / ".system_generated" / "logs" / "transcript_full.jsonl")

    def sub_guard(child: str, tpath: str, command: str) -> dict:
        return run_guard({"hookEventName": "PreToolUse", "conversationId": child, "rootConversationId": "root-2",
                          "transcriptPath": tpath, "cwd": str(repo), "workspacePaths": [str(repo)],
                          "toolCall": {"id": "4", "name": "run_command", "args": {"CommandLine": command}}})

    r_read = sub_guard("child-reader", reader_tpath, f"cat {repo}/.sikstack/config.toml | tail -5")
    check("guard passes a code-reader's read (its page says what it never opens)", r_read == {}, str(r_read))
    r_reader_push = sub_guard("child-reader", reader_tpath, "git push origin main")
    check("guard denies code-reader git push", r_reader_push.get("decision") == "deny", str(r_reader_push))
    r_exec_push = sub_guard("child-exec", exec_tpath, "true && git push origin main 2>&1 | tail -1")
    check("guard denies slice-executor git push, naming the invariant",
          r_exec_push.get("decision") == "deny" and "invariant 1" in r_exec_push.get("reason", ""), str(r_exec_push))
    r_exec_commit = sub_guard("child-exec", exec_tpath, "git commit --allow-empty -m test")
    check("guard passes slice-executor git commit", r_exec_commit == {}, str(r_exec_commit))

    # advice has no channel here (PreToolUse's `allow` would approve the call): it is the plain pass
    p_adv = _run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import agy_guard; "
                  "agy_guard.guard.decide = lambda *a: ('advice', 'a line'); sys.exit(agy_guard.main())", str(PLUGIN / "hooks")], PLUGIN,
                 stdin=json.dumps({"toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}}, "cwd": str(repo)}), env=hook_env)
    check("guard drops a line of advice: {}, never an allow", p_adv.returncode == 0 and json.loads(p_adv.stdout or "null") == {},
          p_adv.stdout + p_adv.stderr)


def test_adapter_route_and_meter(tmp: Path) -> None:
    (tmp / "ad").mkdir(exist_ok=True)
    repo = _make_git_repo(tmp / "ad")
    adapter = PLUGIN / "adapters" / "antigravity" / "adapter.py"
    engine = PLUGIN / "scripts" / "workflow.py"
    _run([sys.executable, str(engine), "init"], repo)
    _run([sys.executable, str(engine), "phase", "new", "--name", "Test phase", "--objective", "Test objective"], repo)

    # Default routes: all inherit
    p = _run([sys.executable, str(adapter), "route"], repo)
    lines = p.stdout.splitlines()
    check("route table defaults all 7 rows to inherit",
          p.returncode == 0 and len(lines) == 8 and all("inherit" in ln for ln in lines[1:]),
          p.stdout + p.stderr)

    # Slice route: pass_model=no, pass_effort=no
    p_next = _run([sys.executable, str(engine), "next"], repo)
    phase_id = next(ln.split("=", 1)[1] for ln in p_next.stdout.splitlines() if ln.startswith("current_phase="))
    p_sl = _run([sys.executable, str(adapter), "route", f"{phase_id}.REVIEW"], repo)
    check("slice route prints inherit + pass_model=no + playbook",
          p_sl.returncode == 0 and "model=inherit" in p_sl.stdout and "pass_model=no" in p_sl.stdout
          and "pass_effort=no" in p_sl.stdout and "playbook=" in p_sl.stdout,
          p_sl.stdout + p_sl.stderr)

    # Coexistence with [claude.*] and [antigravity.*] override
    cfg = repo / ".sikstack" / "config.toml"
    cfg.write_text(
        '[claude.mid]\nmodel = "opus"\neffort = "medium"\n\n[antigravity.explore]\nmodel = "flash"\n',
        encoding="utf-8",
    )
    p_ex = _run([sys.executable, str(adapter), "route", "--explore"], repo)
    check("config.toml [antigravity.explore] overrides while ignoring [claude.*]",
          p_ex.returncode == 0 and "model=flash" in p_ex.stdout and "pass_model=yes" in p_ex.stdout,
          p_ex.stdout + p_ex.stderr)

    # Meter on synthetic Antigravity transcript
    tdir = tmp / "meter_logs"
    tdir.mkdir()
    (tdir / "t1.jsonl").write_text(
        "\n".join(json.dumps(x) for x in [
            {"step_index": 1, "type": "SYSTEM_MESSAGE", "content": f"slice: {phase_id}.REVIEW\nwork"},
            {"step_index": 2, "type": "PLANNER_RESPONSE", "model": "gemini-4-neon-high",
             "input_tokens": 1200, "cache_read_tokens": 300, "output_tokens": 150},
        ]) + "\n",
        encoding="utf-8",
    )
    p_m = _run([sys.executable, str(adapter), "meter", "--transcripts", str(tdir), "--json"], repo)
    mdata = json.loads(p_m.stdout) if p_m.returncode == 0 else {}
    sl_row = (mdata.get("slices") or {}).get(f"{phase_id}.REVIEW") or {}
    check("meter sums Antigravity PLANNER_RESPONSE tokens per slice",
          p_m.returncode == 0 and sl_row.get("input_tokens") == 1200 and sl_row.get("output_tokens") == 150,
          p_m.stdout + p_m.stderr)


def test_builder(tmp: Path) -> None:
    if not BUILDER.is_file():
        print("SKIP: builder script not present outside platform repo")
        return
    out = tmp / "built-agy"
    p = _run([sys.executable, str(BUILDER), "--source", str(PLUGIN), "--out", str(out)], REPO_ROOT)
    check("build_antigravity_plugin builds bundle", p.returncode == 0 and (out / "plugin.json").is_file(), p.stdout + p.stderr)
    p_chk = _run([sys.executable, str(BUILDER), "--source", str(PLUGIN), "--check"], REPO_ROOT)
    check("build_antigravity_plugin --check passes (including agy plugin validate --strict if installed)",
          p_chk.returncode == 0, p_chk.stdout + p_chk.stderr)

    # The bundle's paths and subagent types exist in it (feedback b7a62914, c0c102a6)
    feedback = (out / "skills" / "feedback" / "SKILL.md").read_text(encoding="utf-8")
    check("feedback skill's plugin.json path resolves in the bundle",
          "`../../plugin.json`" in feedback and (out / "skills" / "feedback" / "../../plugin.json").resolve().is_file(),
          feedback)
    ground = (out / "skills" / "do-whole-phase" / "reference" / "ground.md").read_text(encoding="utf-8")
    fresh = (out / "skills" / "explain" / "reference" / "fresh-eyes.md").read_text(encoding="utf-8")
    check("approach judge and fresh-eyes reader name the bundle's slice-executor, never self",
          "`TypeName: slice-executor`" in ground and "`slice-executor` subagent" in fresh
          and "TypeName: self" not in ground and (out / "agents" / "slice-executor.md").is_file(), ground + fresh)
    # The bundle's route, run as a shared engine outside it runs it (a bundle entry's forward names the bundle by these
    # two variables; this source folder is a Claude Code plugin), prints Claude Code's playbook per kind and its
    # grounding doc, each a file of the bundle: research investigation.md, qa verify.md, a decomposition's advice its
    # own ground.md.
    (tmp / "rt").mkdir()
    repo = _make_git_repo(tmp / "rt")
    engine, agy_adapter = out / "scripts" / "workflow.py", PLUGIN / "adapters" / "antigravity" / "adapter.py"
    forwarded = {"SIKSTACK_HARNESS": "antigravity", "SIKSTACK_HARNESS_ROOT": str(out)}
    _run([sys.executable, str(engine), "init"], repo)
    _run([sys.executable, str(engine), "phase", "new", "--phase", "P1", "--name", "R", "--objective", "o"], repo)
    for sid, kind in (("S1", "research"), ("S2", "qa")):
        _run([sys.executable, str(engine), "slice", "new", "--phase", "P1", "--slice", sid, "--name", kind,
              "--kind", kind, "--order", "10"], repo)
    root = out.resolve()

    def in_bundle(line_key: str, text: str, tail: str) -> bool:
        lines = [ln.split("=", 1)[1] for ln in text.splitlines() if ln.startswith(line_key + "=")]
        if line_key == "advice":
            lines = [m for ln in lines for m in re.findall(r"\(([^()]*ground\.md)\)", ln)]
        return len(lines) == 1 and lines[0].endswith(tail) and Path(lines[0]).is_file() \
            and root in Path(lines[0]).resolve().parents

    routes = {sid: _run([sys.executable, str(agy_adapter), "route", f"P1.{sid}"], repo, env=forwarded)
              for sid in ("S1", "S2", "DECOMP")}
    shown = "\n".join(f"{sid}: {p.stdout}{p.stderr}" for sid, p in routes.items())
    check("the bundle's route prints investigation.md for research and verify.md for qa, each a file of the bundle, and "
          "a decomposition's advice names the bundle's own ground.md",
          all(p.returncode == 0 for p in routes.values())
          and in_bundle("playbook", routes["S1"].stdout, "/skills/do-whole-phase/playbooks/investigation.md")
          and in_bundle("playbook", routes["S2"].stdout, "/skills/do-whole-phase/playbooks/verify.md")
          and in_bundle("advice", routes["DECOMP"].stdout, "/skills/do-whole-phase/reference/ground.md"), shown)
    src_adapters = sorted(p.relative_to(PLUGIN).as_posix() for p in (PLUGIN / "adapters").rglob("*.py"))
    missing = [rel for rel in src_adapters if not (out / rel).is_file()]
    check("bundle ships every adapters/ module", bool(src_adapters) and not missing, str(missing))
    # The stamp alone judges an engine: the retired override's name is in no bundle file past the changelog's history
    # (spelled in halves, so this file never holds it).
    raise_var = ("SIKSTACK_ENGINE_" + "RAISE").encode()
    named = [p.relative_to(out).as_posix() for p in sorted(out.rglob("*")) if p.is_file()
             and p.relative_to(out).parts[0] != "changelog" and p.name != "CHANGELOG.md" and raise_var in p.read_bytes()]
    check("the built bundle names no engine-stamp override variable outside its changelog", not named, str(named))

    # --check catches the class: seed a bad path and bad subagent types in a scratch copy of the plugin
    import shutil
    seeded = tmp / "seeded" / "sikstack"
    shutil.copytree(PLUGIN, seeded, ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache"))
    seed_md = seeded / "skills" / "do-whole-phase" / "reference" / "ground.md"
    seed_md.write_text(
        seed_md.read_text(encoding="utf-8")
        + "\nSeeded: read `${CLAUDE_PLUGIN_ROOT}/skills/nope/missing.md`, dispatch `subagent_type: ghost-agent`,"
        " then `TypeName: self`, then `sikstack:ghost-reader`, and read `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/x.json`"
        " and `.claude-plugin/plugin.json`.\n",
        encoding="utf-8",
    )
    # and a route playbook name the bundle has no file for (the old Antigravity table's qa.md)
    seed_route = seeded / "adapters" / "antigravity" / "adapter_route.py"
    seed_route.write_text(seed_route.read_text(encoding="utf-8").replace('"qa": ["verify.md"]', '"qa": ["qa.md"]', 1),
                          encoding="utf-8")
    p_bad = _run([sys.executable, str(BUILDER), "--source", str(seeded), "--check"], REPO_ROOT)
    want = ("../../nope/missing.md", "skills/nope/missing.md", "'ghost-agent'", "'self'", "sikstack:ghost-reader",
            ".claude-plugin/x.json", "manifest path .claude-plugin/plugin.json",
            "route prints skills/do-whole-phase/playbooks/qa.md for kind qa, which is not in the bundle",
            "KIND_PLAYBOOKS", "differs from adapters/claude_code/adapter_route.py's PLAYBOOKS")
    absent = [w for w in want if w not in p_bad.stderr]
    check("--check fails on a seeded bad path, bad subagent types and a route playbook the bundle lacks, naming each",
          p_bad.returncode != 0 and not absent, f"exit {p_bad.returncode}, not named: {absent}\n{p_bad.stderr}")

    # Verify wf_setup / wf_stamp read root plugin.json cleanly in built bundle
    src_ver = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    probe = _run(
        [sys.executable, "-c",
         f"import sys; sys.path.insert(0, {str(out / 'scripts')!r}); "
         "import wf_setup; print(wf_setup.plugin_version(), wf_setup._is_antigravity())"],
        out,
    )
    check("built bundle wf_setup reads root plugin.json version and detects Antigravity",
          probe.returncode == 0 and probe.stdout.strip() == f"{src_ver} True",
          probe.stdout + probe.stderr)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="sikstack-agy-tests-") as td:
        tmp = Path(td)
        # The session-start hook installs the shared engine (scripts/wf_shared.py): only ever into this scratch folder.
        os.environ["SIKSTACK_LOCAL"] = str(tmp / "local")
        for name in ("SIKSTACK_HARNESS", "SIKSTACK_HARNESS_ROOT"):
            os.environ.pop(name, None)
        test_hooks_and_scratchpad(tmp)
        test_adapter_route_and_meter(tmp)
        test_builder(tmp)
    if FAILED:
        print(f"\n{len(FAILED)} check(s) failed: {', '.join(FAILED)}", file=sys.stderr)
        return 1
    print("\nAll Antigravity checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
