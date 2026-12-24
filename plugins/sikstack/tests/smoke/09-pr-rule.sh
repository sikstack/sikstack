# tests/smoke/09-pr-rule.sh: the PR rule. Test 19.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 19: P51 PR rule v1 -- the pr block and its commands, pr check's size/budgets/leaks/headings, the pass guard, validate and next, the draft due at the would-pass and its open steps (a REVIEW stop halts a run), the pr skill and the PR reader's retirement, the team-rule banner, the symlinked skills exclude, the root linguist lines, the _is_ancestor regression; zero GitHub writes =="
# Tiny and core only. Every remote is local (a bare origin) and gh is a stub on PATH: nothing reaches GitHub.
pr_t0=$(date +%s)
newtmp PRW; PRR="$PRW/ws"
mkhost "$PRR" > "$PRW/install.txt" 2>&1 || bad "pr probe: the fresh install failed"
PRG="$PRW/gh"; mkdir -p "$PRG"; printf '#!/bin/sh\nprintf "%%s\\n" "$*" >> "%s/gh.log"\necho "stub: no such PR" >&2; exit 1\n' "$PRG" > "$PRG/gh"; chmod +x "$PRG/gh"
pw() { ( cd "$PRR" && PATH="$PRG:$PATH" python3 "$(wf_entry "$1")" "$@" ); }
pgit() { git -C "$PRR" "$@"; }
pgit config user.email smoke@example.invalid; pgit config user.name smoke
mkdir -p "$PRR/src" "$PRR/tests" "$PRR/gen"; printf 'gen/** linguist-generated=true\n' >> "$PRR/.gitattributes"
seq 1 50 | sed 's/^/old /' > "$PRR/src/old.py"; printf 'a\nb\nc\n' > "$PRR/src/app.py"; printf '{}\n' > "$PRR/package-lock.json"
( cd "$PRR/.sikstack" && git add -A && git commit -q --allow-empty -m baseline && cd .. && git add -A && git commit -q --allow-empty -m baseline ) >/dev/null 2>&1 || bad "pr probe: baseline commit failed"
# (1) phase new stamps the empty pr block.
pw phase new --phase P1 --name "PR probe" --objective "toy" >/dev/null 2>&1 && ( cd "$PRR/.sikstack" && git add -A && git commit -q --allow-empty -m p1 && cd .. && git add -A && git commit -q --allow-empty -m p1 ) >/dev/null 2>&1
[ "$(phase_field "$PRR" P1 pr)" = '{"branches": [], "waived": null}' ] && ok "phase new stamps pr = {branches: [], waived: null}" || bad "phase new pr block wrong: $(phase_field "$PRR" P1 pr)"
# (2) pr branch: three refusals leave phase.json byte-identical; then it cuts and records the branch.
pgit branch feat/other main
h0=$(sha "$PRR/.sikstack/works/phases/active/P1/phase.json")
pw pr branch P1 --name feat/other > "$PRW/r1.txt" 2>&1; r1=$?
pw pr branch P1 --name main > "$PRW/r2.txt" 2>&1; r2=$?
echo dirty >> "$PRR/src/app.py"; pw pr branch P1 --name feat/b > "$PRW/r3.txt" 2>&1; r3=$?; pgit checkout -q -- src/app.py
h1=$(sha "$PRR/.sikstack/works/phases/active/P1/phase.json")
b_out=$(pw pr branch P1 --name feat/a 2>&1); b_rc=$?
[ "$r1" -eq 1 ] && grep -q "already exists .* is not checked out there" "$PRW/r1.txt" && [ "$r2" -eq 1 ] && grep -q "that is the base or default branch itself" "$PRW/r2.txt" \
  && [ "$r3" -eq 1 ] && grep -q "uncommitted tracked changes a switch would carry onto feat/b: src/app.py" "$PRW/r3.txt" && [ "$h0" = "$h1" ] \
  && [ "$b_rc" -eq 0 ] && printf '%s\n' "$b_out" | grep -qx 'pr_branch=host:feat/a base=main' && [ "$(pgit branch --show-current)" = feat/a ] \
  && [ "$(phase_field "$PRR" P1 pr.branches.0.branch)" = '"feat/a"' ] && [ "$(phase_field "$PRR" P1 pr.branches.0.url)" = null ] \
  && ok "pr branch refuses an existing unchecked-out branch, the default branch and a dirty tracked tree (phase.json byte-identical), then cuts feat/a from main and records it" \
  || bad "pr branch wrong (rc $r1/$r2/$r3/$b_rc, sha $h0 -> $h1) -- $(cat "$PRW/r1.txt" "$PRW/r2.txt" "$PRW/r3.txt") / $b_out"
# (3) pr check size: a generated file, a lockfile, a deletion and a binary are excluded; test lines count.
seq 1 30 > "$PRR/gen/out.txt"; printf '{"a":1}\n' > "$PRR/package-lock.json"; pgit rm -q src/old.py; printf '\000\001\002bin' > "$PRR/src/logo.bin"
seq 1 20 | sed 's/^/assert /' > "$PRR/tests/test_app.py"; printf 'd\ne\n' >> "$PRR/src/app.py"
( cd "$PRR" && git add gen src tests package-lock.json && git commit -qm "feat: toy" ) >/dev/null 2>&1 || bad "pr probe: product commit failed"
# the review's record (P125): the pass and the pre-pass pr record read it; pr check prints no claims= line
mkrec "$PRR" P1
c_out=$(pw pr check P1 2>&1); c_rc=$?
[ "$c_rc" -eq 0 ] && printf '%s\n' "$c_out" | grep -qx 'size=22 size_status=info' && ! printf '%s\n' "$c_out" | grep -q '^claim' \
  && printf '%s\n' "$c_out" | grep -qx 'size_excluded=4 files (generated 1, lockfiles 1, deleted 1, binary 1; counted 2 files)' \
  && printf '%s\n' "$c_out" | grep -qx 'pr_check=host:feat/a base=main' && printf '%s\n' "$c_out" | grep -q '^body=missing (topics/pr-body.md)$' \
  && printf '%s\n' "$c_out" | grep -qx 'pr_check=warn' \
  && ok "pr check size excludes the generated file, the lockfile, the deletion and the binary (size_excluded=4) and counts the test lines; the label is host:, and a missing default body is body=missing and pr_check=warn (exit 0), never pass; no claims= line" || bad "pr check size or missing-body verdict wrong (rc=$c_rc) -- $c_out"
# (4)(5) bodies in the older format, which still pass: the two budgets, the leaks, the warn, the passes, and a team template's headings.
python3 - "$PRW" <<'PY'
import sys
d = sys.argv[1]
def body(review="Check the parser.", changed="The parser reads two more lines.", why="It needed them.", extra="", order=None):
    secs = {"Summary": "Adds two lines to the toy app.", "Review": review, "What is changed": changed, "Why": why, "Related issue": "None."}
    return "".join(f"## {h}\n\n{secs[h]}\n\n" for h in (order or list(secs))) + extra
bodies = {"ok": body(), "visible": body(changed="word " * 720),
          "whole": body(extra="<!--\n" + "word " * 1300 + "\n-->\n"), "phase": body(why="It was planned in P51."),
          "path": body(why="See workflow/docs/current/qa.md."), "warn": body(why="One slice was enough."),
          "sik": body(why="Moved the notes under .sikstack/works/ for later."), "sikbare": body(why="The `.sikstack` folder holds them."),
          "pass": body(why="The S3 bucket p95 latency dropped, as sikstack and foo.sikstack.dev measured."),
          "domain": body(why="It serves sikstack.com and *.sikstack.com (the wildcard certificate)."),
          "sikparen": body(why="The notes stay in the workspace (.sikstack)."),
          "order": body(order=["Summary", "Review", "Why", "What is changed", "Related issue"]),
          "missing": body(order=["Summary", "Review", "What is changed", "Why"])}
for k, v in bodies.items():
    open(f"{d}/body-{k}.md", "w").write(v)
PY
pcb() { pw pr check P1 --body "$PRW/body-$1.md" > "$PRW/check-$1.txt" 2>&1; printf '%s' "$?"; }
pcl() { grep -qx "$2" "$PRW/check-$1.txt"; }
if [ "$(pcb ok)" = 0 ] && pcl ok 'pr_check=pass' && pcl ok 'headings=ok' && pcl ok 'leaks=none' \
    && [ "$(pcb visible)" = 1 ] && pcl visible 'visible=[0-9]*/3500 over' \
    && [ "$(pcb whole)" = 1 ] && pcl whole 'whole=[0-9]*/6000 over' && pcl whole 'visible=[0-9]*/3500 ok' \
    && [ "$(pcb phase)" = 1 ] && grep -q '^leak=phase_id:P51 ' "$PRW/check-phase.txt" && [ "$(pcb path)" = 1 ] && grep -q '^leak=workspace_path:workflow/ ' "$PRW/check-path.txt" \
    && [ "$(pcb sik)" = 1 ] && grep -q '^leak=workspace_path:.sikstack ' "$PRW/check-sik.txt" && [ "$(pcb sikbare)" = 1 ] && grep -q '^leak=workspace_path:.sikstack ' "$PRW/check-sikbare.txt" \
    && [ "$(pcb warn)" = 0 ] && grep -q '^leak_warn=slice x1 ' "$PRW/check-warn.txt" && pcl warn 'pr_check=warn' \
    && [ "$(pcb pass)" = 0 ] && pcl pass 'leaks=none' && pcl pass 'pr_check=pass' \
    && [ "$(pcb domain)" = 0 ] && pcl domain 'leaks=none' && [ "$(pcb sikparen)" = 1 ] && grep -q '^leak=workspace_path:.sikstack ' "$PRW/check-sikparen.txt"; then
  ok "pr check bodies: a body in the older format passes, each of the two budgets fails over and passes within; P51, workflow/ and .sikstack (as a path, bare or in parentheses) fail; 'slice' alone warns (exit 0); 'S3 bucket', 'p95', the plain word sikstack and the domains sikstack.com and *.sikstack.com pass"
else bad "pr check body checks wrong -- $(for k in ok visible whole phase path sik sikbare warn pass domain sikparen; do printf '[%s] %s ' "$k" "$(grep -E 'visible=|whole=|leak|headings|pr_check=' "$PRW/check-$k.txt" | tr '\n' ' ')"; done)"; fi
mkdir -p "$PRR/.github"; printf '## Summary\n\n## What is changed\n\n## Why\n\n## Related issue\n' > "$PRR/.github/pull_request_template.md"
if [ "$(pcb ok)" = 0 ] && pcl ok 'template=.github/pull_request_template.md' && [ "$(pcb order)" = 1 ] && pcl order 'headings=order:Why' \
    && [ "$(pcb missing)" = 1 ] && pcl missing 'headings=missing:Related issue' && pcl missing 'template=.github/pull_request_template.md'; then
  ok "pr check headings: out-of-order and missing headings fail against the team's template too, and a body keeping its order passes"
else bad "pr check template headings wrong -- $(cat "$PRW/check-ok.txt" "$PRW/check-order.txt" "$PRW/check-missing.txt")"; fi
# (5b) the body format of the pr skill's body.md: the template as shipped and a filled one pass, fold included; any section but
# Proof may be left out; two swapped ones fail; ids and workspace paths leak as in any body, inside the fold too; a team's template still decides.
python3 - "$PRW" "$PLUGIN/skills/pr/reference/body.md" <<'PY' || bad "pr probe: body.md's template was not read"
import re, sys
d, doc = sys.argv[1:]
top = '> **Asked:** "can the export keep my column order?"\n\n**Now:** an export keeps the column order of the screen.\n\n'
secs = {
    "Your call": "1. Change old saved exports too? Yes rewrites each file once. **Recommended: no.**",
    "Proof": "| Should be true | Shown by | Result |\n|---|---|---|\n| The order is kept | export test, 3 orders | pass |\n"
             "| An empty table still exports | export test, no rows | pass |\n\n**Not proven:** nothing ran on a table over 1 GB.",
    "If it goes wrong": "- **Reaches:** everyone who exports, at their next export.\n- **Undo:** revert; saved files stay readable.",
    "Worth reading yourself": "- `src/export.py`: where the order is read."}
fold = "<details><summary>For the next agent</summary>\n\nThe order is read at export time; storing it with the table lost: two writers.\n</details>\n"
def body(order=tuple(secs), tail=fold):
    return top + "".join(f"## {h}\n{secs[h]}\n\n" for h in order) + tail
y, p, w, r = secs
bodies = {"new": body(), "no-call": body((p, w, r)), "no-wrong": body((y, p, r)), "no-read": body((y, p, w)), "no-fold": body(tail=""),
          "only-proof": body((p,), ""), "no-proof": body((y, w, r)), "swap": body((p, y, w, r)), "swap-end": body((y, p, r, w)), "done": "Done.\n",
          "new-id": body(tail=fold.replace("two writers", "see P51")), "new-dir": body() + "See .sikstack/works/.\n", "new-file": body() + "See plan.md.\n",
          "template": re.search(r"^\x60{4}markdown\n(.*?\n)\x60{4}$", open(doc, encoding="utf-8").read(), re.M | re.S).group(1)}
for k, v in bodies.items():
    open(f"{d}/body-{k}.md", "w", encoding="utf-8").write(v)
PY
nb_bad=""; nb() { local rc; rc=$(pcb "$1"); [ "$rc" = "$2" ] && grep -q "$3" "$PRW/check-$1.txt" || nb_bad="$nb_bad [$1: rc $rc, wanted $2 and $3: $(grep -E 'headings|leak|visible|pr_check=[pwf]' "$PRW/check-$1.txt" | tr '\n' ' ')]"; }
nb new 1 '^headings=missing:Summary,missing:What is changed'   # the team's template is still there
rm -f "$PRR/.github/pull_request_template.md"
for k in template new no-call no-wrong no-read no-fold only-proof; do nb "$k" 0 '^headings=ok$'; nb "$k" 0 '^pr_check=pass$'; done
nb no-proof 1 '^headings=missing:Proof$'; nb done 1 '^headings=missing:Proof$'; nb swap 1 '^headings=order:Proof$'; nb swap-end 1 '^headings=order:Worth reading yourself$'
nb new-id 1 '^leak=phase_id:P51 '; nb new-dir 1 '^leak=workspace_path:.sikstack '; nb new-file 1 '^leak=workspace_file:plan.md '
[ -z "$nb_bad" ] && ok "pr check takes body.md's template and a body filled from it, whole or without any one section but Proof; no Proof (or a bare \"Done.\") and two swapped sections fail; an id, .sikstack/ or plan.md leaks, in the fold too; a team's template still decides the headings" \
  || bad "pr check on the body format --$nb_bad"
# (F2) a missing --body file fails; by hand (no phase) a clean --body passes against the default branch; no phase and no
# --body is refused in one line naming both forms, writing nothing. Size has no default limit (D4 amended): a big branch with a
# clean body is info and passes; only a team's --limit warns (over), on either route; a 0 or non-integer limit is refused.
pw pr check P1 --body "$PRW/no-such-body.md" > "$PRW/check-nobody.txt" 2>&1; a4=$?
pw pr check --body "$PRW/body-ok.md" > "$PRW/check-hand.txt" 2>&1; a6=$?
e0=$(sha "$PRR/.sikstack/works/events.jsonl"); pw pr check > "$PRW/check-none.txt" 2>&1; a7=$?; e1=$(sha "$PRR/.sikstack/works/events.jsonl")
{ pgit switch -qc feat/big && seq 1 1100 > "$PRR/src/big.py" && pgit add src/big.py && pgit commit -qm "feat: big" && pgit switch -q feat/a; } >/dev/null 2>&1
pw pr check --body "$PRW/body-ok.md" --branch feat/big > "$PRW/check-big.txt" 2>&1; a8=$?
pw pr check --body "$PRW/body-ok.md" --branch feat/big --limit 400 > "$PRW/check-lim.txt" 2>&1; a9=$?
pw pr check P1 --body "$PRW/body-ok.md" --limit 400 > "$PRW/check-limok.txt" 2>&1; a10=$?
pw pr check P1 --body "$PRW/body-ok.md" --limit 10 > "$PRW/check-limph.txt" 2>&1; a11=$?
pw pr check P1 --body "$PRW/body-ok.md" --limit 0 > "$PRW/check-lim0.txt" 2>&1; a12=$?
pw pr check --body "$PRW/body-ok.md" --limit 4k > "$PRW/check-limx.txt" 2>&1; a13=$?
if [ "$a4" = 1 ] && pcl nobody "body=missing ($PRW/no-such-body.md)" && pcl nobody 'pr_check=fail' \
    && [ "$a6" = 0 ] && pcl hand 'pr_check=host:feat/a base=main' && pcl hand 'note=by hand (no phase) -- measured feat/a against the default branch main' \
    && pcl hand 'size=22 size_status=info' && pcl hand 'headings=ok' && pcl hand 'pr_check=pass' \
    && [ "$a7" -ne 0 ] && [ "$(wc -l < "$PRW/check-none.txt" | tr -d ' ')" = 1 ] && grep -q 'pr check <P>' "$PRW/check-none.txt" && grep -q 'pr check --body <file>' "$PRW/check-none.txt" && [ "$e0" = "$e1" ] \
    && [ "$a8" = 0 ] && grep -q '^size=1[0-9][0-9][0-9] size_status=info$' "$PRW/check-big.txt" && pcl big 'pr_check=pass' && ! grep -qE '^size_over=|target=|flag=' "$PRW/check-big.txt" \
    && [ "$a9" = 0 ] && grep -q '^size=1[0-9][0-9][0-9] limit=400 size_status=over$' "$PRW/check-lim.txt" && grep -q '^size_over=[0-9]* changed lines over the team' "$PRW/check-lim.txt" && pcl lim 'pr_check=warn' \
    && [ "$a10" = 0 ] && pcl limok 'size=22 limit=400 size_status=ok' && pcl limok 'pr_check=pass' \
    && [ "$a11" = 0 ] && pcl limph 'size=22 limit=10 size_status=over' && pcl limph 'size_over=12 changed lines over the team'"'"'s limit of 10 -- split it into a stack (pr branch --base) or a series, or name the exception in the body' && pcl limph 'pr_check=warn' \
    && [ "$a12" = 1 ] && [ "$(wc -l < "$PRW/check-lim0.txt" | tr -d ' ')" = 1 ] && grep -q '^pr check --limit 0: refused' "$PRW/check-lim0.txt" \
    && [ "$a13" = 1 ] && [ "$(wc -l < "$PRW/check-limx.txt" | tr -d ' ')" = 1 ] && grep -q '^pr check --limit 4k: refused' "$PRW/check-limx.txt"; then
  ok "pr check: a missing --body file fails (exit 1); by hand with no phase, a clean --body on feat/a passes against the default branch main; no phase and no --body is refused in one line naming both forms, writing nothing; with no team limit a 1,000-line branch is size_status=info and passes; a team --limit warns over it (by hand and in a phase, with size_over=) and is ok within it; --limit 0 and 4k are refused in one line"
else bad "pr check missing --body / by-hand route / size limit wrong (rc $a4/$a6/$a7/$a8/$a9/$a10/$a11/$a12/$a13) -- $(cat "$PRW/check-nobody.txt" "$PRW/check-hand.txt" "$PRW/check-none.txt" "$PRW/check-big.txt" "$PRW/check-lim.txt" "$PRW/check-limok.txt" "$PRW/check-limph.txt" "$PRW/check-lim0.txt" "$PRW/check-limx.txt")"; fi
# (6a) each branch opens as a draft when the review would pass: while the REVIEW runs with a branch unopened, next prints
# pr_draft=due; while the REVIEW is pending (a decision on a waived gate, or an operator-action), next prints no due line.
{ pw slice finish P1.DECOMP --outcome cut && pw gate P1 waive --note toy && pw slice start P1.REVIEW \
  && : > "$PRR/.sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md"; } >/dev/null 2>&1 \
  || bad "pr probe: could not bring P1 to its review"
P1D="$PRR/.sikstack/works/phases/active/P1"; gsig() { cat "$P1D/phase.json" "$PRR/.sikstack/works/events.jsonl" "$P1D/slices/P1.REVIEW/slice.json" | sha_stdin; }
plain=$(pw next 2>&1)
if printf '%s\n' "$plain" | grep -q '^pr_draft=due -- when the review would pass: push each branch and open it as a draft (pr skill: Open the drafts).*; a repo recorded team (pr team) pushes and opens nothing before that accept$' \
    && printf '%s\n' "$plain" | grep -qx 'pr_branch=host:feat/a base=main url=none'; then
  ok "while a waived gate's REVIEW runs with a branch unopened, next prints pr_branch= and pr_draft=due, which holds a team repo until the accept"
else bad "the draft's due line wrong -- next: $plain"; fi

pw slice status P1.REVIEW pending --stop-kind decision --on-words "an answer resumes it" >/dev/null 2>&1; nx_d=$(pw next 2>&1)
pw slice status P1.REVIEW in_progress >/dev/null 2>&1
pw slice status P1.REVIEW pending --stop-kind operator-action --on-words "gh auth login resumes the open" >/dev/null 2>&1; nx_o=$(pw next 2>&1)
pw slice status P1.REVIEW in_progress >/dev/null 2>&1
u_out=$(pw pr record P1 --url https://github.com/example/toy/pull/1 2>&1); nx_u=$(pw next 2>&1)
if printf '%s\n' "$nx_d" | grep -qx 'waiting_on_operator=P1.REVIEW' && ! printf '%s\n' "$nx_d" | grep -q '^pr_draft=' \
    && printf '%s\n' "$nx_o" | grep -qx 'waiting_on_operator=P1.REVIEW' && ! printf '%s\n' "$nx_o" | grep -q '^pr_draft=' \
    && printf '%s\n' "$nx_u" | grep -qx 'pr_branch=host:feat/a base=main url=https://github.com/example/toy/pull/1' && ! printf '%s\n' "$nx_u" | grep -q '^pr_draft=\|^pr_push='; then
  ok "a REVIEW stop on a waived gate (decision, or an operator-action) is a stop next waits on, and next prints no due line while the REVIEW is pending (D120; it prints while in_progress and in_review); once pr record --url ran, next prints the url and no due line"
else bad "REVIEW stop / url wrong -- decision: $nx_d / operator-action: $nx_o / url: $nx_u"; fi
{ pw slice status P1.REVIEW in_progress && pw review P1 --verdict pass; } > "$PRW/pass1.txt" 2>&1 \
  && grep -q '^phase P1 review: pass' "$PRW/pass1.txt" && ! grep -q '^advice: pr_' "$PRW/pass1.txt" && printf '%s\n' "$u_out" | grep -q '^advice: the PR.s state was not read (gh pr failed: stub: no such PR)' \
  && ok "with the PR's URL recorded the pass records with no pr_ advice; gh answering no PR, pr record --url records the URL with an advice line" || bad "pass after pr record --url wrong -- $u_out / $(cat "$PRW/pass1.txt")"
( cd "$PRR/.sikstack" && git add -A && git commit -q --allow-empty -m "p1 done" && cd .. && git add -A && git commit -q --allow-empty -m "p1 done" ) >/dev/null 2>&1
# (6b) an unopened PR at a pass is advice: a recorded branch with no URL, and an empty block with committed product files,
# each pass with one advice: pr_draft=due line; pr branch records the checked-out branch.
pw phase new --phase P2 --name "PR probe 2" --objective "toy" >/dev/null 2>&1; ( cd "$PRR/.sikstack" && git add -A && git commit -q --allow-empty -m p2 && cd .. && git add -A && git commit -q --allow-empty -m p2 && git switch -qc feat/c \
  && echo more >> src/app.py && git add src && git commit -qm "feat: more" ) >/dev/null 2>&1
{ pw slice finish P2.DECOMP --outcome cut && pw gate P2 waive --note toy && pw slice start P2.REVIEW && : > "$PRR/.sikstack/works/phases/active/P2/slices/P2.REVIEW/result.md"; } >/dev/null 2>&1
k_out=$(pw pr branch P2 --name feat/c 2>&1); pw slice status P2.REVIEW in_review >/dev/null 2>&1; nx2=$(pw next 2>&1)
mkrec "$PRR" P2; e_out=$(pw review P2 --verdict pass 2>&1); e_rc=$?
( cd "$PRR/.sikstack" && git add -A && git commit -q --allow-empty -m "p2 done" && cd .. && git add -A && git commit -q --allow-empty -m "p2 done" ) >/dev/null 2>&1
pw phase new --phase P5 --name "PR probe 5" --objective "toy" >/dev/null 2>&1; ( cd "$PRR/.sikstack" && git add -A && git commit -q --allow-empty -m p5 && cd .. && git add -A && git commit -q --allow-empty -m p5 \
  && echo five >> src/app.py && git add src && git commit -qm "feat: five" ) >/dev/null 2>&1
{ pw slice finish P5.DECOMP --outcome cut && pw gate P5 waive --note toy && pw slice start P5.REVIEW && : > "$PRR/.sikstack/works/phases/active/P5/slices/P5.REVIEW/result.md"; } >/dev/null 2>&1
mkrec "$PRR" P5; f_out=$(pw review P5 --verdict pass 2>&1); f_rc=$?
if printf '%s\n' "$k_out" | grep -q '^pr branch: feat/c recorded (already checked out)' && printf '%s\n' "$nx2" | grep -q '^pr_draft=due ' \
    && [ "$e_rc" -eq 0 ] && printf '%s\n' "$e_out" | grep -q '^phase P2 review: pass' && printf '%s\n' "$e_out" | grep -q '^advice: pr_draft=due -- host:feat/c (base main) has no PR: push it and open it as a draft (pr skill: Open the drafts; close P2 prints the commands), or sikstack pr record P2 --waive' \
    && [ "$f_rc" -eq 0 ] && printf '%s\n' "$f_out" | grep -q '^phase P5 review: pass' && printf '%s\n' "$f_out" | grep -q '^advice: pr_draft=due -- phase P5 changed 1 product file(s) (phase scope P5) but records no PR branch'; then
  ok "an unopened PR at a pass is advice: pr branch records a checked-out branch and next prints pr_draft=due (REVIEW in_review); the pass with that branch unopened, and a pass with an empty block over committed product files, each record with one advice: pr_draft=due line"
else bad "the pr_draft advice at a pass wrong (rc $e_rc/$f_rc) -- $k_out / $nx2 / $e_out / $f_out"; fi
( cd "$PRR/.sikstack" && git add -A && git commit -q --allow-empty -m "p5 done" && cd .. && git add -A && git commit -q --allow-empty -m "p5 done" ) >/dev/null 2>&1
# (6c) an uncleared required gate still refuses with the PR waived; (6d) a phase with
# no pr block (an older phase) passes as before and prints no pr line.
{ pw phase new --phase P3 --name "PR probe 3" --objective "toy" && pw slice finish P3.DECOMP --outcome cut && pw gate P3 require \
  && pw slice start P3.REVIEW && : > "$PRR/.sikstack/works/phases/active/P3/slices/P3.REVIEW/result.md" && pw pr record P3 --waive --note "toy"; } >/dev/null 2>&1
q_out=$(pw review P3 --verdict pass 2>&1); q_rc=$?; nx3=$(pw next 2>&1)
pw gate P3 open --walkthrough "probe" >/dev/null 2>&1
[ "$q_rc" -ne 0 ] && printf '%s\n' "$q_out" | grep -q 'gate P3 open --walkthrough' && printf '%s\n' "$nx3" | grep -qx 'pr_waived=toy' \
  && ok "an uncleared required acceptance gate still refuses the pass with the PR waived (next prints pr_waived=)" || bad "required gate with a waived PR wrong (rc=$q_rc) -- $q_out / $nx3"
w_out=$( { pw gate P3 clear --words accept && pw review P3 --verdict pass; } 2>&1 ); w_rc=$?
[ "$w_rc" -eq 0 ] && printf '%s\n' "$w_out" | grep -q '^pr: waived (toy) -- pass recorded without a PR' && ! printf '%s\n' "$w_out" | grep -q '^advice: pr_' \
  && ok "cleared with words, the waived PR's pass records with its pr: waived line and no pr_ advice" || bad "the waived pass wrong (rc $w_rc) -- $w_out"
{ pw phase new --phase P4 --name "Old phase" --objective "toy" && python3 - "$PRR/.sikstack/works/phases/active/P4/phase.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d.pop("pr"); d.pop("pass_record"); json.dump(d, open(sys.argv[1], "w"), indent=2)
PY
} >/dev/null 2>&1
( cd "$PRR/.sikstack" && git add -A && git commit -q --allow-empty -m p4 && cd .. && git add -A && git commit -q --allow-empty -m p4 && echo again >> src/app.py && git add src && git commit -qm "feat: again" ) >/dev/null 2>&1
{ pw slice finish P4.DECOMP --outcome cut && pw gate P4 waive --note toy && pw slice start P4.REVIEW && : > "$PRR/.sikstack/works/phases/active/P4/slices/P4.REVIEW/result.md"; } >/dev/null 2>&1
nx4=$(pw next 2>&1); o_out=$(pw review P4 --verdict pass 2>&1); o_rc=$?
[ "$o_rc" -eq 0 ] && ! printf '%s\n' "$nx4" | grep '^pr_' | grep -qv '^pr_open=P1 ' && ! printf '%s\n' "$o_out" | grep -q '^pr' \
  && ok "a phase with no pr block (created before P51) passes as before, and next prints no pr line for it (P52: only the other phase's pr_open= line)" || bad "an older phase changed (rc=$o_rc) -- $nx4 / $o_out"
# (7) validate flags a malformed pr block (an unknown key, a duplicate pair, a bad URL, a repo at root) and a malformed pr_rules.
cp "$P1D/phase.json" "$PRW/p1.json"
pr_bad() { python3 - "$P1D/phase.json" "$1" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); b = d["pr"]; e = b["branches"][0]
kind = sys.argv[2]
if kind == "key": b["extra"] = 1
elif kind == "dup": b["branches"].append(dict(e))
elif kind == "url": e["url"] = "ftp://example/x"
elif kind == "repo": e["repo"] = "nosuch"
json.dump(d, open(sys.argv[1], "w"), indent=2)
PY
pw check --no-rebuild > "$PRW/val-$1.txt" 2>&1; v=$?; cp "$PRW/p1.json" "$P1D/phase.json"; printf '%s' "$v"; }
vk=$(pr_bad key); vd=$(pr_bad dup); vu=$(pr_bad url); vr=$(pr_bad repo)
PRM="$PRR/.sikstack/.agentic-nested.json"; cp "$PRM" "$PRW/marker.json"   # nested: the rules live in the marker's pr_rules key
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["pr_rules"]={"decided": {}}; json.dump(d, open(sys.argv[1], "w"), indent=2)' "$PRM"
pw check --no-rebuild > "$PRW/val-rules.txt" 2>&1; vp=$?; cp "$PRW/marker.json" "$PRM"
if [ "$vk" != 0 ] && [ "$vd" != 0 ] && [ "$vu" != 0 ] && [ "$vr" != 0 ] && [ "$vp" -ne 0 ] && grep -q 'pr: unknown field(s) extra' "$PRW/val-key.txt" \
    && grep -q 'host:feat/a is recorded twice' "$PRW/val-dup.txt" && grep -q "url 'ftp://example/x' must be null or an http(s) URL" "$PRW/val-url.txt" \
    && grep -q "repo 'nosuch': this install has no repos registry" "$PRW/val-repo.txt" && grep -q '.agentic-nested.json: pr_rules.decided must be a list' "$PRW/val-rules.txt" && pw check --no-rebuild >/dev/null 2>&1; then
  ok "validate flags a malformed pr block (unknown key, duplicate pair, non-http(s) URL, a repo with no registry) and a malformed pr_rules, and passes once restored"
else bad "validate missed a malformed pr block or pr_rules (rc $vk/$vd/$vu/$vr/$vp) -- $(for k in key dup url repo rules; do printf '[%s] %s ' "$k" "$(grep -i 'pr' "$PRW/val-$k.txt" | head -2 | tr '\n' ' ')"; done)"; fi
# (8 stub) the pr skill's open steps, parsed from its close checklist (reference/close.md, Open the drafts), run against a
# local bare origin and a stub gh: the push lands the branch, then exactly one gh pr create --draft with
# --body-file and no --reviewer, then pr record --url records the URL it printed.
newtmp GHS; git init -q --bare "$GHS/origin.git"; pgit remote add origin "$GHS/origin.git"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" >> "%s/gh.log"\necho https://github.com/example/toy/pull/9\n' "$GHS" > "$GHS/gh"; chmod +x "$GHS/gh"
pr_cmds=$(python3 - "$PLUGIN/skills/pr/reference/close.md" <<'PY'
import re, sys
t = open(sys.argv[1]).read().split("\n## Open the drafts\n", 1)[1].split("\n## ", 1)[0]
# 1 is the pictures, 2 the check of the final body; 3 is the push alone (pr base-in runs before the review, do-whole-phase reference/review.md)
push = re.search(r"^3\. [^\n]*?`(git push [^`]+)`", t, re.M).group(1); create = re.search(r"^4\. `(gh pr create [^`]+)`", t, re.M).group(1)
record = re.search(r"^5\. \x60sikstack (pr record [^\x60]+)\x60", t, re.M).group(1)  # \x60: a backtick (bash 3.2 counts them in $(...))
for c in (push, create, record):
    print(c.replace("<b>", "feat/c").replace("<base>", "main").replace('"<title>"', '"Toy change"').replace("<body>", "BODY")
          .replace("<P>", "P2").replace(" [--repo <name>]", ""))
PY
)
pr_gitpush=$(printf '%s\n' "$pr_cmds" | sed -n 1p); pr_create=$(printf '%s\n' "$pr_cmds" | sed -n 2p | sed "s|BODY|$PRW/body-ok.md|")
pr_rec=$(printf '%s\n' "$pr_cmds" | sed -n 3p)
( cd "$PRR" && eval "$pr_gitpush" ) >/dev/null 2>&1; s_push=$?
s_url=$( cd "$PRR" && export PATH="$GHS:$PATH" && eval "$pr_create" 2>/dev/null ); s_create=$?
pr_rec_run=$(printf '%s' "$pr_rec" | sed "s|<url>|$s_url|"); pw $pr_rec_run > "$PRW/open-rec.txt" 2>&1; s_rec=$?   # unquoted: plain words, no spaces in a value
if [ "$s_push" -eq 0 ] && git -C "$GHS/origin.git" rev-parse --verify --quiet refs/heads/feat/c >/dev/null && [ "$s_create" -eq 0 ] \
    && [ "$(cat "$GHS/gh.log")" = "pr create --draft --base main --head feat/c --title Toy change --body-file $PRW/body-ok.md" ] \
    && [ "$pr_rec" = "pr record P2 --branch feat/c --url <url>" ] && [ "$s_rec" -eq 0 ] \
    && [ "$(phase_field "$PRR" P2 pr.branches.0.url)" = '"https://github.com/example/toy/pull/9"' ]; then
  ok "the pr skill's Open the drafts steps push to the (local) origin, then one gh pr create --draft (no --reviewer) with --body-file on a stub gh, then pr record --url records the URL it printed"
else bad "pr skill open steps wrong (push $s_push, create $s_create, record $s_rec) -- $pr_cmds / $(cat "$GHS/gh.log" 2>/dev/null) / $(cat "$PRW/open-rec.txt")"; fi
# (8b) the pictures of the body: close.md's Screenshots commands, run as written against a local bare origin, with no
# pr-assets branch and then with one: each link names a pushed commit holding that file, and the product tree and branch stay as they were.
newtmp PAS; python3 - "$PLUGIN/skills/pr/reference/close.md" "$PAS" "$PRW/body-new.md" "$PRW/body-pics.md" <<'PY' && [ "$(pcb pics)" = 0 ] && pcl pics 'pr_check=pass' \
  && ok "close.md's Screenshots commands push the pictures to pr-assets, made as an orphan the first time and added to the second; each link names a commit and a file on the origin, the first one still after the second push; no image enters the product tree, no worktree is left, and the body holding the links passes pr check" \
  || bad "close.md's Screenshots commands are wrong -- $(cat "$PRW/check-pics.txt" 2>/dev/null)"
import re, subprocess, sys
from pathlib import Path
doc, top, src, out = Path(sys.argv[1]).read_text(encoding="utf-8"), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
repo, origin = top / "repo", top / "origin.git"
def sh(cmd, cwd=repo, check=True):
    p = subprocess.run(["bash", "-c", cmd], cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert p.returncode == 0 or not check, (cmd, p.stderr.decode())
    return p
sh("git init -q --bare origin.git && git init -q repo && cd repo && git remote add origin ../origin.git && echo a > app.py"
   " && git add app.py && git commit -qm 'chore: init' && git switch -qc feat/x", cwd=top)
head = sh("git rev-parse HEAD").stdout
block, link = re.search(r"^\*\*Screenshots\.\*\*.*?^\x60{3}bash\n(.*?)^\x60{3}$.*?\x60(!\[[^\x60]+)\x60", doc, re.M | re.S).groups()
def shoot(n, branch, expect_found):
    shots, tmp = top / f"shots{n}", top / f"tmp{n}"
    shots.mkdir(); tmp.mkdir()
    png = b"\x89PNG\r\n\x1a\n" + str(n).encode()
    (shots / "list-after.png").write_bytes(png)
    names = {"<dir>": str(shots), "<tmp>": str(tmp), "<folder>": branch.replace("/", "-"), "<b>": branch, "<file>": "list-after.png", "<surface>": "list"}
    def fill(s):
        for k, v in names.items():
            s = s.replace(k, v)
        return s
    found = None
    for line in block.strip().split("\n"):
        cmd, _, note = line.partition("  # ")
        if note.startswith("the fetch found") and found != (note == "the fetch found it"):
            continue
        p = sh(fill(cmd), check=not cmd.startswith("git fetch"))
        if cmd.startswith("git fetch"):
            found = p.returncode == 0
            assert found is expect_found, (n, found)
        if note == "<sha>":
            names["<sha>"] = p.stdout.decode().strip()
    assert not tmp.exists(), "the temporary worktree is left"
    return fill(link), png
def holds(got):
    sha, path = re.search(r"\]\(\.\./blob/([0-9a-f]{40})/([^?)]+)\?raw=true\)$", got[0]).groups()
    sh(f"git merge-base --is-ancestor {sha} pr-assets", cwd=origin)
    assert sh(f"git cat-file blob {sha}:{path}", cwd=origin).stdout == got[1], got[0]
one = shoot(1, "feat/x", False); holds(one)
two = shoot(2, "feat/y", True); holds(two); holds(one)
assert sh("git ls-tree --name-only pr-assets", cwd=origin).stdout.split() == [b"feat-x", b"feat-y"]
assert sh("git rev-parse HEAD").stdout == head and not sh("git status --porcelain").stdout
assert len(sh("git worktree list").stdout.strip().split(b"\n")) == 1
Path(out).write_text(Path(src).read_text(encoding="utf-8").replace("## Your call", one[0] + " " + two[0] + "\n\n## Your call"), encoding="utf-8")
PY
# (S7) the pr skill: its name, an allowed-tools list with no remote write and no recording command, its two references, its core size.
python3 - "$PLUGIN/skills/pr" <<'PY' && ok "the pr skill: name: pr, no git push / gh pr create|comment|edit|ready|merge / pr record / pr branch / pr sync / --record / bare Bash in allowed-tools (gh pr checks and the bare pr team read allowed), its core names exactly reference/body.md, close.md, open.md, reopen.md and stack.md (all shipped), core <= 8,192 B" || bad "the pr skill's frontmatter, references or core size changed"
import re, sys
from pathlib import Path
d = Path(sys.argv[1]); core = (d / "SKILL.md").read_bytes(); text = core.decode()
fm = text.split("---\n", 2)[1]
assert re.search(r"^name: pr$", fm, re.M)
tools = re.search(r"^allowed-tools: (.*)$", fm, re.M).group(1)
for gone in ("git push", "gh pr create", "gh pr comment", "gh pr edit", "gh pr ready", "gh pr merge", "pr record", "pr branch", "pr sync", "--record"):
    assert gone not in tools, gone
tl = [t.strip() for t in tools.split(",")]
assert "Bash" not in tl, "bare Bash"
assert "Bash(gh pr checks:*)" in tl and "Bash(sikstack pr team)" in tl, tl
assert set(re.findall(r"`reference/([\w.-]+\.md)`", text)) == {"body.md", "close.md", "open.md", "reopen.md", "stack.md"} == {p.name for p in (d / "reference").glob("*.md")}
assert len(core) <= 8192, len(core)
PY
# (S8) the PR reader retired in 0.24.0, never dispatched: route --reader is an unknown flag, the table has no reader row,
# and a [claude.reader] table an older config.toml holds is skipped with one warning= line, never an error.
r_out=$(pw route --reader 2>&1); r_rc=$?
cp "$PRR/.sikstack/config.toml" "$PRW/config.keep"; printf '\n[claude.reader]\nmodel = "opus"\n' >> "$PRR/.sikstack/config.toml"
r_tab=$(pw route 2>&1); r_tab_rc=$?; cp "$PRW/config.keep" "$PRR/.sikstack/config.toml"
[ "$r_rc" = 2 ] && printf '%s\n' "$r_out" | grep -q 'unrecognized arguments: --reader' && [ "$r_tab_rc" = 0 ] \
  && ! printf '%s\n' "$r_tab" | grep -q '^reader ' && printf '%s\n' "$r_tab" | grep -q '^warning=config.toml line [0-9]*: the \[claude.reader\] row retired in sikstack 0.24.0 (the fresh-eyes PR reader); its table is skipped -- drop it$' \
  && ok "the PR reader is retired: route --reader is an unknown flag, the route table has no reader row, and an old [claude.reader] table is skipped with one warning" \
  || bad "the PR reader's retirement is wrong (rc $r_rc/$r_tab_rc) -- $r_out / $r_tab"
# code-reader: the code row's dispatch lines; the agent installs fresh.
c_out=$(pw route --code 2>&1)
printf '%s\n' "$c_out" | grep -qx 'route=code' && printf '%s\n' "$c_out" | grep -qx 'subagent_type=sikstack:code-reader' && printf '%s\n' "$c_out" | grep -qx 'model=sonnet' && printf '%s\n' "$c_out" | grep -qx 'effort=high' \
  && [ -f "$PLUGIN/agents/code-reader.md" ] && grep -qx 'name: code-reader' "$PLUGIN/agents/code-reader.md" \
  && ok "route --code prints route=code, subagent_type=code-reader, model=sonnet and effort=high, and the plugin ships agents/code-reader.md" || bad "code-reader route or fresh install wrong -- $c_out"
# A bare nested host for the regression below (the installer's team-rule banners were cut with it).
newtmp PRH; { mkdir -p "$PRH/bare" && echo hi > "$PRH/bare/README.md" && git -C "$PRH/bare" init -q && git -C "$PRH/bare" add -A && git -C "$PRH/bare" commit -qm "chore: init" && mkhost "$PRH/bare"; } >/dev/null 2>&1
# (9) the regression S6 fixed: a nested phase whose host branch left the default branch (merge-base != anchor != HEAD) gets a
# phase scope and a passing review, no TypeError (a duplicate _is_ancestor shadowed P40's); no top-level def is defined twice.
BH="$PRH/bare"; bw() { ( cd "$BH" && PATH="$PRG:$PATH" python3 "$ENG" "$@" ); }
( cd "$BH" && git switch -qc feat/toy && echo b > b.txt && git add b.txt && git commit -qm "feat: b" ) >/dev/null 2>&1
bw phase new --phase P1 --name toy --objective toy >/dev/null 2>&1; ( cd "$BH" && echo c > c.txt && git add c.txt && git commit -qm "feat: c" ) >/dev/null 2>&1
s_out=$(bw phase scope P1 2>&1); s_rc=$?
{ bw slice finish P1.DECOMP --outcome cut && bw gate P1 waive --note toy && bw slice start P1.REVIEW && : > "$BH/.sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md" \
  && bw pr branch P1 --name feat/toy && mkrev "$BH" P1 && bw pr record P1 --url https://github.com/example/toy/pull/2; } >/dev/null 2>&1
v_out=$(bw review P1 --verdict pass 2>&1); v_rc=$?
if [ "$s_rc" -eq 0 ] && printf '%s\n' "$s_out" | grep -q '^product_files=1 ' && [ "$v_rc" -eq 0 ] && printf '%s\n' "$v_out" | grep -q '^phase P1 review: pass' \
    && ! printf '%s\n%s\n' "$s_out" "$v_out" | grep -q TypeError \
    && python3 - "$PLUGIN"/scripts/*.py <<'PY'
import ast, collections, sys
names = collections.Counter(n.name for f in sys.argv[1:] for n in ast.parse(open(f).read()).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
assert not [k for k, v in names.items() if v > 1], [k for k, v in names.items() if v > 1]
PY
then ok "a nested phase whose host branch left main gets its phase scope and a passing review (no _is_ancestor TypeError), and no engine function is defined twice"
else bad "the _is_ancestor regression is back (scope rc=$s_rc, review rc=$v_rc) -- $s_out / $v_out"; fi
# (S13) on a nested host with an origin, a PR base is recorded as the branch name gh pr create --base takes, and pr check
# diffs origin/<base>: the default records main (not origin/main); --base origin/main records main; a stack part's base stays
# feat/o; a sha is refused; an old record holding base=origin/main reads as main; a base with no remote ref diffs the local branch.
newtmp PRO; git init -q --bare "$PRO/origin.git"; NH="$PRO/host"; mkdir -p "$NH"; ngit() { git -C "$NH" "$@"; }
nw() { ( cd "$NH" && python3 "$ENG" "$@" ); }
{ ngit init -q . && ngit symbolic-ref HEAD refs/heads/main && ngit config user.email smoke@example.invalid && ngit config user.name smoke \
  && echo a > "$NH/app.txt" && ngit add app.txt && ngit commit -qm "chore: init" && ngit remote add origin "$PRO/origin.git" \
  && ngit push -q origin main && ngit remote set-head origin main && mkhost "$NH" \
  && git -C "$NH/.sikstack" config user.email smoke@example.invalid && git -C "$NH/.sikstack" config user.name smoke \
  && nw phase new --phase P1 --name base --objective toy; } >/dev/null 2>&1 || bad "pr base probe: the nested host with an origin failed to set up"
o1=$(nw pr branch P1 --name feat/o 2>&1); { echo b >> "$NH/app.txt" && ngit commit -qam "feat: b"; } >/dev/null 2>&1
o2=$(nw pr branch P1 --name feat/p --base origin/main 2>&1); ngit switch -q feat/o
o3=$(nw pr branch P1 --name feat/q --base feat/o 2>&1); ngit switch -q feat/o
nw pr branch P1 --name feat/s --base "$(ngit rev-parse main)" > "$PRO/o4.txt" 2>&1; o4=$?
oc1=$(nw pr check P1 --branch feat/o 2>&1); oc3=$(nw pr check P1 --branch feat/q 2>&1)
python3 - "$NH/.sikstack/works/phases/active/P1/phase.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["pr"]["branches"][0]["base"] = "origin/main"; json.dump(d, open(sys.argv[1], "w"), indent=2)
PY
oc_old=$(nw pr check P1 --branch feat/o 2>&1); o_nx=$(nw next 2>&1); o_val=$(nw check --no-rebuild 2>&1); o_vrc=$?
if printf '%s\n' "$o1" | grep -qx 'pr_branch=host:feat/o base=main' && printf '%s\n' "$o2" | grep -qx 'pr_branch=host:feat/p base=main' \
    && printf '%s\n' "$o3" | grep -qx 'pr_branch=host:feat/q base=feat/o' && [ "$o4" -eq 1 ] && grep -q 'a PR base must be a branch' "$PRO/o4.txt" \
    && printf '%s\n' "$oc1" | grep -qx 'pr_check=host:feat/o base=main' && printf '%s\n' "$oc1" | grep -qx 'diff_base=origin/main' \
    && printf '%s\n' "$oc1" | grep -qx 'size=1 size_status=info' && printf '%s\n' "$oc3" | grep -qx 'diff_base=feat/o' \
    && printf '%s\n' "$oc1" | grep -q '^body=missing (topics/pr-body--feat-o.md)$' && printf '%s\n' "$oc1" | grep -qx 'pr_check=warn' \
    && printf '%s\n' "$oc_old" | grep -qx 'pr_check=host:feat/o base=main' && printf '%s\n' "$oc_old" | grep -qx 'diff_base=origin/main' \
    && printf '%s\n' "$o_nx" | grep -qx 'pr_branch=host:feat/o base=main url=none' && [ "$o_vrc" -eq 0 ]; then
  ok "with an origin, pr branch records the PR base as a branch name (default main, --base origin/main as main, a stack part's feat/o) and refuses a sha; pr check prints diff_base=origin/main, or the local branch with no remote ref; an old base=origin/main record reads as main; a nested host keeps host: and a missing default body warns, never passes"
else bad "PR base as a branch name wrong (sha rc $o4, validate rc $o_vrc) -- $o1 / $o2 / $o3 / $(cat "$PRO/o4.txt") / $oc1 / $oc3 / $oc_old / $(printf '%s\n' "$o_nx" | grep pr_) / $(printf '%s\n' "$o_val" | tail -3)"; fi
# (S2) a repo holding a copy of this plugin (by name): a branch changing its leak rule gets one pr_check_self= line with
# the installed verdict kept (its message names the fixed case: fail), and the branch command it prints passes; a branch
# touching another plugin file, or a plugin.json naming another plugin, gets none.
newtmp PSF; PS="$PSF/ws"; mkdir -p "$PS"; sg() { git -C "$PS" "$@"; }; psw() { ( cd "$PS" && python3 "$ENG" "$@" ); }
{ sg init -q && sg symbolic-ref HEAD refs/heads/main && sg config user.email smoke@example.invalid && sg config user.name smoke && mkhost "$PS" \
  && mkdir -p "$PS/tools/eng" && cp -R "$PLUGIN/scripts" "$PLUGIN/.claude-plugin" "$PS/tools/eng/" && printf '__pycache__/\n' > "$PS/.gitignore" \
  && sg add -A && sg commit -qm "chore: vendor" && sg switch -q -c feat/fix \
  && sed -i.bak 's/\(("phase_id", re.compile(r"[^"]*\)P\\d+/\1P(?!100\\b)\\d+/' "$PS/tools/eng/scripts/wf_pr_check.py" \
  && rm "$PS/tools/eng/scripts/wf_pr_check.py.bak" && sg commit -qam "fix: accept the P100 model name" \
  && sg switch -q -c feat/other main && echo "# x" >> "$PS/tools/eng/scripts/wf_land.py" && sg commit -qam "chore: note" \
  && sg switch -q -c feat/name main && echo "# x" >> "$PS/tools/eng/scripts/wf_pr_check.py" \
  && sed -i.bak 's/"name": "[^"]*"/"name": "other"/' "$PS/tools/eng/.claude-plugin/plugin.json" && rm "$PS/tools/eng/.claude-plugin/plugin.json.bak" \
  && sg commit -qam "chore: rename"; } >/dev/null 2>&1 || bad "pr check self probe: setup failed"
psc() { sg switch -q "feat/$1"; psw pr check --body "$PRW/body-ok.md" > "$PSF/c-$1.txt" 2>&1; printf '%s' "$?"; }
ps_fix=$(psc fix); ps_oth=$(psc other); ps_nam=$(psc name); sg switch -q feat/fix
ps_cmd=$(sed -n 's/^pr_check_self=.*: \(python3 .*\) -- that command.*/\1/p' "$PSF/c-fix.txt")
( cd "$PS" && eval "$ps_cmd" ) > "$PSF/c-br.txt" 2>&1; ps_br=$?
if [ "$ps_fix" = 1 ] && grep -q '^leak=phase_id:P100 ' "$PSF/c-fix.txt" && grep -qx 'pr_check=fail' "$PSF/c-fix.txt" && [ "$(grep -c '^pr_check_self=' "$PSF/c-fix.txt")" = 1 ] \
    && grep -q "^pr_check_self=feat/fix changes this engine's own pr check rules (tools/eng/scripts/wf_pr_check.py), .*keep a case the fix accepts out of commit messages and the body.*: python3 .*/tools/eng/scripts/workflow.py pr check --branch feat/fix --body .* -- that command's pr_check=pass counts for this close$" "$PSF/c-fix.txt" \
    && [ "$ps_br" = 0 ] && grep -qx 'pr_check=pass' "$PSF/c-br.txt" && ! grep -q '^pr_check_self=' "$PSF/c-br.txt" \
    && [ "$ps_oth" = 0 ] && [ "$ps_nam" = 0 ] && ! grep -q '^pr_check_self=' "$PSF/c-other.txt" "$PSF/c-name.txt"; then
  ok "pr check on a branch changing this plugin's own leak rule prints one pr_check_self= line (the installed fail kept), whose command passes by the branch's rule; another plugin file, or another plugin's name, prints none"
else bad "pr_check_self wrong (rc $ps_fix/$ps_br/$ps_oth/$ps_nam) -- $(cat "$PSF/c-fix.txt" "$PSF/c-br.txt") / $(grep pr_check "$PSF/c-other.txt" "$PSF/c-name.txt")"; fi
echo "pr rule test runtime: $(( $(date +%s) - pr_t0 ))s"
