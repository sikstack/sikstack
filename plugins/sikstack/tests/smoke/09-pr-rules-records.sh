# tests/smoke/09-pr-rules-records.sh: the PR rule's ids, body slugs and older records. Test 19b.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 19b: pr check's phase-id boundary, colliding body slugs, and an older engine's records (components, pr_rules.decided, carved_from, previews) read by nothing =="
prb_t0=$(date +%s)
newtmp PBW; PBR="$PBW/ws"
mkhost "$PBR" >/dev/null 2>&1 || bad "pr-19b: mkhost failed"
pbw() { ( cd "$PBR" && python3 "$ENG" "$@" ); }
pbg() { git -C "$PBR" "$@"; }
pb_chk() { pbw pr check "$@" > "$PBW/chk.txt" 2>&1; printf '%s' "$?"; }
pb_has() { grep -q "$1" "$PBW/chk.txt"; }
{ pbw phase new --phase P1 --name "PR followups" --objective "toy" && pbw pr branch P1 --name feat/nr \
  && echo "s&p" > "$PBR/index.txt" && pbg add index.txt && pbg commit -qm "feat: track S&P500 index"; } >/dev/null 2>&1 || bad "pr-19b: setup failed"
printf '## Summary\n\nTracks S&P500 index.\n\n## Review\n\nRead it.\n\n## What is changed\n\nAdds index.txt.\n\n## Why\n\nBenchmarking.\n\n## Related issue\n\nNone.\n' > "$PBW/sp.md"
# (1) phase-id word boundary: S&P500 passes in body & commit; real phase/slice IDs still fail.
sp_ok=1
[ "$(pb_chk P1 --body "$PBW/sp.md")" = 0 ] && pb_has '^leaks=none$' && pb_has '^pr_check=pass$' || sp_ok=0
id_bad=""
for tok in 'P500' '(P51)' '`P51`' 'phases/P51/' 'P1 & P2' 'P51-b1' 'P12.S3'; do
  printf '## Summary\n\nMentions %s.\n\n## Review\n\nRead it.\n\n## What is changed\n\nOne.\n\n## Why\n\nCheck.\n\n## Related issue\n\nNone.\n' "$tok" > "$PBW/tok.md"
  trc=$(pb_chk P1 --body "$PBW/tok.md")
  [ "$trc" = 1 ] && pb_has '^leak=\(phase_id\|slice_id\):' || id_bad="$id_bad [$tok:$trc]"
done
{ pbg switch -qc feat/sp-leak main && echo x > "$PBR/x.txt" && pbg add x.txt && pbg commit -qm "fix: touch P500"; } >/dev/null 2>&1
[ "$(pb_chk --branch feat/sp-leak --body "$PBW/sp.md")" = 1 ] && pb_has '^leak=phase_id:P500 (commit ' || sp_ok=0
pbg switch -q feat/nr
[ "$sp_ok" = 1 ] && [ -z "$id_bad" ] && ok "pr check boundary allows S&P500 in body and commit (leaks=none) while catching P500, (P51), \`P51\`, phases/P51/, P1 & P2, P51-b1, P12.S3 and commit leaks" \
  || bad "phase-id boundary wrong (sp=$sp_ok id_bad=$id_bad) -- $(cat "$PBW/chk.txt")"
# (2) pr branch refuses exact- and case-colliding body keys before git switch or phase.json write.
pbw pr branch P1 --name feat/login >/dev/null 2>&1 || bad "pr-19b: feat/login failed"
h0=$(sha "$PBR/.sikstack/works/phases/active/P1/phase.json")
pbw pr branch P1 --name feat-login > "$PBW/c1.txt" 2>&1; r1=$?
pbw pr branch P1 --name FEAT/login > "$PBW/c3.txt" 2>&1; r3=$?
h1=$(sha "$PBR/.sikstack/works/phases/active/P1/phase.json")
! pbg show-ref -q refs/heads/feat-login && ng=ok || ng=bad
pbg switch -qc feat-login main >/dev/null 2>&1
pbw pr branch P1 --name feat-login > "$PBW/c2.txt" 2>&1; r2=$?
h2=$(sha "$PBR/.sikstack/works/phases/active/P1/phase.json")
pbg switch -q feat/login
if [ "$r1$r2$r3" = 111 ] && [ "$h0" = "$h1" ] && [ "$h0" = "$h2" ] && [ "$ng" = ok ] \
    && grep -q 'feat-login.*feat/login.*topics/pr-body--feat-login.md.*nothing was written' "$PBW/c1.txt" \
    && grep -q 'topics/pr-body--feat-login.md' "$PBW/c2.txt" \
    && grep -q 'FEAT/login.*feat/login.*topics/pr-body--FEAT-login.md.*nothing was written' "$PBW/c3.txt"; then
  ok "pr branch refuses exact- and case-colliding slugs (feat-login, FEAT/login vs feat/login) before git switch or phase.json write"
else bad "pr branch slug collision wrong ($r1/$r2/$r3 ng=$ng) -- $(cat "$PBW"/c[123].txt)"; fi
# (3) multi-repo: same-repo case-colliding slug refuses, cross-repo & re-record succeed.
newtmp PBM; MH="$PBM/host"; mw() { ( cd "$MH" && python3 "$ENG" "$@" ); }
for r in api web; do mkdir -p "$MH/$r" && git -C "$MH/$r" init -q && echo base > "$MH/$r/f.txt" && git -C "$MH/$r" add f.txt && git -C "$MH/$r" commit -qm "chore: init"; done
api_b=$(git -C "$MH/api" branch --show-current)
{ mkhost "$MH" && mw repo add api && mw repo add web && mw phase new --phase P1 --name "Multi" --objective "toy" \
  && mw pr branch P1 --repo api --name feat/Login && mw pr branch P1 --repo web --name feat-login; } >/dev/null 2>&1 || bad "pr-19b: multi-repo setup failed"
hm0=$(sha "$MH/.sikstack/works/phases/active/P1/phase.json")
mw pr branch P1 --repo api --name feat-login > "$PBM/mcol.txt" 2>&1; mc_rc=$?
hm1=$(sha "$MH/.sikstack/works/phases/active/P1/phase.json")
mw pr branch P1 --repo api --name feat/Login --base "$api_b" >/dev/null 2>&1; mre=$?
if [ "$mc_rc" = 1 ] && [ "$hm0" = "$hm1" ] && [ "$mre" = 0 ] && ! git -C "$MH/api" show-ref -q refs/heads/feat-login \
    && grep -q 'feat-login.*feat/Login.*topics/pr-body-api--feat-login.md.*nothing was written' "$PBM/mcol.txt"; then
  ok "multi-repo host: same-repo case-colliding slug refuses (feat/Login vs feat-login), cross-repo & re-record succeed"
else bad "multi-repo 19b wrong (mc=$mc_rc mre=$mre) -- $(cat "$PBM/mcol.txt")"; fi
# (4) an older engine's records, built by hand: a component record and a decided rule in the marker, a branch entry with
# carved_from, a phase with previews (each in any shape, a wrong one included), and works/project.json's own copy. Every command answers exactly
# as without them, and pr check still judges the body by its own rule.
pbw gate P1 waive --note toy >/dev/null 2>&1; PBM0="$PBR/.sikstack/.agentic-nested.json"; PBP="$PBR/.sikstack/works/phases/active/P1/phase.json"
printf '## Summary\n\nOne.\n\n## What is changed\n\nOne.\n\n## Why\n\nOne.\n\n## Related issue\n\nNone.\n' > "$PBW/no-rev.md"
cp "$PBM0" "$PBW/m.keep"; cp "$PBP" "$PBW/p.keep"
or_run() { { for c in next "check --no-rebuild" "close P1 --dry-run" "pr check P1 --branch feat/nr --body $PBW/no-rev.md" "phase scope P1"; do
  printf '== %s\n' "$c"; pbw $c; printf 'rc=%s\n' "$?"; done; } > "$PBW/or-$1.txt" 2>&1; cp "$PBW/m.keep" "$PBM0"; cp "$PBW/p.keep" "$PBP"; }  # shellcheck disable=SC2086
or_set() { python3 - "$PBM0" "$PBP" "$1" <<'PY'
import json, sys
marker, phase, kind = sys.argv[1:]
m, p = json.load(open(marker)), json.load(open(phase))
if kind == "components":
    m["components"] = [{"repo": None, "root": "shared", "components": [{"name": "api", "paths": ["api/"]}], "evidence": "x", "at": "2026-12-01T00:00:00+09:00", "strict": True}]
elif kind == "components-odd":
    m["components"] = {"x": 1}
elif kind == "decided":
    m["pr_rules"] = {"decided": [{"rule": "no ## Review", "choice": "team", "note": None, "at": "2026-12-01T00:00:00+09:00"}, {"rule": 1}]}
elif kind == "carved":
    p["pr"]["branches"][0]["carved_from"] = {"component": "api", "work": "0" * 40, "tip": "1" * 40}
elif kind == "carved-odd":
    p["pr"]["branches"][0]["carved_from"] = "x"
elif kind == "previews":
    p["previews"] = [{"repo": None, "branch": "feat/nr", "path": None, "rel_path": "x/2026-12-01-p.md", "version": 2, "head": "0" * 40, "shots": [{"name": "a.png", "path": "topics/gone.png"}]}]
elif kind == "previews-odd":
    p["previews"] = {"x": 1}
json.dump(m, open(marker, "w"), indent=2); json.dump(p, open(phase, "w"), indent=2)
PY
}
or_bad=""; or_run none
grep -qx 'headings=ok' "$PBW/or-none.txt" && [ "$(grep -c '^rc=0$' "$PBW/or-none.txt")" -ge 3 ] && grep -qx 'Workflow validation passed.' "$PBW/or-none.txt" || or_bad="$or_bad [none: $(cat "$PBW/or-none.txt")]"
for k in components components-odd decided carved carved-odd previews previews-odd; do
  or_set "$k"; or_run "$k"; cmp -s "$PBW/or-none.txt" "$PBW/or-$k.txt" || or_bad="$or_bad [$k: $(diff "$PBW/or-none.txt" "$PBW/or-$k.txt")]"
done
[ -z "$or_bad" ] && ok "a marker holding components or decided rules, a branch holding carved_from and a phase holding previews, whatever their shape: next, check (exit 0), close --dry-run, pr check and phase scope print exactly what they print without them" \
  || bad "an older engine's record is still read --$or_bad"
printf '{"schema": 1, "commit_convention": null, "repos": null, "components": [{"repo": null}], "fast_checks": [{"repo": null, "command": "make t", "at": "2026-12-01T00:00:00+09:00"}]}\n' > "$PBR/.sikstack/works/project.json"
or_f=$( cd "$PBR" && python3 -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import wf_stamp, wf_model
m = json.load(open(sys.argv[2])); m["pr_rules"] = {"decided": []}; json.dump(m, open(sys.argv[2], "w"))
wf_stamp.project_facts_fold(); m = json.load(open(sys.argv[2]))
print("components" in m, m["fast_checks"][0]["command"], m["pr_rules"], "components" in wf_model.project_facts({"components": 1}))' "$PLUGIN/scripts" "$PBM0" 2>&1 )
cp "$PBW/m.keep" "$PBM0"; rm "$PBR/.sikstack/works/project.json"
[ "$or_f" = "False make t {'decided': []} False" ] && ok "works/project.json from an older engine: its components key is not folded in, its other facts are, a key the file lacks leaves the marker's own (an older engine meeting this engine's file), and this engine writes none" \
  || bad "the project facts fold wrong -- $or_f"
echo "pr rule 19b test runtime: $(( $(date +%s) - prb_t0 ))s"
