# tests/smoke/02-workspace.sh: a fresh workspace: gate, kinds, rotate, archive, the route table. Test 5.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 5: a fresh workspace (sikstack init): it validates, seeds no phase, and the gate, the kinds, rotate, archive and the route table hold =="
newtmp F
mkws F >/dev/null 2>&1; rc=$?
[ "$rc" -eq 0 ] && ok "sikstack init makes a workspace (exit 0)" || bad "sikstack init exit=$rc"
( cd "$F" && python3 "$ENG" check --no-rebuild >/dev/null 2>&1 ) && ok "fresh workspace validates" || bad "fresh workspace failed validate"
nphf=$(find "$F/works/phases/active" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')
[ "$nphf" = "0" ] && ok "fresh install seeds no phases (empty start)" || bad "fresh install seeded $nphf phase(s)"
seed_er=$(cd "$F" && python3 "$ADP" route 2>&1)
printf '%s\n' "$seed_er" | grep -qE '^mid +sikstack:slice-executor +opus +medium +default$' && ! printf '%s\n' "$seed_er" | grep -q '^cheap ' \
  && ! printf '%s\n' "$seed_er" | grep -q '^override=' \
  && ok "a fresh install has no cheap row (v83) and its mid row is opus@medium, with no override= line" || bad "a fresh install's route table or override lines wrong: $seed_er"
# v32 operator acceptance gate, probed once against a real engine (throwaway workspace).
( cd "$F" && python3 "$ENG" phase new --phase P1 --name "Gate probe" --objective "probe the gate" >/dev/null 2>&1 ) \
  && grep -q '"acceptance"' "$F/works/phases/active/P1/phase.json" && ok "phase new stamps the acceptance gate block" || bad "phase new did not stamp the acceptance block"
( cd "$F" && python3 "$ENG" slice status P1.DECOMP done >/dev/null 2>&1 )  # an open slice refuses the pass first (Test 100)
echo x > "$F/../gate-probe.txt"   # a product file, not committed: with none the pass needs no gate (Test 109's no-product)
( cd "$F" && python3 "$ENG" review P1 --verdict pass 2>&1 | grep -q 'gate P1 require' ) \
  && ok "review --verdict pass refuses an undeclared acceptance gate on a phase with a product file" || bad "an undeclared acceptance gate did not refuse the pass"
rm "$F/../gate-probe.txt"; ( cd "$F" && python3 "$ENG" slice status P1.DECOMP todo >/dev/null 2>&1 )
( cd "$F" && python3 "$ENG" gate P1 waive >/dev/null 2>&1 ) && bad "gate waive should require --note" || ok "gate waive without --note is rejected"
# The v34 kind set, probed against the same throwaway engine. slice new makes an unknown kind with one
# advice: line naming the set (exit 0); validate() only WARNS of it.
uk=$( cd "$F" && python3 "$ENG" slice new --phase P1 --slice P1.S9 --name "typo" --kind cowork 2>&1 ); uk_rc=$?
[ "$uk_rc" -eq 0 ] && [ -d "$F/works/phases/active/P1/slices/P1.S9" ] \
  && [ "$(printf '%s\n' "$uk" | grep -c '^advice: kind cowork is not one of co-work, decomposition, docs, fix, implementation, qa, research, review; it routes on the high row$')" -eq 1 ] \
  && ok "slice new makes an unknown --kind with one advice: line naming the set, research included (exit 0)" || bad "slice new on an unknown --kind (rc $uk_rc) -- $uk"
rm -r "$F/works/phases/active/P1/slices/P1.S9" && ( cd "$F" && python3 "$ENG" check >/dev/null 2>&1 )
# 0.3.0 retired deferred jobs: defer-job, deferred, promote-deferred and drop-deferred each refuse in one line,
# exit 1, naming the agenda's way, and write nothing (here with the old verbs' own arguments).
rv_tree() { ( cd "$F" && find works -type f | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
rv_t0=$(rv_tree); rv_bad=""
for rv_cmd in "defer-job --title x --reason r --trigger t --source manual" "deferred" "promote-deferred D1 --phase P8 --slice P8.S1 --create-phase" "drop-deferred D1 --reason x"; do
  rv=$( cd "$F" && python3 "$ENG" $rv_cmd 2>&1 ); rv_rc=$?; rv_v=${rv_cmd%% *}  # shellcheck disable=SC2086
  { [ "$rv_rc" -eq 1 ] && [ "$(printf '%s\n' "$rv" | wc -l | tr -d ' ')" = 1 ] && printf '%s\n' "$rv" | grep -qE "^sikstack $rv_v is retired \(deferred jobs are agenda items now, since 0\.3\.0\): .*agenda"; } || rv_bad="$rv_bad [$rv_v rc=$rv_rc: $rv]"
done
[ -z "$rv_bad" ] && [ "$rv_t0" = "$(rv_tree)" ] && [ ! -d "$F/works/phases/active/P8" ] \
  && ok "defer-job, deferred, promote-deferred and drop-deferred each refuse in one line, exit 1, pointing at the agenda; nothing written" \
  || bad "a retired deferred verb is not a one-line refusal --$rv_bad"
# The two-word ones, as an older plugin's skills call them on the shared engine: the same line in a folder with no
# workspace, naming what to do instead, with no traceback and no friction offer.
newtmp RVN; rv_bad=""
while IFS='|' read -r rv_cmd rv_way; do
  for rv_at in "$RVN" "$F"; do
    rv=$( cd "$rv_at" && python3 "$ENG" $rv_cmd 2>&1 ); rv_rc=$?; rv_v=$(printf '%s' "$rv_cmd" | cut -d' ' -f1,2)  # shellcheck disable=SC2086
    { [ "$rv_rc" -eq 1 ] && [ "$(printf '%s\n' "$rv" | wc -l | tr -d ' ')" = 1 ] && printf '%s\n' "$rv" | grep -q "^sikstack $rv_v is retired (.*): .*$rv_way"; } || rv_bad="$rv_bad [$rv_cmd rc=$rv_rc: $rv]"
  done
done <<'RVEOF'
pr carve P1 --stack web=api|sikstack pr branch <P> --name
pr components|sikstack pr branch <P> --name
pr components --record --strict|sikstack pr branch <P> --name
pr preview P1|gh pr create --draft
pr preview|sikstack pr record <P>
pr rules|sikstack pr team
pr rules --rule x --choice team|sikstack pr team
repo detect-rules api|sikstack repo rules <name> --set
repo map-anchors api|sikstack phase scope <P> --repo <name> --base
RVEOF
[ -z "$rv_bad" ] && [ "$rv_t0" = "$(rv_tree)" ] \
  && ok "pr carve, pr components, pr preview, pr rules (bare and with flags), repo detect-rules and repo map-anchors each refuse in one line naming what to do instead, exit 1, in a workspace and in a folder with none; nothing written" \
  || bad "a retired pr or repo command is not a one-line refusal --$rv_bad"
( cd "$F" && python3 "$ENG" slice new --phase P1 --slice P1.S1 --name "design round" --kind co-work >/dev/null 2>&1 ) \
  && ok "slice new accepts --kind co-work (absent from history, present in the set)" || bad "slice new rejected --kind co-work"
# v36 research kind: in the set (the advice above names it) and creatable.
( cd "$F" && python3 "$ENG" slice new --phase P1 --slice P1.S2 --name "learn first" --kind research --risk high >/dev/null 2>&1 ) \
  && grep -q '"kind": "research"' "$F/works/phases/active/P1/slices/P1.S2/slice.json" \
  && ok "slice new accepts --kind research (v36, findings-only, always the high tier)" || bad "slice new rejected --kind research"
# Doc consolidation is retired: a passing review stamps no debt, and a phase.json still carrying an older
# install's `consolidation: "pending"` is ignored -- validate passes,
# next names no debt, and the phase archives like any other.
( cd "$F" && python3 "$ENG" phase new --phase P2 --name "Old debt probe" --objective "probe" >/dev/null 2>&1 \
  && python3 "$ENG" gate P2 waive --note "probe" >/dev/null 2>&1 \
  && python3 "$ENG" slice status P2.DECOMP done >/dev/null 2>&1 \
  && python3 "$ENG" slice status P2.REVIEW done >/dev/null 2>&1 \
  && python3 "$ENG" review P2 --verdict pass >/dev/null 2>&1 ) || bad "old-debt probe: could not pass P2"
! grep -q '"consolidation"' "$F/works/phases/active/P2/phase.json" \
  && ok "a passing review stamps no doc-consolidation debt" || bad "the passing review stamped a consolidation field"
python3 - "$F/works/phases/active/P2/phase.json" <<'PY2'
import json, sys
p = sys.argv[1]
d = json.load(open(p)); d["consolidation"] = "pending"; d["consolidates"] = ["P1"]
json.dump(d, open(p, "w"), indent=2)
PY2
old_next=$( cd "$F" && python3 "$ENG" next 2>&1 ); old_val=$( cd "$F" && python3 "$ENG" check --no-rebuild 2>&1 ); old_rc=$?
[ "$old_rc" -eq 0 ] && ! printf '%s\n%s\n' "$old_next" "$old_val" | grep -q "consolidation\|stale_docs\|oversized_doc_sections" \
  && ok "an older install's consolidation fields are ignored: validate passes and neither next nor validate names a debt" \
  || bad "the retired consolidation fields were read (rc=$old_rc): $old_val"
# phase rotate (v54; the docs-phase branches retired with the debt): rotate=archive is its one result off a
# parallel stream, archiving every cleanly archivable phase and leaving the open ones. Probed on a copy.
newtmp ROT; cp -R "$F/../." "$ROT/"; ROT="$ROT/.sikstack"
rot_out=$( cd "$ROT" && python3 "$ENG" phase rotate 2>&1 ); rot_rc=$?
[ "$rot_rc" -eq 0 ] && [ "$(printf '%s\n' "$rot_out" | head -1)" = "rotate=archive" ] && printf '%s\n' "$rot_out" | grep -q "^rotated 1 done phase(s) to archived:" \
  && [ ! -d "$ROT/works/phases/active/P2" ] && [ -d "$ROT/works/phases/active/P1" ] \
  && ( cd "$ROT" && python3 "$ENG" check --no-rebuild >/dev/null 2>&1 ) \
  && ok "phase rotate prints rotate=archive and archives the done phase (its old consolidation stamp ignored), leaving the open one" \
  || bad "phase rotate did not archive the done phase with rotate=archive (rc=$rot_rc): $rot_out"
rot_ao=$( cd "$ROT" && python3 "$ENG" phase rotate --archive-only 2>&1 ); rot_ao_rc=$?
[ "$rot_ao_rc" -eq 0 ] && ! printf '%s\n' "$rot_ao" | grep -q "^rotate=" \
  && ok "phase rotate --archive-only exits 0 and prints no rotate= line" \
  || bad "phase rotate --archive-only failed (rc=$rot_ao_rc) or printed a rotate= line: $rot_ao"
( cd "$F" && python3 "$ENG" phase archive P2 >/dev/null 2>&1 ) && [ ! -d "$F/works/phases/active/P2" ] \
  && ok "phase archive archives a phase carrying an older install's consolidation stamp" || bad "phase archive held a phase on a retired consolidation stamp"
# The fixture becomes a git repo here; the later dashboard test re-inits it harmlessly.
( cd "$F" && git init -q . >/dev/null 2>&1 && git add -A >/dev/null 2>&1 \
    && git -c user.email=smoke@example.invalid -c user.name=smoke commit -qm "fixture baseline" >/dev/null 2>&1 ) \
  || bad "could not make the fixture a git repo"
python3 - "$F/works/phases/active/P1/slices/P1.S1/slice.json" <<'PY2'
import json, sys
p = sys.argv[1]
d = json.load(open(p)); d["kind"] = "invented-by-an-adopter"
json.dump(d, open(p, "w"), indent=2)
PY2
kind_out=$( cd "$F" && python3 "$ENG" check --no-rebuild 2>&1 ); kind_rc=$?
printf '%s\n' "$kind_out" | grep -q "unknown kind 'invented-by-an-adopter'" && [ "$kind_rc" -eq 0 ] \
  && ok "validate warns on an unknown kind and still exits 0 (adopting history survives)" \
  || bad "validate did not warn exit-code-neutrally on an unknown kind (rc=$kind_rc)"
python3 - "$F/works/phases/active/P1/slices/P1.S1/slice.json" <<'PY2'
import json, sys
p = sys.argv[1]
d = json.load(open(p)); d["kind"] = "co-work"
json.dump(d, open(p, "w"), indent=2)
PY2
# v53 route table: .sikstack/config.toml's [claude.<row>] tables override the adapter's rows key by key, and route prints
# the routing decision, writing nothing (sync-agents retired with the installer: every row is passed per dispatch). Its
# probes unset the environment variables it reads, so a run inside an ocx session (a loopback ANTHROPIC_BASE_URL) or on
# Bedrock still sees the plain table.
erenv() { env -u ANTHROPIC_BASE_URL -u CLAUDE_CODE_EFFORT_LEVEL -u CLAUDE_CODE_SUBAGENT_MODEL_FORCE -u CLAUDE_CODE_USE_BEDROCK -u CLAUDE_CODE_USE_VERTEX -u CLAUDE_CODE_USE_FOUNDRY -u ANTHROPIC_DEFAULT_HAIKU_MODEL "$@"; }
er() { ( cd "$F" && erenv python3 "$ADP" route "$@" 2>&1 ); }
printf '[claude.high]\nmodel = "fable"\n' > "$F/config.toml"; er_out=$(er P1.DECOMP)
printf '%s\n' "$er_out" | grep -qx 'model=fable' && printf '%s\n' "$er_out" | grep -qx 'subagent_type=sikstack:slice-executor' \
  && grep -q "^model: opus$" "$PLUGIN/agents/slice-executor.md" \
  && ok "a [claude.high] alias override shows in route and touches no agent file (the row is passed per dispatch)" \
  || bad "a [claude.high] override is missing from route, or an agent file changed: $er_out"
printf '[claude.high]\nmodel = "claude-opus-5-5"\n' > "$F/config.toml"
hi_out=$( cd "$F" && python3 "$ADP" route 2>&1 ); hi_rc=$?
[ "$hi_rc" -ne 0 ] && printf '%s\n' "$hi_out" | grep -q 'must be an Agent-tool alias' \
  && ok "a full model id on any row is refused (every row is passed per dispatch, so an alias only)" || bad "[claude.high] full id not refused (rc=$hi_rc): $hi_out"
printf '[notes]\nserver = "https://example.invalid"\n\n[claude.mid]\nmodel = "sonnet"\n' > "$F/config.toml"; er_out=$(er)
printf '%s\n' "$er_out" | grep -qE '^mid +sikstack:slice-executor +sonnet +medium +model config.toml / effort default$' \
  && ok "config.toml's other tables are skipped whole; its [claude.mid] row is read" || bad "a foreign table in config.toml broke route: $er_out"
printf 'mode = "flex"\n' > "$F/config.toml"
mode_out=$( cd "$F" && python3 "$ADP" route 2>&1 ); mode_rc=$?
[ "$mode_rc" -ne 0 ] && printf '%s\n' "$mode_out" | grep -q 'retired in workspace v53' \
  && ok "a leftover mode = line is refused with the v53 migration message" || bad "mode = \"flex\" was not refused with the v53 migration (rc=$mode_rc): $mode_out"
printf '[claude.low]\nmodel = "sonnet"\n' > "$F/config.toml"
( cd "$F" && python3 "$ADP" route 2>&1 | grep -q 'retired in workspace v23' ) && ok "retired [claude.low] section rejected with a migration message" || bad "[claude.low] should be rejected as a retired tier"
printf '[codex.high]\nmodel = "gpt-5.6-sol"\n' > "$F/config.toml"
( cd "$F" && python3 "$ADP" route 2>&1 | grep -q 'removed in workspace v31' ) && ok "leftover [codex.*] section rejected with the v31 migration message" || bad "[codex.*] should be rejected as removed support"
printf '[claude.cheap]\nmodel = "haiku"\n' > "$F/config.toml"
( cd "$F" && python3 "$ADP" route 2>&1 | grep -q 'the cheap row was retired in workspace v83' ) \
  && ok "a leftover [claude.cheap] is refused with the v83 migration message" || bad "[claude.cheap] should be rejected as a retired row"
printf '[claude.research]\nmodel = "claude-opus-5-5"\n' > "$F/config.toml"
( cd "$F" && python3 "$ADP" route 2>&1 | grep -q 'must be an Agent-tool alias' ) \
  && ok "a full model id on the research row is refused (it runs a file the mid row owns, so an alias only)" || bad "[claude.research] accepted a full model id"
printf '[claude.research]\neffort = "hgih"\n' > "$F/config.toml"
( cd "$F" && python3 "$ADP" route 2>&1 | grep -q 'effort must be one of' ) \
  && ok "an effort outside the Agent tool's levels is refused" || bad "[claude.research] accepted an unknown effort"
printf '[claude.nope]\nmodel = "opus"\n' > "$F/config.toml"
( cd "$F" && python3 "$ADP" route 2>&1 | grep -q 'unknown route' ) \
  && ok "an unknown [claude.<row>] is refused" || bad "[claude.nope] was accepted"
rm -f "$F/config.toml"
er_out=$(er)
[ "$(printf '%s\n' "$er_out" | grep -cE '^(high|research|design|critic|code|mid|explore|cross) ')" = "8" ] && ! printf '%s\n' "$er_out" | grep -qE '^(cheap|judge) ' && printf '%s\n' "$er_out" | grep -qx 'proxy=none' \
  && printf '%s\n' "$er_out" | grep -qE '^route +agent +model +effort +source$' \
  && printf '%s\n' "$er_out" | grep -qE '^design +sikstack:design-drafter +opus +high +default$' \
  && printf '%s\n' "$er_out" | grep -qE '^critic +sikstack:design-critic +sonnet +high +default$' \
  && printf '%s\n' "$er_out" | grep -qE '^code +sikstack:code-reader +sonnet +high +default$' \
  && printf '%s\n' "$er_out" | grep -qE '^cross +run-agent cross-reviewer +neon +high +default$' \
  && printf '%s\n' "$er_out" | grep -qE '^high +sikstack:slice-executor +opus +high +default$' && printf '%s\n' "$er_out" | grep -qE '^research +sikstack:slice-executor +opus +high +default$' \
  && printf '%s\n' "$er_out" | grep -qE '^mid +sikstack:slice-executor +opus +medium +default$' \
  && printf '%s\n' "$er_out" | grep -qE '^explore +Explore +haiku +xhigh +default$' \
  && ! printf '%s\n' "$er_out" | grep -q '^warning=fairness' && ! printf '%s\n' "$er_out" | grep -q 'tier' && ! printf '%s\n' "$er_out" | grep -q '^fallback=' \
  && ok "route (bare) prints the seven rows and the cross-reviewer with the agent column, no tier and no cheap row (opus@high, the reader and the critic sonnet@high, mid opus@medium, explore haiku@xhigh, the cross-review neon@high) and proxy=none; explore names Claude Code's built-in Explore, bare" || bad "route bare table wrong: $er_out"
er_out=$(er P1.DECOMP)
printf '%s\n' "$er_out" | grep -qx 'route=high' && ! printf '%s\n' "$er_out" | grep -q '^tier=' \
  && printf '%s\n' "$er_out" | grep -qx 'subagent_type=sikstack:slice-executor' && printf '%s\n' "$er_out" | grep -qx 'model=opus' \
  && printf '%s\n' "$er_out" | grep -qx 'effort=high' && printf '%s\n' "$er_out" | grep -qx 'attribution=Claude Opus 5.5' \
  && ok "route sends a decomposition slice to the high row (slice-executor, opus@high, Claude Opus 5.5, no tier= line)" || bad "route P1.DECOMP wrong: $er_out"
er_out=$(er P1.S2)
printf '%s\n' "$er_out" | grep -qx 'route=research' && printf '%s\n' "$er_out" | grep -qx 'effort=high' \
  && printf '%s\n' "$er_out" | grep -qx 'subagent_type=sikstack:slice-executor' \
  && ok "route sends a research slice to the research row (slice-executor, opus@high)" || bad "route research slice wrong: $er_out"
( cd "$F" && python3 "$ENG" slice new --phase P1 --slice P1.S9 --name "docs probe" --kind docs --risk low >/dev/null 2>&1 ) \
  || bad "route probe: slice new P1.S9 (docs, low) failed"
er_out=$(er P1.S9)
printf '%s\n' "$er_out" | grep -qx 'route=mid' && printf '%s\n' "$er_out" | grep -qx 'reason=kind docs rated low' && ! printf '%s\n' "$er_out" | grep -q '^tier=' \
  && printf '%s\n' "$er_out" | grep -qx 'subagent_type=sikstack:slice-executor' && printf '%s\n' "$er_out" | grep -qx 'model=opus' \
  && printf '%s\n' "$er_out" | grep -qx 'effort=medium' && printf '%s\n' "$er_out" | grep -qx 'attribution=Claude Opus 5.5' && ! printf '%s\n' "$er_out" | grep -q '^fallback=' \
  && ok "a low docs slice runs on the mid row, opus@medium (v83: no Haiku slice row)" || bad "route low docs slice wrong: $er_out"
er_out=$( cd "$F" && erenv CLAUDE_CODE_USE_BEDROCK=1 python3 "$ADP" route P1.S9 2>&1 )
er_x=$( cd "$F" && erenv CLAUDE_CODE_USE_FOUNDRY=1 python3 "$ADP" route --explore 2>&1 )
printf '%s\n' "$er_out" | grep -qx 'model=opus' && ! printf '%s\n' "$er_out" | grep -q '^fallback=' \
  && printf '%s\n' "$er_x" | grep -qx 'model=haiku' && ! printf '%s\n' "$er_x" | grep -q '^fallback=' \
  && ok "on Bedrock and Foundry nothing falls back: a low docs slice stays on the mid row and explore keeps haiku" || bad "platform fallback wrong: $er_out / $er_x"
er_out=$(er P1.S9 --retry)
printf '%s\n' "$er_out" | grep -qx 'route=high' && printf '%s\n' "$er_out" | grep -qx 'attempt=2' && printf '%s\n' "$er_out" | grep -qx 'reason=second attempt' \
  && printf '%s\n' "$er_out" | grep -qx 'subagent_type=sikstack:slice-executor' && printf '%s\n' "$er_out" | grep -qx 'model=opus' \
  && ok "route --retry sends a second attempt to the high row (the same slice-executor, on opus)" || bad "route --retry wrong: $er_out"
printf '[claude.mid]\nmodel = "sonnet"\neffort = "high"\n' > "$F/config.toml"
er_out=$(er P1.S9)
printf '%s\n' "$er_out" | grep -qx 'model=sonnet' && printf '%s\n' "$er_out" | grep -qx 'attribution=Claude Sonnet 5.5' \
  && ok "a [claude.mid] override carries a low docs slice with it (sonnet, attributed to Claude Sonnet 5.5)" || bad "route mid override on a docs slice wrong: $er_out"
er_out=$( cd "$F" && env -u CLAUDE_CODE_EFFORT_LEVEL -u CLAUDE_CODE_SUBAGENT_MODEL_FORCE ANTHROPIC_BASE_URL=http://127.0.0.1:10100 python3 "$ADP" route P1.S9 2>&1 )
printf '%s\n' "$er_out" | grep -qx 'model=sonnet' && ! printf '%s\n' "$er_out" | grep -q '^fallback=' \
  && ok "behind a loopback ANTHROPIC_BASE_URL (ocx/Kiro) a slice row never falls back" || bad "route proxy moved a slice row: $er_out"
er_out=$(er)
printf '%s\n' "$er_out" | grep -qx 'override=mid sonnet@high (default opus@medium)' && [ "$(printf '%s\n' "$er_out" | grep -c '^override=')" = "1" ] \
  && ok "the bare table prints an override= line for the row executors.toml pins, beside its default" || bad "route override= line wrong: $er_out"
printf '[claude.mid]\nmodel = "opus"\neffort = "medium"\n' > "$F/config.toml"
er_out=$(er)
printf '%s\n' "$er_out" | grep -q '^override=mid opus@medium same as the default ' \
  && ok "a row set to its default prints override=... same as the default" || bad "route same-as-default override wrong: $er_out"
er_out=$( cd "$F" && env -u CLAUDE_CODE_EFFORT_LEVEL -u CLAUDE_CODE_SUBAGENT_MODEL_FORCE ANTHROPIC_BASE_URL=http://127.0.0.1:10100 python3 "$ADP" route --explore 2>&1 )
printf '%s\n' "$er_out" | grep -qx 'model=sonnet' && printf '%s\n' "$er_out" | grep -qx 'subagent_type=Explore' \
  && ok "behind the same proxy route --explore falls back to sonnet" || bad "route --explore proxy fallback wrong: $er_out"
# The code reader, the critic, the drafter and the cross-reviewer: the phase's line in intent.md, then config.toml, then
# the default. `has <text> <line>...`: every line is in <text>, whole.
has() { local out="$1" l; shift; for l in "$@"; do printf '%s\n' "$out" | grep -qxF -- "$l" || return 1; done; }
ERI="$F/works/phases/active/P1/intent.md"; cp "$ERI" "$F/intent.bak"
intent() { { cat "$F/intent.bak"; printf '\n%b\n' "$1"; } > "$ERI"; }
er_out=$(er --drafter); er_c=$(er --code); er_x=$(er --cross)
has "$er_out" agent=design-drafter route=design 'drafter_source=design row' subagent_type=sikstack:design-drafter run_with=agent model=opus pass_model=yes effort=high pass_effort=yes \
  && has "$er_c" agent=code-reader route=code 'reader_source=code row' subagent_type=sikstack:code-reader run_with=agent model=sonnet pass_model=yes effort=high \
  && has "$er_x" agent=cross-reviewer route=cross cross_source=default run_with=run-agent model=neon effort=high pass_model=no pass_effort=no \
  && ! printf '%s\n' "$er_x" | grep -q '^subagent_type=' \
  && ok "the defaults: the drafter opus@high and the reader sonnet@high on Claude Code's own subagents, the cross-reviewer by run-agent" || bad "a default dispatch is wrong: $er_out / $er_c / $er_x"
er_same=1; for r in drafter critic code cross; do [ "$(er --$r)" = "$(er --$r --phase P1)" ] || er_same=0; done
[ "$er_same" = 1 ] && ok "a phase without the line routes as no phase does" || bad "a phase without a Models: line changed a route"
intent 'Models: reader neon; critic opus; drafter sonnet'
er_out=$(er --code --phase P1); er_c=$(er --critic --phase P1); er_d=$(er --drafter --phase P1)
has "$er_out" 'reader_source=phase P1 Models: reader neon' run_with=run-agent model=neon pass_model=no effort=high pass_effort=no 'attribution=Antigravity (neon)' \
  && has "$er_c" 'critic_source=phase P1 Models: critic opus' run_with=agent model=opus pass_model=yes \
  && has "$er_d" 'drafter_source=phase P1 Models: drafter sonnet' run_with=agent model=sonnet 'attribution=Claude Sonnet 5.5' \
  && has "$(er --code)" model=sonnet && has "$(er --cross --phase P1)" model=neon \
  && ok "a phase's Models: line sets the reader (neon, by run-agent, its model passed to no subagent), the critic and the drafter, for that phase alone" || bad "the phase's Models: line is wrong: $er_out / $er_c / $er_d"
printf '[claude.code]\nmodel = "helium"\neffort = "medium"\n[claude.critic]\nmodel = "off"\n[cross]\nmodel = "off"   # both tools\n[claude.design]\neffort = ""\nmodel = "neon"\n' > "$F/config.toml"
er_out=$(er); er_c=$(er --code); er_x=$(er --critic); er_d=$(er --drafter)
printf '%s\n' "$er_out" | grep -qE '^code +run-agent sikstack:code-reader +helium +medium +config.toml$' && printf '%s\n' "$er_out" | grep -qE '^critic +- +off +- ' \
  && printf '%s\n' "$er_out" | grep -qE '^cross +- +off +- +config.toml$' && printf '%s\n' "$er_out" | grep -qE '^mid +sikstack:slice-executor +opus +medium +default$' \
  && has "$er_out" 'override=critic off (default sonnet@high)' 'override=cross off (default neon@high)' 'override=code helium@medium (default sonnet@high)' \
  && has "$er_c" run_with=run-agent model=helium effort=medium && has "$er_d" run_with=run-agent model=neon effort=high \
  && [ "$er_x" = "$(printf 'route=critic\noff=config.toml [claude.critic]')" ] && [ "$(er --cross)" = "$(printf 'route=cross\noff=config.toml [cross]')" ] \
  && ok "config.toml sets the workspace's: helium at the row's effort, the critic off, the cross-review off by [cross]; a role that is off prints where and nothing to dispatch" || bad "the config.toml choices are wrong: $er_out / $er_c / $er_x / $er_d"
has "$(er --code --phase P1)" model=neon effort=medium && has "$(er --critic --phase P1)" model=opus run_with=agent \
  && ok "the phase's line wins over config.toml, the effort staying the row's, and turns a critic on that config.toml turns off" || bad "the phase's line lost to config.toml: $(er --code --phase P1) / $(er --critic --phase P1)"
rm -f "$F/config.toml"; intent 'Models: critic off; cross off'
[ "$(er --critic --phase P1)" = "$(printf 'route=critic\noff=phase P1 Models: critic off')" ] && [ "$(er --cross --phase P1)" = "$(printf 'route=cross\noff=phase P1 Models: cross off')" ] \
  && has "$(er --critic)" model=sonnet && ok "the phase's line turns the critic and the cross-review off for that phase alone" || bad "a phase's off is wrong: $(er --critic --phase P1) / $(er --cross --phase P1)"
printf '[cross]\nmodel = "neon"\n' > "$F/config.toml"; er_c=$(er --cross); er_crc=$?
printf '[claude.cross]\nmodel = "off"\n' > "$F/config.toml"; er_d=$(er); er_drc=$?
printf '[claude.mid]\nmodel = "neon"\n' > "$F/config.toml"; er_x=$(er); er_xrc=$?
printf '[claude.code]\nmodel = "off"\n' > "$F/config.toml"; er_out=$(er); er_rc=$?; rm -f "$F/config.toml"
[ "$er_crc" != 0 ] && printf '%s\n' "$er_c" | grep -q 'line 2: \[cross\] takes model = "off" and nothing else' && [ "$er_drc" != 0 ] && printf '%s\n' "$er_d" | grep -q "switch is the table \[cross\]" \
  && [ "$er_xrc" != 0 ] && printf '%s\n' "$er_x" | grep -q 'must be an Agent-tool alias (opus, sonnet, haiku)$' && [ "$er_rc" != 0 ] && printf '%s\n' "$er_out" | grep -q '(opus, sonnet, haiku), or helium, neon (run on agy)$' \
  && ok "refused in one line: another value under [cross], a [claude.cross] row (naming [cross]), agy's models on a slice row, off on the reader's" || bad "a bad config.toml choice was accepted or unclear: $er_c / $er_d / $er_x / $er_out"
# The lines' forms, on the module both harnesses read by: "" is no setting, a word the refusal holds is a refusal, and
# `~` before the value says a warning= line came with it.
python3 -B - "$PLUGIN/adapters/claude_code" "$F" <<'PY2' && ok "Models: and Drafter: are read plain, in bold, as a list item and in small letters, never in a quote or a fence; prose and a choice in another form are a warning, a mistyped setting a refusal that says how to write it and offers neither model kept for an explicit ask" || bad "a Models: or Drafter: form is read wrong (above)"
import pathlib, sys
sys.path.insert(0, sys.argv[1])
from adapter_models import phase_choice
pdir = pathlib.Path(sys.argv[2]) / "P9"; pdir.mkdir()
bad = []
for text, role, want in (
        ("Drafter: fable", "drafter", "fable"), ("Drafter: Opus", "drafter", "opus"), ("**Drafter:** fable", "drafter", "fable"),
        ("- **Drafter:** `fable`", "drafter", "fable"), ("- Drafter: neon", "drafter", "neon"), ("Drafter: fable", "reader", ""),
        ("Drafter: haiku", "drafter", "!'haiku'"), ("Drafter: haiku", "reader", ""), ("Drafter: fable\nDrafter: opus", "drafter", "!two models"),
        ("- drafter: opus / neon.", "drafter", "~"), ("- **Drafter:** opus or neon", "drafter", "~"), ("Drafter:", "drafter", "~"),
        ("> Drafter: fable", "drafter", "~"), ("- > Drafter: fable", "drafter", "~"), ("> they said\nDrafter: fable", "drafter", "~"),
        ("> they said\n\nDrafter: fable", "drafter", "fable"), ("> they said\n- Drafter: fable", "drafter", "fable"),
        ("```\nDrafter: fable\n```\nDrafter: opus", "drafter", "~opus"), ("~~~ text\nModels: reader neon\n```\nModels: foo\n~~~", "reader", "~"),
        ("````\n```\nModels: reader neon\n````", "reader", "~"), ("- ```\n  Models: reader neon\n  ```\nModels: reader opus", "reader", "~opus"),
        ("```x```\nModels: reader neon", "reader", "neon"),
        ("Models: reader neon; critic off; drafter sonnet; cross off", "critic", "off"), ("Models: Reader Neon;", "reader", "neon"),
        ("- **Models:** cross off.", "cross", "off"), ("Models: drafter carbon", "drafter", "carbon"), ("Models: critic fable", "critic", "fable"),
        ("models: reader neon; cross off", "cross", "off"), ("drafter: fable", "drafter", "fable"), ("> Models: reader neon", "reader", "~"),
        ("Drafter = fable", "drafter", "~"), ("Drafter model: fable", "drafter", "~"), ("| Drafter | fable |", "drafter", "~"),
        ("Drafter = fable", "reader", ""), ("> Models: a row per order", "reader", ""), ("The drafter runs on opus.", "drafter", ""),
        ("Models: cross-tenant User and Account tables", "cross", "~off"), ("Models: cross-tenant User and Account tables", "reader", "~"),
        ("Models: Reader neon; Cross-review disabled", "cross", "~off"), ("> Models: crossreview disabled", "cross", "~off"),
        ("Models: Neon Postgres schema for orders", "cross", "~"), ("Models: Neon Postgres schema for orders", "reader", "~"),
        ("Models: screen reader fields on Document", "reader", "~"), ("- **Models:** carbon emission estimates", "drafter", "~"),
        ("Models: the settings page lists Sonnet and Opus by price.", "critic", "~"), ("Models: Reader, Order", "reader", "~"),
        ("Models: reader neom", "reader", "!cannot read"), ("Models: critic opuss", "reader", "!cannot read"), ("Drafter: opuss", "drafter", "!'opuss'"),
        ("Drafter: undecided", "drafter", "~"),
        ("Models: critic off", "reader", ""), ("Models: critic off\nModels: reader neon", "reader", "neon"),
        ("Models: reader neon\nModels: reader opus", "reader", "!two models"), ("Models: reader neon; reader opus", "critic", "!two models"),
        ("Models: drafter neon\nDrafter: opus", "drafter", "!two models"), ("Models: drafter opus\nDrafter: opus", "drafter", "opus"),
        ("Models: reader neon, critic off", "reader", "!cannot read"), ("Models: reader haiku", "critic", "!cannot read"),
        ("Models: reader off", "reader", "!cannot read"), ("Models: cross neon", "cross", "!cannot read"), ("Models: redaer neon", "reader", "!cannot read"),
        ("Models: reader", "reader", "~"), ("Models: User and Order get a field", "reader", "~"), ("Models:", "reader", "~")):
    (pdir / "intent.md").write_text(text + "\n", encoding="utf-8")
    try:
        model, source, notes = phase_choice(pdir, role)
        got, said = ("~" if notes else "") + (model or ""), " ".join(notes)
        fine = got == want and bool(source) == bool(model) and all(n.startswith("warning=") and "\n" not in n for n in notes)
    except SystemExit as exc:
        got = said = str(exc)
        fine = want.startswith("!") and want[1:] in said and 'one line such as "Models: ' in said and "\n" not in said
    if not fine or "fable" in said.replace("Drafter: fable", "") or "carbon" in said:
        bad.append((text, role, want, got))
print("\n".join(map(repr, bad)), end="\n" if bad else "")
raise SystemExit(bool(bad))
PY2
intent '## Design Style\n\nbuild-after: one flow.\nDrafter: fable'
er_out=$(er --drafter --phase P1)
has "$er_out" model=fable effort=high run_with=agent 'attribution=Claude Fable 5.2' 'drafter_source=phase P1 Drafter: fable' \
  && ok "a phase's Drafter: fable still dispatches the drafter on fable at the design row's effort" || bad "route --drafter --phase fable wrong: $er_out"
er_out=$( cd "$F" && env -u CLAUDE_CODE_EFFORT_LEVEL -u CLAUDE_CODE_SUBAGENT_MODEL_FORCE ANTHROPIC_BASE_URL=http://127.0.0.1:10100 python3 "$ADP" route --drafter --phase P1 2>&1 )
has "$er_out" model=opus && printf '%s\n' "$er_out" | grep -q '^fallback=design model fable -> opus ' \
  && ok "behind a loopback proxy a Fable drafter falls back to opus" || bad "route --drafter proxy fallback wrong: $er_out"
intent '- drafter: opus / neon.'
er_out=$(er --drafter --phase P1); er_rc=$?
[ "$er_rc" = 0 ] && has "$er_out" model=opus 'drafter_source=design row' && printf '%s\n' "$er_out" | grep -q '^warning=.*read as prose' \
  && ok "a prose bullet about the drafter is no setting, and a warning says so" || bad "a prose bullet about the drafter stopped or changed route (rc=$er_rc): $er_out"
intent 'Models: reader neon'
er_out=$( cd "$F" && env -u ANTHROPIC_BASE_URL -u CLAUDE_CODE_SUBAGENT_MODEL_FORCE CLAUDE_CODE_EFFORT_LEVEL=low python3 "$ADP" route --code --phase P1 2>&1 )
er_c=$(er --explore --phase P1); er_crc=$?
! printf '%s\n' "$er_out" | grep -q '^warning=' && [ "$er_crc" != 0 ] && printf '%s\n' "$er_c" | grep -q 'goes with --drafter, --critic, --code or --cross' \
  && ok "a run-agent dispatch carries no warning about Claude Code's own subagents, and --phase goes with the four roles only" || bad "route --code env warning or --explore --phase wrong: $er_out / $er_c"
mv "$F/intent.bak" "$ERI"
er_out=$( { er; er --help; for r in code critic drafter cross; do er --$r; done; cat "$PLUGIN/templates/config.toml"; } 2>&1 )
! printf '%s\n' "$er_out" | grep -qiE 'fable|carbon' && ok "no route output, its help or the config.toml seed offers fable or carbon" || bad "fable or carbon is offered: $(printf '%s\n' "$er_out" | grep -iE 'fable|carbon' | cut -c1-300)"
# P36.S5B, v75: the critic runs design-critic and may share the drafter's model. 2.0.0 retired the judge row:
# --judge is gone, and a [claude.judge] table left in config.toml is a warning= line, never an error.
er_out=$(er --critic); er_j=$( cd "$F" && python3 "$ADP" route --judge 2>&1 ); er_jrc=$?
printf '%s\n' "$er_out" | grep -qx 'route=critic' && printf '%s\n' "$er_out" | grep -qx 'subagent_type=sikstack:design-critic' \
  && printf '%s\n' "$er_out" | grep -qx 'model=sonnet' && printf '%s\n' "$er_out" | grep -qx 'effort=high' \
  && [ "$er_jrc" = 2 ] && printf '%s\n' "$er_j" | grep -q 'unrecognized arguments: --judge' \
  && ok "route --critic (sonnet@high) dispatches design-critic; route --judge is gone (usage error)" || bad "route --critic/--judge wrong: $er_out / $er_j"
printf '[claude.critic]\nmodel = "opus"\neffort = "xhigh"\n' > "$F/config.toml"
er_out=$( cd "$F" && env -u ANTHROPIC_BASE_URL python3 "$ADP" route --critic 2>&1 ); er_rc=$?
[ "$er_rc" -eq 0 ] && printf '%s\n' "$er_out" | grep -qx 'model=opus' \
  && ! printf '%s\n' "$(er)" | grep -q '^warning=fairness' \
  && ok "a critic on the drafter's model is accepted (exit 0, model=opus) and the bare table does not warn (v75)" || bad "the critic on the drafter's model was refused or warned (rc=$er_rc): $er_out"
printf '[claude.judge]\nmodel = "fable"\neffort = "high"\n[claude.mid]\neffort = "high"\n' > "$F/config.toml"
er_out=$( cd "$F" && env -u ANTHROPIC_BASE_URL -u CLAUDE_CODE_EFFORT_LEVEL -u CLAUDE_CODE_SUBAGENT_MODEL_FORCE python3 "$ADP" route 2>&1 ); er_rc=$?
er_s=$( cd "$F" && env -u ANTHROPIC_BASE_URL -u CLAUDE_CODE_EFFORT_LEVEL -u CLAUDE_CODE_SUBAGENT_MODEL_FORCE python3 "$ADP" route P1.DECOMP 2>&1 ); er_src=$?
[ "$er_rc" -eq 0 ] && [ "$er_src" -eq 0 ] && printf '%s\n' "$er_out" | grep -q '^warning=config.toml line 1: the \[claude.judge\] row retired in sikstack 2.0.0' \
  && printf '%s\n' "$er_out" | grep -qE '^mid +sikstack:slice-executor +opus +high ' && ! printf '%s\n' "$er_out" | grep -q '^judge ' \
  && printf '%s\n' "$er_s" | grep -q '^warning=config.toml line 1: the \[claude.judge\]' \
  && ok "a [claude.judge] table left in config.toml is a warning= line (exit 0), skipped, and the rows after it still read" || bad "a [claude.judge] table was refused or silent (rc=$er_rc/$er_src): $er_out / $er_s"
rm -f "$F/config.toml"
( cd "$F" && env -u ANTHROPIC_BASE_URL -u CLAUDE_CODE_SUBAGENT_MODEL_FORCE CLAUDE_CODE_EFFORT_LEVEL=high python3 "$ADP" route P1.DECOMP 2>&1 | grep -q '^warning=CLAUDE_CODE_EFFORT_LEVEL' ) \
  && ok "route warns that CLAUDE_CODE_EFFORT_LEVEL outranks every per-dispatch effort" || bad "route did not warn on CLAUDE_CODE_EFFORT_LEVEL"
cp "$PLUGIN/templates/config.toml" "$F/config.toml"
er_out=$(er)
printf '%s\n' "$er_out" | grep -qE '^mid +sikstack:slice-executor +opus +medium +default$' && ! printf '%s\n' "$er_out" | grep -q '^agent files' \
  && ! printf '%s\n' "$er_out" | grep -q '^override=' \
  && ok "the shipped config.toml seed sets no row: the defaults, no override= line" || bad "route on the shipped config.toml seed wrong: $er_out"
( cd "$F" && python3 "$ENG" executor-mode 2>&1 | grep -q 'invalid choice' ) \
  && ok "executor-mode is gone from the engine (v53: route replaces it)" || bad "the engine still accepts executor-mode"

echo "== Test 104: the pointer follows the running phase -- with no phase started next points at the first planned phase by order (and hints its worktree start); a later phase started on this checkout holds the pointer past an older planned one, its typed pending stop prints WAITING ON OPERATOR with stop_kind= and on_words=, and worktree status, the resume card and backlog.md agree; with the stop cleared next names the older planned phase as the one that can start beside it; a blocked later phase leaves the pointer on the planned one, an in-review one holds it and names the planned one; two started phases keep phase order =="
newtmp CPW; CPH="$CPW/host"; mkhost "$CPH" > "$CPW/install.txt" 2>&1 || bad "pointer probe: the install failed -- $(tail -2 "$CPW/install.txt")"
ptr() { ( cd "$CPH" && python3 "$ENG" "$@" 2>&1 ); }
{ ptr phase new --phase P1 --name Older --objective "planned first" && ptr phase new --phase P2 --name Later --objective "started first"; } > "$CPW/new.txt" \
  || bad "pointer probe: phase new failed -- $(tail -2 "$CPW/new.txt")"
CP_TAIL=" -- the default: run it before the phase's first slice start, unless the operator keeps the phase on this checkout"
# (a) nothing started: the first planned phase by order, and its worktree start.
cp_a=$(ptr next)
printf '%s\n' "$cp_a" | grep -qx 'current_phase=P1' && printf '%s\n' "$cp_a" | grep -qx 'current_slice=P1.DECOMP' \
  && printf '%s\n' "$cp_a" | grep -qx "hint: P1 starts in its own worktree: sikstack worktree start P1 --host-branch <name>$CP_TAIL" \
  && ok "with no phase started, next points at the first planned phase by order and hints its worktree start" \
  || bad "the pointer with no phase started is wrong -- $(printf '%s\n' "$cp_a" | grep -E '^(current|hint)' | tr '\n' ' ')"
# (b) P2 started here (P1 still planned), one wave slice running and one in a typed pending stop.
{ ptr slice start P2.DECOMP && ptr slice new --phase P2 --slice P2.S1 --name one --depends-on none \
  && ptr slice new --phase P2 --slice P2.S2 --name two --depends-on none && ptr slice finish P2.DECOMP --outcome cut \
  && ptr slice start P2.S1 && ptr slice start P2.S2 \
  && ptr slice status P2.S2 pending --stop-kind decision --on-words "the operator picks the schema; P2.S2 resumes with it"; } > "$CPW/b.txt" \
  || bad "pointer probe: P2's slices failed -- $(tail -2 "$CPW/b.txt")"
cp_b=$(ptr next); cp_st=$(ptr worktree status); cp_card=$(ptr next --card)
printf '%s\n' "$cp_b" | grep -qx 'current_phase=P2' && printf '%s\n' "$cp_b" | grep -qx 'waiting_on_operator=P2.S2' \
  && printf '%s\n' "$cp_b" | grep -q '^WAITING ON OPERATOR: slice P2.S2 is pending' && printf '%s\n' "$cp_b" | grep -qx 'stop_kind=decision' \
  && printf '%s\n' "$cp_b" | grep -qx 'on_words=the operator picks the schema; P2.S2 resumes with it' \
  && [ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$CPH/.sikstack/works/phases/active/P1/phase.json")" = planned ] \
  && printf '%s\n' "$cp_st" | grep -qx 'current_phase=P2' && printf '%s\n' "$cp_st" | grep -qx 'waiting_on_operator=P2.S2' \
  && printf '%s\n' "$cp_card" | grep -q '^pointer: phase P2 in_progress' \
  && grep -qx -- '- Current phase: `P2`' "$CPH/.sikstack/works/backlog.md" && grep -qx -- '- Waiting on operator: `P2.S2`' "$CPH/.sikstack/works/backlog.md" \
  && ( cd "$CPH" && python3 "$ENG" check --no-rebuild >/dev/null 2>&1 ) \
  && ok "a started phase holds the pointer past an older planned one: next prints current_phase=P2, waiting_on_operator=P2.S2, WAITING ON OPERATOR, stop_kind= and on_words=; worktree status, the resume card and backlog.md agree; check passes" \
  || bad "the pointer does not follow the running phase -- next: $(printf '%s\n' "$cp_b" | grep -E '^(current|waiting|WAITING|stop_kind|on_words)' | tr '\n' ' ') status: $(printf '%s\n' "$cp_st" | grep -E '^(current_phase|waiting)' | tr '\n' ' ') card: $(printf '%s\n' "$cp_card" | grep '^pointer')"
# (c) the stop cleared: P2 runs, and the older planned P1 is the phase that can start beside it.
ptr slice status P2.S2 in_progress >/dev/null; cp_c=$(ptr next)
printf '%s\n' "$cp_c" | grep -qx 'current_phase=P2' && printf '%s\n' "$cp_c" | grep -qx 'current_slice=P2.S1' && ! printf '%s\n' "$cp_c" | grep -q '^WAITING' \
  && printf '%s\n' "$cp_c" | grep -qx "hint: P1 is planned ahead of P2 -- it can run in parallel on its own branch: sikstack worktree start P1 --host-branch <name>$CP_TAIL" \
  && ok "with the stop cleared next stays on P2 and names the older planned P1 as the phase that can start beside it" \
  || bad "the pointer or hint after the stop is wrong -- $(printf '%s\n' "$cp_c" | grep -E '^(current|WAITING|hint)' | tr '\n' ' ')"
# (d) a blocked phase runs nothing: the older planned P1 keeps the pointer; in review, P2 holds it and the hint names
# P1; (e) two started phases keep phase order.
ptr phase status P2 blocked >/dev/null; cp_d=$(ptr next); ptr phase status P2 in_review >/dev/null; cp_r=$(ptr next)
ptr phase status P2 in_progress >/dev/null
ptr slice start P1.DECOMP >/dev/null; cp_e=$(ptr next)
printf '%s\n' "$cp_d" | grep -qx 'current_phase=P1' && printf '%s\n' "$cp_d" | grep -qx 'current_slice=P1.DECOMP' \
  && printf '%s\n' "$cp_r" | grep -qx 'current_phase=P2' && printf '%s\n' "$cp_r" | grep -q '^hint: P1 is planned ahead of P2 ' \
  && printf '%s\n' "$cp_e" | grep -qx 'current_phase=P1' && printf '%s\n' "$cp_e" | grep -qx 'current_slice=P1.DECOMP' && ! printf '%s\n' "$cp_e" | grep -q '^hint:' \
  && ok "a blocked later phase leaves the pointer on the older planned P1; an in-review one holds it and its hint names P1; two started phases keep phase order (P1 then)" \
  || bad "blocked, in review or two started phases are wrong -- blocked: $(printf '%s\n' "$cp_d" | grep '^current' | tr '\n' ' ') in review: $(printf '%s\n' "$cp_r" | grep -E '^(current|hint|no open)' | tr '\n' ' ') both: $(printf '%s\n' "$cp_e" | grep -E '^(current|hint)' | tr '\n' ' ')"
unset -f ptr
