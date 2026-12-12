# tests/smoke/36-restore.sh: phase rotate --include-open-prs, pr sync as a read of a leased phase, phase restore (P130-3g). Tests 59 60.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 59: phase rotate --include-open-prs and phase restore in a local host (P130-3g) -- with a done phase holding an open PR, a clean done phase, an unfinished phase and a done phase with a set: plain rotate archives the clean one only, --include-open-prs (and --archive-only --include-open-prs) archives the open-PR one too with its advice: line, the unfinished and the set phases stay, and in a second host a closed-unmerged and a never-synced PR phase stay while ready and draft ones go; phase restore brings a review-passed and a forced archive back with the record byte-equal to the one archived, no manifest, a phase_restored event, check passing and next listing it; a restore of an active or unknown id and phase reopen on an archived phase are refused with nothing written, the reopen naming phase restore; restoring an old archive whose set is still on disk prints its worktree remove lines and names its branches as kept, with no branch delete and nothing changed =="
rs_t0=$(date +%s)
newtmp RSW; RSW=$(cd "$RSW" && pwd -P); RSH="$RSW/host"; RSA="$RSH/.sikstack/works/phases"
rs() { ( cd "$RSH" && python3 "$ENG" "$@" ) 2>&1; }
# rs_pass <P>: a waived-gate phase driven to done with a passing review (no product files, so no pass record).
rs_pass() { rs gate "$1" waive --note toy && rs slice status "$1.DECOMP" done && rs slice status "$1.REVIEW" in_progress \
  && : > "$RSA/active/$1/slices/$1.REVIEW/result.md" && rs review "$1" --verdict pass; }
# rs_edit <P> <python statement on d>: a hand edit of an active phase.json (an open PR record, a set's block).
rs_edit() { python3 -c 'import json,sys
p = sys.argv[1]; d = json.load(open(p)); exec(sys.argv[2]); json.dump(d, open(p, "w"), indent=2); open(p, "a").write("\n")' "$RSA/active/$1/phase.json" "$2"; }
RS_PR='d["pr"] = {"branches": [{"repo": None, "branch": "feat/one", "base": "main", "url": "https://github.com/acme/toy/pull/1", "recorded_at": "2026-12-01T00:00:00Z", "opened_at": "2026-12-01T00:00:00Z", "state": "ready"}], "waived": None}'
{ mkhost "$RSH" && rs phase new --phase P1 --name One --objective toy && rs phase new --phase P2 --name Two --objective toy \
  && rs phase new --phase P3 --name Three --objective toy && rs phase new --phase P4 --name Four --objective toy \
  && rs phase new --phase P5 --name Five --objective toy && rs_pass P1 && rs_pass P2 && rs_pass P4 && rs slice start P5.DECOMP \
  && rs_edit P1 "$RS_PR" && rs_edit P4 "$RS_PR" \
  && rs_edit P4 'd["execution"] = {"mode": "parallel", "branch": "phase/P4-four", "worktree": "/nonexistent/wt/.sikstack", "host_worktree": "/nonexistent/wt", "host_branch": "hb4"}' \
  && cp "$RSA/active/P2/phase.json" "$RSW/P2.before" && cp "$RSA/active/P5/phase.json" "$RSW/P5.before" \
  && git -C "$RSH/.sikstack" add -A && git -C "$RSH/.sikstack" commit -qm "chore: the phases" && cp -R "$RSH" "$RSW/copy"; } > "$RSW/setup.txt" 2>&1 \
  || bad "restore probe: setup failed -- $(tail -3 "$RSW/setup.txt")"
rs_act() { ( cd "$1/.sikstack/works/phases/active" && ls | tr '\n' ' ' ); }
# (1) plain rotate: P2 only; then --include-open-prs: P1 too, with its advice line; P3 (unfinished) and P4 (a set) stay.
rs phase rotate > "$RSW/r1.txt"; rs_r1=$?; rs_a1=$(rs_act "$RSH")
rs phase rotate --include-open-prs > "$RSW/r2.txt"; rs_r2=$?; rs_a2=$(rs_act "$RSH")
( cd "$RSW/copy" && python3 "$ENG" phase rotate --archive-only --include-open-prs ) > "$RSW/r3.txt" 2>&1; rs_r3=$?; rs_a3=$(rs_act "$RSW/copy")
RS_ADV='advice: P1: PR host:feat/one is ready, not merged (pr sync P1 reads it); archived anyway, so next no longer lists it'
if [ "$rs_r1" = 0 ] && [ "$rs_a1" = "P1 P3 P4 P5 " ] && grep -q '^rotated 1 done phase(s) to archived:$' "$RSW/r1.txt" && ! grep -q '^advice:' "$RSW/r1.txt" \
    && grep -q '^- P4: it has its own worktree set (phase/P4-four); phase archive P4 retires it$' "$RSW/r1.txt" \
    && [ "$rs_r2" = 0 ] && [ "$rs_a2" = "P3 P4 P5 " ] && grep -qxF "$RS_ADV" "$RSW/r2.txt" && grep -q '^- P1: .sikstack/works/phases/archived/[^ ]*_P1_one$' "$RSW/r2.txt" \
    && grep -q '^- P4: it has its own worktree set' "$RSW/r2.txt" && ! grep -q 'advice: P4' "$RSW/r2.txt" \
    && [ "$rs_r3" = 0 ] && [ "$rs_a3" = "P3 P4 P5 " ] && grep -q '^rotated 2 done phase(s) to archived:$' "$RSW/r3.txt" && grep -qxF "$RS_ADV" "$RSW/r3.txt" && ! grep -q '^rotate=' "$RSW/r3.txt"; then
  ok "phase rotate archives only the clean done P2 (P1's open PR, P3 unfinished and P4's set stay, P4 named with phase archive P4); --include-open-prs then archives P1 with its advice: line, never P4 (a set, an open PR too) or P3; --archive-only --include-open-prs on a copy archives both P1 and P2 in one sweep"
else bad "rotate --include-open-prs -- rc=$rs_r1/$rs_r2/$rs_r3 active=[$rs_a1]/[$rs_a2]/[$rs_a3] $(cat "$RSW/r1.txt" "$RSW/r2.txt" "$RSW/r3.txt" | tr '\n' '|')"; fi
# (2) restore: P2 (archived by the rotate, review passed) and P5 (forced, in progress) come back as archived.
rs_edit P4 'd.pop("execution")'
rs phase archive P5 --force > "$RSW/a5.txt" 2>&1
rs phase restore P2 > "$RSW/s2.txt"; rs_s2=$?; rs phase restore P5 > "$RSW/s5.txt"; rs_s5=$?
rs_ev=$(python3 -c 'import json,sys
ev = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
print(" ".join(e["phase"] + ":" + str((e.get("manifest") or {}).get("archive_reason")) for e in ev if e.get("type") == "phase_restored"))' "$RSH/.sikstack/works/events.jsonl")
rs next > /dev/null; rs_next=$(python3 -c 'import json,sys; print(" ".join(p["id"] + ":" + p["status"] for p in json.load(open(sys.argv[1]))["active_phases"]))' "$RSH/.sikstack/works/index.json")
if [ "$rs_s2" = 0 ] && [ "$rs_s5" = 0 ] && cmp -s "$RSW/P2.before" "$RSA/active/P2/phase.json" && cmp -s "$RSW/P5.before" "$RSA/active/P5/phase.json" \
    && [ ! -e "$RSA/active/P2/archive_manifest.json" ] && [ ! -e "$RSA/active/P5/archive_manifest.json" ] \
    && [ -z "$(ls "$RSA/archived" | grep -e '_P2_' -e '_P5_')" ] && [ -f "$RSA/active/P5/slices/P5.DECOMP/slice.json" ] \
    && [ "$rs_ev" = "P2:phase_review_passed P5:forced" ] && grep -q '^restored phase P5: .sikstack/works/phases/active/P5, from works/phases/archived/[^ ]*_P5_five (status in_progress, review ' "$RSW/s5.txt" \
    && [ "$rs_next" = "P2:done P3:planned P4:done P5:in_progress" ] && rs check > "$RSW/check.txt"; then
  ok "phase restore P2 (review passed) and P5 (forced, in progress) bring each back under active/ with phase.json byte-equal to the record archived, no archive_manifest.json, no archived folder left, a phase_restored event carrying the manifest's archive_reason; the rebuilt index lists P2 (done) and P5 (in_progress) active again; check passes"
else bad "phase restore -- rc=$rs_s2/$rs_s5 events=[$rs_ev] $(cat "$RSW/s2.txt" "$RSW/s5.txt" | tr '\n' '|') next: [$rs_next] check: $(tail -3 "$RSW/check.txt" 2>/dev/null)"; fi
# (3) the refusals: an active id, an id never archived, and phase reopen on an archived phase (P1), each writing nothing.
rs_t1=$(tree_sha "$RSH/.sikstack")
rs phase restore P2 > "$RSW/f1.txt"; rs_f1=$?; rs phase restore P9-zz > "$RSW/f2.txt"; rs_f2=$?
rs phase reopen P1 --note "team-reported: one more change" > "$RSW/f3.txt"; rs_f3=$?
if [ "$rs_f1" = 1 ] && grep -q '^phase restore P2: refused -- P2 is already active (.sikstack/works/phases/active/P2) -- nothing was written$' "$RSW/f1.txt" \
    && [ "$rs_f2" = 1 ] && grep -q '^phase restore P9-zz: refused -- P9-zz is not archived .* -- nothing was written$' "$RSW/f2.txt" \
    && [ "$rs_f3" = 1 ] && grep -q 'P1 is archived; .*phase restore P1' "$RSW/f3.txt" && [ "$rs_t1" = "$(tree_sha "$RSH/.sikstack")" ]; then
  ok "phase restore of an active id (P2) and of an id never archived (P9-zz) are refused naming why, and phase reopen P1 on the archived P1 is refused naming phase restore P1; the workspace is byte-unchanged"
else bad "restore refusals -- rc=$rs_f1/$rs_f2/$rs_f3 $(cat "$RSW/f1.txt" "$RSW/f2.txt" "$RSW/f3.txt" | tr '\n' '|')"; fi
# (4) --include-open-prs takes only PRs open on GitHub as last synced: in a fresh host, done phases whose PR is ready (P1)
# or draft (P2) are archived; one closed without merging (P3) and one never synced (P4) stay, with no advice line.
RSH0=$RSH; RSA0=$RSA; RSH="$RSW/host2"; RSA="$RSH/.sikstack/works/phases"
( mkhost "$RSH" && for p in P1 P2 P3 P4; do rs phase new --phase "$p" --name "N$p" --objective toy && rs_pass "$p" || exit 1; done \
  && rs_edit P1 "$RS_PR" && rs_edit P2 "$RS_PR"'; d["pr"]["branches"][0]["state"] = "draft"' && rs_edit P3 "$RS_PR"'; d["pr"]["branches"][0]["state"] = "closed"' \
  && rs_edit P4 "$RS_PR"'; d["pr"]["branches"][0].pop("state"); d["pr"]["branches"][0].pop("opened_at")' ) > "$RSW/setup2.txt" 2>&1 \
  || bad "open-PR probe: setup failed -- $(tail -3 "$RSW/setup2.txt")"
rs phase rotate --include-open-prs > "$RSW/r4.txt"; rs_r4=$?; rs_a4=$(rs_act "$RSH")
[ "$rs_r4" = 0 ] && [ "$rs_a4" = "P3 P4 " ] && grep -q '^rotated 2 done phase(s) to archived:$' "$RSW/r4.txt" && grep -q '^left 2 phase(s) active: P3, P4$' "$RSW/r4.txt" \
  && grep -q '^advice: P1: PR host:feat/one is ready' "$RSW/r4.txt" && grep -q '^advice: P2: PR host:feat/one is draft' "$RSW/r4.txt" \
  && ! grep -q '^advice: P[34]' "$RSW/r4.txt" \
  && ok "phase rotate --include-open-prs archives the done phases whose PR was last synced as ready (P1) or draft (P2), each with its advice: line; the one closed without merging (P3) and the never-synced one (P4) stay active, with no advice line" \
  || bad "--include-open-prs and non-open PRs -- rc=$rs_r4 active=[$rs_a4] $(tr '\n' '|' < "$RSW/r4.txt")"
RSH=$RSH0; RSA=$RSA0
# (5) an older archive left its set on disk: P6 run in a set (DECOMP started on its phase branch), then
# archived the old way (the active folder with its execution block moved to archived/). Restore prints the worktree
# remove line of each worktree and names the branches as kept, with no branch delete; no worktree or branch changes.
rs_wl() { for r in "$RSH" "$RSH/.sikstack"; do git -C "$r" worktree list --porcelain | grep '^worktree '; git -C "$r" for-each-ref --format='%(refname) %(objectname)' refs/heads; done; }
{ rs phase new --phase P6 --name Six --objective toy && git -C "$RSH/.sikstack" add -A && git -C "$RSH/.sikstack" commit -qm "chore: P6" \
  && rs worktree start P6 --host-branch hb6 && RSW6=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["execution"]["host_worktree"])' "$RSA/active/P6/phase.json") \
  && [ -n "$RSW6" ] && ( cd "$RSW6" && python3 "$ENG" slice start P6.DECOMP ) && git -C "$RSW6/.sikstack" add -A && git -C "$RSW6/.sikstack" commit -qm "chore(works): start P6.DECOMP" \
  && git -C "$RSH/.sikstack" checkout -q -- works/backlog.md && mkdir -p "$RSA/archived" && mv "$RSA/active/P6" "$RSA/archived/20260101_000000_P6_six" \
  && printf '{"archived_at": "2026-01-01T00:00:00Z", "archive_reason": "forced", "phase_id": "P6"}\n' > "$RSA/archived/20260101_000000_P6_six/archive_manifest.json" \
  && { rs check > /dev/null; true; } && git -C "$RSH/.sikstack" add -A && git -C "$RSH/.sikstack" commit -qm "chore: an old archive of P6"; } > "$RSW/setup6.txt" 2>&1 \
  || bad "old-archive probe: setup failed -- $(tail -3 "$RSW/setup6.txt")"
rs_w6=$(rs_wl); rs phase restore P6 > "$RSW/s6.txt"; rs_s6=$?
rs_q() { python3 -c 'import shlex,sys; print(shlex.quote(sys.argv[1]))' "$1"; }
if [ "$rs_s6" = 0 ] && [ -n "$RSW6" ] && [ -d "$RSW6" ] && [ "$(rs_wl)" = "$rs_w6" ] \
    && grep -q "^its worktree set is still on disk at $RSW6 " "$RSW/s6.txt" \
    && grep -qxF "  git -C $(rs_q "$RSH/.sikstack") worktree remove $(rs_q "$RSW6/.sikstack")" "$RSW/s6.txt" \
    && grep -qxF "  git -C $(rs_q "$RSH") worktree remove $(rs_q "$RSW6")" "$RSW/s6.txt" && [ "$(grep -c '^  git -C ' "$RSW/s6.txt")" = 2 ] \
    && grep -qxF "kept: hb6 (in $(rs_q "$RSH")), phase/P6-six (in $(rs_q "$RSH/.sikstack")) -- merge or delete them yourself; a phase branch may hold slice progress the restored record lacks" "$RSW/s6.txt" \
    && ! grep -q 'branch -[dD]' "$RSW/s6.txt"; then
  ok "phase restore P6 of an old archive whose set is still up prints the worktree remove line of the nested and the host worktree, names hb6 and phase/P6-six as kept (merge or delete them yourself), prints no branch -d, and leaves every worktree and branch tip as it was"
else bad "restore of an old archive with a live set -- rc=$rs_s6 set=[$RSW6] $(tr '\n' '|' < "$RSW/s6.txt") $(tail -3 "$RSW/setup6.txt")"; fi
echo "restore test runtime: $(( $(date +%s) - rs_t0 ))s"

# ---------------------------------------------------------------------------
echo "== Test 60: pr sync as a read of a leased phase and phase restore in a linked multi-repo checkout (P130-3g), two checkouts against one local fake sikstack and a stub gh -- from the default checkout pr sync on the phase leased to its worktree prints the pr_sync= lines, exits 0, sends nothing, leaves the phase folder byte-unchanged and names the holder as the recorder, while the holder's own pr sync records it; phase restore of an archived phase whose folder left the disk brings it back on disk and moves it archived -> active in sikstack in one batch; a restore of an active id sends nothing =="
rr_t0=$(date +%s)
newtmp RRW; RRW=$(cd "$RRW" && pwd -P); RRX="$RRW/xdg"; RRH="$RRW/host"; RRG="$RRW/gh"; mkdir -p "$RRG"
rr() { _h=$1; shift; ( cd "$_h" && PATH="$RRG:$PATH" XDG_CONFIG_HOME="$RRX" python3 "$ENG" "$@" ) 2>&1; }
rr_file() { fake_get "$RRS" "/_fake/file?path=$1"; }
# A stub gh: pr view answers its canned file, every call is logged, anything else is refused.
printf '%s\n' '#!/bin/sh' 'D=$(cd "$(dirname "$0")" && pwd); printf "%s\n" "$*" >> "$D/gh.log"' \
  'case "$1 $2" in "pr view") cat "$D/pr-$(basename "$3").json";; *) echo "stub: refused $*" >&2; exit 9;; esac' > "$RRG/gh"; chmod +x "$RRG/gh"
printf '{"state":"OPEN","isDraft":false,"mergedAt":null,"baseRefName":"main","headRefOid":"0123456789abcdef0123456789abcdef01234567","reviewDecision":null}\n' > "$RRG/pr-7.json"
{ mkdir -p "$RRH/alpha" && git -C "$RRH/alpha" init -q && git -C "$RRH/alpha" commit -q --allow-empty -m start \
  && mkhost "$RRH" && rr "$RRH" repo add alpha && rr "$RRH" init \
  && rr "$RRH" phase new --phase P1 --name One --objective one && rr "$RRH" phase new --phase P2 --name Two --objective two \
  && git -C "$RRH/.sikstack" add -A && git -C "$RRH/.sikstack" commit -qm install; } > "$RRW/setup.txt" 2>&1 \
  || bad "linked restore probe: setup failed -- $(tail -3 "$RRW/setup.txt")"
RRK="rr-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$RRK" > "$RRW/key"; chmod 600 "$RRW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$RRW/fake" --port-file "$RRW/port" --key-file "$RRW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$RRW/fake.txt" 2>&1 &
RR_PID=$!
for _ in $(seq 1 100); do [ -s "$RRW/port" ] && break; sleep 0.1; done
RRS="http://127.0.0.1:$(cat "$RRW/port" 2>/dev/null)"
printf '%s\n' "$RRK" | rr "$RRH" link "$RRS/projects/proj-1" --paste-key > "$RRW/link.txt" || bad "linked restore probe: link failed -- $(tail -2 "$RRW/link.txt")"
rr_id=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$RRH/.sikstack/config.toml")
# (1) P1 leased to its worktree; its holder records a PR (a hand edit its next command sends), the default checkout pulls it.
RRW1="$RRH/.claude/worktrees/P1-one"
{ rr "$RRH" worktree start P1 --host-branch feat/one --repo alpha=feat/one --repo-base alpha=main \
  && python3 -c 'import json,sys
p = sys.argv[1]; d = json.load(open(p))
d["pr"] = {"branches": [{"repo": "alpha", "branch": "feat/one", "base": "main", "url": "https://github.com/acme/alpha/pull/7", "recorded_at": "2026-12-01T00:00:00Z", "opened_at": "2026-12-01T00:00:00Z"}], "waived": None}
json.dump(d, open(p, "w"), indent=2); open(p, "a").write("\n")' "$RRW1/.sikstack/works/phases/active/P1/phase.json" \
  && rr "$RRW1" check && rr "$RRH" next; } > "$RRW/p1.txt" 2>&1 || bad "linked restore probe: P1's lease and PR record failed -- $(tail -3 "$RRW/p1.txt")"
rr_t1=$(tree_sha "$RRH/.sikstack/works/phases/active/P1"); rr_m=$(fake_mark "$RRW")
rr "$RRH" pr sync P1 > "$RRW/s1.txt"; rr_rc=$?
rr_c=$(fake_commits "$RRW" "$rr_m"); rr_t2=$(tree_sha "$RRH/.sikstack/works/phases/active/P1")
if [ "$rr_rc" = 0 ] && grep -qx 'pr_sync=alpha:feat/one state=ready base=main head=0123456 review=none merged_at=none' "$RRW/s1.txt" \
    && grep -qx "pr_sync_recorded=no -- phase P1 is leased to checkout $rr_id.P1, so this checkout wrote nothing; that checkout records it (its own pr sync P1, or close P1)" "$RRW/s1.txt" \
    && [ -z "$rr_c" ] && [ "$rr_t1" = "$rr_t2" ] && ! rr_file works/phases/active/P1/phase.json | grep -q '"state"'; then
  ok "pr sync P1 from the default checkout, P1 leased to $rr_id.P1: exit 0, the pr_sync= line from gh, a line naming the holder as the recorder; no commit request reached sikstack and P1's folder is byte-unchanged"
else bad "pr sync as a read -- rc=$rr_rc commits=[$rr_c] unchanged=$([ "$rr_t1" = "$rr_t2" ] && echo y) $(cat "$RRW/s1.txt" | tr '\n' '|')"; fi
rr_m=$(fake_mark "$RRW"); rr "$RRW1" pr sync P1 > "$RRW/s2.txt"; rr_rc=$?
[ "$rr_rc" = 0 ] && ! grep -q 'pr_sync_recorded=no' "$RRW/s2.txt" && rr_file works/phases/active/P1/phase.json | grep -q '"state": "ready"' \
  && [ "$(fake_commits "$RRW" "$rr_m" | grep -c "^200 $rr_id.P1 ")" = 1 ] \
  && ok "pr sync P1 in its holder still records: sikstack's P1 holds state ready, sent under the holder's id" \
  || bad "pr sync in the holder -- rc=$rr_rc $(cat "$RRW/s2.txt" | tr '\n' '|') $(fake_commits "$RRW" "$rr_m")"
# (2) P2 archived (forced): the commit step takes its folder off this disk; phase restore P2 brings it back in one batch.
rr "$RRH" phase archive P2 --force > "$RRW/a2.txt"
rr_arc=$(sed -n 's/^archived phase P2: sikstack holds it at \(works\/phases\/archived\/[^ ]*\)\/, off this disk .*/\1/p' "$RRW/a2.txt")
rr_before=$(rr_file "$rr_arc/phase.json"); rr_gone=$([ -n "$rr_arc" ] && [ ! -e "$RRH/.sikstack/$rr_arc" ] && echo y)
rr_m=$(fake_mark "$RRW"); rr "$RRH" phase restore P2 > "$RRW/r2.txt"; rr_rc=$?
rr_c=$(fake_commits "$RRW" "$rr_m")
if [ "$rr_rc" = 0 ] && [ "$rr_gone" = y ] && [ -n "$rr_before" ] && [ "$(cat "$RRH/.sikstack/works/phases/active/P2/phase.json")" = "$rr_before" ] \
    && [ "$(rr_file works/phases/active/P2/phase.json)" = "$rr_before" ] && [ -z "$(rr_file "$rr_arc/phase.json")" ] && [ -z "$(rr_file "$rr_arc/archive_manifest.json")" ] \
    && [ ! -e "$RRH/.sikstack/works/phases/active/P2/archive_manifest.json" ] && [ ! -e "$RRH/.sikstack/$rr_arc" ] \
    && [ "$(printf '%s\n' "$rr_c" | grep -c '^200 ')" = 1 ] && printf '%s\n' "$rr_c" | grep -q "^200 $rr_id phase restore P2 | .*move:works/phases/active/P2/phase.json" \
    && rr "$RRH" next | grep -qE '(^|[^A-Za-z0-9])P2([^0-9]|$)' && rr "$RRH" check > /dev/null; then
  ok "phase restore P2, its archived folder only in sikstack: P2 back on disk under active/ with sikstack's archived record byte-equal, and in one batch sikstack moves it archived -> active (no archived phase.json or manifest left there); next lists P2; check passes"
else bad "the linked restore -- rc=$rr_rc gone=$rr_gone arc=$rr_arc commits=[$(printf '%s\n' "$rr_c" | cut -c1-300 | tr '\n' ';')] $(cat "$RRW/r2.txt" | tr '\n' '|')"; fi
rr_m=$(fake_mark "$RRW"); rr_t1=$(truth_tree "$RRH/.sikstack"); rr "$RRH" phase restore P2 > "$RRW/r3.txt"; rr_rc=$?
[ "$rr_rc" = 1 ] && grep -q 'P2 is already active' "$RRW/r3.txt" && [ -z "$(fake_commits "$RRW" "$rr_m")" ] && [ "$rr_t1" = "$(truth_tree "$RRH/.sikstack")" ] \
  && ok "phase restore P2 once it is active is refused; nothing is sent and the tree is unchanged" \
  || bad "the linked restore refusal -- rc=$rr_rc $(cat "$RRW/r3.txt") $(fake_commits "$RRW" "$rr_m")"
if grep -rqF "$RRK" "$RRW"/*.txt "$RRW/fake" "$RRH/.sikstack" 2>/dev/null; then bad "the workspace key leaked into a tree, the output or the request log"; fi
kill "$RR_PID" 2>/dev/null; wait "$RR_PID" 2>/dev/null
echo "linked restore test runtime: $(( $(date +%s) - rr_t0 ))s"
