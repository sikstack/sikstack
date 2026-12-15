# The sikstack plugin's skill pins: the skills' invocation markers and ways in, create-phase's style words, the
# explain skill's frontmatter and references, do-whole-phase's agent names and wave.md, and design-cowork's command
# forms, its claude-canvas reference and the design templates (check.mjs, canvas.mjs, options.html); then the wave's
# out-of-set rule, the grounding's every-copy line and the code reader's scratch checkout.
# Not a script of its own: tests/smoke.sh's Test 0 runs it after tests/static_pins.py and tests/static_pins_engine.py,
# one top-level statement at a time, in their namespace (root, LIVE, P, skills, _re, engine_src and skill_dir_text
# are static_pins.py's names). Moved whole out of static_pins.py to keep that file under the 40,960 B warning line.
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
create_phase = (root / "skills/create-phase/SKILL.md").read_text()
for required in ("`build-after`", "`design-only`", "`paired`", "## Design Style", "`Drafter: "):  # the style words and the line route --drafter reads
    assert required in create_phase, required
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
_dwp_all = skill_dir_text("do-whole-phase")
for required in ("`sikstack:design-drafter`", "`sikstack:design-critic`",
                 "`${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md`"):  # agent names and paths other files resolve
    assert required in _dwp_all, required
assert "do-whole-phases" not in skills, sorted(skills)
assert not any(k.startswith("${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phases/") for k in LIVE), "do-whole-phases still ships"
_wave_rel = "${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/wave.md"
assert _wave_rel in LIVE, "wave.md ships with do-whole-phase"
wave = (root / "skills/do-whole-phase/reference/wave.md").read_text(encoding="utf-8")
assert "## Wave" in wave, "wave.md: the heading the plan and route key on"
design = " ".join(skill_dir_text("design-cowork").split())
for required in (  # command forms an agent runs as written
    "sikstack design-publish --folder <folder> [--repo <name>] --page '<entry or route>'",
    "sikstack design-sign --slice <S> --words", "`sikstack-adapter route --drafter --phase <P>`",
    "`git -C .sikstack add -- works/phases/active/<P> works/events.jsonl works/state.json works/index.json works/backlog.md works/agenda.md`",
    "`${CLAUDE_PLUGIN_ROOT}/templates/design/check.mjs`",
):
    assert required in design, required
_cc_key = "${CLAUDE_PLUGIN_ROOT}/skills/design-cowork/reference/claude-canvas.md"
_cc = " ".join(LIVE[_cc_key].split())
for required in ("node \"${CLAUDE_PLUGIN_ROOT}/templates/design/canvas.mjs\" --base",
                 "node \"${CLAUDE_PLUGIN_ROOT}/tests/canvas_check.mjs\" <scratch>/canvas"):
    assert required in _cc, required
design = " ".join("\n".join(v for k, v in LIVE.items() if k.startswith("${CLAUDE_PLUGIN_ROOT}/skills/design-cowork/") and k != _cc_key).split())
_cw = " ".join((root / "skills/do-whole-phase/reference/co-work.md").read_text(encoding="utf-8").split())
# F1 (0.9.0): an unquoted --page value is a shell glob on zsh for a bracketed route ("no matches found"), so no skill
# text writes the bare form.
for _name, _text in (("design-cowork", design), ("co-work.md", _cw)):
    assert "--page <entry or route>" not in _text, (_name, "unquoted --page")
raw_design = (root / "skills/design-cowork/SKILL.md").read_text()
front = raw_design.split("---\n", 2)[1]
allowed = next(ln for ln in front.splitlines() if ln.startswith("allowed-tools:"))
tools = [t.strip() for t in allowed.split(":", 1)[1].split(",")]
assert "Agent" in tools and not any(t.startswith("Artifact") for t in tools), allowed
desc = next(ln for ln in front.splitlines() if ln.startswith("description:"))[len("description: "):]
assert desc.startswith('"') and desc.endswith('"'), desc
workflow_src = engine_src()
for gone in ("DESIGN_ROOT_REL", "DESIGN_PREVIEW", "design_preview", "design_scan", "DesignBrowser", "design-open"):
    assert gone not in workflow_src, gone
assert "`${CLAUDE_PLUGIN_ROOT}/templates/design/options.html`" in (root / "agents/design-drafter.md").read_text(), "the drafter names the options template"
for _tpl in ("check.mjs", "check-run.mjs", "canvas.mjs", "options.html", "TASTE.md"):
    assert (root / "templates/design" / _tpl).is_file(), _tpl
_opt = (root / "templates/design/options.html").read_text(encoding="utf-8")
assert "THROWN AWAY AFTER THE PICK" in _opt and "data-decision" in _opt and "data-switch" in _opt, "options.html"
_ck = "".join((root / "templates/design" / _f).read_text(encoding="utf-8") for _f in ("check.mjs", "check-run.mjs"))
for required in ("console", "request", "overflow", "clipped", "overlap", "target", "manifest.json", "?state=<key>", "ok"):
    assert required in _ck, ("check.mjs", required)
# 0.7.0: canvas.mjs imports the layout check's walk (never a copy) and writes the Design type's skeleton.
_cv = (root / "templates/design/canvas.mjs").read_text(encoding="utf-8")
for required in ('from "./check.mjs"', "pagesFromManifest", "plan(", "READ_STATE", "makeDriver", '<script src="./support.js"></script>',
                 "data-dc-script", "$preview", "[data-design-states]{display:none", "MAX_H = 8000", 'ENTRY = "Main.dc.html"',
                 "plan.json", "--plan-only", "@@shot:", "never writes the canvas's files",
                 # 0.7.0: a shot loads every lazy image and iframe, spans fixed elements, and fits its artboard whole
                 'el.loading = "eager"', "i.decode()", "page.setViewportSize", "SHOT_MAX = MAX_H - CAPTION", "maxH: SHOT_MAX"):
    assert required in _cv, ("canvas.mjs", required)
assert (root / "tests/canvas_shoot.mjs").is_file(), "tests/canvas_shoot.mjs"
for required in ("export function pagesFromManifest", "export function plan", "export const READ_STATE", "export function makeDriver"):
    assert required in _ck, ("check.mjs", required)
# A wave's out-of-set stop only on a real conflict: a path a returning slice reported joins its set with one advice
# line only when it was clean at its dispatch, no check stop names it and no other slice's set holds it, whatever that
# slice's state (one not started may start, edit and commit that file first); any other stops, and the executor edits
# only a file in no set. The dirty list is every dirty path outside the slice's own set (a not-started or committed
# slice's file included: maybe the operator's own work, the contract's invariant 3). A dirty path no slice reported is no stop
# while another slice runs (it may be that slice's edit) and no commit takes it; once the wave drains it stops. A
# slice's set is its breakdown block plus its `## Wave` additions.
_wv = " ".join(wave.split())
assert "dirty product paths in no set" not in _wv, "the dirty list skips a not-started or committed slice's set again"
assert "no other slice in flight, no waiting commit and no check stop on disk holds it" not in _wv, "a join takes a started-later slice's file again"
for required in ("plus each path its `## Wave` set line added (an answer or a join): siblings' `## Wave` lines and its commit read that.",
                 "and `dirty at dispatch:` every dirty product path outside its own set (`git status --porcelain --untracked-files=all`) or `none`. Write it afresh at every dispatch; a re-dispatch keeps its first dirty list.",
                 "outside its set **joins its set** only when it is off its `dirty at dispatch:` line, no check stop on disk names it, and no other slice's set holds it (that slice's breakdown block or `## Wave` set line, whatever its state: not started, in flight, waiting to commit or committed): write it into its `## Wave` set line and one `advice: <path> joined <id>'s set` line into the run's report; no stop. Any other such path fails.",
                 "One that is not, which no returning slice reported, never joins a set: it may be the operator's own work, or a running slice's edit. While another slice is in flight it is no stop and no commit takes it (a commit stages only its set); once none is, it fails.",
                 "unless a check stop names a path in its set (its `## Wave` set line, joined paths included)."):
    assert required in _wv, ("reference/wave.md", required)
_pw = " ".join((root / "skills/do-whole-phase/playbooks/wave.md").read_text(encoding="utf-8").split())
for required in ("or a file in no set:** no `## <slice id>` block of `topics/breakdown.md` and no slice's `## Wave` set line (in its `plan.md`) holds it. Name such a file in `files_changed` with one line saying it was outside your set; the orchestrator joins it to your set.",
                 "One on `## Wave`'s `dirty at dispatch:` line, or dirty before your edit, may be the operator's own work: leave it and return `needs_operator`; the orchestrator never joins a listed one.",
                 "A file in any other slice's set, started or not, means the declaration was wrong"):
    assert required in _pw, ("playbooks/wave.md", required)
assert "a file no `## Wave` set holds" not in _pw, "a wave slice edits a not-started slice's file again"
assert "a waiting commit's set or no set, means" not in _pw, "a file in no set stops a wave slice again"
# Grounding finds every copy of a value set a slice changes (a list or enum copied across packages and their tests).
assert "A slice that changes a list, enum or set of kinds gets every copy of it in its set: search the whole repo, every package and its tests, for each value." \
    in " ".join((root / "skills/do-whole-phase/playbooks/decompose.md").read_text(encoding="utf-8").split()), "decompose.md: every copy"
assert "a list or enum, by each value in every package and its tests." \
    in " ".join((root / "skills/do-whole-phase/reference/ground.md").read_text(encoding="utf-8").split()), "ground.md: every copy"
# The code reader's scratch copy is a detached worktree it removes (no recursive delete), its path written out: the
# guard passes the executor class's throwaway checkout only by a path it can read (tests/smoke Test 71), never `$(...)`
# and never with a redirect; a probe that writes git state runs in a nested `git init` (the worktree shares the git dir).
_cr = " ".join((root / "agents/code-reader.md").read_text(encoding="utf-8").split())
for required in ("`mktemp -d` prints `<dir>`, then `git -C <repo> worktree add --detach <dir> <head>`, the path written out (the guard reads no `$(...)`)",
                 "for `head=working-tree`, at `HEAD` with the tree's diff and untracked files laid on it.",
                 "Run the add and the remove bare: the guard denies either with a redirect (`2>&1`, `>/dev/null`).",
                 "It shares the repo's git dir (`info/exclude`, stash, refs, hooks), so a throwaway install, or any probe that writes git state, runs in its own `git init` folder inside `<dir>`.",
                 "End with `git -C <repo> worktree remove --force <dir>`, after a failed probe too.",
                 "**Never** edit or check out in the repo (the one exception: that scratch worktree, added and removed),"):
    assert required in _cr, ("code-reader.md", required)
assert "git archive <head>" not in _cr and "$(mktemp" not in _cr, "the reader's scratch copy is one it cannot remove, or one the guard denies"
