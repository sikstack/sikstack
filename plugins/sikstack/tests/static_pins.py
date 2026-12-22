# The sikstack plugin's structural pins: what the shipped skills, agents, contract and engine are made of, never what
# a sentence says. A skill's sentence can be reworded without a test failing (each wording pin was cut only after naming
# what it was the only check of): a rule an agent must follow is held by a behaviour test where
# it has a code path, and a recipe a skill gives an agent is a shipped command a test runs as written
# (tests/repro_copy_test.py, tests/contract_patch_test.py).
# Run by tests/smoke.sh's Test 0 one top-level statement at a time, so every failing pin is reported, not the first;
# tests/static_pins_engine.py (the engine's structural lints) and tests/static_pins_skills.py (the skills' frontmatter
# and ways in) run next, in this file's namespace, as does any tests/static_pins_*.py.
from pathlib import Path
import sys
root = Path(sys.argv[1])  # the plugin folder
P = "${CLAUDE_PLUGIN_ROOT}"
CLAUDE_PLUGIN_ROOT = "{CLAUDE_PLUGIN_ROOT}"  # so an f-string pin "${CLAUDE_PLUGIN_ROOT}/..." reads literally
def _live():  # every shipped text file, keyed by the name the skills use for it
    out = {}
    for f in sorted((root / "skills").rglob("*")):
        if f.is_file(): out[f"{P}/skills/" + f.relative_to(root / "skills").as_posix()] = f.read_text(encoding="utf-8")
    for f in sorted((root / "agents").glob("*.md")): out[f"{P}/agents/" + f.name] = f.read_text(encoding="utf-8")
    for f in sorted((root / "scripts").glob("*.py")): out["scripts/" + f.name] = f.read_text(encoding="utf-8")
    return out
LIVE = _live()
def _shipped(pat):  # the files the old payload/ held: skills, agents, the contract
    return [*(root / "skills").rglob(pat), *(root / "agents").glob(pat), root / "contract.md"]
def _pay(rel):  # an old payload/ path, mapped into the plugin
    rel = str(rel)
    for a, b in (("claude/skills/", "skills/"), ("claude/agents/", "agents/")):
        if rel.startswith(a): return root / (b + rel[len(a):])
    return root / rel
root = Path(sys.argv[1])
skills = {p.parent.name for p in (root / "skills").glob("*/SKILL.md")}
assert len(skills) == 15, len(skills)  # 0.80.0: executor-route retired (`sikstack-adapter route` and its --help say it); 0.24.0: the one-slice skill retired (never run); 0.10.0: explain added; 0.5.0: archive-phase retired (rotate-backlog and `phase archive <P>` archive); 1.0.0: update-workspace and retrofit retired with the installer; sik-mode, setup, sign-in and feedback added; 0.13.0: sign-in became link; 0.3.0: defer-job, deferred and promote-deferred retired with deferred jobs
assert not skills & {"defer-job", "deferred", "promote-deferred"}, skills
def engine_src():  # the engine's source: every module, payload/scripts/*.py (the shell's engine_src)
    return "".join(f.read_text(encoding="utf-8") for f in sorted((root / "scripts").glob("*.py")))
def skill_dir_text(name):
    pre = f"${CLAUDE_PLUGIN_ROOT}/skills/{name}/"
    keys = sorted((k for k in LIVE if k.startswith(pre)), key=lambda k: (k != pre + "SKILL.md", k))
    return "\n".join(LIVE[k] for k in keys)
import re as _re
import re
import ast as _ast
for name in ("design-cowork", "do-whole-phase"):
    core = (root / "skills" / name / "SKILL.md").read_bytes()
    assert len(core) <= 8192, (name, len(core))  # re-attached whole after a compaction
    named = set(_re.findall(r"`reference/([\w.-]+\.md)`", core.decode()))
    shipped = {k.rsplit("/", 1)[1] for k in LIVE if k.startswith(f"${CLAUDE_PLUGIN_ROOT}/skills/{name}/reference/")}
    assert named and named == shipped, (name, sorted(named ^ shipped))
for gone in ("AGENTS.md", ".agents", ".codex"):
    assert not (root / gone).exists(), gone
# Every reference in the shipped text resolves (whitespace never matters): a `${CLAUDE_PLUGIN_ROOT}/<path>` names a
# shipped file or folder; a `sikstack:<name>` an agent or a skill; a `reference/` or `playbooks/` file a file of its
# own skill, or of the skill its line names in backticks (`do-whole-phase`'s `reference/review.md`); a
# `<skill>/reference/` or `<skill>/playbooks/` path (bare, under `skills/`, or behind `../`) a file of that skill.
_refs_bad = []
for _f in [*sorted((root / "skills").rglob("*.md")), *sorted((root / "agents").glob("*.md")), root / "contract.md"]:
    _rel = _f.relative_to(root).as_posix()
    for _ln in _f.read_text(encoding="utf-8").splitlines():
        _refs_bad += [(_rel, _m) for _m in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]*[\w/])", _ln) if not (root / _m).exists()]
        _refs_bad += [(_rel, "sikstack:" + _m) for _m in re.findall(r"(?<![\w-])sikstack:([a-z][\w-]*)", _ln)
                      if not (root / "agents" / f"{_m}.md").is_file() and not (root / "skills" / _m / "SKILL.md").is_file()]
        if _rel.startswith("skills/"):
            _own = root / "skills" / _rel.split("/")[1]
            for _m in re.findall(r"`(?:\.\./)?((?:reference|playbooks)/[\w.-]+\.md)`", _ln):
                _homes = [_own] + [root / "skills" / _s for _s in re.findall(r"`([\w-]+)`", _ln) if _s in skills]
                if not any((_h / _m).is_file() for _h in _homes):
                    _refs_bad.append((_rel, _m))
        # a skill-to-skill path, bare or relative: `pr/reference/close.md`, `../../review-phase/reference/rounds.md`
        _refs_bad += [(_rel, f"{_s}/{_m}") for _s, _m in re.findall(
            r"(?<![\w/.$}-])(?:\.\./)*(?:skills/)?([\w-]+)/((?:reference|playbooks)/[\w.-]+\.md)", _ln)
            if not (root / "skills" / _s / _m).is_file()]
assert not _refs_bad, ("a reference that resolves to no shipped file", _refs_bad)
assert not (root / "agents/slice-executor-mid.md").exists()
assert not (root / "agents/slice-executor-high.md").exists()
body = (root / "agents/slice-executor.md").read_text(encoding="utf-8")
fm = body.split("---\n", 2)[1]
assert "name: slice-executor\n" in fm and "model: opus\n" in fm and "effort: medium\n" in fm, fm
assert "permissionMode: bypassPermissions\n" in fm, fm
assert "tools: Read, Edit, Write, Glob, Grep, Bash, WebSearch, WebFetch, Agent\n" in fm, fm
assert not (root / "skills/design-cowork/reference/mockup.md").exists()
# 0.24.0: every pass_<x>= key route prints is one the dispatch step reads (a dropped `effort` runs a high slice at the
# card's medium): the engine's key and its reader's name for it, a reference that must resolve.
_pass_keys = set(re.findall(r'f"(pass_\w+)=', (root / "adapters/claude_code/adapter_route.py").read_text(encoding="utf-8")))
assert _pass_keys == {"pass_model", "pass_effort"}, _pass_keys
_dispatch_md = (root / "skills/do-whole-phase/reference/dispatch.md").read_text(encoding="utf-8")
assert all(f"`{k}=yes`" in _dispatch_md for k in _pass_keys), ("dispatch.md does not read", _pass_keys)
_seen = {}
for _k, _v in LIVE.items():
    if _k.startswith("${CLAUDE_PLUGIN_ROOT}/skills/"):
        assert _v not in _seen, ("a skill file shipped twice", _seen.get(_v), _k)
        _seen[_v] = _k
for _f in sorted((root / "agents").glob("*.md")):
    _fm = _f.read_text().split("---\n", 2)[1]
    assert "mcp__claude-in-chrome" not in _fm, _f.name
claude = (root / "contract.md").read_text()
for _f in sorted((root / "scripts").glob("*.py")):
    for _n in _ast.walk(_ast.parse(_f.read_text(encoding="utf-8"))):
        _mods = [a.name for a in _n.names] if isinstance(_n, _ast.Import) else [_n.module or ""] if isinstance(_n, _ast.ImportFrom) else []
        assert not [m for m in _mods if m.split(".")[0] in ("adapter", "wf_adapter", "adapters")], (_f.name, _mods)
assert not (root / "scripts/wf_adapter.py").exists() and not (root / "adapters/claude_code/executors.toml").exists()
assert (root / "adapters/claude_code/adapter.py").is_file() and (root / "templates/config.toml").is_file()  # the routes ship as init's config.toml
assert len(claude.splitlines()) <= 60, "the contract is over 60 lines"
# Each rule row of the contract's table names what it protects (an invariant's number or valid state) and what
# enforces it: the table's shape, whatever its words.
_rows = [ln for ln in claude.splitlines() if ln.startswith("| ") and not ln.startswith("| Rule")]
assert len(_rows) >= 7 and all(ln.count(" | ") == 2 and ln.split(" | ")[2].strip(" |") for ln in _rows), _rows
assert all(re.fullmatch(r"invariants? [1-4](, [1-4])*|valid state", ln.split(" | ")[1]) for ln in _rows), _rows
# 0.5.1: every request the engine makes carries User-Agent: sikstack/<version> (urllib's own is blocked by the network
# in front of sikstack): each urllib.request.Request( in scripts/ sits in a function that sets the header from
# wf_setup's one helper, and nothing opens a URL another way. Test 36 drives the agent through the fake gate; this lint
# holds every call site, a new one included, which no run reaches.
_ua_sites = []
for _f in sorted((root / "scripts").glob("*.py")):
    _src = _f.read_text(encoding="utf-8")
    assert "urlopen(" not in _src and "import Request" not in _src, _f.name
    _calls = []
    def _visit(_node, _fn):
        for _child in _ast.iter_child_nodes(_node):
            _inner = _child if isinstance(_child, (_ast.FunctionDef, _ast.AsyncFunctionDef)) else _fn
            _fn_ = getattr(_child, "func", None)
            if isinstance(_child, _ast.Call) and isinstance(_fn_, _ast.Attribute) and _fn_.attr == "Request" \
                    and isinstance(_fn_.value, _ast.Attribute) and _fn_.value.attr == "request" \
                    and isinstance(_fn_.value.value, _ast.Name) and _fn_.value.value.id == "urllib":
                _calls.append((_child.lineno, _fn))
            _visit(_child, _inner)
    _visit(_ast.parse(_src), None)
    assert _src.count("urllib.request.Request(") == len(_calls), (_f.name, len(_calls))
    for _line, _fn in _calls:
        _body = _ast.get_source_segment(_src, _fn) if _fn is not None else ""
        assert '"User-Agent": ' in _body and ("user_agent()" in _body), f"{_f.name}:{_line} sends no sikstack User-Agent"
        _ua_sites.append(f"{_f.name}:{_fn.name}")
assert sorted(_ua_sites) == ["wf_cloud.py:call", "wf_cloud_lease.py:api_call", "wf_library.py:library_call",
                             "wf_setup.py:post_json", "wf_setup.py:register"], _ua_sites
# The frontmatter a restricted skill runs its commands by: link's one command, read-code's keep of the reader's output.
_lk_front = (root / "skills/link/SKILL.md").read_text(encoding="utf-8").split("\n---\n", 1)[0]
assert "allowed-tools: Bash(sikstack link:*)" in _lk_front, _lk_front
assert not (root / "skills/sign-in").exists()
_rc_front = (root / "skills/read-code/SKILL.md").read_text(encoding="utf-8").split("\n---\n", 1)[0]
_rc_tools = [t.strip() for t in next(ln for ln in _rc_front.splitlines() if ln.startswith("allowed-tools:")).split(":", 1)[1].split(",")]
assert "Bash(sikstack-adapter keep-read:*)" in _rc_tools, ("read-code cannot keep the reader's output", _rc_tools)
# Claude Code (seen in 2.1.333) refuses a subagent's Write to a `.md` whose basename starts with findings, report,
# summary or analysis, in any case and folder: no shipped brief names such a file (the CHANGELOG and its archive
# changelog/ only record history). A harness refusal no smoke run can reach, held by this one lint.
_refused = re.compile(r"(?<![\w-])(?:findings|report|summary|analysis)[\w<>.-]*\.md\b", re.I)
_named = [(f.relative_to(root).as_posix(), m.group(0)) for f in sorted(root.rglob("*.md"))
          if f.name != "CHANGELOG.md" and f.relative_to(root).parts[0] != "changelog"
          for m in _refused.finditer(f.read_text(encoding="utf-8"))]
assert not _named, _named
