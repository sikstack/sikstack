# tests/smoke/13-cloud-transport.sh: cloud mode's transport half (sources lib-cloud-safety.sh). Test 22b.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 22b: cloud mode's transport half, against a local fake sikstack of its own -- a change over 8,000,000 B goes as several batches, and one file too big for any batch is refused; every failure inside the boundary is one line, never a traceback (a cut or malformed answer, a commit answer cut mid-body, a fetch that does not decode, a write error during a pull), and the hook's note; compact-resume stays inside the hook's 15 s on a slow, dripping or slow-but-moving server; a request fails only when it stalls: a slow but moving pull, push and pushing resend each finish past 10 s (judged by the fake's pacing, which also calls a link too fast for that floor a miss), a stalled or dripping server ends an ordinary command in one line in bounded time, a 409 whose body stalls keeps its batch (never 0 conflicts), and no late timer turns a whole answer into a failure; every wait is judged, the set-up included: behind an HTTPS proxy that answers its CONNECT late or drips it, the hook keeps its 9 s and an ordinary command ends in one line; over TLS a byte counts as it crosses the socket and the handshake still verifies; a key holding a control character is refused unquoted =="
. "$SMOKE_DIR/lib-cloud-safety.sh"   # SF (its .sikstack/ linked to a fresh fake at SFS), the sf_* helpers, the first sync
# (g) a change over the server's limit goes as several batches in order, each under 8,000,000 B as sent with its own
# batch_id; one file too big for any batch is refused before anything is sent. These rows judge no wait, so the engine
# runs on the shipped clock (sf1: 10 s idle limits, not the suite's 1 s): the fake taking in a 6 MB batch on a busy
# machine went past 1 s with no byte moving and failed the split under a parallel run.
sf1() { SIKSTACK_TEST_TIME_SCALE=1 sf "$@"; }
mkdir -p "$SF/.sikstack/works/phases/active/P1/topics"
for i in 1 2 3; do python3 -c 'import sys; open(sys.argv[1], "w").write(("line of a big topic %s\n" % sys.argv[2]) * 140000)' \
  "$SF/.sikstack/works/phases/active/P1/topics/big-$i.md" "$i"; done
sf_m=$(fake_mark "$SFW"); sf1 next > "$SFW/g0.txt"; sf_rc=$?; sf_r=$(sf_check "$sf_m" split 3)
[ "$sf_rc" = 0 ] && [ "$sf_r" = ok ] \
  && ok "a 9 MB change goes as several batches in order, each under 8,000,000 B as sent with its own batch_id, and all of it lands" \
  || bad "the big change was not split -- rc=$sf_rc $sf_r / $(tail -1 "$SFW/g0.txt")"
python3 -c 'import sys; open(sys.argv[1], "w").write("x" * 8100000)' "$SF/.sikstack/works/phases/active/P1/topics/huge.md"
sf_m=$(fake_mark "$SFW"); sf1 next > "$SFW/g.txt"; sf_rc=$?; sf_r=$(sf_check "$sf_m" toobig)
[ "$sf_rc" = 1 ] && [ "$sf_r" = ok ] && tail -1 "$SFW/g.txt" | grep -qE "^works/phases/active/P1/topics/huge\.md is [0-9,]+ bytes as sent, over sikstack's 8,000,000-byte batch limit: it is on disk but not in sikstack" \
  && ok "one file too big for any batch is refused with one line naming it, exit 1, nothing sent" \
  || bad "the too-big file was not refused -- rc=$sf_rc $sf_r / $(tail -1 "$SFW/g.txt")"
rm -f "$SF/.sikstack/works/phases/active/P1/topics/huge.md"
sf_m=$(fake_mark "$SFW"); sf1 next >/dev/null; sf_rc=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_rc" = 0 ] && [ "$sf_r" = ok ] || bad "the checkout did not settle after the too-big file left -- rc=$sf_rc $sf_r"
# (i) every failure inside the boundary ends in one line, never a traceback: a cut or malformed answer (http.client's
# IncompleteRead, BadStatusLine, LineTooLong) refuses the command with P8's line and the tree unchanged, and the
# session hook still prints its card with the line as a note.
sf_no_tb() { ! grep -q '^Traceback' "$1"; }
for sf_how in truncate:IncompleteRead status:BadStatusLine longline:LineTooLong; do
  fake_post "$SFS" /_fake/control "{\"break\": {\"route\": \"head\", \"how\": \"${sf_how%%:*}\"}}"
  sf_t1=$(sf_tree); sf next > "$SFW/i.txt"; sf_rc=$?; sf_t2=$(sf_tree)
  echo '{}' | sf compact-resume > "$SFW/i2.txt"; sf_rc2=$?
  fake_post "$SFS" /_fake/control '{"break": null}'
  [ "$sf_rc" = 1 ] && [ "$(grep -c '' "$SFW/i.txt")" = 1 ] && [ "$sf_t1" = "$sf_t2" ] \
    && grep -qE "^sikstack is not reachable at http://127\.0\.0\.1:[0-9]+ \(${sf_how#*:}.*\): in cloud mode nothing runs offline, and nothing was changed\.$" "$SFW/i.txt" \
    && [ "$sf_rc2" = 0 ] && grep -q '^compaction=done' "$SFW/i2.txt" && grep -qE "^note: sikstack is not reachable at .*\(${sf_how#*:}" "$SFW/i2.txt" && sf_no_tb "$SFW/i2.txt" \
    && ok "an answer cut or malformed at the begin step (${sf_how#*:}): the command is refused with P8's one line and the tree unchanged, and compact-resume prints its card with the line as a note, exit 0" \
    || bad "a ${sf_how#*:} at the begin step was not one line -- rc=$sf_rc/$sf_rc2 $(head -2 "$SFW/i.txt") / $(tail -2 "$SFW/i2.txt")"
done
# The answers that were already one line stay so: a proxy's 502 in front of a stopped API, a body that is not JSON.
sf_bad=""
for sf_how in "bad-gateway:^sikstack is not reachable at .* \(HTTP 502 on head\): in cloud mode nothing runs offline, and nothing was changed\.$" \
              "garbage:^sikstack answered for project None, not proj-1: this checkout's link is broken, and nothing was changed$"; do
  fake_post "$SFS" /_fake/control "{\"break\": {\"route\": \"head\", \"how\": \"${sf_how%%:*}\"}}"
  sf next > "$SFW/i0.txt"; sf_rc=$?; fake_post "$SFS" /_fake/control '{"break": null}'
  { [ "$sf_rc" = 1 ] && [ "$(grep -c '' "$SFW/i0.txt")" = 1 ] && grep -qE "${sf_how#*:}" "$SFW/i0.txt"; } || sf_bad="$sf_bad [${sf_how%%:*}: rc=$sf_rc $(head -1 "$SFW/i0.txt")]"
done
[ -z "$sf_bad" ] && ok "a 502 from a proxy and a body that is not JSON still end in their one line, exit 1" || bad "a 502 or a non-JSON answer --$sf_bad"
# A commit answer cut mid-body is a lost answer: one line, the journal keeps the batch, the next command resends it.
fake_post "$SFS" /_fake/control '{"break": {"route": "commit", "how": "truncate"}}'
sf agenda-add --title cut --author person:smoke > "$SFW/i3.txt"; sf_rc=$?
fake_post "$SFS" /_fake/control '{"break": null}'; sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_rc2=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_rc" = 1 ] && sf_no_tb "$SFW/i3.txt" && [ "$(tail -1 "$SFW/i3.txt")" != "" ] \
  && tail -1 "$SFW/i3.txt" | grep -q '^this change is on disk but not in sikstack (sikstack unreachable: IncompleteRead(.*)): run sync$' \
  && [ "$sf_rc2" = 0 ] && [ "$sf_r" = ok ] \
  && ok "a commit answer cut mid-body: the command exits 1 with the one on-disk line, and the next command resends the batch and settles" \
  || bad "a cut commit answer wrong -- rc=$sf_rc/$sf_rc2 $sf_r / $(tail -2 "$SFW/i3.txt")"
# A fetch whose base64 does not decode stops the pull before anything is written.
printf 'pulled as base64\n' > "$SFW/b64.md"; sf_put works/phases/active/P1/topics/b64.md "$SFW/b64.md"
fake_post "$SFS" /_fake/control '{"break": {"route": "fetch", "how": "badbase64"}}'
sf_t1=$(sf_tree); sf next > "$SFW/i4.txt"; sf_rc=$?; sf_t2=$(sf_tree)
echo '{}' | sf compact-resume > "$SFW/i5.txt"; sf_rc2=$?
fake_post "$SFS" /_fake/control '{"break": null}'; sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_rc3=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_rc" = 1 ] && [ "$(grep -c '' "$SFW/i4.txt")" = 1 ] && [ "$sf_t1" = "$sf_t2" ] \
  && grep -qE '^sikstack is not reachable at .* \(a fetched file did not decode as base64: works/phases/active/P1/topics/b64\.md\): in cloud mode nothing runs offline, and nothing was changed\.$' "$SFW/i4.txt" \
  && [ "$sf_rc2" = 0 ] && grep -q '^compaction=done' "$SFW/i5.txt" && grep -q '^note: sikstack is not reachable at .*did not decode as base64' "$SFW/i5.txt" \
  && [ "$sf_rc3" = 0 ] && [ "$sf_r" = ok ] \
  && ok "a fetch whose base64 does not decode: one line naming the file, nothing written, the hook's note; the next good answer pulls it" \
  || bad "bad base64 in a fetch wrong -- rc=$sf_rc/$sf_rc2/$sf_rc3 $sf_r / $(head -2 "$SFW/i4.txt") / $(tail -1 "$SFW/i5.txt")"
# A write error during the pull (a file stands where sikstack's folder goes): one line naming the path; the file pulled
# before it is on disk and recorded in base.json with the head kept, and once the way is clear the pull resumes.
printf 'pulled first\n' > "$SFW/pa.md"; printf 'pulled second\n' > "$SFW/pb.md"
sf_put works/phases/active/P1/topics/a-first.md "$SFW/pa.md"; sf_put works/phases/active/P1/topics/blocked/b.md "$SFW/pb.md"
printf 'in the way\n' > "$SF/.sikstack/works/phases/active/P1/topics/blocked"
sf_h0=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["head"])' "$SF/.sikstack/.hi2vi/base.json")
sf next > "$SFW/i6.txt"; sf_rc=$?
sf_rec=$(python3 - "$SF/.sikstack" "$sf_h0" <<'PY'
import hashlib, json, sys
from pathlib import Path
root, h0 = Path(sys.argv[1]), int(sys.argv[2])
base = json.loads((root / ".hi2vi/base.json").read_text())
a = "works/phases/active/P1/topics/a-first.md"
ok = (base["head"] == h0 and base["files"].get(a, {}).get("sha256") == hashlib.sha256((root / a).read_bytes()).hexdigest()
      and "works/phases/active/P1/topics/blocked/b.md" not in base["files"] and not (root / ".hi2vi/journal.json").exists())
print("ok" if ok else f"base {base['head']} vs {h0}: {base['files'].get(a)}")
PY
)
echo '{}' | sf compact-resume > "$SFW/i7.txt"; sf_rc2=$?
rm -f "$SF/.sikstack/works/phases/active/P1/topics/blocked"; sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_rc3=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_rc" = 1 ] && [ "$(grep -c '' "$SFW/i6.txt")" = 1 ] && [ "$sf_rec" = ok ] \
  && grep -qE '^works/phases/active/P1/topics/blocked/b\.md could not be written here from sikstack \([A-Za-z]+Error: .*\): 1 pulled path\(s\) landed before it and are recorded in \.hi2vi/base\.json; fix it, then run the command again \(the pull resumes from there\)$' "$SFW/i6.txt" \
  && [ "$sf_rc2" = 0 ] && grep -q '^compaction=done' "$SFW/i7.txt" && grep -q '^note: works/phases/active/P1/topics/blocked/b\.md could not be written' "$SFW/i7.txt" \
  && [ "$sf_rc3" = 0 ] && [ "$sf_r" = ok ] \
  && ok "a write error during a pull: one line naming the path, what landed before it recorded in base.json (the head kept, no journal), the hook's note; then the pull resumes and settles" \
  || bad "a write error during a pull wrong -- rc=$sf_rc/$sf_rc2/$sf_rc3 $sf_rec $sf_r / $(head -2 "$SFW/i6.txt") / $(tail -1 "$SFW/i7.txt")"
# The session hook's budget: a slow but answering server (5 s per answer, a pull waiting: head, manifest and fetch
# would take 15 s), then one that sends a byte a second (no socket read ever times out). compact-resume stays inside
# the hook's 15 s timeout (its cloud time is held to 9 s) and prints its card with the line as a note. The cloud time
# is the engine's whole, timed in-process (sf_timed and sf_within, lib-cloud-safety.sh).
# sf_hook_ok <out> <rc> <wall ms> <cloud ms> <requests>: exit 0, a request made, cloud time within the 9 s budget and
# 2 s (as the proxy rows below), the whole under the hook's real 15 s, the card, the budget's line as a note.
sf_hook_ok() { [ "$2" = 0 ] && [ "$5" -ge 1 ] && sf_within "$3" "$4" 11 && grep -q '^compaction=done' "$1" \
  && grep -qF "note: sikstack is not reachable at $SFS (the session hook's $(sc 9) s for sikstack ran out)" "$1"; }
printf 'pulled slowly\n' > "$SFW/slow.md"; sf_put works/phases/active/P1/topics/slow.md "$SFW/slow.md"
for sf_sw in "slow:5:answers each request 5 s late" "drip:1:sends its answers a byte a second"; do
  sf_k=${sf_sw%%:*}; sf_n=${sf_sw#*:}; sf_lbl=${sf_n#*:}; sf_n=${sf_n%%:*}
  fake_post "$SFS" /_fake/control "{\"$sf_k\": $sf_n}"
  read -r sf_rc sf_s sf_w sf_wn < <(sf_timed "$SFW/i8.txt" compact-resume)
  fake_post "$SFS" /_fake/control "{\"$sf_k\": 0}"
  sf_hook_ok "$SFW/i8.txt" "$sf_rc" "$sf_s" "$sf_w" "$sf_wn" \
    && ok "compact-resume on a server that $sf_lbl waits $(ms_s "$sf_w")s on it ($(ms_s "$sf_s")s in all), inside its 9 s and the hook's 15 s: exit 0, the card, the budget's line as a note" \
    || bad "compact-resume on a server that $sf_lbl -- rc=$sf_rc cloud ${sf_w}ms over $sf_wn request(s), ${sf_s}ms in all $(tail -2 "$SFW/i8.txt")"
done
sleep "$(sc 2)"; sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_rc=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_rc" = 0 ] && [ "$sf_r" = ok ] || bad "the checkout did not settle after the slow server -- rc=$sf_rc $sf_r"
# A request fails when it stalls, never while its bytes still move. On a steady slow link (the fake reads and sends at
# 48,000 B/s) a 624 KB file takes about 13 s to pull and as long to push: a limit on the whole request would refuse
# each. The session hook still stops at its 9 s with the note; an ordinary command pulls and pushes it whole, and a
# batch left `pushing` is resent at the begin step over the same link.
sf_big() { python3 -c 'import sys; open(sys.argv[1], "w").write((sys.argv[2] + " of a slow transfer\n") * 24000)' "$1" "$2"; }
sf_big "$SFW/slowpull.md" pulled; sf_put works/phases/active/P1/topics/slow-pull.md "$SFW/slowpull.md"
fake_post "$SFS" /_fake/control '{"rate": 48000}'
read -r sf_rc sf_s sf_w sf_wn < <(sf_timed "$SFW/s1.txt" compact-resume)
sf_hook_ok "$SFW/s1.txt" "$sf_rc" "$sf_s" "$sf_w" "$sf_wn" \
  && ok "compact-resume with a 624 KB pull waiting on a slow link waits $(ms_s "$sf_w")s on it ($(ms_s "$sf_s")s in all), inside its 9 s and the hook's 15 s: exit 0, the card, the budget's line as a note" \
  || bad "compact-resume on a slow link -- rc=$sf_rc cloud ${sf_w}ms over $sf_wn request(s), ${sf_s}ms in all $(tail -2 "$SFW/s1.txt")"
sf_s=$(now_ms); sf_m=$(fake_mark "$SFW"); sf_pm=$(sf_pmark); sf next > "$SFW/s2.txt"; sf_rc=$?; sf_s=$(( $(now_ms) - sf_s ))
sf_r=$(sf_check "$sf_m" synced); sf_mv=$(sf_moved "$sf_pm" 10)
[ "$sf_rc" = 0 ] && [ "${sf_mv%% *}" = ok ] && [ "$sf_r" = ok ] && sf_no_tb "$SFW/s2.txt" \
  && ok "a slow but moving pull finishes: a 624 KB file at 48,000 B/s keeps one request moving $(ms_s "${sf_mv#ok }")s by the fake's pacing ($(ms_s "$sf_s")s in all), over 10 s, and lands whole (exit 0, base, sikstack and the disk agree)" \
  || bad "a slow but moving pull was refused -- rc=$sf_rc ${sf_s}ms $sf_mv / $sf_r / $(grep -m1 'sikstack' "$SFW/s2.txt")"
sf_big "$SF/.sikstack/works/phases/active/P1/topics/slow-push.md" pushed
sf_s=$(now_ms); sf_m=$(fake_mark "$SFW"); sf_pm=$(sf_pmark); sf next > "$SFW/s3.txt"; sf_rc=$?; sf_s=$(( $(now_ms) - sf_s ))
sf_r=$(sf_check "$sf_m" synced); sf_mv=$(sf_moved "$sf_pm" 10)
[ "$sf_rc" = 0 ] && [ "${sf_mv%% *}" = ok ] && [ "$sf_r" = ok ] && sf_no_tb "$SFW/s3.txt" \
  && ok "a slow but moving push finishes: a 624 KB change at 48,000 B/s keeps one request moving $(ms_s "${sf_mv#ok }")s by the fake's pacing ($(ms_s "$sf_s")s in all), over 10 s, and lands once" \
  || bad "a slow but moving push was refused -- rc=$sf_rc ${sf_s}ms $sf_mv / $sf_r / $(tail -1 "$SFW/s3.txt")"
fake_post "$SFS" /_fake/control '{"rate": 0, "commit": "drop-before"}'; sf_big "$SF/.sikstack/works/phases/active/P1/topics/slow-resend.md" resent
sf_v=$(sf_revs revisions); sf_m=$(fake_mark "$SFW"); sf next > "$SFW/s4.txt"; sf_rc=$?; sf_r=$(sf_check "$sf_m" unsent "$sf_v")
sf_bid=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["batches"][0])' "$SF/.sikstack/.hi2vi/journal.json" 2>/dev/null)
fake_post "$SFS" /_fake/control '{"rate": 48000}'
sf_s=$(now_ms); sf_m=$(fake_mark "$SFW"); sf_pm=$(sf_pmark); sf next > "$SFW/s5.txt"; sf_rc2=$?; sf_s=$(( $(now_ms) - sf_s ))
sf_r2=$(sf_check "$sf_m" resent "$sf_bid" "$sf_v" first); sf_mv=$(sf_moved "$sf_pm" 10)
fake_post "$SFS" /_fake/control '{"rate": 0}'
[ "$sf_rc" = 1 ] && [ "$sf_r" = ok ] && [ "$sf_rc2" = 0 ] && [ "${sf_mv%% *}" = ok ] && [ "$sf_r2" = ok ] \
  && ok "a pushing batch resent at the begin step over a slow link (one request moving $(ms_s "${sf_mv#ok }")s by the fake's pacing, $(ms_s "$sf_s")s in all, over 10 s) lands once" \
  || bad "a slow resend of a pushing batch -- rc=$sf_rc/$sf_rc2 ${sf_s}ms $sf_mv / $sf_r / $sf_r2 / $(tail -1 "$SFW/s5.txt")"
# The floor still fails a link too fast for it, so it can never pass by being loosened: the same 624 KB pull with the
# fake's rate 1,000 times higher lands, and sf_moved judges its paced span too fast.
sf_big "$SFW/fastpull.md" fast; sf_put works/phases/active/P1/topics/fast-pull.md "$SFW/fastpull.md"
fake_post "$SFS" /_fake/control '{"rate": 48000000}'
sf_m=$(fake_mark "$SFW"); sf_pm=$(sf_pmark); sf next > "$SFW/s5b.txt"; sf_rc=$?
sf_r=$(sf_check "$sf_m" synced); sf_mv=$(sf_moved "$sf_pm" 10)
fake_post "$SFS" /_fake/control '{"rate": 0}'
[ "$sf_rc" = 0 ] && [ "$sf_r" = ok ] && case "$sf_mv" in "too fast: the longest paced request "*) true;; *) false;; esac \
  && ok "a pull too fast for the floor is a miss: the same 624 KB at 48,000,000 B/s lands, and the floor's judge says $sf_mv" \
  || bad "the floor passed a link too fast for it -- rc=$sf_rc $sf_r / $sf_mv"
# A stalled server and a dripping one still end an ordinary command in one line, in bounded time: no byte for 10 s, or
# fewer than 1024 bytes in a 10 s window (a byte a second).
sf_bad=""; sf_ws=""
for sf_sw in "slow:12:no byte moved for $(sc 10) s" "drip:1:fewer than 1024 bytes moved in $(sc 10) s"; do
  sf_k=${sf_sw%%:*}; sf_n=${sf_sw#*:}; sf_why=${sf_n#*:}; sf_n=${sf_n%%:*}
  fake_post "$SFS" /_fake/control "{\"$sf_k\": $sf_n}"
  sf_t1=$(sf_tree); read -r sf_rc sf_s sf_w sf_wn < <(sf_timed "$SFW/s6.txt" next); sf_t2=$(sf_tree)
  fake_post "$SFS" /_fake/control "{\"$sf_k\": 0}"; sf_ws="$sf_ws $sf_k $(ms_s "$sf_w")s;"
  { [ "$sf_rc" = 1 ] && [ "$sf_wn" -ge 1 ] && sf_within "$sf_s" "$sf_w" 17 && [ "$sf_t1" = "$sf_t2" ] && [ "$(grep -c '' "$SFW/s6.txt")" = 1 ] \
    && grep -qF "sikstack is not reachable at $SFS ($sf_why): in cloud mode nothing runs offline, and nothing was changed." "$SFW/s6.txt"; } \
    || sf_bad="$sf_bad [$sf_k: rc=$sf_rc cloud ${sf_w}ms over $sf_wn request(s), ${sf_s}ms in all $(head -1 "$SFW/s6.txt")]"
done
[ -z "$sf_bad" ] && ok "a server that stalls (no byte for 10 s) or drips (a byte a second) ends an ordinary command in one line, its wait on it within 17 s, between one 10 s floor window and two (waits:${sf_ws%;}), the tree unchanged" \
  || bad "a stalled or dripping server --$sf_bad"
sleep "$(sc 2)"
# A 409 whose body stalls is no answer: it never reads as a batch with no conflicts. The journal keeps the batch; the
# next command resends it and meets sikstack's whole 409 (1 conflict), then the mismatch waits for sync.
sf_p=works/phases/active/P1/topics/slow-pull.md; printf 'changed here\n' >> "$SF/.sikstack/$sf_p"
fake_post "$SFS" /_fake/control "{\"race\": {\"path\": \"$sf_p\", \"content\": \"changed in sikstack by another checkout\\n\"}, \"break\": {\"route\": \"commit\", \"how\": \"hold\"}}"
sf next > "$SFW/s7.txt"; sf_rc=$?; fake_post "$SFS" /_fake/control '{"break": null}'
sf_j=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("state"))' "$SF/.sikstack/.hi2vi/journal.json" 2>/dev/null)
sf next > "$SFW/s8.txt"; sf_rc2=$?
[ "$sf_rc" = 1 ] && [ "$(tail -1 "$SFW/s7.txt")" = "this change is on disk but not in sikstack (sikstack unreachable: no byte moved for $(sc 10) s): run sync" ] \
  && [ "$sf_j" = pushing ] && [ "$sf_rc2" = 1 ] && grep -qF "(1 conflict(s)): run sync" "$SFW/s8.txt" && sf_no_tb "$SFW/s8.txt" \
  && ok "a 409 whose body stalls is one line and keeps the batch (never 0 conflicts); the resend meets sikstack's whole 409 with its conflict" \
  || bad "a 409 with a stalled body -- rc=$sf_rc/$sf_rc2 journal=$sf_j $(tail -1 "$SFW/s7.txt") / $(tail -1 "$SFW/s8.txt")"
sf_put "$sf_p" "$SF/.sikstack/$sf_p"
sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_rc=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_rc" = 0 ] && [ "$sf_r" = ok ] || bad "the checkout did not settle after the stalled 409 -- rc=$sf_rc $sf_r"
# No timer can turn a whole answer into an unreachable one: with the limit at 1 s and 1.5 s spent after the answer is
# read (where a wall-clock alarm would land), the request still returns sikstack's answer.
sf_late=$( cd "$SF" && XDG_CONFIG_HOME="$SFX" python3 - <<'PY' 2>&1
import importlib.util, sys, time
spec = importlib.util.spec_from_file_location("workflow_engine", __import__("os").environ["ENG"])
mod = importlib.util.module_from_spec(spec)
sys.modules["workflow_engine"] = mod
spec.loader.exec_module(mod)
cloud = sys.modules["wf_cloud"]  # the cloud part the engine imported
net = sys.modules["wf_net"]  # the transport the engine imported (beside wf_cloud): the limit it reads, and its clock
net.CLOUD_TIMEOUT = 1  # 1 s on the wall clock: the suite's 0.1 s was crossed by a busy machine before the answer came
real = cloud.CloudLink._exchange
def late(self, *a, **k):
    answer = real(self, *a, **k)
    time.sleep(1.5)
    return answer
cloud.CloudLink._exchange = late
try:
    status, payload = cloud.CloudLink().call("GET", "head")
    print(f"answer {status} {isinstance(payload.get('head'), int)}")
except Exception as exc:
    print(f"{exc.__class__.__name__}: {exc}")
PY
)
[ "$sf_late" = "answer 200 True" ] && ok "an answer already read is never turned into unreachable by a late timer" || bad "a late timer turned a whole answer into a failure -- $sf_late"
# The connection's set-up is judged too. Behind an HTTPS proxy that answers its CONNECT 6 s late and then forwards
# nothing, or drips its CONNECT answer a byte every 2 s, the session hook still ends inside its 9 s with the note and an
# ordinary command in one line after one set-up window, never two (the connect is one wait the idle limit bounds; then
# the floor judges each step of the tunnel and the TLS handshake, its window counted from the request's start and only
# the peer's bytes counted in it). The checkout points at an
# https sikstack only the proxy could reach (never resolved here: urllib hands the name to the proxy); each command is
# cut at 40 s by pid, so a hang fails the row, not the suite. Each wait is the engine's whole cloud time, timed in-process
# as sf_timed's (lib-cloud-safety.sh); next's limit is 15 s: one 10 s window and what surrounds it, short of two.
# The proxy: tests/cloud_proxy.py.
# sf_capped <out> <proxy> <args>: one engine command behind HTTPS_PROXY (none: ""), its cloud time timed in-process
# (tests/cloud_capped_run.py), cut at 40 s; prints "<rc|killed> <wall ms> <cloud ms|none> <requests>".
sf_capped() { _out=$1; _px=$2; shift 2; rm -f "$SFW/net.txt"
  echo "$( cd "$SF" && XDG_CONFIG_HOME="$SFX" python3 "$PLUGIN/tests/cloud_capped_run.py" "$_out" "$SFW/net.txt" "$_px" "$@" ) $(cat "$SFW/net.txt" 2>/dev/null || echo none 0)"; }
sf_px_pids=()
for sf_k in late drip; do
  python3 "$PLUGIN/tests/cloud_proxy.py" "$SFW/px-$sf_k" "$sf_k" "$SMOKE_SCALE" > /dev/null 2>&1 & sf_px_pids+=($!)
done
for _ in $(seq 1 50); do [ -s "$SFW/px-late" ] && [ -s "$SFW/px-drip" ] && break; sleep 0.1; done
cp "$SF/.sikstack/config.toml" "$SFW/link.bak"; cp "$SFX/sikstack/workspace-keys.json" "$SFW/keys2.bak"
set_link "$SF/.sikstack" "https://sikstack.invalid"
python3 - "$SFX/sikstack/workspace-keys.json" "$SFS" <<'PY'
import json, sys
keys, old = sys.argv[1:]
k = json.load(open(keys)); k["https://sikstack.invalid"] = k[old]; json.dump(k, open(keys, "w"))
PY
sf_bad=""; sf_ws=""
for sf_k in late drip; do
  sf_px="http://127.0.0.1:$(cat "$SFW/px-$sf_k")"
  read -r sf_rc sf_s sf_w sf_wn < <(sf_capped "$SFW/p-$sf_k-hook.txt" "$sf_px" compact-resume); sf_ws="$sf_ws $sf_k hook $(ms_s "$sf_w")s;"
  { [ "$sf_rc" = 0 ] && [ "$sf_wn" -ge 1 ] && sf_within "$sf_s" "$sf_w" 11 && grep -q '^compaction=done' "$SFW/p-$sf_k-hook.txt" \
    && grep -qF "note: sikstack is not reachable at https://sikstack.invalid (the session hook's $(sc 9) s for sikstack ran out)" "$SFW/p-$sf_k-hook.txt"; } \
    || sf_bad="$sf_bad [$sf_k hook: rc=$sf_rc cloud ${sf_w}ms over ${sf_wn} request(s), ${sf_s}ms in all $(tail -1 "$SFW/p-$sf_k-hook.txt")]"
  sf_t1=$(sf_tree); read -r sf_rc sf_s sf_w sf_wn < <(sf_capped "$SFW/p-$sf_k-next.txt" "$sf_px" next); sf_t2=$(sf_tree)
  sf_ws="$sf_ws $sf_k next $(ms_s "$sf_w")s;"
  { [ "$sf_rc" = 1 ] && [ "$sf_wn" -ge 1 ] && sf_within "$sf_s" "$sf_w" 15 && [ "$sf_t1" = "$sf_t2" ] && [ "$(grep -c '' "$SFW/p-$sf_k-next.txt")" = 1 ] \
    && grep -qF "sikstack is not reachable at https://sikstack.invalid (fewer than 1024 bytes moved in $(sc 10) s): in cloud mode nothing runs offline, and nothing was changed." "$SFW/p-$sf_k-next.txt"; } \
    || sf_bad="$sf_bad [$sf_k next: rc=$sf_rc cloud ${sf_w}ms over ${sf_wn} request(s), ${sf_s}ms in all $(head -1 "$SFW/p-$sf_k-next.txt")]"
done
kill "${sf_px_pids[@]}" 2>/dev/null; wait "${sf_px_pids[@]}" 2>/dev/null
cp "$SFW/link.bak" "$SF/.sikstack/config.toml"; cp "$SFW/keys2.bak" "$SFX/sikstack/workspace-keys.json"; chmod 600 "$SFX/sikstack/workspace-keys.json"
# The set-up floor counts only the peer's bytes, whatever this machine's TLS library sends (a ClientHello is about
# 200 B on LibreSSL, over 1,500 B on OpenSSL 3.5). In-process, the limit at 2 s: a peer answers 39 B at 1.2 s and then
# swallows a 2,000 B ClientHello; the floor ends the set-up at 2 s (counting our own bytes, the idle limit at 3.2 s).
# The in-process rows run on a clock of their own, sf_ip = 0.5 (sci prints a wait on it): the suite's 0.1 puts their
# limits at 0.1-0.2 s of wall time, which a busy machine crossed (the late-timer row above, at 0.1 s, under a parallel run).
sf_ip=0.5; sci() { awk -v v="$1" -v s="$sf_ip" 'BEGIN { printf "%g", v * s }'; }
sf_own=$( cd "$SF" && SF_IP=$sf_ip python3 - <<'PY' 2>&1
import importlib.util, os, socket, sys, threading, time
spec = importlib.util.spec_from_file_location("workflow_engine", __import__("os").environ["ENG"])
mod = importlib.util.module_from_spec(spec); sys.modules["workflow_engine"] = mod; spec.loader.exec_module(mod)
mod = sys.modules["wf_net"]  # the transport the engine imported: its names, and the limit it reads
S = float(os.environ["SF_IP"])  # the in-process rows' clock
mod.CLOUD_TIMEOUT = 2 * S
a, b = socket.socketpair()
def peer():
    time.sleep(1.2 * S); b.sendall(b"HTTP/1.1 200 Connection established\r\n"[:37] + b"\r\n")
    while b.recv(65536): pass
threading.Thread(target=peer, daemon=True).start()
s, t = mod._CloudSocket(a, mod._CloudWire()), time.monotonic()
try:
    s.recv_into(bytearray(64)); s.sendall(b"x" * 2000); s.recv_into(bytearray(64)); print("no stall")
except mod._CloudStall as exc:
    print(f"{exc} {'early' if time.monotonic() - t < 2.8 * S else 'late'}")
PY
)
[ "$sf_own" = "fewer than 1024 bytes moved in $(sci 2) s early" ] || sf_bad="$sf_bad [own set-up bytes: $sf_own]"
[ -z "$sf_bad" ] && ok "behind an HTTPS proxy that answers CONNECT 6 s late then forwards nothing, or drips it, compact-resume's wait on it ends inside its 9 s with the note and next's within 15 s (one set-up window, never two) in one line (each the engine's whole cloud time), the tree unchanged; the set-up's floor counts only the peer's bytes (waits:${sf_ws%;})" \
  || bad "a late or dripping HTTPS proxy --$sf_bad"
# Over TLS a byte counts as it crosses the socket, never a whole record at a time; the handshake keeps the context's
# verification. In-process, with the idle limit scaled to 2 s: a local TLS server behind a 4,000 B/s link sends a
# 17,000-byte answer, its first record 16 KiB (4 s on that link); a quick answer verifies its certificate (made here
# by openssl) and hostname, and an untrusted one is refused.
if command -v openssl >/dev/null 2>&1 && openssl req -x509 -newkey rsa:2048 -nodes -keyout "$SFW/tls.key" -out "$SFW/tls.crt" -days 2 \
     -subj /CN=localhost -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" > "$SFW/openssl.txt" 2>&1; then
  sf_tls=$( cd "$SF" && XDG_CONFIG_HOME="$SFX" SF_IP=$sf_ip python3 "$PLUGIN/tests/cloud_tls_probe.py" "$SFW/tls.crt" "$SFW/tls.key" 2>&1 )
  printf '%s\n' "$sf_tls" | grep -q '^untrusted: CloudUnreachable: .*CERTIFICATE_VERIFY_FAILED' \
    && printf '%s\n' "$sf_tls" | grep -qE '^quick: 200 0 ' \
    && sf_rt=$(printf '%s\n' "$sf_tls" | sed -n 's/^record: 200 17000 \([0-9.]*\)s$/\1/p') \
    && [ -n "$sf_rt" ] && awk -v t="$sf_rt" -v lo="$(sci 3)" -v hi="$(sci 20)" 'BEGIN { exit !(t >= lo && t < hi) }' \
    && ok "over TLS the handshake verifies its certificate (an untrusted one refused) and a 16 KiB record crossing a slow link counts byte by byte: 17,000 B at 4,000 B/s finish with the idle limit at 2 s ($(printf '%s' "$sf_tls" | tr '\n' ' '))" \
    || bad "TLS waits -- $(printf '%s' "$sf_tls" | tr '\n' ' ')"
else
  echo "note: no openssl to make a test certificate: the TLS row is skipped ($(tail -1 "$SFW/openssl.txt" 2>/dev/null))"
fi
# Any other failure inside the begin or the commit step (simulated: the step raises a RuntimeError) is one line too:
# before the command, it did not run (the hook prints its card and the note); after it, the change is on disk only, the
# journal stays running and names the failure, and the next command refuses naming sync.
sf_boom() { _s=$1; shift; ( cd "$SF" && XDG_CONFIG_HOME="$SFX" python3 - "$_s" "$@" <<'PY'
import importlib.util, sys
entry = __import__("os").environ["ADP"] if sys.argv[2:3] == ["compact-resume"] else __import__("os").environ["ENG"]
spec = importlib.util.spec_from_file_location("workflow_entry", entry)
mod = importlib.util.module_from_spec(spec)
sys.modules["workflow_entry"] = mod
spec.loader.exec_module(mod)
def boom(self, *a, **k):
    raise RuntimeError("a failure inside the step")
setattr(sys.modules["wf_cloud_session"].CloudSession, sys.argv[1], boom)
sys.exit(mod.main(sys.argv[2:]))
PY
) 2>&1 | tee -a "$SF_OUT"; return "${PIPESTATUS[0]}"; }
sf_t1=$(sf_tree); sf_boom begin next > "$SFW/j.txt"; sf_rc=$?; sf_t2=$(sf_tree)
echo '{}' | sf_boom begin compact-resume > "$SFW/j2.txt"; sf_rc2=$?
sf_boom commit agenda-add --title boom --author person:smoke > "$SFW/j3.txt"; sf_rc3=$?
sf next > "$SFW/j4.txt"; sf_rc4=$?
[ "$sf_rc" = 1 ] && [ "$(cat "$SFW/j.txt")" = "the step before the command stopped (RuntimeError: a failure inside the step), so the command did not run: run sync to see this checkout against sikstack" ] \
  && [ "$sf_t1" = "$sf_t2" ] && [ "$sf_rc2" = 0 ] && grep -q '^compaction=done' "$SFW/j2.txt" && grep -q '^note: the step before the command stopped (RuntimeError' "$SFW/j2.txt" \
  && [ "$sf_rc3" = 1 ] && sf_no_tb "$SFW/j3.txt" && [ "$(tail -1 "$SFW/j3.txt")" = "this change is on disk but not in sikstack (RuntimeError: a failure inside the step): run sync" ] \
  && [ "$sf_rc4" = 1 ] && grep -qF 'stopped before it finished, RuntimeError: ' "$SFW/j4.txt" \
  && ok "any other failure of the begin or the commit step is one line: the command did not run (the hook's note), or its change is on disk only with the journal naming it to the next command" \
  || bad "a non-cloud failure inside the boundary -- rc=$sf_rc/$sf_rc2/$sf_rc3/$sf_rc4 $(head -1 "$SFW/j.txt") / $(tail -1 "$SFW/j2.txt") / $(tail -1 "$SFW/j3.txt") / $(head -1 "$SFW/j4.txt")"
rm -f "$SF/.sikstack/.hi2vi/journal.json"; sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_rc=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_rc" = 0 ] && [ "$sf_r" = ok ] || bad "the checkout did not settle after the simulated failure -- rc=$sf_rc $sf_r"
# A key in the key file that holds a control character is refused, and never quoted in the line.
sf_kf="$SFX/sikstack/workspace-keys.json"; cp "$sf_kf" "$SFW/keys.bak"
python3 - "$sf_kf" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for projects in d.values():
    projects["proj-1"]["key"] += "\ntail"
json.dump(d, open(sys.argv[1], "w"))
PY
sf next > "$SFW/i9.txt"; sf_rc=$?; cp "$SFW/keys.bak" "$sf_kf"; chmod 600 "$sf_kf"
[ "$sf_rc" = 1 ] && [ "$(grep -c '' "$SFW/i9.txt")" = 1 ] && ! grep -qF "$SFK" "$SFW/i9.txt" && grep -q 'holds spaces or control characters' "$SFW/i9.txt" \
  && ok "a key file whose key holds a newline is refused with one line, and the key is not in it" \
  || bad "a key with a newline -- rc=$sf_rc $(head -2 "$SFW/i9.txt" | sed "s/$SFK/<key>/g")"
# (h) the key never reaches the tree (journal and outbox included), the output or the fake's request log.
if grep -rqF "$SFK" "$SF" "$SF_OUT" "$SFW/fake" 2>/dev/null; then bad "the workspace key leaked into the tree, the output or the request log"
else ok "the workspace key appears nowhere in the checkout (journal and outbox included), the output or the fake's request log"; fi
kill "$SF_PID" 2>/dev/null; wait "$SF_PID" 2>/dev/null
echo "cloud safety test runtime: $(( $(date +%s) - sf_t0 ))s"
