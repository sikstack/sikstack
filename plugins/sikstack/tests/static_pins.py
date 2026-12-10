# The sikstack plugin's text pins: the shipped skills, agents, contract, templates and engine source hold the
# rules the smoke suite cannot run. Ported from the workspace suite's Test 0 (the installer's own pins cut).
# Run by tests/smoke.sh one top-level statement at a time, so every failing pin is reported, not the first.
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
    for f in sorted((root / "templates/works").glob("*")): out["works/templates/" + f.name] = f.read_text(encoding="utf-8")
    for f in sorted((root / "scripts").glob("*.py")): out["scripts/" + f.name] = f.read_text(encoding="utf-8")
    out["adapters/claude_code/adapter.py"] = (root / "adapters/claude_code/adapter.py").read_text(encoding="utf-8")
    out["config.toml"] = (root / "templates/config.toml").read_text(encoding="utf-8")
    out["CLAUDE.md"] = (root / "contract.md").read_text(encoding="utf-8")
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
assert len(skills) == 16, len(skills)  # 0.24.0: the one-slice skill retired (never run); 0.10.0: explain added; 0.5.0: archive-phase retired (rotate-backlog and `phase archive <P>` archive); 1.0.0: update-workspace and retrofit retired with the installer; sik-mode, setup, sign-in and feedback added; 0.13.0: sign-in became link; 0.3.0: defer-job, deferred and promote-deferred retired with deferred jobs
assert not skills & {"defer-job", "deferred", "promote-deferred"}, skills
def engine_src():  # the engine's source: every module, payload/scripts/*.py (the shell's engine_src)
    return "".join(f.read_text(encoding="utf-8") for f in sorted((root / "scripts").glob("*.py")))
def skill_dir_text(name):
    pre = f"${CLAUDE_PLUGIN_ROOT}/skills/{name}/"
    keys = sorted((k for k in LIVE if k.startswith(pre)), key=lambda k: (k != pre + "SKILL.md", k))
    return "\n".join(LIVE[k] for k in keys)
import re as _re
for name in ("design-cowork", "do-whole-phase"):
    core = (root / "skills" / name / "SKILL.md").read_bytes()
    assert len(core) <= 8192, (name, len(core))  # re-attached whole after a compaction
    named = set(_re.findall(r"`reference/([\w.-]+\.md)`", core.decode()))
    shipped = {k.rsplit("/", 1)[1] for k in LIVE if k.startswith(f"${CLAUDE_PLUGIN_ROOT}/skills/{name}/reference/")}
    assert named and named == shipped, (name, sorted(named ^ shipped))
for gone in ("AGENTS.md", ".agents", ".codex"):
    assert not (root / gone).exists(), gone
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
import re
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
for _tpl in ("check.mjs", "canvas.mjs", "options.html", "TASTE.md"):
    assert (root / "templates/design" / _tpl).is_file(), _tpl
_opt = (root / "templates/design/options.html").read_text(encoding="utf-8")
assert "THROWN AWAY AFTER THE PICK" in _opt and "data-decision" in _opt and "data-switch" in _opt, "options.html"
_ck = (root / "templates/design/check.mjs").read_text(encoding="utf-8")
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
_cc_check = (root / "tests/canvas_check.mjs").read_text(encoding="utf-8")
for required in ("It only reads.", "a placeholder is left", "is not a /_blob/ url", "missing file: project/", "frames overlap: ", "not Main.dc.html"):
    assert required in _cc_check, ("canvas_check.mjs", required)
review = (root / "skills/review-phase/SKILL.md").read_text()
for required in ("`## Operator Runtime`", "`## Regression Checklist`", "## Gate sections (written at merge)"):  # headings other files address
    assert required in review, required
# 0.32.0: where an upheld code-reader finding in the phase's own lines may end is the engine's R1 (wf_record), not prose;
# the text names the record the pass reads, the lens for a test that copies UI logic, and L2's adding suggestion.
_review_flat = " ".join(review.split())
for required in ("**Write the record** `topics/review-record.json` whole each dispatch (fields: `${CLAUDE_PLUGIN_ROOT}/scripts/wf_record.py`'s docstring): `kind: review`;",
                 "A test that copies UI logic instead of rendering it is a finding.",
                 "A suggestion that shrinks or clarifies (`change: shrink`) is taken unasked; one that adds, only with a `run` that exercised the real behaviour.",
                 "The pass refuses without it, naming the rule."):
    assert required in _review_flat, required
assert "the pass and `gate open` refuse until the review writes `topics/review-record.json` for the tip" in (root / "skills/do-whole-phase/reference/review.md").read_text(encoding="utf-8")
# 0.32.0 (L3, P125 walkthrough 23): a plan's ban on real calls covers paid or quota calls only, in the implementation
# plan rule and the fix playbook, one line each.
_L3 = "A plan's ban on real calls covers paid or quota calls only: a zero-cost probe of real behaviour is allowed, and expected when a claim rests on it."
for _f in ("skills/do-whole-phase/SKILL.md", "skills/do-whole-phase/playbooks/fix.md"):
    assert _L3 in " ".join((root / _f).read_text(encoding="utf-8").split()), (_f, "L3")
# 0.32.0 (L1, R3): the plan rule names the unchanged case and a contract's run or vendor page; route's advice reads the same words.
_dwp = " ".join((root / "skills/do-whole-phase/SKILL.md").read_text(encoding="utf-8").split())
for required in ("`Unchanged:` a case the change must not affect, run on the base and the head", "`Unchanged: none — <why>`",
                 "a run (`run: <command> -> <what it printed>`) or the vendor's own page, else `unread` (a tool description or a sibling file is `unread`)"):
    assert required in _dwp, required
# 0.30.0: the report keeps what must be fixed apart from what it only suggests; both become fix slices,
# and up to 3 fix rounds run unasked (the engine's FIX_ROUNDS_UNASKED, its stop line in the smoke suite).
for required in ("**fix now** (*Must fix*:", "**note** (*Suggested*,", "taken unasked in a fix slice, listed at the pass)", "`findings`: *Must fix*, then *Suggested*",
                 "**The closing run** (the review's dispatch after a fix round;", "and that round's fix diff for regressions (step 2's code reader)",
                 "once per closing run, and once per suggestion check, on that diff only"):  # both closing runs' reads found real defects
    assert required in review, required
assert "no second code read" not in review, "the closing run's code reader is back to none"
# 0.30.0: a writer call can take minutes, and no timeout keeps every caller in the foreground (a background subagent's
# call is moved to the background at 180 s whatever it names). So each documented call states the wait rule: read the
# output only after the call has finished (its finish notice, when moved), and use it only on exit 0 with `usage=`.
for _wf in ("skills/pr/reference/body.md", "skills/explain/reference/writer.md"):
    _wt = " ".join((root / _wf).read_text(encoding="utf-8").split())
    for required in ("with `timeout: 600000`; if it moves to the background, read its output only after its finish notice",
                     "only on exit 0 with"):
        assert required in _wt, (_wf, required)
_wh = _re.search(r"^WRITE_HELP = \((.*?)\)\n\n", (root / "adapters/claude_code/adapter.py").read_text(encoding="utf-8"), _re.S | _re.M)
_wh = "".join(_re.findall(r'"((?:[^"\\]|\\.)*)"', _wh.group(1))) if _wh else ""
assert "run it with timeout: 600000; if it moves to the background, read its output only after its finish notice, and use it " \
       "only on exit 0 with the usage= line" in _wh, "write --help no longer states the wait-for-finish rule"
_orch_review = (root / "skills/do-whole-phase/reference/review.md").read_text(encoding="utf-8")
for required in ("Suggestions are taken unasked: in this round's fix slices, or on a pass in one fix slice that rewrites the PR body; then dispatch the `REVIEW` slice once more as the suggestion check.", "with no stop and no word, after the suggestion check when the pass carries suggestions.", "**Up to 3 rounds unasked.**", "When `review` prints `fix_passes=4`, cut no fix",
                 # 0.32.0 (P125 closing run 1, finding 1): any failed suggestion is the next round's fix. The orchestrator's
                 # own revert left the reverted finding no ruling R1 accepts. Closing run 2 (C02): R1 reads any `fix` by
                 # a done fix slice clean, so a reverted changed-line fix would pass with the bug at the tip; that one is
                 # fixed forward, its reproduction in the fix's matrix, which the closing run re-runs at the tip.
                 "Any failed suggestion makes it `changes_requested`, a round's verdict: the next round's fix slice fixes forward, never reverts, one that fixed a code reader finding in changed lines, its matrix that finding's reproduction, and may revert any other"):
    assert required in " ".join(_orch_review.split()), required
# 0.30.0 (C05): a pass's suggestion slice gets the closing run's checks once on its diff; not a fix round.
for required in ("**The suggestion check** (the dispatch after a pass's suggestion slice;", "runs once on that slice's diff: the validation suite, step 2's code reader on it, and `pr check` on the rewritten body.",
                 "Every suggestion held: `pass`, which is no fix round, so `fix_passes` does not count it.",
                 "Any suggestion failed: `changes_requested`, each a *Must fix* with its run. One that fixed a code reader finding in changed lines is fixed forward, never reverted, its matrix that finding's reproduction; only another may be reverted, its finding ruled `agenda` or `drop`. The rest are `fix` by the next round's fix slice.",
                 # 0.32.0 (P125 closing run 1, F2's gap): the record names each read with the head it read at.
                 "`code_reader`, each read as `{path, repo, head}`: the repo it read and the head it read at"):
    assert required in _review_flat, required
for _gone in ("revert:", "for the orchestrator to revert", "honest outcome", "a revert is your commit", "After a revert, rewrite",
              "reverts or fixes", "in changed lines or not"):  # closing run 2 (C02): no revert path for a changed-line fix
    assert _gone not in _review_flat and _gone not in " ".join(_orch_review.split()), ("the orchestrator's revert is back", _gone)
assert "as an `External contract:` item" in _dwp, "the plan rule no longer names the label L1 and route read"
# 0.32.0 (C08, C09): a legacy phase still rules every finding by the text; the review never passes on reports alone.
for required in ("on a phase created before 0.32.0, under `result.md`'s `## Code reader`, and fix each upheld one in changed lines",
                 "Never pass on other slices' reports alone.", "Never stop what the operator or another project runs."):
    assert required in review, required
assert "checked by `pr check` alone" not in _orch_review, "a revert is checked by `pr check` alone again"
assert "with no stop and no word." not in _orch_review, "the drafts open before the suggestion check again"
assert "FIX_ROUNDS_UNASKED = 3" in (root / "scripts/wf_store.py").read_text(encoding="utf-8")
ops = (root / "templates/docs/operations.md").read_text()
assert "## Operator Runtime" in ops and "UNFILLED" in ops
assert "- Browser instrument for the agent: playwright-cli (`@playwright/cli`" in ops
assert "- Saved sign-in: <path of a `playwright-cli state-save` file made by the hand-off" in ops
assert "the account the operator signs in to in the hand-off window (a test account where the product has one), mode 600, outside every repo" in ops
assert "deviceId" not in ops and "Claude in Chrome" not in ops
qa = (root / "templates/docs/qa.md").read_text()
assert "## Regression Checklist" in qa
assert "- [ ] <surface>: <one observable behaviour> (P<N>)" in qa
assert "phase scope <P>" in qa and "re-runs the whole list" not in qa
assert not (root / "agents/slice-executor-mid.md").exists()
assert not (root / "agents/slice-executor-high.md").exists()
body = (root / "agents/slice-executor.md").read_text(encoding="utf-8")
fm = body.split("---\n", 2)[1]
assert "name: slice-executor\n" in fm and "model: opus\n" in fm and "effort: medium\n" in fm, fm
assert "permissionMode: bypassPermissions\n" in fm, fm
assert "tools: Read, Edit, Write, Glob, Grep, Bash, WebSearch, WebFetch, Agent\n" in fm, fm
for required in ("`done` | `escalate` | `needs_operator`", "`blocked`", "- `route`, `model`, `effort`:"):  # the verdict fields the meter and orchestrator read
    assert required in body, required
assert not (root / "skills/design-cowork/reference/mockup.md").exists()
# 0.24.0: every pass_<x>= key route prints is one the dispatch step reads (a dropped `effort` runs a high slice at the card's medium).
_pass_keys = set(re.findall(r'f"(pass_\w+)=', (root / "adapters/claude_code/adapter.py").read_text(encoding="utf-8")))
assert _pass_keys == {"pass_model", "pass_effort"}, _pass_keys
_dispatch_md = (root / "skills/do-whole-phase/reference/dispatch.md").read_text(encoding="utf-8")
assert all(f"`{k}=yes`" in _dispatch_md for k in _pass_keys), ("dispatch.md does not read", _pass_keys)
assert "`subagent_type: sikstack:code-reader`" in (root / "skills/review-phase/SKILL.md").read_text(encoding="utf-8")  # the review dispatches the reader by it
_seen = {}
for _k, _v in LIVE.items():
    if _k.startswith("${CLAUDE_PLUGIN_ROOT}/skills/"):
        assert _v not in _seen, ("a skill file shipped twice", _seen.get(_v), _k)
        _seen[_v] = _k
assert "../blob/<sha>/<folder>/<file>.png?raw=true" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"], "the screenshot link form"
assert "`${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md`" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/parallel-phase/SKILL.md"]
# 0.33.0: a branch takes its base in through the engine, which settles a release-version clash; a review never raises it.
# The base comes in before each review dispatch (the orchestrator's review.md), so the tip the pass rests on holds it
# and the pass record's head stays the tip: the drafts' push is the push alone. The base can move again while the gate
# waits, so `land` takes it in first; after the pass the guard holds no push (finding 19 case 3, C01). The engine
# stops at `land` only for a solo repo (a team repo's reads skipped), and a hand merge is pushed and re-recorded too.
assert "**Base in first**, before each dispatch (closing runs too), so the reviewed tip holds the base: `sikstack pr base-in <P> [--repo <name>] --branch <b>` where `<b>` is checked out" in (root / "skills/do-whole-phase/reference/review.md").read_text(encoding="utf-8")
assert "\n1. `git push -u origin <b>`, never `--force`.\n" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"]
assert "- **`land`** (a solo repo): `pr base-in` first, where checked out (the base may have moved since the review); a `result=merged` is pushed, re-recorded (`pr record --url`), its CI read; `result=aborted`: merge by hand, then the same. A team repo's `land` reads `skipped` (the team merges):" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"]
assert LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"].count("base-in") == 1, "close.md runs base-in only at land"
assert "Before each review, `pr base-in` runs where its branch is checked out, and only there" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/stack.md"]
assert "`base` and `head` (the range `phase scope` reads)" in review
# A closing run's or suggestion check's read stops at its last fix commit: a base-in merge above it would bring the
# base's own commits into "that diff" (S11, C02).
assert "on that diff only (`base`: the last read's `head`, `head` its last fix commit, not a base-in merge; a new output path)" in review
assert "or a version clash with it (`pr base-in` settles it), is an observation" in review
assert "`${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md`" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/worktree.md"]
for _f in sorted((root / "agents").glob("*.md")):
    _fm = _f.read_text().split("---\n", 2)[1]
    assert "mcp__claude-in-chrome" not in _fm, _f.name
explore = (root / "agents/Explore.md").read_text()
explore_fm = explore.split("---\n", 2)[1]
assert "tools: Read, Grep, Glob\n" in explore_fm and "omitClaudeMd: true\n" in explore_fm
assert "Agent" not in [ln for ln in explore_fm.splitlines() if ln.startswith("tools:")][0]
claude = (root / "contract.md").read_text()
for required in (
    # The four invariants the operator signed (2026-11-20) and the principle names they steer by, each exactly once.
    "**Nothing is pushed, merged or paid for without the operator's word.**",
    "**A sign-off is the operator's literal words**",
    "**The operator's own work is never touched:**",
    "**Reports are truthful:**",
    "**Prove it works:**", "**Subtract before you add:**", "**Settle by a run:**", "**Finish line first:**",
    "**Stop what you start:**", "**Take your own recommendation:**", "**Ask, don't archive:**", "**The correction ladder:**",
):
    assert claude.count(required) == 1, required
import ast as _ast
for _f in sorted((root / "scripts").glob("*.py")):
    for _n in _ast.walk(_ast.parse(_f.read_text(encoding="utf-8"))):
        _mods = [a.name for a in _n.names] if isinstance(_n, _ast.Import) else [_n.module or ""] if isinstance(_n, _ast.ImportFrom) else []
        assert not [m for m in _mods if m.split(".")[0] in ("adapter", "wf_adapter", "adapters")], (_f.name, _mods)
assert not (root / "scripts/wf_adapter.py").exists() and not (root / "adapters/claude_code/executors.toml").exists()
assert (root / "adapters/claude_code/adapter.py").is_file() and (root / "templates/config.toml").is_file()  # the routes ship as init's config.toml
assert len((root / "contract.md").read_bytes()) <= 4096, "the contract is over its 4,096 B cap"
assert len(claude.splitlines()) <= 60, "the contract is over 60 lines"
# 0.30.0: the writer line is scoped. No [writer] table means no call; with one, only important written prose goes
# through it, never chat, commits or status lines (each Korean reply would be a ~10k-token agy call). What to do on a
# failure is said by the failure's own reason= line (tests/writer_test.py), not by the card.
_wl = [ln for ln in claude.splitlines() if "sikstack-adapter write" in ln]
assert len(_wl) == 1 and _wl[0].startswith("- Only with `[writer]`:"), _wl
assert all(w in _wl[0] for w in ("PR bodies", "docs", "Korean copy", "not chat, commits or status")), _wl
assert "anything in Korean" not in claude, "the contract's writer line is unscoped again"
_rows = [ln for ln in claude.splitlines() if ln.startswith("| ") and not ln.startswith("| Rule")]
assert len(_rows) >= 9 and all(ln.count(" | ") == 1 and ln.split(" | ")[1].strip(" |") for ln in _rows), _rows
# 0.22.0: agenda-feedback list prints no value sikstack sent as is: a name, id, time, channel, value or URL goes through
# _feedback_token (one line, JSON-quoted when not one plain word), a message or comment through _feedback_line.
_fl = (root / "scripts/wf_feedback.py").read_text(encoding="utf-8").split("\ndef feedback_list(", 1)[1].split("\ndef ", 1)[0]
assert not re.search(r"\{(?:p|r|row|project)\.get\(", _fl) and not re.search(r"\{(?:name|names)\}", _fl), \
    "agenda-feedback list interpolates a value of sikstack's without _feedback_token"
assert _fl.count("token(") >= 7 and "_feedback_line(r.get('message'))" in _fl, "the list's tokens"
# 0.3.0: deferred jobs are retired, so nothing is filed: every loose end is fixed now, dropped with a reason, or
# (the exception) an agenda entry that says what would make it actionable. The line, word for word, in each place
# that routes one; no shipped text but the CHANGELOG and the old installer's manifest names defer-job.
# 0.6.0: the exception is an item on the agenda the loose end belongs to (items first), never a new agenda for it.
FILING = "fix it now, drop it with a reason, or (the exception) an item on its agenda that says what would make it actionable"
for rel in ("contract.md", "skills/review-phase/SKILL.md", "skills/agenda/SKILL.md", "templates/works/phase.md"):
    assert FILING in (root / rel).read_text(encoding="utf-8"), rel
# The PR rule's engine wording (old Test 19 S9): the help and lines the skills point at.
ENGINE = "".join(v for k, v in sorted(LIVE.items()) if k.startswith("scripts/"))  # every module of the engine
for required, gone in (
    (["a change request (the team's or the operator's) reopens it on the PR branch", "--note is empty; say whose change request it is and what it asks"], ["a team's change request reopens it in its own worktree", "say what the team asked for"]),
    (["(a change request after the phase was done, the team's or the operator's)", 'help="whose change request it is and what it asks: \\"team-reported: <what>\\" or \\"operator-reported: <what>\\" (recorded as the review note'],
     ["a team asked for changes after the phase was done", "what the team asked for:", "a team's new change request becomes a new phase", "# A team asks for changes after the phase is done"]),
    (["pr_draft=due -- when the review would pass", "the draft opens when the review passes (pr skill: Open the drafts)"],
     ["pr_push_parked", "_pr_push_stop_why", "PR push stop", "the operator's push opens"]),
):
    for r in required:
        assert r in ENGINE, r
    for g in gone:
        assert g not in ENGINE, g
# 0.5.1: every request the engine makes carries User-Agent: sikstack/<version> (urllib's own is blocked by the network
# in front of sikstack): each urllib.request.Request( in scripts/ sits in a function that sets the header from
# wf_setup's one helper, and nothing opens a URL another way.
import ast as _ast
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
assert sorted(_ua_sites) == ["wf_cloud.py:api_call", "wf_cloud.py:call", "wf_library.py:library_call", "wf_setup.py:post_json",
                             "wf_setup.py:register"], _ua_sites
assert 'return f"sikstack/{plugin_version()}"' in (root / "scripts/wf_setup.py").read_text(encoding="utf-8")
# The engine stamp's guard (works/engine.json): a process older than the stamp writes nothing, so every raw write to the
# workspace sits in a function that crosses the guard (engine_mutation or engine_write, in wf_store) or is named below
# with why it may skip it. A raw write: shutil's move, rmtree and copies; os.replace, rename, remove, unlink, rmdir; a
# path's unlink, rmdir, write_text, write_bytes, touch; open/fdopen for writing. A git runner that takes its subcommand
# from a variable is a known one (the workspace's own repo goes through wf_store._git, which guards its mutations), and a
# literal git mutation outside _git is allowed only where no workspace exists yet.
_ENGINE_GUARD_FREE_MODULES = {"wf_init.py", "wf_migrate.py", "wf_setup.py", "wf_library.py"}  # before a workspace exists, or none at all
_ENGINE_GUARD_ALLOW = {
    "wf_store.py:_write_text_raw",  # write_text's body, behind engine_write
    "wf_cloud.py:_cloud_write_bytes", "wf_cloud.py:_cloud_remove",  # sikstack's truth landing in a pull (judged after it)
    "wf_cloud.py:clear_journal", "wf_cloud.py:_push",  # CLOUD_DIR, the link's local bookkeeping
    # CLOUD_DIR again, in commands whose stale refusal must come first: each is also in _ENGINE_FIRST below, which pins
    # the verdict before its first effect, so this entry never hides the order.
    "wf_cloud.py:cloud_link_with", "wf_cloud.py:cloud_unlink", "wf_cloud.py:cloud_unlink_from_disk",
    "wf_cloud.py:remove",  # the inbox applier's undo of a crashed entry: the tree put back as the entry found it
    "wf_cloud.py:cloud_save_key", "wf_net.py:cloud_device_sign_in",  # the user's key file and sign-in's data dir
    "wf_cold.py:keep", "wf_cold.py:_materialize", "wf_cold.py:cmd_cold_clear",  # .sikstack/cache/, the cold reads' cache
    "wf_git.py:_parallel_start_nested",  # copies the host's CLAUDE.local.md into the host worktree (outside the workspace)
    "wf_design.py:design_publish",  # packs the build into a temporary file (outside the workspace)
    "wf_library_verbs.py:cmd_render",  # the render page and its frame list, in a temporary folder (no workspace)
    "adapter.py:writer_run_agy",  # the writer's own temporary folder, agy's cwd, removed after (no workspace)
    "wf_release.py:merge_file",  # git merge-file's three inputs, in a temporary folder (no workspace)
}
_ENGINE_GIT_RUNNERS = {  # subprocess git with a variable subcommand
    "wf_store.py:_git",  # the workspace's runner: its mutations cross engine_mutation
    "wf_agenda.py:_git_lines_in", "wf_git.py:_pr_generated_paths",  # cat-file and check-attr queries
    "wf_git.py:_repo_git", "wf_design.py:_design_git",  # a product repo's reads (registry checks, design-sign)
    "wf_release.py:_release_git",  # a product repo's release reads (show, ls-tree, merge-base, diff)
}
_ENGINE_GIT_MUTATING = {"add", "am", "apply", "checkout", "cherry-pick", "clean", "commit", "gc", "init", "merge", "mv", "notes",
                        "pull", "rebase", "reset", "restore", "revert", "rm", "stash", "switch", "tag", "update-ref", "worktree", "branch"}
def _engine_mode(_args, _keywords):  # an open mode that writes (w, a, x or +)
    _modes = [a for a in _args if isinstance(a, _ast.Constant)] + [k.value for k in _keywords if k.arg == "mode"]
    return any(isinstance(m, _ast.Constant) and isinstance(m.value, str) and set(m.value) & set("wax+") for m in _modes)
def _engine_raw_kind(_call):
    _f = _call.func
    if isinstance(_f, _ast.Attribute):
        _recv = _f.value.id if isinstance(_f.value, _ast.Name) else None
        if _recv == "shutil" and _f.attr in ("move", "rmtree", "copy", "copy2", "copyfile", "copytree"):
            return f"shutil.{_f.attr}"
        if _recv == "os" and _f.attr in ("replace", "rename", "remove", "unlink", "rmdir", "removedirs"):
            return f"os.{_f.attr}"
        if _recv == "os" and _f.attr == "fdopen":
            return "os.fdopen" if _engine_mode(_call.args[1:2], _call.keywords) else None
        if _recv != "os" and _f.attr in ("unlink", "rmdir", "write_text", "write_bytes", "touch"):
            return f".{_f.attr}"
        if _f.attr == "open" and _recv != "os" and _engine_mode(_call.args[:1], _call.keywords):
            return ".open"
    if isinstance(_f, _ast.Name) and _f.id == "open" and _engine_mode(_call.args[1:2], _call.keywords):
        return "open"
    return None
def _engine_git_kind(_call):
    _f = _call.func
    if not (isinstance(_f, _ast.Attribute) and _f.attr == "run" and isinstance(_f.value, _ast.Name) and _f.value.id == "subprocess"):
        return None
    _argv = _call.args[0] if _call.args else None
    if not (isinstance(_argv, _ast.List) and _argv.elts and isinstance(_argv.elts[0], _ast.Constant) and _argv.elts[0].value == "git"):
        return None
    _rest = list(_argv.elts[1:])
    while _rest and isinstance(_rest[0], _ast.Constant) and str(_rest[0].value).startswith("-"):  # -C <dir>, --no-optional-locks
        _rest = _rest[2:] if _rest[0].value == "-C" else _rest[1:]
    if not _rest or not isinstance(_rest[0], _ast.Constant):
        return "runner"
    return "mutation" if _rest[0].value in _ENGINE_GIT_MUTATING else None
_engine_bad, _engine_seen = [], set()
def _engine_visit(_name, _src, _node, _fn):
    for _child in _ast.iter_child_nodes(_node):
        _inner = _child if isinstance(_child, (_ast.FunctionDef, _ast.AsyncFunctionDef)) else _fn
        if isinstance(_child, _ast.Call):
            _key = f"{_name}:{_fn.name if _fn is not None else '<module>'}"
            _raw, _git_kind = _engine_raw_kind(_child), _engine_git_kind(_child)
            if _raw and _name not in _ENGINE_GUARD_FREE_MODULES:
                _lines = _src.splitlines()[_fn.lineno - 1:_fn.end_lineno] if _fn is not None else []
                _body = "\n".join(_lines)
                if _key in _ENGINE_GUARD_ALLOW:
                    _engine_seen.add(_key)
                elif "engine_mutation(" not in _body and "engine_write(" not in _body:
                    _engine_bad.append(f"{_key}:{_child.lineno} {_raw} writes outside the engine stamp's guard")
            if _git_kind == "runner":
                if _key in _ENGINE_GIT_RUNNERS:
                    _engine_seen.add(_key)
                elif _name not in _ENGINE_GUARD_FREE_MODULES:
                    _engine_bad.append(f"{_key}:{_child.lineno} runs git with a variable subcommand outside the known runners")
            if _git_kind == "mutation" and _name not in _ENGINE_GUARD_FREE_MODULES:
                _engine_bad.append(f"{_key}:{_child.lineno} runs a git mutation outside wf_store._git")
        _engine_visit(_name, _src, _child, _inner)
for _f in sorted((root / "scripts").glob("*.py")) + [root / "adapters/claude_code/adapter.py"]:
    _src = _f.read_text(encoding="utf-8")
    _engine_visit(_f.name, _src, _ast.parse(_src), None)
assert not _engine_bad, _engine_bad
assert not (_ENGINE_GUARD_ALLOW | _ENGINE_GIT_RUNNERS) - _engine_seen, sorted((_ENGINE_GUARD_ALLOW | _ENGINE_GIT_RUNNERS) - _engine_seen)
_store = (root / "scripts/wf_store.py").read_text(encoding="utf-8")
assert 'ENGINE_STAMP_REL = "works/engine.json"' in _store
assert _store.split("def rebuild_index_and_state() -> None:\n", 1)[1].startswith("    if engine_stale():")
# The order of a stale refusal: in a stale process it comes before any of the command's effects. Each function below has
# effects past the workspace's guarded writers (a request that changes sikstack, CLOUD_DIR, the [cloud] or [design]
# table, the key file, a sign-in, the inbox's answers), so every one of its effect calls (_ENGINE_EFFECTS) must be gated
# by a check that blocks a stale process, never by a verdict whose answer is ignored. An effect is gated when, walking
# the function's statements in source order, a stop came since the last pull or held-stamp judgement (begin, _pull,
# engine_judge_held: each may bring a later stamp, so the verdict must be taken again after it), or when it sits in the
# branch an `if` on the verdict's `stale` takes for a process that is not stale. A stop is engine_refuse_stale() as a
# statement, or an `if` on the verdict's `stale` (engine_verdict()["stale"], or a name assigned from it since the last
# pull) whose stale branch ends in a return, a raise or engine_refuse_stale(). A bare engine_verdict() gates nothing.
# CloudSession.commit is on the list, so a call to it needs no verdict of its own.
_ENGINE_STOP = "engine_refuse_stale"
_ENGINE_RESETS = {"begin", "_pull", "engine_judge_held"}
_ENGINE_EFFECTS = {"send", "_push", "evict", "settle_appends", "cloud_restore_cold", "rmtree", "cloud_drop_link",
                   "cloud_write_link", "config_write_table", "cloud_save_key", "cloud_exclude", "write_back", "keep_held",
                   "cloud_inbox_apply", "cloud_keep", "cloud_device_sign_in", "cloud_link_with", "_link_drop_design",
                   "_cloud_remove", "_git", "mkdir"}
_ENGINE_FIRST = {  # file:function -> effect calls allowed before the verdict, each with why
    "wf_cloud.py:cloud_link": {}, "wf_cloud.py:cloud_link_with": {}, "wf_cloud.py:cloud_rekey_with": {},
    "wf_cloud.py:cloud_unlink": {}, "wf_cloud.py:cloud_unlink_from_disk": {}, "wf_cloud.py:commit": {},
    "wf_cloud.py:cloud_inbox_step": {},
    "wf_cloud.py:cloud_sync_run": {"_push": "the resend of a journaled batch: an earlier command's push, as it composed it"},
}
def _engine_name(_call):
    _f = _call.func
    return _f.attr if isinstance(_f, _ast.Attribute) else getattr(_f, "id", "")
def _engine_stale_test(_test, _names):  # True: stale when the test holds; False: stale when it fails; None: no stale test
    if isinstance(_test, _ast.UnaryOp) and isinstance(_test.op, _ast.Not):
        _inner = _engine_stale_test(_test.operand, _names)
        return None if _inner is None else not _inner
    if isinstance(_test, _ast.Subscript) and isinstance(_test.value, _ast.Call) and _engine_name(_test.value) == "engine_verdict" \
            and isinstance(_test.slice, _ast.Constant) and _test.slice.value == "stale":
        return True
    if isinstance(_test, _ast.Name) and _test.id in _names:
        return True
    return None
def _engine_ends(_block):  # a stale process never falls out of this branch
    _last = _block[-1] if _block else None
    return isinstance(_last, (_ast.Return, _ast.Raise)) or (isinstance(_last, _ast.Expr) and isinstance(_last.value, _ast.Call)
                                                            and _engine_name(_last.value) == _ENGINE_STOP)
class _EngineOrder:
    def __init__(self, key, allowed):
        self.key, self.allowed, self.gated, self.names, self.effects, self.bad = key, allowed, False, set(), 0, []
    def scan(self, node, stop=None):  # the calls in one statement's own expressions, in source order
        _calls = sorted((c for c in _ast.walk(node) if isinstance(c, _ast.Call)), key=lambda c: (c.lineno, c.col_offset))
        for _c in _calls:
            _n = _engine_name(_c)
            if _n in _ENGINE_RESETS:
                self.gated = False
                self.names.clear()
            elif _c is stop:
                self.gated = True
            elif _n in _ENGINE_EFFECTS:
                self.effects += 1
                if not self.gated and _n not in self.allowed:
                    self.bad.append(f"{self.key}:{_c.lineno} {_n} runs with no stale check blocking it (a stop since the last pull, or the not-stale branch of an if on the verdict)")
    def walk(self, stmts):
        for _s in stmts:
            if isinstance(_s, _ast.If):
                _pol = _engine_stale_test(_s.test, self.names)
                self.scan(_s.test)
                if _pol is None:
                    self.walk(_s.body)
                    self.walk(_s.orelse)
                    continue
                _stale, _live = (_s.body, _s.orelse) if _pol else (_s.orelse, _s.body)
                self.walk(_stale)
                _after_stale = self.gated
                self.gated = True
                self.walk(_live)
                self.gated = self.gated if _engine_ends(_stale) else (self.gated and _after_stale)
            elif isinstance(_s, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                self.walk(_s.body)  # a nested callback, run after the statements before it
            elif isinstance(_s, (_ast.For, _ast.AsyncFor, _ast.While)):
                self.scan(_s.iter if hasattr(_s, "iter") else _s.test)
                self.walk(_s.body)
                self.walk(_s.orelse)
            elif isinstance(_s, (_ast.With, _ast.AsyncWith)):
                for _item in _s.items:
                    self.scan(_item.context_expr)
                self.walk(_s.body)
            elif isinstance(_s, _ast.Try):
                self.walk(_s.body)
                for _h in _s.handlers:
                    self.walk(_h.body)
                self.walk(_s.orelse)
                self.walk(_s.finalbody)
            else:
                _stop = _s.value if isinstance(_s, _ast.Expr) and isinstance(_s.value, _ast.Call) \
                    and _engine_name(_s.value) == _ENGINE_STOP else None
                self.scan(_s, _stop)
                if isinstance(_s, (_ast.Assign, _ast.AnnAssign, _ast.AugAssign)):
                    _targets = _s.targets if isinstance(_s, _ast.Assign) else [_s.target]
                    _ids = {n.id for t in _targets for n in _ast.walk(t) if isinstance(n, _ast.Name)}
                    self.names -= _ids
                    if isinstance(_s, _ast.Assign) and _s.value is not None and _engine_stale_test(_s.value, self.names) is True \
                            and all(isinstance(t, _ast.Name) for t in _targets):
                        self.names |= _ids
_order_bad = []
for _key, _allowed in sorted(_ENGINE_FIRST.items()):
    _file, _fname = _key.split(":")
    _defs = [n for n in _ast.walk(_ast.parse((root / "scripts" / _file).read_text(encoding="utf-8")))
             if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef)) and n.name == _fname]
    if len(_defs) != 1:
        _order_bad.append(f"{_key}: {len(_defs)} definitions")
        continue
    _walker = _EngineOrder(_key, _allowed)
    _walker.walk(_defs[0].body)
    _order_bad += _walker.bad
    if not _walker.effects:
        _order_bad.append(f"{_key}: no effect call left to order (update _ENGINE_FIRST)")
assert not _order_bad, _order_bad
# The walker's own teeth: a verdict whose answer is ignored, or a stop taken before a pull or a held-stamp judgement,
# leaves the effect ungated; a stop, a stale branch that returns, or the not-stale branch gates it.
for _snippet, _gated in (("engine_verdict()\ns.send(x)", False), ("engine_refuse_stale()\ns.begin()\ns.send(x)", False),
                         ("engine_refuse_stale()\nengine_judge_held(d, w)\ns.send(x)", False),
                         ("x = engine_refuse_stale()\ns.send(x)", False), ("if engine_verdict()['stale']:\n    s.clear()\ns.send(x)", False),
                         ("stale = engine_verdict()['stale']\ns.begin()\nif stale:\n    return 0\ns.send(x)", False),
                         ("engine_refuse_stale()\ns.send(x)", True), ("if engine_verdict()['stale']:\n    return 0\ns.send(x)", True),
                         ("s.begin()\nstale = engine_verdict()['stale']\nif stale:\n    s.clear()\nelse:\n    s.send(x)", True),
                         ("if not engine_verdict()['stale']:\n    s.send(x)", True),
                         ("s.begin()\nstale = engine_verdict()['stale']\nif stale:\n    engine_refuse_stale()\nshutil.rmtree(p)", True)):
    _walker = _EngineOrder("selftest", {})
    _walker.walk(_ast.parse("def f():\n" + "".join(f"    {_l}\n" for _l in _snippet.splitlines())).body[0].body)
    assert _walker.effects and (not _walker.bad) == _gated, (_snippet, _walker.bad)
assert {"wf_cloud.py:cloud_link_with", "wf_cloud.py:cloud_unlink", "wf_cloud.py:cloud_unlink_from_disk"} <= set(_ENGINE_FIRST)
_wd_src = (root / "scripts/wf_design.py").read_text(encoding="utf-8")
_wd_fn = next(n for n in _ast.parse(_wd_src).body if isinstance(n, _ast.FunctionDef) and n.name == "design_link")
assert {_engine_name(c) for c in _ast.walk(_wd_fn) if isinstance(c, _ast.Call)} == {"print"}, "design-link is a stub"
assert any(isinstance(n, _ast.Return) and getattr(n.value, "value", None) == 2 for n in _ast.walk(_wd_fn)), "design-link exits 2"
assert 'RETIRED_LINE = ("retired: there is one link now. Run /sikstack:link' in _wd_src
# The boundary: workflow.run takes the verdict before every command that runs outside the cloud boundary (the design and
# feedback API verbs, link and its old name sign-in) but sync and unlink, which take it after their pull (both on the list above).
assert 'if args.cmd not in ("sync", "unlink"):\n            engine_verdict()' in (root / "scripts/workflow.py").read_text(encoding="utf-8")
# The Migration notes reach the agent in every form the CHANGELOG writes them: a list item (its wrapped lines indented)
# or a paragraph of its own (to the next blank line), as 0.11.0's is. The engine's own parser, run over the whole
# CHANGELOG, reads each release's first note whole.
_notes_ns = {"re": re}
exec(compile(_ast.Module(body=[_n for _n in _ast.parse(_store).body
                               if (isinstance(_n, _ast.Assign) and [getattr(_t, "id", "") for _t in _n.targets] in (["ENGINE_CHANGELOG_RE"], ["ENGINE_NOTE_RE"]))
                               or (isinstance(_n, _ast.FunctionDef) and _n.name == "_changelog_notes")], type_ignores=[]),
             "wf_store.py", "exec"), _notes_ns)
assert {"ENGINE_CHANGELOG_RE", "ENGINE_NOTE_RE", "_changelog_notes"} <= set(_notes_ns), sorted(_notes_ns)
_log = (root / "CHANGELOG.md").read_text(encoding="utf-8")
_read = _notes_ns["_changelog_notes"](_log)
_mark = re.compile(r"^(- )?\*\*Migration notes(?::\*\*|\.\*\*|\*\*[:.])\s*")
_heads = list(_notes_ns["ENGINE_CHANGELOG_RE"].finditer(_log))
_missed = []
for _i, _h in enumerate(_heads):
    _lines = _log[_h.end():_heads[_i + 1].start() if _i + 1 < len(_heads) else len(_log)].split("\n")
    _at = next((_j for _j, _l in enumerate(_lines) if _mark.match(_l)), None)
    if _at is None:
        continue
    _block = [_lines[_at]]
    for _l in _lines[_at + 1:]:
        if not _l.strip() or (_lines[_at].startswith("- ") and not _l.startswith(" ")):
            break
        _block.append(_l)
    if " ".join(_read.get(_h.group(1), "").split()) != " ".join(_mark.sub("", "\n".join(_block)).split()):
        _missed.append(_h.group(1))
assert not _missed, _missed
assert _read.get("0.11.0", "").endswith("pass `--no-webkit`."), _read.get("0.11.0")
_lk = (root / "skills/link/SKILL.md").read_text(encoding="utf-8")
for _r in ('sikstack link [<address>] [--release] --data-dir "${CLAUDE_PLUGIN_DATA}"', "(600000 ms)", "allowed-tools: Bash(sikstack link:*)"):
    assert _r in _lk, _r
assert not (root / "skills/sign-in").exists()
_su = (root / "skills/setup/SKILL.md").read_text(encoding="utf-8")
assert 'sikstack setup [--email "<email>"] --data-dir "${CLAUDE_PLUGIN_DATA}"' in _su
# Claude Code (seen in 2.1.333) refuses a subagent's Write to a `.md` whose basename starts with findings, report,
# summary or analysis, in any case and folder: no shipped brief names such a file (the CHANGELOG only records history).
_refused = re.compile(r"(?<![\w-])(?:findings|report|summary|analysis)[\w<>.-]*\.md\b", re.I)
_named = [(f.relative_to(root).as_posix(), m.group(0)) for f in sorted(root.rglob("*.md")) if f.name != "CHANGELOG.md"
          for m in _refused.finditer(f.read_text(encoding="utf-8"))]
assert not _named, _named
# 0.20.0: a single-repo install's `next` holds the first product commit in plain words; the skills that hold it name the
# engine's token as written, so a rename of the line breaks here, not in a stranger's first commit.
assert 'COMMIT_STYLE_NOT_AGREED = "commit_style=not agreed yet"' in LIVE["scripts/wf_git.py"]
assert "agree with the operator how its commits" in LIVE["scripts/wf_git.py"] and "or the commit skill's (type(scope): summary)" in LIVE["scripts/wf_git.py"]

# RTL (0.24.0): the one retired-terms lint. Each row is the release whose change added the negative (`<=1.0.0`: carried
# over from the workspace suite at the plugin's first release), where the terms must never appear, and the terms.
# Where: a file or a folder (ending in /) under the plugin; `shipped` is skills/, agents/, contract.md and templates/;
# a leading `-` excludes (migrate_v102.json is data about old installs: it names their files). Matched on whitespace-flattened text, so a phrase broken across lines still counts. A term
# retired from now on is one more row here, never a new statement.
RETIRED_TERMS = [
    ("0.9.0", ["skills/create-phase/SKILL.md"], ("## The docs-phase route", "docs-debt", "--consolidates", "## Doc impact", "served at a local URL",
                                                 "## The explain route", "## The research route", "## Explain", "Research: <subject>", "/explain:explain", "explain_unit")),
    ("2.0.0", ["skills/create-phase/SKILL.md"], ("Mockup: requested", "Mockup: on request", "canvas", "in-product mockup")),
    ("<=1.0.0", ["skills/create-phase/SKILL.md"], ("ask which design tool", "Design tool: drafter", "Design tool: claude-design", "DesignSync",
                                                   "design-deck", "design-register", "sign on the cards", "the drafted cards")),
    ("0.9.0", ["skills/", "agents/", "contract.md", "templates/works/", "templates/config.toml", "scripts/", "adapters/",
               "-scripts/migrate_v102.json", "-skills/explain/"],
     ("/explain:explain", "explain@sikstack", "explain-critic", "explain_unit", "explain_phase", "explain-decomposition", "explain-chapter",
      "explain-review", "playbooks/explain.md", "an explain phase", "## Explain")),
    ("0.9.0", ["skills/", "agents/", "contract.md", "templates/docs/operations.md"], ("/explain:explain", "explain@sikstack", "explain:explain-critic", "/explain:setup")),
    ("0.9.0", ["skills/explain/SKILL.md"], ("deferred/", "deferred job")),
    ("<=1.0.0", ["skills/"], ("Codex",)),
    ("0.7.0", ["skills/design-cowork/"], ("linked checkouts only",)),
    ("2.1.0", ["skills/design-cowork/", "-skills/design-cowork/reference/claude-canvas.md"],
     ("Artifact", "Design canvas", "Design System Artifact", "DesignSync", "claude-design", "design-open", "design-publish-plan", "design-readback",
      "design-canvas", "design-close", "design-check", "design-preview", "design-init", "design-system", "design-migrate", "critic+judge", "the judge",
      "PENDING #", "Mockup: requested", "canvas.json", "handoff.md", "frame pass", "in-product mockup route")),
    ("0.9.0", ["skills/design-cowork/", "-skills/design-cowork/reference/claude-canvas.md"],
     ("Never publish unasked", "Publish only when their words ask to", "publish when they ask", "served at a local URL")),
    ("0.14.0", ["skills/design-cowork/", "-skills/design-cowork/reference/claude-canvas.md"],
     ("2. Stop `pending --stop-kind wave`: the stop's report leads with the connect page",)),
    ("0.9.0", ["skills/do-whole-phase/reference/co-work.md"], ("with the URL and the screenshots",)),
    ("0.14.0", ["skills/do-whole-phase/reference/co-work.md"], ("leads with `/sikstack:link`'s connect page and code instead",)),
    ("0.9.0", ["scripts/wf_design.py"], ("Run only when the operator's words ask to publish",)),
    ("2.0.0", ["agents/design-drafter.md"], ("design-preview", "design-check", "canvas", "Artifact", "judge", "handoff", "mockup")),
    ("2.0.0", ["agents/design-critic.md"], ("judge mode", "## Judge mode", "design_preview", "DesignBrowser", "canvas", "Artifact", "```python")),
    ("<=1.0.0", ["skills/parallel-phase/SKILL.md"], ("runs in its own worktree by default", "enters its worktree at **first execution**",
                                                     "the do-* skills do this for you")),
    ("<=1.0.0", ["skills/review-phase/SKILL.md"], ("MCP surface first", "scripted Playwright-style automation", "Aside", "aside repl", "aside mcp",
                                                   "--account <id>", "not just this phase's lines", "Re-run the whole smoke list",
                                                   "re-runs the whole cumulative")),
    ("0.15.0", ["shipped"], ("never their own",)),
    ("0.15.0", ["shipped", "-skills/design-cowork/reference/build.md"], ("open --headed", "mode 600, before")),
    ("<=1.0.0", ["agents/slice-executor.md"], ("Codex", ".agents/", ".codex/", "AGENTS.md", "## Doc impact", "docs phase", "slice-executor-mid",
                                               "- `tier`", "cycle.md", "screen row")),
    ("<=1.0.0", ["skills/do-whole-phase/reference/review.md"], ("## The code reader, before the review", "route --code")),
    ("<=1.0.0", ["skills/do-whole-phase/", "skills/create-phase/", "skills/review-phase/", "skills/read-code/", "skills/executor-route/",
                 "skills/commit/"], ("docs phase", "docs-phase", "docs-debt", "doc_impact", "doc_versions", "Doc impact list")),
    ("<=1.0.0", ["skills/parallel-phase/", "skills/pr/", "skills/rotate-backlog/", "skills/agenda/"],
     ("docs phase", "docs-phase", "docs-debt", "doc_impact", "doc_versions", "docs-consolidated", "contract's stop rules", "Commit Convention",
      "decomposition carve-out")),
    ("<=1.0.0", ["skills/pr/reference/close.md"], ("### A. Re-read", "### B. Ready and land", "topics/pr-draft", "## One check, one commit")),
    ("<=1.0.0", ["shipped"], ("deviceId", "select_browser", "list_connected_browsers", "**third** halt", "third halt", "Aside", "aside repl",
                              "aside mcp", "aside exec", "aside account", "Agent's Chrome browser name", "whose `name` is",
                              "connected under that name")),
    ("0.15.0", ["contract.md"], ("install-browser",)),
    ("<=1.0.0", ["contract.md"], ("never fan out slices", "## Doc impact", "docs phase", "Docs are versioned durable truth", "doc-new-version",
                                  "loop-sign", "loop-unpark", "loop-tick", "total_usd", "Prefer the **MCP** surface",
                                  "scripted Playwright-style automation", "runs through Aside, not a script", "re-runs the whole cumulative",
                                  "--account <id>", "only PENDING #2 is an approval", "mechanical wait", "can no longer be waived",
                                  "runs in its own worktree by default", "enters its worktree at **first execution**", "never dispatched",
                                  "one dispatched span", "claude-design", "Claude Design", "DesignSync", "for the fullstack doc set",
                                  "appends phase notes/doc impact", "appends durable cross-slice notes", "design exception", "never approval",
                                  "no other pending gate", "Codex", "AGENTS.md", ".agents/", ".codex/")),
    ("0.6.0", ["skills/agenda/SKILL.md"], ("Reserved",)),
    ("3.0.0", ["shipped", "scripts/", "adapters/", "-scripts/migrate_v102.json"], ("deferred-job",)),
    ("3.0.0", ["shipped", "scripts/", "adapters/", "-scripts/migrate_v102.json", "-scripts/workflow.py"], ("defer-job", "promote-deferred", "drop-deferred")),  # workflow.py: the refusal table
    ("0.16.0", ["agents/slice-executor.md"], ("plain compounds and pipes", "put the command in a script file", "The fallback:")),
    ("<=1.0.0", ["shipped", "scripts/", "adapters/", "-scripts/migrate_v102.json"],  # the operator's `push` stop (PR rule v1)
     ("`push` stop", "push stop", "On the operator's `push`", "on the operator's `push`", "say `push`", "pr_push=waiting", "PR_PUSH_WAITING")),
    ("2.0.0", ["agents/design-critic.md", "agents/design-drafter.md"], ("design_preview", "design_root", "```python")),  # was a smoke grep
    ("0.24.0", ["shipped", "scripts/", "adapters/", "hooks/", "bin/", "-scripts/migrate_v102.json"],
     ("do-next-slice", "pr-reader", "split.md", "feature.md")),
    ("0.30.0", ["shipped", "scripts/"], ("The fix pass runs once", "the one fix pass already ran", "your second dispatch after a fix pass",
                                         "Stop instead of another round")),  # up to 3 fix rounds run unasked
    ("0.30.0", ["shipped", "adapters/", "tests/writer_test.py"], ("the Bash tool's foreground maximum", "the caller's tool never has to",
                                                                  "fits the Bash tool's maximum", "inside the Bash tool's 600 s")),  # the Bash tool moves a long call to the background, never stops it
    ("0.30.0", ["shipped", "adapters/", "tests/writer_test.py", "CHANGELOG.md"],
     ("inside the 600 s Bash call", "the 600 s a caller gives", "every documented call runs it in a Bash call", "room for start-up inside a Bash call",
      "since at its 120 s default the tool moves the call", "a Bash call with `timeout: 600000`", "gives every caller 600 s", "inside a Bash call run with")),  # no timeout keeps every caller in the foreground: the wait rule replaced it
    ("0.30.0", ["shipped", "adapters/", "tests/writer_test.py", "CHANGELOG.md"],
     ("in agy too", "here and in agy", "and agy running", "their parent folder", "get their parent folder")),  # real agy (Go) re-enables an inherited SIGINT ignore; a repeated context base name gets a number, never a folder name
    ("0.30.0", ["shipped", "adapters/", "tests/writer_test.py", "CHANGELOG.md"],
     ("stays ignored", "staying ignored", "stay ignored in")),  # write promises only that a signal ends the call with one reason= line, never that an inherited ignore survives
    ("0.32.0", ["shipped"], ("1.5x", "compare the spend", "a go-on and its figure")),  # no phase run stops on its own spend (the operator, 2026-12-10)
]


def _rtl_files(where):
    take, drop = [], []
    for w in where:
        (drop if w.startswith("-") else take).extend(["skills/", "agents/", "contract.md", "templates/"] if w == "shipped" else [w.lstrip("-")])
    hit = lambda rel, ws: any(rel == w or (w.endswith("/") and rel.startswith(w)) for w in ws)
    return [f for f in sorted(root.rglob("*")) if f.is_file() and "__pycache__" not in f.parts
            and hit(f.relative_to(root).as_posix(), take) and not hit(f.relative_to(root).as_posix(), drop)]


_rtl_bad = []
for _release, _where, _terms in RETIRED_TERMS:
    _files = _rtl_files(_where)
    assert _files, ("a retired-terms row names no shipped file", _release, _where)
    for _f in _files:
        _t = " ".join(_f.read_text(encoding="utf-8", errors="replace").split())
        _rtl_bad += [f"{_f.relative_to(root)}: {_g!r} (retired by {_release})" for _g in _terms if _g in _t]
assert not _rtl_bad, _rtl_bad
