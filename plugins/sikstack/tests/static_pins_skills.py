# The sikstack plugin's skill structure: the skills' invocation markers and ways in, the explain skill's frontmatter and
# references, design-cowork's frontmatter and the design templates it names. Not a script of its own:
# tests/smoke.sh's Test 0 runs it after tests/static_pins.py and tests/static_pins_engine.py, one top-level statement
# at a time, in their namespace (root, LIVE, P, skills, _re, engine_src and skill_dir_text are static_pins.py's names).
# No pin here reads a sentence: each was cut only after naming what it was the only check of.
# 0.5.0: review-phase alone carries both markers (path-only: its executor reads it by path); commit and pr stay model-invocable for the spoken ask.
model_invocable = {"explain", "create-phase", "design-cowork", "sik-mode", "parallel-phase", "read-code", "executor-route", "commit", "pr"}
# 0.5.0: the `/` menu holds the skills a person types (10 since 0.10.0's explain); these 7 are the agents' and carry `user-invocable: false`.
agent_only = {"commit", "pr", "review-phase", "parallel-phase", "read-code", "executor-route", "design-cowork"}
assert len(skills) == 16 and len(agent_only) == 7 and agent_only <= set(skills), sorted(skills)
for name in sorted(skills):
    body = (root / "skills" / name / "SKILL.md").read_text()
    front = body.split("\n---\n", 1)[0]
    marker = "disable-model-invocation: true"
    assert (marker in front) == (name not in model_invocable), name
    assert ("\nuser-invocable: false\n" in front + "\n") == (name in agent_only), name
    assert front.count("user-invocable") == (name in agent_only), name
# Every shipped skill has a way in. One with both markers is path-only: neither `/` nor the Skill tool reaches it, and
# `${CLAUDE_PLUGIN_ROOT}` resolves only inside a loaded skill or agent. So another skill or agent must name its
# `${CLAUDE_PLUGIN_ROOT}/skills/<name>/SKILL.md`; the contract (the session card, read where no plugin root resolves)
# must not send anyone to it by name; and its own text must not offer the operator's words as a way in (a spoken ask
# reaches only a model-invocable skill).
_contract = (root / "contract.md").read_text(encoding="utf-8")
_unreached = []
for name in sorted(skills):
    body = (root / "skills" / name / "SKILL.md").read_text()
    front = body.split("\n---\n", 1)[0] + "\n"
    if "\ndisable-model-invocation: true\n" not in front or "\nuser-invocable: false\n" not in front:
        continue
    _path = f"${CLAUDE_PLUGIN_ROOT}/skills/{name}/SKILL.md"
    if not any(_path in v for k, v in LIVE.items() if k.startswith((f"{P}/skills/", f"{P}/agents/"))
               and not k.startswith(f"{P}/skills/{name}/")):
        _unreached.append((name, "no shipped skill or agent reads it by path"))
    if f"`{name}`" in _contract:
        _unreached.append((name, "the session card names it, with no path"))
    if "in words" in body:
        _unreached.append((name, "it offers the operator's words as a way in"))
assert not _unreached, _unreached
for gone in ("reference/explain-decomposition.md", "reference/explain-chapter.md", "reference/explain-review.md", "playbooks/explain.md"):
    assert not (root / "skills/do-whole-phase" / gone).exists(), gone
assert not (root / "agents/explain-critic.md").exists()
_ex = (root / "skills/explain/SKILL.md").read_text(encoding="utf-8")
_ex_front = _ex.split("\n---\n", 1)[0]
assert _ex.startswith("---\nname: explain\n") and '\ndescription: "' in _ex_front, "explain frontmatter"
assert "disable-model-invocation" not in _ex_front and "user-invocable" not in _ex_front
_ex_named = set(_re.findall(r"`reference/([\w.-]+\.md)`", _ex))
_ex_shipped = {k.rsplit("/", 1)[1] for k in LIVE if k.startswith("${CLAUDE_PLUGIN_ROOT}/skills/explain/reference/")}
assert _ex_named == _ex_shipped == {"book.md", "blocks.md", "publish.md", "fresh-eyes.md", "writer.md"}, sorted(_ex_named ^ _ex_shipped)
assert "explain" in skills, skills  # 0.10.0: /sikstack:explain
assert "do-whole-phases" not in skills, sorted(skills)
assert not any(k.startswith("${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phases/") for k in LIVE), "do-whole-phases still ships"
_wave_rel = "${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/wave.md"
assert _wave_rel in LIVE, "wave.md ships with do-whole-phase"
raw_design = (root / "skills/design-cowork/SKILL.md").read_text()
front = raw_design.split("---\n", 2)[1]
allowed = next(ln for ln in front.splitlines() if ln.startswith("allowed-tools:"))
tools = [t.strip() for t in allowed.split(":", 1)[1].split(",")]
assert "Agent" in tools and not any(t.startswith("Artifact") for t in tools), allowed
desc = next(ln for ln in front.splitlines() if ln.startswith("description:"))[len("description: "):]
assert desc.startswith('"') and desc.endswith('"'), desc
for _tpl in ("check.mjs", "check-run.mjs", "canvas.mjs", "options.html", "TASTE.md"):
    assert (root / "templates/design" / _tpl).is_file(), _tpl
assert (root / "tests/canvas_shoot.mjs").is_file(), "tests/canvas_shoot.mjs"
# Valid frontmatter in every skill and agent: it opens the file, names itself (`name:` its folder or file), carries a
# description, and a plain scalar holds no `: ` (invalid YAML that Claude Code tolerates and `claude plugin validate`
# misses; quote it).
_fm_bad = []
for _f in [*sorted((root / "skills").glob("*/SKILL.md")), *sorted((root / "agents").glob("*.md"))]:
    _t = _f.read_text(encoding="utf-8")
    _own = _f.parent.name if _f.name == "SKILL.md" else _f.stem
    if not _t.startswith("---\n") or "\n---\n" not in _t[3:]:
        _fm_bad.append((_f.name, "no frontmatter"))
        continue
    _lines = _t[4:].split("\n---\n", 1)[0].splitlines()
    _keys = dict(ln.split(":", 1) for ln in _lines if ln[:1].isalpha() and ":" in ln)
    if _keys.get("name", "").strip() != _own or not _keys.get("description", "").strip():
        _fm_bad.append((_own, "name or description"))
    _fm_bad += [(_own, ln) for ln in _lines if ln[:1].isalpha() and ":" in ln
                and ": " in ln.split(":", 1)[1].strip() and ln.split(":", 1)[1].strip()[:1] not in "\"'"]
assert not _fm_bad, ("invalid frontmatter", _fm_bad)
