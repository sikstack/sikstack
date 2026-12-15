# The sikstack plugin's text pins: the shipped skills, agents, contract, templates and engine source hold the
# rules the smoke suite cannot run. Ported from the workspace suite's Test 0 (the installer's own pins cut).
# Run by tests/smoke.sh one top-level statement at a time, so every failing pin is reported, not the first;
# tests/static_pins_engine.py (the engine's pins and the retired-terms lint) and tests/static_pins_skills.py (the
# skills' markers and ways in, explain and design-cowork's text and templates) run next, in this file's namespace.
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
import re
_cc_check = (root / "tests/canvas_check.mjs").read_text(encoding="utf-8")
for required in ("It only reads.", "a placeholder is left", "is not a /_blob/ url", "missing file: project/", "frames overlap: ", "not Main.dc.html"):
    assert required in _cc_check, ("canvas_check.mjs", required)
review = (root / "skills/review-phase/SKILL.md").read_text()
for required in ("`## Operator Runtime`", "`## Regression Checklist`", "## Gate sections (written at merge)"):  # headings other files address
    assert required in review, required
# P141: the review names the record the pass reads (`heads` at the tip, a ruling per finding; the fields are
# wf_record's docstring, no format procedure), the lens for a test that copies UI logic, and R2-R7 / L1 / L2's ideas as
# suggestions applied where they fit, none a required field.
_review_flat = " ".join(review.split())
for required in ("`topics/review-record.json`, `heads` at the tip and a ruling per finding (fields: `${CLAUDE_PLUGIN_ROOT}/scripts/wf_record.py`'s docstring)",
                 "A test copying UI logic is a finding;", "**Suggestions, where they fit** (none required):",
                 "- walk the changed surfaces with `playwright-cli`;", "- run an unchanged case on the base and the head;",
                 "- read an external contract at its source (a run or the vendor's page);", "- name the threat model of code that takes input;",
                 "- fix a returning class by a smaller promise, never another guard."):
    assert required in (_review_flat if required[0] != "-" else review), required
for _gone in ("`kind: review`", "`code_reader`", "out-of-model", "`change: shrink`", "`full: <its id>`", "The pass refuses without it"):
    assert _gone not in review, ("the review's record-format procedure is back", _gone)
assert len(review.encode("utf-8")) <= 5888, "the review skill is over about 5 KB"  # raised from 5632: two phases' review rules (main's probe copy in step 2, 0.64.0's words-only clauses)
# P141 (C02): every read's file names its head, so R1 places a first read at the head it saw after a fix shifts lines.
_reader = (root / "agents/code-reader.md").read_text(encoding="utf-8")
assert "named by `head` (`<tmp>/code-read-<sha7>.md`, `-<repo>-<sha7>` per repo)" in _review_flat, "a headless read"
# 0.58.1: the reader writes outside every workspace (the guard keeps it out of .sikstack/); the dispatcher copies the file
# into `topics/`, where the record reads it.
assert "output path outside every `.sikstack/`, in a fresh `mktemp -d` folder" in _review_flat and \
    "copy the file into `topics/` under that name" in _review_flat, "the reader's output in the workspace"
_read_code = " ".join((root / "skills/read-code/SKILL.md").read_text(encoding="utf-8").split())
assert "outside the repo and every `.sikstack/`, in a fresh `mktemp -d` folder" in _read_code and \
    "which you copy into the phase's `topics/` when it returns" in _read_code, "read-code's output in the workspace"
assert "with no phase or slice id anywhere" in _read_code, "read-code names a phase"
assert "the pathspec and the output path." in _reader and "code-read.md" not in review + _reader, "a headless read"
assert "the pass and `gate open` refuse until the review writes `topics/review-record.json` for the tip" in (root / "skills/do-whole-phase/reference/review.md").read_text(encoding="utf-8")
# 0.32.0 (L3, P125 walkthrough 23): a plan's ban on real calls covers paid or quota calls only, in the implementation
# plan rule and the fix playbook, one line each.
_L3 = "A plan's ban on real calls covers paid or quota calls only: a zero-cost probe of real behaviour is allowed, and expected when a claim rests on it."
for _f in ("skills/do-whole-phase/SKILL.md", "skills/do-whole-phase/playbooks/fix.md"):
    assert _L3 in " ".join((root / _f).read_text(encoding="utf-8").split()), (_f, "L3")
# P141: the plan step asks for the claims a check can fail and how to validate them, in any form; no claims template.
_dwp = " ".join((root / "skills/do-whole-phase/SKILL.md").read_text(encoding="utf-8").split())
assert "the goal and what must hold; the how is the executor's" in _dwp and "names what must hold as the claims a check can fail and how each is validated, in any form." in _dwp, "the plan step's claims line"
for _f in ("skills/do-whole-phase/SKILL.md", "skills/do-whole-phase/playbooks/fix.md", "skills/do-whole-phase/playbooks/review.md",
           "skills/do-whole-phase/reference/review.md"):
    _t = (root / _f).read_text(encoding="utf-8")
    for _gone in ("## Claims and contracts", "`Unchanged:", "External contract:", "`Threat model:", "R6 holds"):
        assert _gone not in _t, (_f, "the claims template is back", _gone)
# 0.30.0: the report keeps what must be fixed apart from what it only suggests; both become fix slices,
# and fix rounds run unasked with no count (0.38.0: the engine prints the fix-slice hint on every changes_requested).
for required in ("**fix now** (*Must fix*:", "**note** (*Suggested*,", "taken unasked in a fix slice;", "`findings` (*Must fix*, then *Suggested*)",
                 "**The closing run** checks the round's fixes against their matrices", "**the suggestion check** runs step 2 once on its slice",
                 "A closing run or suggestion check reads only its own diff"):  # both closing runs' reads found real defects
    assert required in _review_flat, required
assert "no second code read" not in review, "the closing run's code reader is back to none"
# 0.30.0: a writer call can take minutes, and no timeout keeps every caller in the foreground (a background subagent's
# call is moved to the background at 180 s whatever it names). So each documented call states the wait rule: read the
# output only after the call has finished (its finish notice, when moved), and use it only on exit 0 with `usage=`.
for _wf in ("skills/pr/reference/body.md", "skills/explain/reference/writer.md"):
    _wt = " ".join((root / _wf).read_text(encoding="utf-8").split())
    for required in ("with `timeout: 600000`; if it moves to the background, read its output only after its finish notice",
                     "only on exit 0 with"):
        assert required in _wt, (_wf, required)
_wh = _re.search(r"^WRITE_HELP = \((.*?)\)\n\n", (root / "adapters/claude_code/adapter_writer.py").read_text(encoding="utf-8"), _re.S | _re.M)
_wh = "".join(_re.findall(r'"((?:[^"\\]|\\.)*)"', _wh.group(1))) if _wh else ""
assert "run it with timeout: 600000; if it moves to the background, read its output only after its finish notice, and use it " \
       "only on exit 0 with the usage= line" in _wh, "write --help no longer states the wait-for-finish rule"
_orch_review = (root / "skills/do-whole-phase/reference/review.md").read_text(encoding="utf-8")
for required in ("Suggestions are taken unasked (a words-only one's text verbatim): in this round's fix slices, or on a pass in one fix slice that rewrites the PR body; then dispatch the `REVIEW` slice once more as the suggestion check.", "with no stop and no word, after the suggestion check when the pass carries suggestions.", "**Rounds run unasked, with no count.**", "Stop only when the shrink a class needs would cut what `intent.md` asks",
                 # 0.32.0 (P125 closing run 1, finding 1): any failed suggestion is the next round's fix. The orchestrator's
                 # own revert left the reverted finding no ruling R1 accepts. Closing run 2 (C02): R1 reads any `fix` by
                 # a done fix slice clean, so a reverted changed-line fix would pass with the bug at the tip; that one is
                 # fixed forward, its reproduction in the fix's matrix, which the closing run re-runs at the tip.
                 "Any failed suggestion makes it `changes_requested`, a round's verdict: the next round's fix slice fixes forward, never reverts, one that fixed a code reader finding in changed lines, its matrix that finding's reproduction, and may revert any other"):
    assert required in " ".join(_orch_review.split()), required
for _gone in ("revert:", "for the orchestrator to revert", "honest outcome", "a revert is your commit", "After a revert, rewrite",
              "reverts or fixes", "in changed lines or not"):  # closing run 2 (C02): no revert path for a changed-line fix
    assert _gone not in _review_flat and _gone not in " ".join(_orch_review.split()), ("the orchestrator's revert is back", _gone)
# 0.38.0 (P127): a class back in any line added since its repo's previous read shrinks, in each text that teaches it;
# a pass refusal goes to the review or a fix slice.
for _f, required in (("skills/do-whole-phase/reference/review.md", "a class back in any line added since its repo's previous read only by a smaller promise (`change: shrink`), never another guard."),
                     ("skills/do-whole-phase/reference/review.md", "for the tip; a refusal goes to the review or a fix slice."),
                     ("skills/do-whole-phase/playbooks/fix.md", "A class back a second time is fixed by a smaller promise")):
    assert required in " ".join((root / _f).read_text(encoding="utf-8").split()), (_f, required)
# 0.47.0 (P128): a round's check fits its diff, by the line the engine prints (`phase scope --base/--head`'s diff=);
# a words-only suggestion at the suggestion check is no round; no unmeasured reason or number ships.
# The fix round (P128 review): the light check runs the pre-check the repo's rules files name (none named: the
# suite), and the orchestrator's pass re-takes the walked surfaces' evidence at the new tip (R2).
# The words-only round (A109-s4): a wording mistake's finding lists every place it sits on the branch, by a named
# search; a words-only suggestion carries its engine-checked text, applied verbatim (reference/review.md), and the
# light check opens no new hunt on it (the closing run's line here; reference/review.md for the orchestrator's);
# a passing closing run's words-only suggestions take the same shortcut as the suggestion check's.
for _f, required in (("skills/review-phase/SKILL.md", "`diff=words` there gets the light check (`pr check`, your read of each changed sentence)."),
                     ("skills/review-phase/SKILL.md", "**The closing run** checks the round's fixes against their matrices, no new hunt;"),
                     ("skills/review-phase/SKILL.md", "test every case it governs; wording: every place on the phase's branches, by a named search."),
                     ("skills/review-phase/SKILL.md", "taken unasked in a fix slice; words-only: its text, checked by a named engine run)"),
                     ("skills/do-whole-phase/reference/review.md", "**A passing review whose suggestions are all words-only (its first run, the suggestion check or a closing run):** no round and no further `REVIEW` dispatch (this stands in for the suggestion check). Apply each replacement text verbatim in a `fix` slice you run;"),
                     ("skills/review-phase/SKILL.md", "on a gated phase (`acceptance.required: true`)"),
                     ("skills/review-phase/SKILL.md", "in a phase worktree (`execution.mode: \"parallel\"`) edit no doc"),
                     ("skills/review-phase/SKILL.md", "`(resolved → <ref>)` counts; never pass with one unrouted."),
                     ("skills/do-whole-phase/reference/review.md", "or `code reader: skipped (operator: \"<their words>\")` for this round."),
                     ("skills/review-phase/SKILL.md", "so is a shipped reason or number no run measured."),
                     ("skills/do-whole-phase/reference/review.md", "once `phase scope` over it prints `diff=words` (else a round), run the light check (the text landed as given; no new hunt), set the record's `heads` to the tip, and record the pass."),
                     ("skills/do-whole-phase/playbooks/fix.md", "Ship no reason or number no run measured: a shrink deletes one.")):
    assert required in " ".join((root / _f).read_text(encoding="utf-8").split()), (_f, required)
# 0.52.0: decompose.md keeps the grounding trigger and a pointer to reference/ground.md; a `contract:` blocker goes
# back to DECOMP (todo, never blocked: that stops every start), in a wave and a review too; the fit lens; `auto` plans a DECOMP inline.
_D = "skills/do-whole-phase/"
_G = _D + "reference/ground.md"
for _f, required in ((_D + "playbooks/decompose.md", "**Ground it first** when the phase adds or reshapes a table, a stored field or state, a migration, or an API or wire contract (a request, response, event or file others read), or its objective needs something remembered across requests; when unsure, ground: read `../reference/ground.md`"),
                     (_G, "--limit 1000 --json number,title,files` (match `files`"), (_G, "the PRs matched beside the command run, or `not read: <why>`."),
                     (_G, "`git diff --binary HEAD --"), (_G, "`git reset -q -- <its new"), (_G, "`git checkout HEAD --` the rest"),
                     (_G, "returning slice and the one ordered just before it"), (_G, "`DECOMP2` cuts `--kind fix` slices"),
                     (_D + "reference/wave.md", "(a `contract:` blocker: `reference/ground.md`, no stop)"),
                     (_D + "reference/review.md", "by the `DECOMP2` after a spike"), ("agents/code-reader.md", "led by the change's own `path:line`"),
                     (_G, "under neutral labels"), (_G, "Its prompt never says which is yours."), (_G, "that drives one end-to-end path"),
                     (_G, "`slice status <slice> todo`. Never leave it `blocked`"),
                     (_D + "reference/verdicts.md", "`contract:` is no stop: back to DECOMP by `reference/ground.md`"),
                     ("agents/slice-executor.md", "`blocked` with `blocker: contract:"), ("skills/review-phase/SKILL.md", "(the fit lens aside: *Findings*)"),
                     ("skills/review-phase/SKILL.md", "**The fit lens:** at head, a second store for state an existing store holds, or a new path bypassing"),
                     ("skills/review-phase/SKILL.md", "shared contract proposes a `DECOMP2` (`do-whole-phase`'s"),
                     ("agents/code-reader.md", "Then the fit lens: search `head` for a store already holding a state the change stores"),
                     (_D + "SKILL.md", "plan inline and `Write` the full `plan.md`, a DECOMP's too;"), (_D + "SKILL.md", "A slice that spends money ("),
                     (_D + "reference/wave.md", "(a spending slice still plans at the gate)"), (_D + "reference/decomposition.md", "inline in `auto`, at the gate only in `gate`."),
                     (_D + "reference/decomposition.md", "report in plain text what gets built")):
    assert required in " ".join((root / _f).read_text(encoding="utf-8").split()), (_f, required)
assert "may be deleted" not in (root / _G).read_text(encoding="utf-8"), "ground.md lets a DECOMP2 delete a slice folder"
# 0.53.0: gh caps a PR's `files` at 100, so the grounding claims no complete open-PR read, only the command it ran.
assert "none found in" not in (root / _G).read_text(encoding="utf-8"), "ground.md claims a complete open-PR read again"
assert "A decomposition slice and" not in (root / _D / "SKILL.md").read_text(encoding="utf-8"), "a DECOMP waits at the gate in auto again"
assert "**Plan it at the gate**" not in (root / _D / "reference/decomposition.md").read_text(encoding="utf-8"), "a DECOMP waits at the gate again"
_dk = (root / "scripts/wf_diffkind.py").read_text(encoding="utf-8")
assert 'diff=words (' in _dk and 'diff=code (the full check): ' in _dk, "the texts quote diff=words / diff=code, which wf_diffkind no longer prints"
# 0.32.0 (C09): the review never passes on reports alone, and stops only what the phase started.
for required in ("Never pass on reports alone.", "never what the operator or another project runs."):
    assert required in review, required
assert "checked by `pr check` alone" not in _orch_review, "a revert is checked by `pr check` alone again"
assert "with no stop and no word." not in _orch_review, "the drafts open before the suggestion check again"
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
_pass_keys = set(re.findall(r'f"(pass_\w+)=', (root / "adapters/claude_code/adapter_route.py").read_text(encoding="utf-8")))
assert _pass_keys == {"pass_model", "pass_effort"}, _pass_keys
_dispatch_md = (root / "skills/do-whole-phase/reference/dispatch.md").read_text(encoding="utf-8")
assert all(f"`{k}=yes`" in _dispatch_md for k in _pass_keys), ("dispatch.md does not read", _pass_keys)
assert "`subagent_type: sikstack:code-reader`" in (root / "skills/review-phase/SKILL.md").read_text(encoding="utf-8")  # the review dispatches the reader by it
_seen = {}
for _k, _v in LIVE.items():
    if _k.startswith("${CLAUDE_PLUGIN_ROOT}/skills/"):
        assert _v not in _seen, ("a skill file shipped twice", _seen.get(_v), _k)
        _seen[_v] = _k
assert "../blob/<sha>/<folder>/<name><ext>?raw=true" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"], "the screenshot link form"
assert "`${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md`" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/parallel-phase/SKILL.md"]
# 0.33.0: a branch takes its base in through the engine, which settles a release-version clash; a review never raises it.
# The base comes in before each review dispatch (the orchestrator's review.md), so the tip the pass rests on holds it
# and the pass record's head stays the tip: the drafts' push is the push alone. The base can move again while the gate
# waits, so `land` takes it in first; after the pass the guard holds no push (finding 19 case 3, C01). The engine
# stops at `land` only for a solo repo (a team repo's reads skipped), and a hand merge is pushed and re-recorded too.
assert "so the reviewed tip holds the base: `sikstack pr base-in <P> [--repo <name>] --branch <b>`, in a temporary worktree when `<b>` is checked out nowhere" in (root / "skills/do-whole-phase/reference/review.md").read_text(encoding="utf-8")
assert "\n1. `git push -u origin <b>`, never `--force`.\n" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"]
# The private preview: each branch is previewed at the would-pass and opened on the operator's word, under the two
# headings the engine's words name; a plain PR from the previewed body file, never a draft, never edited after the
# open; the body's details line points at the first comment.
_close = LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"]
assert "\n## Preview the branches\n" in _close and "\n## Open on the word\n" in _close, "close.md's two headings"
_open_step = _close.split("\n## Open on the word\n", 1)[1].split("\n## ", 1)[0]
assert '\n2. `gh pr create --base <base> --head <b> --title "<the previewed title>" --body-file <body>`: a plain PR, never a draft' in _open_step
assert "The body is never edited after the open." in _open_step and "gh pr edit" not in _open_step, "an edit after the open"
assert "`sikstack pr preview <P>" in _close.split("\n## Preview the branches\n", 1)[1].split("\n## ", 1)[0]
assert '"Details and screenshots: the first comment below"' in (root / "skills/pr/reference/body.md").read_text(encoding="utf-8")
for _rel in ("skills/pr/SKILL.md", "skills/pr/reference/close.md", "skills/pr/reference/open.md", "skills/do-whole-phase/reference/review.md"):
    _t = (root / _rel).read_text(encoding="utf-8")
    assert "Open the drafts" not in _t and "--draft " not in _t and "opens as a draft" not in _t, _rel
# 0.51.0: a branch whose release the engine numbers is landed by `close` itself; every other PR keeps the hand landing.
assert "- **`land`** (a solo repo): `close` lands a branch whose release the engine numbers: main taken in, numbered above it, merged, verified (a rerun re-checks main)" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"]
assert "Any other PR lands by hand: `pr base-in` first, where checked out; a `result=merged` is pushed, re-recorded (`pr record --url`), its CI read, then merged; `result=aborted`: merge by hand, then the same. A team repo's `land` reads `skipped` (the team merges):" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"]
assert LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"].count("base-in") == 1, "close.md runs base-in only at land"
# 0.46.0: the look-back sends an approved report from a file on stdin, never as a shell argument, where a backtick runs
# and `$` expands, so the text sent is not the text approved (C01); Test 32 (h) sends the matrix by this form.
_lb = LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md"].split("\n## Look back", 1)[1]
assert "--message" not in _lb and "<<" not in _lb, "close.md's Look back sends a report inside a shell argument or a heredoc"
assert "written to a scratch file by Write and sent as the one command `sikstack feedback < <file>`" in _lb, "the look-back's send form"
# 0.58.0: the engine's feedback=send line (at_close = "send") has a reading in the look-back: no question, the same form.
assert "- **`feedback=send`** (`at_close = \"send\"`, the operator's standing word): no question; send every draft the same way" in _lb, "the look-back's unasked send"
assert "`pr base-in` takes the base in where its branch is checked out, else in a temporary worktree" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/stack.md"]
assert "`base` and `head` (the range `phase scope` reads)" in review
# A closing run's or suggestion check's read stops at its last fix commit: a base-in merge above it would bring the
# base's own commits into "that diff" (S11, C02). Its output path is new by its head's name.
assert "reads only its own diff (`base`: the last read's `head`, `head` its last fix commit, not a base-in merge)" in review
assert "or a version clash with it (`pr base-in` settles it), is an observation" in review
assert "`${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md`" in LIVE["${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/worktree.md"]
for _f in sorted((root / "agents").glob("*.md")):
    _fm = _f.read_text().split("---\n", 2)[1]
    assert "mcp__claude-in-chrome" not in _fm, _f.name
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
# 0.35.0: the writer runs only on the operator's ask (a [writer] table alone calls nothing), and a slice it is asked
# for carries `## Writer` in its plan, which is what adds writer.md on route. What to do on a failure is said by the
# failure's own reason= line (tests/writer_test.py), not by the card.
_wl = [ln for ln in claude.splitlines() if "sikstack-adapter write" in ln]
assert len(_wl) == 1 and "only on the operator's ask" in _wl[0] and "`## Writer`" in _wl[0], _wl
for _wf in ("skills/pr/reference/body.md", "skills/explain/reference/writer.md", "skills/do-whole-phase/playbooks/writer.md"):
    _wt = (root / _wf).read_text(encoding="utf-8")
    assert "With a `[writer]` table" not in _wt and "This workspace has a writer" not in _wt, (_wf, "the writer is a default again")
# P141: a refusal protects one of the four invariants or valid workflow state, the rest is advice; each rule row
# names what it protects (an invariant's number or valid state) and what enforces it.
assert claude.count("**A refusal protects one of the four invariants or valid workflow state; the rest is advice.**") == 1, "the contract's refusal line"
_rows = [ln for ln in claude.splitlines() if ln.startswith("| ") and not ln.startswith("| Rule")]
assert len(_rows) >= 7 and all(ln.count(" | ") == 2 and ln.split(" | ")[2].strip(" |") for ln in _rows), _rows
assert all(re.fullmatch(r"invariants? [1-4](, [1-4])*|valid state", ln.split(" | ")[1]) for ln in _rows), _rows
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
    (["pr_preview=due -- when the review would pass: preview each branch (pr skill: Preview the branches",
      "has no preview: preview it (pr skill: Preview the branches", "matches its preview: on the operator's word (pr skill: Open on the word)"],
     ["pr_push_parked", "_pr_push_stop_why", "PR push stop", "the operator's push opens", "pr_draft=due", "Open the drafts"]),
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
assert sorted(_ua_sites) == ["wf_cloud.py:call", "wf_cloud_lease.py:api_call", "wf_library.py:library_call",
                             "wf_setup.py:post_json", "wf_setup.py:register"], _ua_sites
assert 'return f"sikstack/{plugin_version()}"' in (root / "scripts/wf_setup.py").read_text(encoding="utf-8")
_lk = (root / "skills/link/SKILL.md").read_text(encoding="utf-8")
for _r in ('sikstack link [<address>] [--release] --data-dir "${CLAUDE_PLUGIN_DATA}"', "(600000 ms)", "allowed-tools: Bash(sikstack link:*)"):
    assert _r in _lk, _r
assert not (root / "skills/sign-in").exists()
_su = (root / "skills/setup/SKILL.md").read_text(encoding="utf-8")
assert 'sikstack setup [--email "<email>"] --data-dir "${CLAUDE_PLUGIN_DATA}"' in _su
# Claude Code (seen in 2.1.333) refuses a subagent's Write to a `.md` whose basename starts with findings, report,
# summary or analysis, in any case and folder: no shipped brief names such a file (the CHANGELOG and its archive
# changelog/ only record history).
_refused = re.compile(r"(?<![\w-])(?:findings|report|summary|analysis)[\w<>.-]*\.md\b", re.I)
_named = [(f.relative_to(root).as_posix(), m.group(0)) for f in sorted(root.rglob("*.md"))
          if f.name != "CHANGELOG.md" and f.relative_to(root).parts[0] != "changelog"
          for m in _refused.finditer(f.read_text(encoding="utf-8"))]
assert not _named, _named
# 0.20.0: a single-repo install's `next` holds the first product commit in plain words; the skills that hold it name the
# engine's token as written, so a rename of the line breaks here, not in a stranger's first commit.
assert 'COMMIT_STYLE_NOT_AGREED = "commit_style=not agreed yet"' in LIVE["scripts/wf_repos.py"]
assert "agree with the operator how its commits" in LIVE["scripts/wf_repos.py"] and "or the commit skill's (type(scope): summary)" in LIVE["scripts/wf_repos.py"]
