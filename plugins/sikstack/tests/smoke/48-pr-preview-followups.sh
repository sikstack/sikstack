# tests/smoke/48-pr-preview-followups.sh: pr preview follow-ups -- saved Library key preferred over KB_API_TOKEN /
# SIKSTACK_LIBRARY_KEY, topics/pr-details rendered as ## First comment, and non-blocking note when the linked server
# does not advertise phase_previews yet. Test 103c.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 103c: pr preview follow-ups -- (1) with KB_API_TOKEN or SIKSTACK_LIBRARY_KEY set for another org, pr preview and --check prefer the linked org's saved key and save Members-only to the Library; without a saved key (or when stale), an env key listing project_id works while a non-matching env key stays local (retaining the saved key's failure reason when both fail); (2) non-empty topics/pr-details.md renders under ## First comment {#first-comment} after ## Screenshots {#screenshots} in both Library and local previews (omitted when absent or whitespace-only; non-UTF-8 refused), and a details file mentioning ## Files changed {#files} never breaks close's preview_match on local previews; (3) when /head omits phase_previews, pr preview (Library save), pr preview --check (separate line after preview_target=library), and close (reread for unopened Library previews) print a non-blocking advisory note without changing stop=reread, and stay silent when phase_previews is advertised or unlinked =="
newtmp PFW; PFW=$(cd "$PFW" && pwd -P); PFX="$PFW/xdg"; PFH="$PFW/h"
PFK="pf-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$PFK" > "$PFW/key"; chmod 600 "$PFW/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$PFW/fake" --port-file "$PFW/port" --key-file "$PFW/key" --project proj-1 --org org-1 --lifetime 900 > "$PFW/fake.txt" 2>&1 &
PF_PID=$!
for _ in $(seq 1 100); do [ -s "$PFW/port" ] && break; sleep 0.1; done
PFS="http://127.0.0.1:$(cat "$PFW/port" 2>/dev/null)"
pf() { ( cd "$PFH" && XDG_CONFIG_HOME="$PFX" CLAUDE_PLUGIN_DATA="$PFW/data" SIKSTACK_SERVER="$PFS" python3 "$ENG" "$@" ) 2>&1; }
pfkeys() { python3 - "$PFX/sikstack/library-keys.json" "$PFS" "$@" <<'PY'
import json, os, sys
path, server, pairs = sys.argv[1], sys.argv[2], sys.argv[3:]
os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
if not pairs:
    if os.path.exists(path): os.unlink(path)
    sys.exit(0)
orgs = {}
for i, pair in enumerate(pairs):
    org, key = pair.split("=", 1)
    orgs[org] = {"key": key, "org_id": org, "org_name": org, "email": "me@example.invalid", "saved_at": f"2026-12-1{i}T00:00:00Z"}
newest = list(orgs.values())[-1]
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(fd, json.dumps({server: {**newest, "orgs": orgs}}).encode()); os.close(fd)
PY
}
fake_ctl "$PFS" '{"library_keys": {"vk_org1key0001": "org-1", "vk_org2key0002": "org-2"}, "library_projects": {"org-1": [{"id": "proj-1", "name": "toy-project"}], "org-2": [{"id": "proj-9", "name": "other"}]}}'
pf_bad=""
{ mkhost "$PFH" && echo a > "$PFH/app.txt" && git -C "$PFH" add app.txt && git -C "$PFH" commit -qm base \
  && pf phase new --phase P1 --name "Preview followups" --objective toy && pf gate P1 require && pf slice finish P1.DECOMP --outcome cut \
  && pf pr branch P1 --name feat/f && echo b >> "$PFH/app.txt" && git -C "$PFH" commit -qam "feat: b" \
  && mkrec "$PFH" P1 && pf slice start P1.REVIEW && : > "$PFH/.sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md" \
  && git -C "$PFH/.sikstack" add -A && git -C "$PFH/.sikstack" commit -qm plan; } > "$PFW/setup.txt" 2>&1 || pf_bad="$pf_bad [setup: $(tail -3 "$PFW/setup.txt")]"
( pf link --no-browser --wait 30 > "$PFW/link.txt"; echo "rc=$?" >> "$PFW/link.txt" ) &
pf_bg=$!
for _ in $(seq 1 150); do grep -q '^code: \|^rc=' "$PFW/link.txt" 2>/dev/null && break; sleep 0.1; done
pf_code=$(code_of "$PFW/link.txt"); [ -n "$pf_code" ] && curl -s -X POST "$PFS/_fake/sign-in" -d "{\"code\":\"$pf_code\",\"state\":\"approved\"}" >/dev/null
wait "$pf_bg"; grep -qx 'rc=0' "$PFW/link.txt" || pf_bad="$pf_bad [link: $(cat "$PFW/link.txt")]"
PFT="$PFH/.sikstack/works/phases/active/P1/topics"; mkdir -p "$PFT"
printf '## Summary\n\nBody text.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne line.\n\n## Why\n\nAsked.\n\n## Related issue\n\nNone.\n' > "$PFT/pr-body.md"

# (1) Saved Library key preferred over KB_API_TOKEN / SIKSTACK_LIBRARY_KEY, plus env fallback
pfkeys org-1=vk_org1key0001
m=$(fake_mark "$PFW"); chk_kb=$(KB_API_TOKEN=vk_org2key0002 pf pr preview P1 --check); rc=$?
[ "$rc" = 0 ] && [ "$chk_kb" = "preview_target=library server=$PFS org=org-1 project=toy-project" ] || pf_bad="$pf_bad [check KB_API_TOKEN: rc=$rc $chk_kb]"
chk_sk=$(SIKSTACK_LIBRARY_KEY=vk_org2key0002 pf pr preview P1 --check); rc=$?
[ "$rc" = 0 ] && [ "$chk_sk" = "preview_target=library server=$PFS org=org-1 project=toy-project" ] || pf_bad="$pf_bad [check SIKSTACK_LIBRARY_KEY: rc=$rc $chk_sk]"
sav_kb=$(KB_API_TOKEN=vk_org2key0002 pf pr preview P1 --title "Followups"); rc=$?
[ "$rc" = 0 ] && printf '%s\n' "$sav_kb" | grep -q "^pr_preview=host:feat/f url=$PFS/documents/41?v=1 " \
  && ! printf '%s\n' "$sav_kb" | grep -q 'does not advertise phase-page preview links' || pf_bad="$pf_bad [save KB_API_TOKEN: rc=$rc $sav_kb]"
lib_reqs=$(tail -n +"$((m + 1))" "$PFW/fake/requests.jsonl" | grep '"route": "library"')
[ "$(printf '%s\n' "$lib_reqs" | grep -c '"org": "org-1"')" = "$(printf '%s\n' "$lib_reqs" | grep -c '')" ] || pf_bad="$pf_bad [sent wrong org key: $lib_reqs]"
# No saved key for org-1: matching env key succeeds; non-matching env key stays local
pfkeys
chk_env_ok=$(KB_API_TOKEN=vk_org1key0001 pf pr preview P1 --check)
[ "$chk_env_ok" = "preview_target=library server=$PFS org=org-1 project=toy-project" ] || pf_bad="$pf_bad [env fallback check: $chk_env_ok]"
sav_env_ok=$(SIKSTACK_LIBRARY_KEY=vk_org1key0001 pf pr preview P1 --title "Followups")
printf '%s\n' "$sav_env_ok" | grep -q "^pr_preview=host:feat/f url=$PFS/documents/41?v=2 " || pf_bad="$pf_bad [env fallback save: $sav_env_ok]"
chk_env_bad=$(KB_API_TOKEN=vk_org2key0002 pf pr preview P1 --check)
printf '%s\n' "$chk_env_bad" | grep -q "^preview_target=local why=the Library key here does not list this workspace's project (proj-1)" \
  || pf_bad="$pf_bad [wrong env key: $chk_env_bad]"
# Stale saved key + wrong env key retains saved key's refusal; stale saved key + valid env key falls back and succeeds
pfkeys org-1=vk_org1stale0003
chk_both_bad=$(KB_API_TOKEN=vk_org2key0002 pf pr preview P1 --check)
printf '%s\n' "$chk_both_bad" | grep -q "^preview_target=local why=the Library key for this workspace's org was refused (" \
  || pf_bad="$pf_bad [stale saved + wrong env: $chk_both_bad]"
chk_stale_ok=$(SIKSTACK_LIBRARY_KEY=vk_org1key0001 pf pr preview P1 --check)
[ "$chk_stale_ok" = "preview_target=library server=$PFS org=org-1 project=toy-project" ] || pf_bad="$pf_bad [stale saved + good env: $chk_stale_ok]"
[ -z "$pf_bad" ] && ok "pr preview and --check prefer the linked org's saved key over KB_API_TOKEN / SIKSTACK_LIBRARY_KEY and save Members-only to the Library; without a saved key (or when stale), an env key listing project_id succeeds while a non-matching one falls back to local (retaining the saved key's failure reason when both fail)" \
  || bad "pr preview saved-key preference --$pf_bad"

# (2) topics/pr-details.md rendered as ## First comment {#first-comment}
dt_bad=""; pfkeys org-1=vk_org1key0001
# Absent details: v1/v2 already saved with no details -> must omit ## First comment
fake_get "$PFS" /_fake/documents | python3 -c 'import json,sys
v = json.load(sys.stdin)["documents"][0]["versions"][0]["markdown"]
assert "## First comment {#first-comment}" not in v, v' || dt_bad="$dt_bad [absent details had First comment]"
# Whitespace-only details: byte-identical to absent
printf '   \n\t\n' > "$PFT/pr-details.md"
pf pr preview P1 --title "Followups" > /dev/null
fake_get "$PFS" /_fake/documents | python3 -c 'import json,sys
vs = json.load(sys.stdin)["documents"][0]["versions"]
assert vs[-1]["markdown"] == vs[0]["markdown"], "whitespace details differed"' || dt_bad="$dt_bad [whitespace details differed]"
# Non-UTF-8 details: refused, nothing written
printf '\xff\xfe' > "$PFT/pr-details.md"
bad_utf=$(pf pr preview P1 --title "Followups"); rc=$?
[ "$rc" != 0 ] && printf '%s\n' "$bad_utf" | grep -q 'pr-details.md is not UTF-8 -- nothing was written' || dt_bad="$dt_bad [bad utf8: rc=$rc $bad_utf]"
# Non-empty details in a Library preview
printf '## Details for this PR\n\nExtra walkthrough notes and verification output.\n' > "$PFT/pr-details.md"
pf pr preview P1 --title "Followups" > "$PFW/det-lib.txt"
fake_get "$PFS" /_fake/documents | python3 -c 'import json,sys
md = json.load(sys.stdin)["documents"][0]["versions"][-1]["markdown"]
s = md.index("## Screenshots {#screenshots}\n\nNone for this branch.\n")
f = md.index("\n## First comment {#first-comment}\n\n## Details for this PR\n\nExtra walkthrough notes and verification output.\n")
assert f > s and md.endswith("Extra walkthrough notes and verification output.\n"), md[s:]' || dt_bad="$dt_bad [library details: $(cat "$PFW/det-lib.txt")]"
# Local preview with details literally mentioning ## Files changed {#files} and ## Screenshots {#screenshots}: preview_match still matches!
printf '## Details for this PR\n\nQuoted below:\n\n## Files changed {#files}\n\n## Screenshots {#screenshots}\n' > "$PFT/pr-details.md"
pfkeys
loc_det=$(pf pr preview P1 --title "Followups")
printf '%s\n' "$loc_det" | grep -q '(local)' || dt_bad="$dt_bad [expected local: $loc_det]"
loc_file=$(pv_md "$PFH/.sikstack/works/phases/active/P1/phase.json" "" feat/f)
python3 - "$loc_file" <<'PY' || dt_bad="$dt_bad [local details frame]"
import sys
md = open(sys.argv[1]).read()
s = md.index("## Screenshots {#screenshots}\n\nNone for this branch.\n")
f = md.index("\n## First comment {#first-comment}\n\n## Details for this PR\n")
assert f > s and "## Files changed {#files}" in md[f:], md[s:]
PY
pf gate P1 open --walkthrough walk > "$PFW/gate.txt" && pf gate P1 clear --words accept >> "$PFW/gate.txt" \
  || dt_bad="$dt_bad [gate clear: $(cat "$PFW/gate.txt")]"
cl_loc=$(pf close P1)
printf '%s\n' "$cl_loc" | grep -q '^stop=reread do=host:feat/f matches its preview:' \
  || dt_bad="$dt_bad [local preview_match failed with Files heading in details: $cl_loc]"
# Quoted full preview tail (matching branch's real 1-file app.txt diff stats & H2 bound) at EOF of details,
# fenced/unfenced tail with ## First comment in details, and fenced tail in body:
printf '## Related issue\n\nExample tail:\n\n## Files changed {#files}\n\n| File | Added | Removed |\n|:--|--:|--:|\n| `app.txt` | 1 | 0 |\n\n## Screenshots {#screenshots}\n\nNone for this branch.\n' > "$PFT/pr-details.md"
pf pr preview P1 --title "Followups" > /dev/null && cl_eof=$(pf close P1)
printf '%s\n' "$cl_eof" | grep -q '^stop=reread do=host:feat/f matches its preview:' \
  || dt_bad="$dt_bad [local preview_match failed with eof_tail_frame in details: $cl_eof]"
printf '## Related issue\n\n```markdown\n\n## Files changed {#files}\n\n| File | Added | Removed |\n|:--|--:|--:|\n| `app.txt` | 1 | 0 |\n\n## Screenshots {#screenshots}\n\nNone for this branch.\n\n## First comment {#first-comment}\n\nSample.\n```\n' > "$PFT/pr-details.md"
pf pr preview P1 --title "Followups" > /dev/null && cl_ffc=$(pf close P1)
printf '%s\n' "$cl_ffc" | grep -q '^stop=reread do=host:feat/f matches its preview:' \
  || dt_bad="$dt_bad [local preview_match failed with fenced_first_comment_frame in details: $cl_ffc]"
printf '## Related issue\n\n## Files changed {#files}\n\n| File | Added | Removed |\n|:--|--:|--:|\n| `app.txt` | 1 | 0 |\n\n## Screenshots {#screenshots}\n\nNone for this branch.\n\n## First comment {#first-comment}\n\nSample.\n' > "$PFT/pr-details.md"
pf pr preview P1 --title "Followups" > /dev/null && cl_ufc=$(pf close P1)
printf '%s\n' "$cl_ufc" | grep -q '^stop=reread do=host:feat/f matches its preview:' \
  || dt_bad="$dt_bad [local preview_match failed with unfenced_first_comment_frame in details: $cl_ufc]"
cp "$PFT/pr-body.md" "$PFW/pr-body.keep"
printf '## Summary\n\nBody text.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne line.\n\n## Why\n\nAsked.\n\n## Related issue\n\n```markdown\n\n## Files changed {#files}\n\n| File | Added | Removed |\n|:--|--:|--:|\n| `app.txt` | 1 | 0 |\n\n## Screenshots {#screenshots}\n\nNone for this branch.\n\n## First comment {#first-comment}\n\nSample.\n```\n' > "$PFT/pr-body.md"
printf '## Related issue\n\n## Files changed {#files}\n\n| File | Added | Removed |\n|:--|--:|--:|\n| `app.txt` | 1 | 0 |\n\n## Screenshots {#screenshots}\n\nNone for this branch.\n' > "$PFT/pr-details.md"
pf pr preview P1 --title "Followups" > /dev/null && cl_fb=$(pf close P1)
printf '%s\n' "$cl_fb" | grep -q '^stop=reread do=host:feat/f matches its preview:' \
  || dt_bad="$dt_bad [local preview_match failed with fenced tail in body + eof tail in details: $cl_fb]"
# Inline triple-backtick code span + <details> tail quote, unclosed fence + screenshot, and fenced tail + unclosed fence:
printf '## Summary\n\n```inline``` code span starts this line.\n\n<details>\n<summary>Sample</summary>\n\n## Files changed {#files}\n\n| File | Added | Removed |\n|:--|--:|--:|\n| `app.txt` | 1 | 0 |\n\n## Screenshots {#screenshots}\n\nNone for this branch.\n\n## First comment {#first-comment}\n\nSample.\n\n</details>\n' > "$PFT/pr-body.md"
printf 'Real details.\n' > "$PFT/pr-details.md"
pf pr preview P1 --title "Followups" --no-assets > /dev/null && cl_ib=$(pf close P1)
printf '%s\n' "$cl_ib" | grep -q '^stop=reread do=host:feat/f matches its preview:' \
  || dt_bad="$dt_bad [local preview_match failed with inline_backticks_divergence: $cl_ib]"
python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="))' "$PFW/shot.png"
printf '## Summary\n\nChanges app.\n\n## Related issue\n\n```text\nunclosed fence in body\n' > "$PFT/pr-body.md"
printf '## Related issue\n\n## Files changed {#files}\n\n| File | Added | Removed |\n|:--|--:|--:|\n| `app.txt` | 1 | 0 |\n\n## Screenshots {#screenshots}\n\nNone for this branch.\n' > "$PFT/pr-details.md"
pf pr preview P1 --title "Followups" --asset shot="$PFW/shot.png" > /dev/null && cl_us=$(pf close P1)
printf '%s\n' "$cl_us" | grep -q '^stop=reread do=host:feat/f matches its preview:' \
  || dt_bad="$dt_bad [local preview_match failed with unclosed_fence_with_screenshot: $cl_us]"
printf '## Summary\n\nChanges app.\n\n## Related issue\n\n```markdown\n\n## Files changed {#files}\n\n| File | Added | Removed |\n|:--|--:|--:|\n| `app.txt` | 1 | 0 |\n\n## Screenshots {#screenshots}\n\nNone for this branch.\n\n## First comment {#first-comment}\n\nSample.\n```\n\n```text\nunclosed\n' > "$PFT/pr-body.md"
printf 'Real details.\n' > "$PFT/pr-details.md"
pf pr preview P1 --title "Followups" --no-assets > /dev/null && cl_fu=$(pf close P1)
printf '%s\n' "$cl_fu" | grep -q '^stop=reread do=host:feat/f matches its preview:' \
  || dt_bad="$dt_bad [local preview_match failed with fenced_tail_then_unclosed: $cl_fu]"
# Truncating pr-body.md before an embedded quoted tail frame + ## First comment {#first-comment} (with hand-edited body_sha256 in phase.json) must fail preview_match:
rm -f "$PFT/pr-details.md"
for tcase in fenced details; do
  if [ "$tcase" = fenced ]; then
    printf '## Summary\n\nExample preview tail:\n\n```markdown\n\n## Files changed {#files}\n\nNo file changed.\n\n## Screenshots {#screenshots}\n\nNone for this branch.\n\n## First comment {#first-comment}\n\nSample.\n```\n\n## Review\n\nCritical caveat.\n' > "$PFT/pr-body.md"
    trunc_text='## Summary\n\nExample preview tail:\n\n```markdown\n'
  else
    printf '## Summary\n\n<details>\n\n## Files changed {#files}\n\nNo file changed.\n\n## Screenshots {#screenshots}\n\nNone for this branch.\n\n## First comment {#first-comment}\n\nSample.\n\n</details>\n\n## Review\n\nCritical caveat.\n' > "$PFT/pr-body.md"
    trunc_text='## Summary\n\n<details>\n'
  fi
  pf pr preview P1 --title "Followups" --no-assets > /dev/null
  printf '%b' "$trunc_text" > "$PFT/pr-body.md"
  pm_trunc=$( cd "$PFH" && python3 - "$PLUGIN/scripts" "$PFH/.sikstack/works/phases/active/P1" "$PFT/pr-body.md" <<'PY'
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import wf_pr_preview
pdir, body = Path(sys.argv[2]), Path(sys.argv[3])
pj = pdir / "phase.json"
data = json.loads(pj.read_text(encoding="utf-8"))
data["previews"][-1]["body_sha256"] = hashlib.sha256(body.read_bytes()).hexdigest()
pj.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
state, changed, _ = wf_pr_preview.preview_match(pdir, data, data["pr"]["branches"][0])
print(state, changed)
PY
)
  cl_trunc=$(pf close P1)
  [ "$pm_trunc" = "changed ['its body file']" ] && printf '%s\n' "$cl_trunc" | grep -q '^stop=reread do=host:feat/f: its body file changed since its preview' \
    || dt_bad="$dt_bad [truncated $tcase body not rejected: pm=$pm_trunc cl=$cl_trunc]"
done
mv "$PFW/pr-body.keep" "$PFT/pr-body.md"
# Tampered local preview file must still be rejected by preview_match (edited body, extra text before tail, corrupted tail):
pf pr preview P1 --title "Followups" --no-assets > /dev/null
tamper_file=$(pv_md "$PFH/.sikstack/works/phases/active/P1/phase.json" "" feat/f)
cp "$tamper_file" "$PFW/tamper.keep"
python3 - "$PFW/tamper.keep" "$tamper_file" <<'PY'
import sys
open(sys.argv[2], "w").write(open(sys.argv[1]).read().replace("Body text.", "Tampered text.", 1))
PY
cl_t1=$(pf close P1)
printf '%s\n' "$cl_t1" | grep -q '^stop=reread do=host:feat/f: its body file changed since its preview' \
  || dt_bad="$dt_bad [tampered body not rejected: $cl_t1]"
python3 - "$PFW/tamper.keep" "$tamper_file" <<'PY'
import sys
s = open(sys.argv[1]).read()
open(sys.argv[2], "w").write(s.replace("\n## Files changed {#files}", "\nExtra injected text.\n\n## Files changed {#files}", 1))
PY
cl_t2=$(pf close P1)
printf '%s\n' "$cl_t2" | grep -q '^stop=reread do=host:feat/f: its body file changed since its preview' \
  || dt_bad="$dt_bad [injected text before tail not rejected: $cl_t2]"
python3 - "$PFW/tamper.keep" "$tamper_file" <<'PY'
import sys
s = open(sys.argv[1]).read()
open(sys.argv[2], "w").write(s.split("\n## Files changed {#files}", 1)[0] + "\n")
PY
cl_t3=$(pf close P1)
printf '%s\n' "$cl_t3" | grep -q '^stop=reread do=host:feat/f: its body file changed since its preview' \
  || dt_bad="$dt_bad [missing tail frame not rejected: $cl_t3]"
cp "$PFW/tamper.keep" "$tamper_file"
cl_t4=$(pf close P1)
printf '%s\n' "$cl_t4" | grep -q '^stop=reread do=host:feat/f matches its preview:' \
  || dt_bad="$dt_bad [restored local preview did not match: $cl_t4]"
[ -z "$dt_bad" ] && ok "topics/pr-details.md renders under ## First comment {#first-comment} after ## Screenshots {#screenshots} in Library and local previews (omitted byte-identically when absent or whitespace-only; non-UTF-8 refused), quoted/fenced/unclosed-fence tail frames never break close's preview_match on local previews, and tampered local preview files are still rejected" \
  || bad "pr-details First comment --$dt_bad"

# (3) Server capability advertisement & advisory note on older server
cap_bad=""; pfkeys org-1=vk_org1key0001; rm -f "$PFT/pr-details.md"
# Default fake advertises phase_previews: no note in --check, preview, or close
chk_cap=$(pf pr preview P1 --check)
[ "$chk_cap" = "preview_target=library server=$PFS org=org-1 project=toy-project" ] || cap_bad="$cap_bad [default check had extra line: $chk_cap]"
sav_cap=$(pf pr preview P1 --title "Followups")
printf '%s\n' "$sav_cap" | grep -q 'does not advertise phase-page preview links' && cap_bad="$cap_bad [default preview warned: $sav_cap]"
cl_cap=$(pf close P1)
printf '%s\n' "$cl_cap" | grep -q 'does not advertise phase-page preview links' && cap_bad="$cap_bad [default close warned: $cl_cap]"
# Older server: /head omits capabilities
fake_ctl "$PFS" '{"capabilities": null}'
chk_old=$(pf pr preview P1 --check)
[ "$(printf '%s\n' "$chk_old" | sed -n '1p')" = "preview_target=library server=$PFS org=org-1 project=toy-project" ] \
  && printf '%s\n' "$chk_old" | sed -n '2p' | grep -q "^note: $PFS does not advertise phase-page preview links yet " \
  || cap_bad="$cap_bad [old check: $chk_old]"
sav_old=$(pf pr preview P1 --title "Followups")
printf '%s\n' "$sav_old" | grep -q "^pr_preview=host:feat/f url=$PFS/documents/" \
  && printf '%s\n' "$sav_old" | grep -q "^note: $PFS does not advertise phase-page preview links yet " \
  || cap_bad="$cap_bad [old preview: $sav_old]"
cl_old=$(pf close P1)
printf '%s\n' "$cl_old" | grep -q "^note: $PFS does not advertise phase-page preview links yet " \
  && printf '%s\n' "$cl_old" | tail -n 1 | grep -q '^stop=reread do=host:feat/f matches its preview:' \
  || cap_bad="$cap_bad [old close: $cl_old]"
# Empty capabilities list behaves the same
fake_ctl "$PFS" '{"capabilities": []}'
chk_empty=$(pf pr preview P1 --check)
printf '%s\n' "$chk_empty" | sed -n '2p' | grep -q "^note: $PFS does not advertise phase-page preview links yet " \
  || cap_bad="$cap_bad [empty caps check: $chk_empty]"
# Local target (no key) stays quiet even on older server
pfkeys
chk_loc_old=$(pf pr preview P1 --check)
printf '%s\n' "$chk_loc_old" | grep -q 'does not advertise phase-page preview links' && cap_bad="$cap_bad [local check warned: $chk_loc_old]"
[ -z "$cap_bad" ] && ok "when /head omits phase_previews, pr preview (Library save), pr preview --check (separate line after preview_target=library), and close (at reread for unopened Library previews, leaving stop=reread intact) print the non-blocking advisory note; default phase_previews capability and local targets print no note" \
  || bad "server capability check --$cap_bad"
kill "$PF_PID" 2>/dev/null; wait "$PF_PID" 2>/dev/null
