# Workspace streams (a phase leased to a second checkout)

**Reach it:** the project's Workspace page, `/projects/<id>/workspace/backlog`: its **Now** panel shows one block per running stream. A linked checkout's own stream is `default` (its heading reads the id); a worktree phase started in a linked checkout is leased to that phase's own checkout (`<parent checkout id>.<phase id>`, `execution.lease` in the phase's `phase.json`) and becomes a second stream, headed by its phase with the phase's host branch beside it, and the panel's head ends "2 streams". The checkout id is a key only: it carries the machine's hostname, so no text on the page holds it. `run.sh workspace <dir> --project verify-streams-<time> --repo alpha` makes the checkout: a multi-repo host (product repo `alpha`, branch main) with the branch's engine, linked to a new project of its own, `verify-streams-<time>` (made through the API), so its streams are only these.

**Drive it:** two phases planned in the default checkout; `worktree start P1` there (the branch's engine: no workflow commit, the lease in sikstack, the nested worktree joined as its own linked checkout); a slice started in each checkout (P1.S1 in the phase checkout, P2.DECOMP in the default one), then `sync` in both; the page reads "2 streams", the default block with P2's current slice, the leased block headed `P1` with `feat/left` and P1's current slice; no text on the page holds the checkout id (read from the scratch checkout's `config.toml`); shot at 1440 and 375 with no sideways overflow. The default block's heading is the bare id "default" (the server sends no label for it): the shots let the review judge whether it needs a copy word.

```bash drive
pw() { playwright-cli -s="$SESSION" "$@" >>"$EV/drive.log" 2>&1; }
js() { playwright-cli -s="$SESSION" --raw eval "$1"; }
q() { printf '%s' "$1" | python3 -c 'import json,sys;print(json.dumps(sys.stdin.read()))'; }
see() { # JS expressions: wait up to 15 s for each to be true
  local e i
  for e in "$@"; do
    i=0
    until [ "$(js "() => ($e)")" = "true" ]; do
      i=$((i + 1)); [ "$i" -gt 15 ] && { echo "not seen: $e (at $(js '() => location.href'))"; return 1; }; sleep 1
    done
    echo "seen: $e"
  done
}
fail() { echo "FAIL $*"; exit 1; }
# block(heading, text): the Now panel holds a block whose h3 is heading and whose text holds text
block() {
  printf '[...document.querySelectorAll("section[aria-label=Now] .panel-body")].some(b => b.querySelector("h3")?.textContent.trim() === %s && b.innerText.includes(%s))' "$(q "$1")" "$(q "$2")"
}

# 0. The member's session; the linked multi-repo host on its own project; P1 and P2 planned in the default checkout.
"$RUN" signin
T=$(date +%H%M%S)
eval "$("$RUN" workspace "$EV/streams-$T" --project "verify-streams-$T" --repo alpha)"
sk() { local d=$1; shift; (cd "$d" && env -u SIKSTACK_ROOT XDG_CONFIG_HOME="$XDG" SIKSTACK_NO_OFFER=1 "$SK" "$@"); }
ID=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$WS/.sikstack/config.toml")
[ -n "$ID" ] || fail "the link wrote no checkout id into [cloud]"
sk "$WS" phase new --phase P1 --name "Left" --objective "run in its own checkout" >>"$EV/streams.log" 2>&1 || fail "phase new P1"
sk "$WS" phase new --phase P2 --name "Right" --objective "run in the default checkout" >>"$EV/streams.log" 2>&1 || fail "phase new P2"

# 1. worktree start P1 in the linked checkout: the set cut, the phase leased to <id>.P1, its worktree joined.
sk "$WS" worktree start P1 --host-branch feat/left --repo alpha=feat/left >"$EV/streams-start.txt" 2>&1 \
  || { cat "$EV/streams-start.txt"; fail "worktree start P1 in the linked checkout"; }
WT=$(sed -n 's/^host_worktree=//p' "$EV/streams-start.txt")
LEASE="$ID.P1"
grep -q "^lease=$LEASE " "$EV/streams-start.txt" || { cat "$EV/streams-start.txt"; fail "worktree start printed no lease=$LEASE"; }
[ "$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$WT/.sikstack/config.toml")" = "$LEASE" ] || fail "the phase checkout's [cloud] is not $LEASE"
echo "ok   worktree start P1 leased the phase to $LEASE; its worktree $WT joined as that checkout"

# 2. A slice started in each checkout, then sync in both.
sk "$WT" slice new --phase P1 --slice P1.S1 --name "Left work" --kind implementation --risk low --order 1 --depends-on none >>"$EV/streams.log" 2>&1 \
  || fail "slice new P1.S1 in the phase checkout"
sk "$WT" slice start P1.S1 >>"$EV/streams.log" 2>&1 || fail "slice start P1.S1 in the phase checkout"
sk "$WS" slice start P2.DECOMP >>"$EV/streams.log" 2>&1 || fail "slice start P2.DECOMP in the default checkout"
for d in "$WT" "$WS"; do
  out=$(sk "$d" sync 2>&1); printf '%s\n' "$out" >>"$EV/streams.log"
  printf '%s\n' "$out" | grep -q '^in sync' || fail "sync in $d: $out"
done
sk "$WS" next >"$EV/streams-next-default.txt" 2>&1; sk "$WT" next >"$EV/streams-next-phase.txt" 2>&1
grep -q '^parallel_phases_elsewhere=P1' "$EV/streams-next-default.txt" || fail "the default checkout does not list P1 elsewhere"
grep -qx 'current_phase=P1' "$EV/streams-next-phase.txt" || fail "the phase checkout's next is not scoped to P1"
echo "ok   P1.S1 started in the phase checkout and P2.DECOMP in the default one; both in sync"

# 3. The Workspace page: 2 streams, the default block on P2's slice, the leased block headed by its phase with its
#    host branch and P1's slice, and no checkout id ($ID, hence $LEASE) anywhere in the page's text. Shot at 1440 and
#    375, no sideways overflow.
pw resize 1440 900
pw goto "$WEB/projects/$PROJECT/workspace/backlog"
see 'document.querySelector("section[aria-label=Now] .panel-head")?.innerText.includes("2 streams") === true' \
  "$(block default P2.DECOMP)" "$(block P1 feat/left)" "$(block P1 P1.S1)"
js '() => document.querySelector("section[aria-label=Now]").innerText' >"$EV/workspace-streams-now.txt"
js '() => document.body.innerText' >"$EV/workspace-streams-page.txt"
[ "$(js "() => document.body.innerText.includes($(q "$ID"))")" = false ] \
  || fail "the page's text holds the checkout id $ID: $(grep -o "$ID[^ ]*" "$EV/workspace-streams-page.txt" | head -1)"
echo "ok   no text on the page holds the checkout id $ID"
for w in 1440 375; do
  pw resize "$w" 900; sleep 1
  [ "$(js '() => document.documentElement.scrollWidth <= document.documentElement.clientWidth')" = true ] || fail "the page at $w scrolls sideways"
  pw screenshot --filename="$EV/workspace-streams-$w.png" --full-page
done
pw resize 1440 900
pw screenshot --filename="$EV/workspace-streams.png"
echo "ok   the Workspace page shows 2 streams: default on P2.DECOMP, P1 on feat/left with P1.S1"
echo "workspace-streams: PASS"
```

**Proof:** the block ends `workspace-streams: PASS`, each `ok` line above it in `feature-workspace-streams.log`. In `$EV`: `streams-start.txt` (`worktree start`'s lines, `lease=<id>.P1`), `streams.log` (the phase and slice commands and both syncs), `streams-next-default.txt` and `streams-next-phase.txt`, `workspace-streams-now.txt` (the Now panel's text), `workspace-streams-page.txt` (the whole page's text, with no checkout id), `workspace-streams-1440.png` and `workspace-streams-375.png` (the two streams, full page), `workspace-streams.png`.
