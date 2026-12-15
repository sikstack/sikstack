# The sikstack plugin's skill pins: the skills' invocation markers and ways in, create-phase's style words, the
# explain skill's frontmatter and references, do-whole-phase's agent names and wave.md, and design-cowork's command
# forms, its claude-canvas reference and the design templates (check.mjs, canvas.mjs, options.html); then the wave's
# out-of-set rule, the grounding's every-copy line and the code reader's scratch checkout.
# Not a script of its own: tests/smoke.sh's Test 0 runs it after tests/static_pins.py and tests/static_pins_engine.py,
# one top-level statement at a time, in their namespace (root, LIVE, P, skills, _re, engine_src and skill_dir_text
# are static_pins.py's names). Moved whole out of static_pins.py to keep that file under the read cap's near line.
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
# Kept reproductions: the reader leaves each probe as a file in its own output folder's `repro/` (the checkout an
# argument, exit 0 gone / 1 shows / 2 cannot run, no `.git`, no machine path); the review (and an in-phase read-code)
# copies it to `topics/repro/<findings-file stem>/`, rules a confirmed finding by it, names it in the upheld ruling's
# `run` (wf_record's docstring: `{<repo>}` for the checkout, carried verbatim on a rewrite) and reruns every kept `run`.
# A second read at one head replaces that read whole (findings file, probes folder, rulings): the copy moves the old
# folder into the reader's own temp folder, so no removal is needed.
# The reader stays blind: it is never told where its probes are kept, and the review's dispatch hands it the same five.
# The copy commands themselves run in tests/repro_copy_test.py (smoke Test 56): fresh, a second read, a retry, no
# repro/, another stem, two readers.
# A probe's own failure is 2; a fix slice's own target expects 0 once fixed; an upheld finding no probe can show has
# no `run`; a rerun that misses its expected exit runs on the base too.
for required in ("**Leave each probe as a file** in `repro/` beside your findings file (`repro/C01.py`, named in that finding's reproduction)",
                 "the checkout its argument (its path, or `<repo>=<path>` per repo), exiting 0 when the problem is gone, 1 while it shows, 2 when it cannot run or no longer applies; it turns its own failure (a crash, a missing tool or file) into 2.",
                 "It only reads that checkout: what it writes (a `git init` included) goes in a temp folder it makes and removes.",
                 "No `.git` in `repro/`, no machine path in a file, no reliance on the working folder. Run it on the scratch checkout; exit 1 there is `confirmed`.",
                 "Never open a `plan.md`, `result.md`, `intent.md`, `phase.md` or `slice.json`, other `topics/` files,"):
    assert required in _cr, ("code-reader.md", required)
assert "topics/repro" not in _cr and "review-record" not in _cr, "the reader is told where the review keeps its probes"
_rv = " ".join((root / "skills/review-phase/SKILL.md").read_text(encoding="utf-8").split())
for required in ("2. **Validate:** re-run each slice's validation, every kept `run` (step 10) and `check`;",
                 "1. **The blind read** of product files, first, beside step 2, unless the operator said skip:",  # A109-s4/f6b1: they overlap
                 "with only the repo path, `base` and `head` (the range `phase scope` reads), the `pathspec=` verbatim and an absolute output path outside every `.sikstack/`, in a fresh `sikstack-read-XXXXXX` folder per reader (`do-whole-phase/reference/scratch.md`), named by `head`",
                 "never the plan, a result, the notebook or a phase id. On its return, copy the file into `topics/` under that name (missing or empty: failed) and its probes: `mkdir -p <tmp>/repro topics/repro/<stem>`, `mv topics/repro/<stem> <tmp>`, `cp -R <tmp>/repro/. topics/repro/<stem>/` (`<stem>`: that name less `.md`).",
                 "re-run a `confirmed` one's kept probe, probe a `suspected` one; an upheld one with none gets one, written as the reader would, or no `run` and a `why` saying none can exist;",
                 "until `check --no-rebuild --record <P>` holds; `run`s and carried rulings as that docstring says."):
    assert required in _rv, ("review-phase/SKILL.md", required)
_rc_raw = (root / "skills/read-code/SKILL.md").read_text(encoding="utf-8")
_rc = " ".join(_rc_raw.split())
for required in ("in a fresh `mktemp -d` folder per reader:",
                 "which you copy into the phase's `topics/` when it returns, its probes by `mkdir -p <tmp>/repro topics/repro/<stem>`, `mv topics/repro/<stem> <tmp>` and `cp -R <tmp>/repro/. topics/repro/<stem>/` (`<stem>`: that name less `.md`).",
                 "`rulings`, one per finding, each `run` as that docstring says;", "edit anything but those phase files;"):
    assert required in _rc, ("read-code/SKILL.md", required)
_rc_tools = [t.strip() for t in next(ln for ln in _rc_raw.split("\n---\n", 1)[0].splitlines() if ln.startswith("allowed-tools:")).split(":", 1)[1].split(",")]
assert {"Bash(mkdir -p:*)", "Bash(mv topics/repro:*)", "Bash(cp -R:*)"} <= set(_rc_tools),("read-code cannot copy the reader's repro/", _rc_tools)
assert "and its probes' `topics/repro/` copy" in (root / "skills/do-whole-phase/playbooks/review.md").read_text(encoding="utf-8"), "playbooks/review.md: the repro copy"
# The review rounds, in one file read by path (skills/review-phase/reference/rounds.md): rounds run unasked only for a
# Must fix and take the suggestions too; a suggestion-only review passes with no round and asks once, on the accept stop
# the operator already gets; a re-read reopens only for a regression or a finding over the bar, which the orchestrator
# calls; fixes inside the review on three conditions, split one commit per class by the recipe Test 90 runs (its RECIPE,
# each command and the fix read's names here, so the text and the run cannot drift); the full suite once per round.
# Rounds stay uncounted.
_rr = " ".join((root / "skills/review-phase/reference/rounds.md").read_text(encoding="utf-8").split())
for required in ("Rounds have no count.",
                 "A review with at least one *Must fix* runs its fix round with no stop, and the round takes the review's suggestions too",
                 "**A suggestion-only review passes with no round.** Its suggestions go to the accept question.",
                 "A re-read of a fix opens another round only for a regression (a case that passed at the round's start and fails at the tip: its probe exits 0, then 1, one run on each) or a finding over the existing Must-fix bar",
                 "The orchestrator, not the fixer, calls the bar from the reader's severity and the probe's exits at the round's start and the tip; exit 2 then 1 on a confirmed blocker or major counts as over it.",
                 "Anything else the re-read finds in the fix's lines is listed in the accept question, never fixed unasked and never filed without words.",
                 "It rides the accept stop the operator already gets: the gate's walkthrough on a required gate; on a waived gate the report stop, which comes before `review --verdict pass` when suggestions are open:",
                 # P152 review C02: the waived gate's stop is registered, so `next` prints WAITING ON OPERATOR at it (the
                 # kept probe runs this step as the text writes it, then the clearing line `next` prints, then the pass).
                 "`sikstack slice status <P>.REVIEW pending --stop-kind decision --on-words \"fix them: one fix and its check, ask again; accept: the words onto each listed ruling, the pass, close\"`.",
                 "(its ruling's `file` and `id`, where it has one)",
                 "**\"Fix them\"** runs one fix and its check, then the accept is asked again",
                 "**An accept with no word on them files them,** each as an agenda item; then the pass is recorded. On a waived gate its literal words, even a bare \"accept\", go onto each ruling the question listed, as `outcome: agenda` with `words: operator: \"<their words>\"`; on a required gate those rulings stay `decision`, settled by the gate's words.",
                 "its kept probe exits 1 before the fix and 0 after; the blind reader, not the fixer, reads the fix diff, once, under the re-read rule above; the fix is small: it touches only files the phase already changed, adds no file outside them and changes no shared contract.",
                 "A finding against the shared contract, one needing a design choice, or a fix outside those files gets its own fix slice.",
                 "Return `fixed_in_review` (the fix slice ids, in order); the review's own `check --record` need not hold while they are `todo`.",
                 "A fix, in the review or in a fix slice, runs only its fast checks. The full suite runs once per round, at the round's final tip, after the reader returns."):
    assert required in _rr, ("rounds.md", required)
import ast as _ast
_split_src = (root / "tests/review_fix_split_test.py").read_text(encoding="utf-8")
_recipe = next(_ast.literal_eval(n.value) for n in _ast.parse(_split_src).body
               if isinstance(n, _ast.Assign) and getattr(n.targets[0], "id", "") == "RECIPE")
assert len(_recipe) >= 10 and all(f"`{c}`" in _rr for c in _recipe.values()), ("rounds.md: the recipe Test 90 runs", _recipe)
for _f, required in (("skills/review-phase/SKILL.md", "no source edits but those `reference/rounds.md` allows"),
                     ("skills/do-whole-phase/reference/review.md", "`${CLAUDE_PLUGIN_ROOT}/skills/review-phase/reference/rounds.md`"),
                     ("skills/do-whole-phase/reference/review.md", "the round's fix slices (`--kind fix`) take its suggestions too"),
                     ("skills/do-whole-phase/reference/review.md", "**`fixed_in_review`** (any verdict): commit those classes first and call the bar on the fix read, by `rounds.md`;"),
                     ("skills/do-whole-phase/reference/review.md", "it files the suggestions the question listed, their rulings left `decision` (`rounds.md`)."),
                     ("skills/do-whole-phase/reference/review.md", "recording the pass before the stop, or, when the accept question is open, after the word, the stop set by `rounds.md`;"),
                     ("skills/do-whole-phase/reference/review.md", "**Record it:** on a pass with no gate to open (waived), when the line above says (before its stop, or after the word), write"),
                     ("skills/do-whole-phase/playbooks/review.md", "`fixed_in_review`: the fix slice ids, in order, or `none`."),
                     ("skills/do-whole-phase/playbooks/fix.md", "Run only your fast checks: the full suite runs once per round, at the round's final tip, after the reader returns."),
                     ("skills/do-whole-phase/playbooks/fix.md", "A shrink that deletes a check carries every case that check caught into the matrix, each run green after"),
                     ("skills/pr/reference/close.md", "a waived gate: record the pass (after the word when the accept question is open: `../../review-phase/reference/rounds.md`)"),
                     ("skills/pr/reference/close.md", "on a waived gate, their word in the session, its literal words onto each ruling the question listed; it files the suggestions it was asked about, a required gate's rulings left `decision`"),
                     ("skills/read-code/SKILL.md", "an upheld one in changed lines is `fix` by a done fix slice, whose diff is read again, or on a waived gate `agenda` with their `words` (a required gate: a `decision`).")):
    assert required in " ".join((root / _f).read_text(encoding="utf-8").split()), (_f, required)
for _k, _v in LIVE.items():  # the 2026-12-10 rule that every suggestion is fixed unasked, in any phrasing
    if _k.startswith(f"{P}/skills/") or _k.startswith(f"{P}/agents/"):
        for _gone in ("Suggestions are taken unasked", "taken unasked in a fix slice", "Suggestions are taken unasked (a words-only"):
            assert _gone not in " ".join(_v.split()), (_k, "the unasked suggestion rule is back", _gone)
_wr_doc = " ".join(_re.search(r'^"""(.*?)"""', (root / "scripts/wf_record.py").read_text(encoding="utf-8"), _re.S).group(1).split())
for required in ("An upheld ruling's `run` is its kept reproduction: a command run from the phase folder, naming the reader's probe file the review copied to `topics/repro/<findings-file stem>/`",
                 "with `{<repo>}` (a `heads` key, `{host}` on a single-repo install) where that repo's checkout path goes, so it holds no machine path",
                 "Whoever reruns it puts each checkout's path in its `{<repo>}` (and, where it cannot `cd`, the phase folder's path before `topics/`; the probe reads no working folder).",
                 "(the findings file's `repro/C01.py` is `topics/repro/<its stem>/C01.py`)",
                 "It exits 0 when the problem is gone, 1 while it shows, 2 when it cannot run, its own failure (a crash, a missing tool or file) included; any other exit reads as 2.",
                 "A read at a head where a findings file of that name is already kept replaces that read whole: its findings file, its `topics/repro/<stem>/` folder and its rulings.",
                 "Every rewrite of the record carries each other earlier ruling, its `run` verbatim.",
                 "a ruling `fix` expects 0 once its fix slice has made the fix (that slice's own rerun included) and 1 before, any other upheld one 1 (its problem stays by design); 2 is reported, never a failure.",
                 "An upheld finding no probe can show (an instruction gap with no code path) has no `run`; its `why` says so."):
    assert required in _wr_doc, ("wf_record.py's docstring", required)
# Every slice works from the phase: the executor's body (every dispatch reads it, the code reader never does) names
# intent.md and the walkthrough beside the plan, leaves the how to it, and reruns what runs through its change (the
# kept reproductions by wf_record's `run` contract) before it returns; a side effect is fixed or reported, a reported
# one routed by *Nothing parks*. The fix playbook's narrowing lines are gone; the executor text covers both.
_se = " ".join((root / "agents/slice-executor.md").read_text(encoding="utf-8").split("\n---\n", 1)[1].split())
for required in ("Work from its `intent.md` (*Confirmed Intent*) and `topics/walkthrough.md`, when they exist, as well as `plan.md`: the plan names the goal and what must hold; the how is yours.",
                 "Before you return, find what runs through what you changed: its callers, the other states of that code, the walkthrough lines through it, and the kept reproductions",
                 "(each `run` in `topics/review-record.json` naming `topics/repro/`, by the `run` contract in `${CLAUDE_PLUGIN_ROOT}/scripts/wf_record.py`'s docstring: a ruling your slice fixes expects 0 once you fixed it).",
                 "Rerun them; one that fails (a kept `run`: misses that docstring's expected exit, not any non-zero exit), rerun on the base too, to tell a side effect from a problem the base had.",
                 "Fix a side effect of your change in the slice, or report it when fixing it would leave your goal. A problem the base already had is one line, never work you take on.",
                 "`rerun` (each run through your change, with its result), `side_effects` (each `fixed` or `reported`, or `none`)"):
    assert required in _se, ("slice-executor.md", required)
_fx = " ".join((root / "skills/do-whole-phase/playbooks/fix.md").read_text(encoding="utf-8").split())
assert "nothing beyond the class" not in _fx and "unchanged case the plan names" not in _fx, "fix.md narrows a fix to its plan again"
assert "A problem the base already had is one line in `result.md`, never work you take on." in _fx, "fix.md: the base's problem"
assert "with the repo's fast check over what runs through its change (callers, the other states of that code, the walkthrough lines through it);" \
    in " ".join((root / "skills/do-whole-phase/playbooks/decompose.md").read_text(encoding="utf-8").split()), "decompose.md: what runs through the change"
assert "`check`, commit. A `reported` side effect does not park (*Nothing parks*): it becomes a fix slice or an agenda item." \
    in " ".join((root / "skills/do-whole-phase/reference/verdicts.md").read_text(encoding="utf-8").split()), "verdicts.md: a reported side effect parks"
