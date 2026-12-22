#!/usr/bin/env bash
# The sikstack plugin's smoke suite: the engine (scripts/), the Claude Code adapter (adapters/claude_code/), the
# hooks (hooks/), and the shipped skills, agents and contract, checked from the plugin's own folder.
#
# Every workspace here is made the way a user makes one: `sikstack init` in a scratch git repo under $TMPDIR, so
# its state is that repo's `.sikstack/` (its own git repo, nested in the repo). A test that names a workspace `$F`
# means that `.sikstack/` folder, run from inside it (the engine walks up to the nearest `.sikstack/`, which is
# itself); the product repo around it is `$F/..`. Test numbers follow the workspace suite this was ported from
# (bootstrap_agentic_workspace's tests/retrofit_smoke.sh at v102).
#
# Cut with the installer (sikstack ships no installer: the plugin is the install, `sikstack init` makes the state):
#   1-3 (retrofit, its idempotence, a foreign scripts/workflow.py), 4 (docs seeding over a docs system),
#   6-7 (dual-apply and the built installer), 8 (an installer flag, retired), 15-16 (--nested installs and their --update),
#   12 (the at-root worktree: there is no at-root workspace any more; the nested worktree is 11, 14, 17 and 28),
#   and the install/--update/--to-multi-repo parts of 5, 17, 19, 23 and 25. Test 0's pins moved to
#   tests/static_pins.py, less the installer's own; Test 29 is new (the finder, init, the hooks, the shipped text), and
#   so are Test 30 (setup, the registration retry, the rules card), Test 31 (migrate from an old install), Test 32
#   (link through the connect page, and feedback, against the fake server), Test 33 (the design publish verbs against it) and
#   Test 34 (the cold set in cloud mode, run after Test 23) and Test 35 (the cold reads and `sikstack cold`, after 34),
#   Test 36 (the engine's agent behind the fake's Cloudflare gate, the 403 block reading and link --release),
#   Test 37 (an edge block in every form: Cloudflare's JSON problem, a page echoing the key, link's start and poll),
#   Test 38 (agenda-feedback: the linked project's feedback onto the agenda, against the fake's triage routes),
#   Test 39 (one link for design builds: the design-link stub, an old [design] table, run after Test 33),
#   Test 40 (the engine stamp, works/engine.json: an older engine refuses to write, a newer one raises it) and
#   Test 41 (the Migration notes after an update: the session-start hook's block and the first write's) and
#   Test 42 (one way to link, 0.13.0: the connect page with an address or none, the saved key, the re-key, jyhe 1 and 2) and
#   Test 43 (worktree phases in a linked multi-repo checkout, 0.14.0: checkout ids, the lease, project facts, teardown) and
#   Test 44 (link adopts the phases in flight, 0.14.0: the branch's truth paths and event lines, the lease, the refusals) and
#   Test 45 (the lease protocol, 0.14.0: reads run anywhere, commits wait per checkout, no move or non-parent release of a
#   leased phase, a lost reopen race sends nothing, the close in its checkout then the default's) and
#   Test 46 (a design stop links an unlinked workspace mid-slice, 0.14.0: the main checkout, a phase's worktree through
#   its default checkout, another's uncommitted change refused) and
#   Test 47 (tasks, 0.17.0: task new / done / drop, next's open_task= line, check's task files, a linked checkout) and
#   Test 48 (a slice start starts its phase, 0.20.0: planned to in_progress once, never backward, its readers) and
#   Test 49 (one project on two machines, 0.23.0: one phase per linked default stream, a leased-elsewhere phase's local
#   divergence put back, worktree teardown --lost) and
#   Test 50 (the lines that hold the cards' rules, 0.24.0: worktree hints, barrier advice, stop lines, route's playbook=,
#   a decomposition's end, pr check's commit scan) and
#   Test 51 (the move notice, 0.25.0: the SessionStart hook of an installed copy on an old GitHub marketplace) and
#   Test 52 (the writer, 0.30.0: sikstack-adapter write against a fake agy, and [writer] beside the route rows) and
#   Test 53 (the pass record, P125: topics/review-record.json refuses the pass, gate open, the close's pass and a pre-pass
#   pr record on R0 and R1 only; pr check prints no claims=; the findings parser on P124's findings) and
#   Test 54 (the guard's pass-record hold, P125: no push or draft of an unread PR branch, no Ready or merge before the pass).
#   Test 55 (pr base-in, 0.33.0: a branch takes its base in and a release-version clash settles itself; a clean merge
#   keeps the hold's read current, a merge that renumbers the release does not).
#   Test 57 (find, 0.40.0: past work as ranked record cards, local and linked; tests/find_test.py).
#   Test 62 (words or code, 0.47.0: phase scope --base/--head prints diff=words or diff=code, JS/TS and YAML comments and JS/TS test titles too; tests/diff_kind_test.py, tests/diff_kind_js_test.py).
#   Test 63 (the stamp alone, P172: in a linked checkout any engine, wherever it runs from, raises an older stamp and
#   writes nothing over a later one; P131's origin rule and its override are gone).
#   Test 69 (mirror, P131: a local, unlinked copy of every record, local and linked; tests/mirror_test.py).
#   Tests 79-81 (the private PR preview: a pass pushes nothing, pr preview, close's reread match, the guard's hold
#   before the word; tests/smoke/44-pr-preview.sh).
#   Tests 5b, 22b and 33b are the second halves of 5, 22 and 33, cut off when the suite was split into
#   area files (P126); Test 33c, Test 33's upload limits, was cut off later to keep its area file under the warning line.
#
# Usage:  bash plugins/sikstack/tests/smoke.sh        (alone in its shell call: never chained)
#         bash plugins/sikstack/tests/smoke.sh <test id>...   (those tests, each with the tests it needs, in suite order)
#         bash plugins/sikstack/tests/smoke.sh --list         (every test id, one line each, with the ids it needs)
#         python3 plugins/sikstack/tests/run_smoke.py         (the whole suite as independent units in parallel)
# Exit 0 if every check passes; non-zero otherwise (2: an unknown test id). Re-runnable; self-cleaning.

# The suite lives in tests/smoke/: lib.sh (the environment, the helpers and smoke_end) and the area files
# NN-<area>.sh, read in name order. A test is the block from its `echo "== Test <id>:` line to the next one.
# SMOKE_NEEDS names what a test reads that only an earlier test leaves (a workspace, a helper, a variable):
# "<id>:<id>,<id>". Every run assembles one script -- lib.sh sourced, the chosen blocks with their needs (closed
# over) in suite order, then smoke_end -- and runs it; no arguments chooses every test.
SMOKE_NEEDS="9:5 10:5,9 10b:5 10d:5 10e:5 10f:5,10e 11:5 41:40 5b:5 33b:33 33c:33 29b:29 80:79"
_smk_dir=$(mktemp -d) || exit 2
python3 - "$(cd "$(dirname "$0")" && pwd)" "$SMOKE_NEEDS" "$_smk_dir/smoke.sh" "$@" <<'PY'
import glob, os, re, shlex, sys
here, decl, out, *ids = sys.argv[1:]
area = os.path.join(here, "smoke")
order, blocks = [], {}
for path in sorted(glob.glob(os.path.join(area, "[0-9][0-9]-*.sh"))):
    lines = open(path, encoding="utf-8").read().split("\n")
    starts = [(i, m.group(1)) for i, l in enumerate(lines) if (m := re.match(r'echo "== Test ([0-9A-Za-z]+):', l))]
    for k, (i, t) in enumerate(starts):
        if t in blocks:
            print(f"smoke.sh: two blocks for test {t} (the second in {os.path.basename(path)})"); sys.exit(2)
        order.append(t)
        blocks[t] = lines[i:(starts[k + 1][0] if k + 1 < len(starts) else len(lines))]
if not order:
    print(f"smoke.sh: no test blocks in {area}/NN-*.sh"); sys.exit(2)
needs = {t: [] for t in order}
for d in decl.split():
    t, _, ns = d.partition(":")
    if t not in needs or any(n not in needs for n in ns.split(",")):
        print(f"smoke.sh: SMOKE_NEEDS names a test with no block here: {d}"); sys.exit(2)
    needs[t] = ns.split(",")
def closure(t, seen):
    for n in needs[t]:
        if n not in seen:
            seen.add(n); closure(n, seen)
    return seen
if ids == ["--list"]:
    print("\n".join(f"{t}:" + "".join(" " + n for n in order if n in closure(t, set())) for t in order)); sys.exit(3)
unknown = [t for t in ids if t not in needs]
if unknown:
    print(f"smoke.sh: no test {' '.join(unknown)} (smoke.sh --list names them)"); sys.exit(2)
ws = os.path.realpath(os.path.dirname(out))
while not os.path.isdir(os.path.join(ws, ".sikstack")) and os.path.dirname(ws) != ws:
    ws = os.path.dirname(ws)
if os.path.isdir(os.path.join(ws, ".sikstack")):
    print(f"smoke.sh: the scratch folder {os.path.dirname(out)} is inside the workspace {ws}/.sikstack: "
          "set TMPDIR to a folder outside every workspace"); sys.exit(2)
chosen = set(ids or order)
for t in ids: closure(t, chosen)
head = ["#!/usr/bin/env bash", f"SMOKE_DIR={shlex.quote(area)}", '. "$SMOKE_DIR/lib.sh"']
body = head + [l for t in order if t in chosen for l in blocks[t]] + ["smoke_end"]
open(out, "w", encoding="utf-8").write("\n".join(body) + "\n")
PY
_smk_rc=$?
if [ "$_smk_rc" = 0 ]; then
  # The tests start in that scratch folder, with no workspace above it (checked above) and no SIKSTACK_ROOT, as in CI:
  # an engine a test imports in-process never finds the caller's workspace by chance.
  _smk_plugin=$(cd "${SMOKE_PLUGIN_DIR:-$(dirname "$0")/..}" && pwd) \
    && ( cd "$_smk_dir" && unset SIKSTACK_ROOT && SMOKE_PLUGIN_DIR="$_smk_plugin" bash smoke.sh ); _smk_rc=$?
elif [ "$_smk_rc" = 3 ]; then _smk_rc=0; fi
rm -rf "$_smk_dir"; exit "$_smk_rc"
