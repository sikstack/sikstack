# Connect

**Reach it:** `/connect?code=<code>`, the page `/sikstack:link` (`sikstack link` in a terminal) opens. A code comes from the API, never the web: a start (`POST /api/installs/sign-in`, unauthenticated) for an install id, which registers an unknown install (no setup, no email), with `kind` (`link`, the default, `design`, or `library`: `sikstack library login`'s sign-in of the machine to one org's Library, with an org key and no project) and an optional `project_id` (ignored for `library`) (the project an address named, or an old `[design]` table's project that `link` offers: the page offers only that one). `{"release": true}` on a start frees an install another account claimed (`/sikstack:link release`): the claim is cleared, the install's older codes end, the answer carries `released`. The engine's own runs against this page are `run.sh approve` (see `SKILL.md`) and the walkthrough's steps.

**The design code is the old-engine path.** From 0.14.0 the engine sends only `kind` `link` (`design-link` is a stub that exits 2), but 0.12 and 0.13 installs still run `sikstack design-link`, which starts a `kind` `design` code, and the server and the page keep answering it: its own title and words, and `other` naming `sikstack design-link --release`. This feature drives that row as such an install does, with the raw start an older engine sends (`start <install> design`, the same unauthenticated `POST /api/installs/sign-in`), never through this branch's engine.

**Drive it:** every state production draws on this stack, each shot at 1440 and 375 and checked for no sideways overflow: signed out (`out`: the facts, no project named, Create account and Sign in); ready with an address (the project and its org named, no pick); connected; already (the same code read again); declined (Don't connect); expired (an unknown code); no-access (a random project id, and the test account's project read by the second account); `other` on a link code naming `/sikstack:link release` and, on the old-engine path, on a design code naming `sikstack design-link --release`; the old-engine design variant (its own title and words, the pick); a release whose code the second account Connects after picking its second org and a New project with an edited name; a later code that picks that same project (joined: the project count stays); an error (a New project named after a project the org has: the API's 409, the page's danger notice); "Use another account" landing on the same code signed out; and a Library sign-in (`library`, the machine signed in to one org the account is in, never a project): its signed out, ready with one org (no pick at all), Signed in (the first poll's org key reading `/api/projects` and `/api/usage`, a later poll without it), already, declined, expired (a release start ends its older code), the second account's ready with every org it is in (the Org radios, one per org `/auth/me` lists: two, or three once `members` made it a member of the test account's org; still no project) and its Signed in, then `other` naming `sikstack library login --release`. Waitlisted is not drawn here (the stack's waitlist is off unless `SIKSTACK_VERIFY_WAITLIST=1`); the design build's layout check covers it. The second account gets a second org (`Verify pick org`) for the org pick and keeps it: run `members` before this feature, or on another `up`.

```bash drive
OTHER="$SESSION-other"; GUEST="$SESSION-guest"
API=$("$RUN" status | sed -n 's/^api *\(http[^ ]*\).*/\1/p')
[ -n "$API" ] || { echo "no API address in run.sh status"; exit 1; }
js() { playwright-cli -s="${2:-$SESSION}" --raw eval "$1"; }
pw() { playwright-cli -s="${S:-$SESSION}" "$@" >>"$EV/drive.log" 2>&1; }
q() { printf '%s' "$1" | python3 -c 'import json,sys;print(json.dumps(sys.stdin.read()))'; }
field() { # key json: the key's value (a boolean as JSON's true/false); a missing key fails
  python3 -c 'import json,sys; d=json.loads(sys.argv[2]); k=sys.argv[1]; k in d or sys.exit(f"no {k} in {sys.argv[2]}"); v=d[k]; print(json.dumps(v) if isinstance(v,bool) else v)' "$1" "$2"
}
see() { # session, then texts: wait up to 15 s for the page to show each
  local s=$1 t i; shift
  for t in "$@"; do
    i=0
    until [ "$(js "() => document.body.innerText.includes($(q "$t"))" "$s")" = "true" ]; do
      i=$((i + 1)); [ "$i" -gt 15 ] && { echo "not seen in $s: $t (at $(js '() => location.href' "$s"))"; return 1; }; sleep 1
    done
    echo "seen in $s: $t"
  done
}
must() { [ $# -eq 3 ] || { echo "FAIL must takes 3 arguments, got $#"; return 1; }; [ "$2" = "$3" ] && echo "ok   $1" || { echo "FAIL $1: got '$2', want '$3'"; return 1; }; }
title() { js '() => document.querySelector("h1")?.innerText' "${1:-$SESSION}" | tr -d '"'; }
shots() { # name: 1440 and 375, each checked for sideways overflow, then back to 1440
  local w
  for w in 1440 375; do
    pw resize "$w" 900
    sleep 1
    must "$1 at $w has no sideways overflow" "$(js '() => document.documentElement.scrollWidth <= document.documentElement.clientWidth' "${S:-$SESSION}")" true
    pw screenshot --filename="$EV/connect-$1-$w.png" --full-page
  done
  pw resize 1440 900
}
ready() { # session: wait for an enabled Connect
  local i=0
  until [ "$(js '() => !!document.querySelector(".sk-actions button.btn-primary:not([disabled])")' "$1")" = "true" ]; do
    i=$((i + 1)); [ "$i" -gt 15 ] && { echo "no Connect in $1 (title '$(title "$1")')"; return 1; }; sleep 1
  done
}
post() { curl -sS -X POST "$API$1" -H 'Content-Type: application/json' -d "$2"; } # path body
start() { # install [kind] [project_id|-] [release]: a new code; prints the API's answer
  python3 -c 'import json,sys
i, k, p, r = (sys.argv[1:] + ["", "", ""])[:4]
b = {"install_id": i, "repo": "verify-repo", "plugin_version": "0.13.0", "kind": k or "link"}
if p and p != "-": b["project_id"] = p
if r == "release": b["release"] = True
print(json.dumps(b))' "$@" | { read -r body; post /api/installs/sign-in "$body"; }
}
poll() { post /api/installs/sign-in/poll "$(printf '{"poll_token": "%s"}' "$1")"; }
picked() { # session: the checked project radio's value ("" = New project)
  js '() => document.querySelector("input[name=connect-project]:checked")?.value' "$1" | tr -d '"'
}

# 0. Both accounts; the test account's project sikstack; install ids for a link and a design link (no setup: the start
#    registers them).
"$RUN" signin
"$RUN" signin other
SIK=$("$RUN" api GET /app/projects | sed 1d | python3 -c 'import json,sys; print(next(p["id"] for p in json.load(sys.stdin)["projects"] if p["name"] == "sikstack"))')
A="verify-link-$(date +%s)-$RANDOM"; B="verify-design-$(date +%s)-$RANDOM"

# 1. Signed out: the facts, no project named even though the code names one, Create account and Sign in.
OUT=$(start "$A" link "$SIK"); CODE=$(field code "$OUT")
must "a start answers five keys and registers the install" "$(python3 -c 'import json,sys; print(",".join(sorted(json.loads(sys.argv[1]))))' "$OUT")" "code,expires_in,interval,poll_token,url"
playwright-cli -s="$GUEST" close >/dev/null 2>&1 || true
playwright-cli -s="$GUEST" open "$WEB/connect?code=$CODE" --config="$EV/cli.config.json" >>"$EV/drive.log" 2>&1
see "$GUEST" "Sign in to connect this repo and see its work on the web." "Create account" "verify-repo"
must "signed out names no project" "$(js '() => document.body.innerText.includes("sikstack in")' "$GUEST")" false
must "no setup email row (link needs no setup)" "$(js '() => document.body.innerText.includes("Setup email")' "$GUEST")" false
must "the install's facts read plainly: Repo, Plugin, Installed; no install id, no Set up" "$(js '() => [...document.querySelectorAll(".sk-facts dt")].map(e => e.innerText).join(",")' "$GUEST" | tr -d '"')" "Repo,Plugin,Installed"
S="$GUEST" shots out
playwright-cli -s="$GUEST" close >>"$EV/drive.log" 2>&1

# 2. Ready with an address: the project and its org named, no pick; the account under Connect. Connect: Connected;
#    the same code again: Already connected.
pw goto "$WEB/connect?code=$CODE"
ready "$SESSION"
see "$SESSION" "Connect this repo?" "Connecting links this repo to sikstack in " "Signed in as" "Use another account"
must "no project pick with an address" "$(js '() => document.querySelectorAll("input[name=connect-project]").length')" 0
shots ready-address
pw click '.sk-actions button.btn-primary'
see "$SESSION" "Connected" "uploads this repo’s earlier work to sikstack" "Open sikstack on the web"
shots connected
APPROVED=$(poll "$(field poll_token "$OUT")")
must "the code is approved" "$(field status "$APPROVED")" approved
must "for the address's project" "$(field project_id "$APPROVED")" "$SIK"
pw goto "$WEB/connect?code=$CODE"
see "$SESSION" "Already connected" "This repo is already connected to sikstack."
shots already

# 3. Declined: Don't connect.
DEC=$(start "$A" link "$SIK"); pw goto "$WEB/connect?code=$(field code "$DEC")"; ready "$SESSION"
pw click '.sk-actions button:not(.btn-primary)'
see "$SESSION" "Not connected" "Nothing changed."
shots declined
must "the declined code polls denied" "$(field status "$(poll "$(field poll_token "$DEC")")")" denied

# 4. Expired: a code the API never made.
pw goto "$WEB/connect?code=ZZZZ-ZZZZ"
see "$SESSION" "This code no longer works" "/sikstack:link"
shots expired

# 5. No access: a project id nobody holds, and the test account's project read by the second account; one sentence,
#    naming nothing.
NA=$(start "$A" link "$(python3 -c 'import uuid; print(uuid.uuid4())')")
pw goto "$WEB/connect?code=$(field code "$NA")"
see "$SESSION" "Project not found" "This account has no project at this address." "/sikstack:link"
shots no-access
NB=$(start "verify-noaccess-$RANDOM" link "$SIK")
S="$OTHER" pw goto "$WEB/connect?code=$(field code "$NB")"
see "$OTHER" "Project not found"
must "the other account is not told the project's name" "$(js '() => document.body.innerText.includes("sikstack in")' "$OTHER")" false

# 6. Other, on a link code: install A is the test account's; the second account reads a new code.
OL=$(start "$A")
S="$OTHER" pw goto "$WEB/connect?code=$(field code "$OL")"
see "$OTHER" "Connected to another account" "/sikstack:link release" "on the install’s machine, then Connect the new code."
must "the link release is in .cmd-inline" "$(js '() => [...document.querySelectorAll(".cmd-inline")].map(e => e.innerText).join("|")' "$OTHER" | tr -d '"')" "/sikstack:link release"
S="$OTHER" shots other-link

# 7. The old-engine path: a 0.12 or 0.13 install's `design-link` starts a kind=design code (this branch's engine sends only
#    kind=link), so the start is the raw API call that engine makes. The design variant: its title, the pick (no address),
#    words about publishing only. The test account picks sikstack; then the second account reads a new design code of
#    that install: other, naming the old engine's design-link release.
D1=$(start "$B" design)
pw goto "$WEB/connect?code=$(field code "$D1")"; ready "$SESSION"
see "$SESSION" "Publish designs from this repo?"
pw click 'label.check:has(.sk-pick-name:text-is("sikstack")) input'
see "$SESSION" "Connecting lets this repo publish design builds to sikstack in " "Its workspace stays on this machine."
shots ready-design
pw click '.sk-actions button.btn-primary'
see "$SESSION" "Connected" "This repo publishes its design builds to sikstack now."
must "the design code is approved for sikstack" "$(field project_id "$(poll "$(field poll_token "$D1")")")" "$SIK"
OD=$(start "$B" design)
S="$OTHER" pw goto "$WEB/connect?code=$(field code "$OD")"
see "$OTHER" "Connected to another account" "sikstack design-link --release"
must "the design release is in .cmd-inline, not the link's" "$(js '() => [...document.querySelectorAll(".cmd-inline")].map(e => e.innerText).join("|")' "$OTHER" | tr -d '"')" "sikstack design-link --release"
S="$OTHER" shots other-design

# 8. Release install A; the older code ends; the second account (two orgs now) picks its second org, then New project,
#    named apart from the folder's default, and Connects.
must "the second account makes a second org" "$("$RUN" api other POST /app/orgs '{"name": "Verify pick org"}' | head -1)" "status=201"
REL=$(start "$A" link - release)
must "a release start answers released: true" "$(field released "$REL")" true
must "the older code polls expired" "$(field status "$(poll "$(field poll_token "$OL")")")" expired
S="$OTHER" pw goto "$WEB/connect?code=$(field code "$REL")"; ready "$OTHER"
see "$OTHER" "Org" "Project" "New project" "Signed in as other-verify@example.com"
S="$OTHER" pw click 'fieldset.sk-pick:has(legend:text-is("Org")) label.check:has(span:text-is("Verify pick org")) input'
must "a new org with no project picks New project" "$(picked "$OTHER")" ""
must "New project's name defaults to the folder's" "$(js '() => document.querySelector("input[aria-label=\"New project’s name\"]").value' "$OTHER" | tr -d '"')" verify-repo
S="$OTHER" shots ready-pick-org
S="$OTHER" pw fill 'role=textbox[name="New project’s name"]' verify-picked
see "$OTHER" "Connecting creates the project verify-picked in Verify pick org"
S="$OTHER" shots new-project
S="$OTHER" pw click '.sk-actions button.btn-primary'
see "$OTHER" "Connected"
MADE=$(poll "$(field poll_token "$REL")")
must "the released code is approved" "$(field status "$MADE")" approved
must "for the new project" "$(field project_name "$MADE")" verify-picked
PICKED=$(field project_id "$MADE")
S="$OTHER" pw screenshot --filename="$EV/connect-released-connected.png"
# The install is the second account's now: the test account reads a new code as other.
pw goto "$WEB/connect?code=$(field code "$(start "$A")")"
see "$SESSION" "Connected to another account"

# 9. A later code picks the project step 8 made: joined, no project made.
C="verify-join-$(date +%s)-$RANDOM"
JOIN=$(start "$C")
S="$OTHER" pw goto "$WEB/connect?code=$(field code "$JOIN")"; ready "$OTHER"
S="$OTHER" pw click 'fieldset.sk-pick:has(legend:text-is("Org")) label.check:has(span:text-is("Verify pick org")) input'
S="$OTHER" pw click 'label.check:has(.sk-pick-name:text-is("verify-picked")) input'
see "$OTHER" "Connecting links this repo to verify-picked in Verify pick org"
S="$OTHER" shots ready-pick-existing
S="$OTHER" pw click '.sk-actions button.btn-primary'
see "$OTHER" "Connected"
must "the join is approved for the same project" "$(field project_id "$(poll "$(field poll_token "$JOIN")")")" "$PICKED"

# 10. Error: a New project named after a project the test account's org has (the API's 409); the page stays ready
#     with its danger notice.
E=$(start "verify-error-$RANDOM")
pw goto "$WEB/connect?code=$(field code "$E")"; ready "$SESSION"
pw click 'label.check:has(.sk-pick-name:text-is("New project")) input'
pw fill 'role=textbox[name="New project’s name"]' sikstack
pw click '.sk-actions button.btn-primary'
see "$SESSION" "Could not connect this repo. Try again."
must "the error is the danger notice" "$(js '() => !!document.querySelector(".notice-danger[role=alert]")')" true
shots error
must "the code stays pending" "$(field status "$(poll "$(field poll_token "$E")")")" pending

# 11. Use another account: signs out and lands on the same code, signed out.
FIFTH=$(start "$C"); CODE5=$(field code "$FIFTH")
S="$OTHER" pw goto "$WEB/connect?code=$CODE5"
see "$OTHER" "Signed in as other-verify@example.com" "Use another account"
S="$OTHER" pw click 'button.link.link-row'
see "$OTHER" "Sign in to connect this repo and see its work on the web." "Create account"
must "still the same code" "$(js '() => new URLSearchParams(location.search).get("code")' "$OTHER" | tr -d '"')" "$CODE5"
must "signed out: no account line" "$(js '() => document.body.innerText.includes("Signed in as")' "$OTHER")" false
S="$OTHER" pw screenshot --filename="$EV/connect-after-use-another.png"

# 12. A Library sign-in (`sikstack library login`, kind library): the machine, never a repo, signs in to one org the
#     account is in (an owner's or a member's), never a project; an address's project_id is ignored. Signed out;
#     ready with one org (no pick); Signed in, and the first poll's org key reads the Library and /api/usage; already;
#     declined; expired (a release start ends the install's older code); the second account's ready with every org it
#     is in (the Org radios, no project) and its Signed in; then the test account's other, naming
#     `sikstack library login --release`.
"$RUN" signin other
LI="verify-library-$(date +%s)-$RANDOM"
L1=$(start "$LI" library "$SIK")
playwright-cli -s="$GUEST" close >/dev/null 2>&1 || true
playwright-cli -s="$GUEST" open "$WEB/connect?code=$(field code "$L1")" --config="$EV/cli.config.json" >>"$EV/drive.log" 2>&1
see "$GUEST" "Sign this machine in to the Library?" "on this machine save to and search your Library." "Machine" "Create account"
must "library signed out: no Repo row" "$(js '() => [...document.querySelectorAll(".sk-facts dt")].map(e => e.innerText).includes("Repo")' "$GUEST")" false
S="$GUEST" shots library-out
playwright-cli -s="$GUEST" close >>"$EV/drive.log" 2>&1
pw goto "$WEB/connect?code=$(field code "$L1")"; ready "$SESSION"
see "$SESSION" "Sign this machine in to the Library?" "Connecting lets sikstack library on this machine save to and search the Library of "
must "library: no project pick" "$(js '() => document.querySelectorAll("input[name=connect-project]").length')" 0
must "library, one org: no org pick" "$(js '() => document.querySelectorAll("input[name=connect-org]").length')" 0
must "library names the command in the mono face" "$(js '() => [...document.querySelectorAll(".cmd-inline")].map(e => e.innerText).join("|")' | tr -d '"')" "sikstack library"
shots library-ready
ME=$(js '() => document.querySelector(".connect-addr")?.innerText' | tr -d '"\n')
pw click '.sk-actions button.btn-primary'
see "$SESSION" "Signed in" "on this machine is signed in to " "Open the Library on the web"
must "the way on is the Library" "$(js '() => document.querySelector("a.link-row")?.getAttribute("href")' | tr -d '"')" /library
shots library-connected
GOT=$(poll "$(field poll_token "$L1")")
must "the library code is approved" "$(field status "$GOT")" approved
must "the first poll's fields" "$(python3 -c 'import json,sys; print(",".join(sorted(json.loads(sys.argv[1]))))' "$GOT")" "email,key,org_id,org_name,status,web_url"
must "for the account that approved" "$(field email "$GOT")" "$ME"
must "web_url is the Library" "$(field web_url "$GOT" | sed 's#^.*://[^/]*##')" /library
KEY=$(field key "$GOT")
must "the library key reads the Library" "$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $KEY" "$API/api/projects")" 200
must "the library key reads usage" "$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $KEY" "$API/api/usage?days=7")" 200
must "no key, no usage" "$(curl -s -o /dev/null -w '%{http_code}' "$API/api/usage")" 401
unset KEY
sleep 5
must "a later poll carries no key" "$(python3 -c 'import json,sys; print("key" in json.loads(sys.argv[1]))' "$(poll "$(field poll_token "$L1")")")" False
pw goto "$WEB/connect?code=$(field code "$L1")"
see "$SESSION" "Already signed in" "on this machine is already signed in to "
shots library-already
L2=$(start "$LI" library); pw goto "$WEB/connect?code=$(field code "$L2")"; ready "$SESSION"
pw click '.sk-actions button:not(.btn-primary)'
see "$SESSION" "Not signed in" "on this machine stays signed out."
shots library-declined
must "the declined library code polls denied" "$(field status "$(poll "$(field poll_token "$L2")")")" denied
L3=$(start "$LI" library); L4=$(start "$LI" library - release)
must "a library release start answers released: true" "$(field released "$L4")" true
pw goto "$WEB/connect?code=$(field code "$L3")"
see "$SESSION" "This code no longer works" "Run sikstack library login again."
shots library-expired
S="$OTHER" pw goto "$WEB/connect?code=$(field code "$L4")"; ready "$OTHER"
see "$OTHER" "Sign this machine in to the Library?" "Org"
OTHER_ORGS=$("$RUN" api other GET /auth/me | sed -n '2,$p' | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["tenants"]))')
must "library, every org the second account is in: the Org radios" "$(js '() => document.querySelectorAll("input[name=connect-org]").length' "$OTHER")" "$OTHER_ORGS"
must "library, its orgs: still no project pick" "$(js '() => document.querySelectorAll("input[name=connect-project]").length' "$OTHER")" 0
S="$OTHER" pw click 'fieldset.sk-pick:has(legend:text-is("Org")) label.check:has(span:text-is("Verify pick org")) input'
see "$OTHER" "save to and search the Library of Verify pick org."
S="$OTHER" shots library-ready-pick-org
S="$OTHER" pw click '.sk-actions button.btn-primary'
see "$OTHER" "Signed in" "on this machine is signed in to Verify pick org."
must "the second account's key is for its picked org" "$(field org_name "$(poll "$(field poll_token "$L4")")")" "Verify pick org"
pw goto "$WEB/connect?code=$(field code "$(start "$LI" library)")"
see "$SESSION" "Connected to another account" "sikstack library login --release"
must "the library release is in .cmd-inline" "$(js '() => [...document.querySelectorAll(".cmd-inline")].map(e => e.innerText).join("|")' | tr -d '"')" "sikstack library login --release"
shots library-other
pw screenshot --filename="$EV/connect.png"
echo "connect: PASS"
```

**Proof:** the block ends `connect: PASS`, every `must` printing `ok` and every `see` seen, in `feature-connect.log`. In `$EV`, each at 1440 and 375 (`connect-<state>-<width>.png`): `out`, `ready-address` (the project and org in the sentence, no pick), `connected`, `already`, `declined`, `expired`, `no-access`, `other-link` (`/sikstack:link release` in the mono face), `ready-design` (the old-engine design code: the design title and words), `other-design` (the old-engine design code's `other`: `sikstack design-link --release`), `ready-pick-org` (the Org pick, New project with the folder's name), `new-project` (the edited name in the sentence), `ready-pick-existing` (an existing project picked), `error` (the danger notice); `connect-released-connected.png` the second account's Connect after the release; `connect-after-use-another.png` the same code signed out; the Library sign-in's `library-out`, `library-ready` (one org: no pick, `sikstack library` in the mono face), `library-connected`, `library-already`, `library-declined`, `library-expired`, `library-ready-pick-org` (the Org radios, one per org the second account is in, no project list) and `library-other` (`sikstack library login --release`). The second account's saved sign-in ends signed out (the next `signin other` logs in again), and it keeps `Verify pick org`.
