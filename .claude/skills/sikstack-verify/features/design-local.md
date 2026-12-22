# Design from a workspace linked after its phase began

**Reach it:** design builds publish through the one link, `sikstack link` (`/sikstack:link`): its `[cloud]` table in `.sikstack/config.toml` (server, project and the checkout's id, never the key; the key stays in `$XDG_CONFIG_HOME/sikstack/workspace-keys.json`). A workspace that was local, with a phase already running in its own worktree, links from its default checkout: the link uploads the workspace to an empty project, adopts the phase in flight (the phase is leased to its worktree, `<checkout id>.<phase id>`, which joins the same project as its own checkout) and turns on cloud mode. Then `design-publish --folder <build>` runs from the default checkout or from that phase checkout, with no `[design]` table, and prints `url=`, the build's viewer, where a member turns sharing on and copies the share link a teammate with no account opens. `sikstack design-link` is retired (a stub that exits 2 naming `/sikstack:link`); an older engine's `[design]` table is the smoke's (Test 39), and the connect page's design code is `connect`'s old-engine row. `design-service` is the same service from a checkout linked from the start.

`run.sh local <dir> --page` makes that workspace: a scratch nested install (the branch's engine) with phase P1 in its own worktree, cut while the install is local, then `link --no-browser` with no address from the default checkout: its connect page (`connect page: <url>`) is answered in the member's session by `run.sh approve`, which picks New project and names it `verify-local-<time>` (an adopt needs an empty project; without `--page`, `local` makes that project through the API and hands a workspace key minted for it to `link <address> --paste-key` on stdin). The key stays in the home's XDG folder, which `down` removes. The build is platform's own `web/design`, made in a scratch copy of `web/` (deleted when the block ends). The signed-out sweep is `design-local.sweep.js` beside this file, run with `run-code --filename=`.

**Drive it:** the link adopts P1 (its worktree's `[cloud]` names `<id>.P1`; `next` prints `store=cloud` in both checkouts and the phase checkout's is scoped to P1; no `[design]` table, no key in either `config.toml`; `worktree start` on a new phase still runs, leased too); publish from the phase checkout and from the default checkout, both in `design-builds`; the member opens the printed viewer, turns sharing on and copies the link; a signed-out browser on that link lands in the build's review frame (`/_review/?page=<first page>`), opens the build's page list (`/_pages`, every manifest page and state linked into the frame, no sideways overflow) and clicks a page and a state from it at 1440 and 375, then, inside the frame, clicks every page from the framed front page's links and every state from the frame's states menu at 1440 and 375, closing a modal state with its own Cancel before the next pick, and the counts match the manifest with no console error and no link off the build's host.

```bash drive
GUEST="$SESSION-guest"
REPO=$(cd "$(dirname "$RUN")/../../.." && pwd)
pw() { playwright-cli -s="$SESSION" "$@" >>"$EV/drive.log" 2>&1; }
js() { playwright-cli -s="${2:-$SESSION}" --raw eval "$1"; }
see() { # JS expressions: wait up to 10 s for each to be true in $SESSION
  local e i
  for e in "$@"; do
    i=0
    until [ "$(js "() => ($e)")" = "true" ]; do
      i=$((i + 1)); [ "$i" -gt 10 ] && { echo "not seen: $e (at $(js '() => location.href'))"; return 1; }; sleep 1
    done
    echo "seen: $e"
  done
}
fail() { echo "FAIL $*"; exit 1; }

# 0. The member's session; the local install with P1 in its worktree, then the link from the default checkout through
#    the connect page (a New project); the build in a scratch web/.
"$RUN" signin
eval "$("$RUN" local "$EV/design-local-$(date +%H%M%S)" --page)"
sk() { local d=$1; shift; (cd "$d" && env -u SIKSTACK_ROOT XDG_CONFIG_HOME="$XDG" SIKSTACK_NO_OFFER=1 "$SK" "$@"); }
grep -q "^store=cloud server=http://127.0.0.1:[0-9]* project=$PROJECT" "$EV/link-page.log" \
  || fail "link did not print store=cloud for project $PROJECT (see $EV/link-page.log)"
grep -q '^connect page: http' "$EV/link-page.log" || fail "link opened no connect page"
! grep -qi 'paste' "$EV/link-page.log" || fail "link asked for a key"
[ -f "$EV/link-page-ready.png" ] || fail "no shot of the link's connect page"
echo "ok   link from the default checkout $WS went through the connect page (New project $PNAME, no key typed)"
SCR=$(mktemp -d "${TMPDIR:-/tmp}/sikstack-verify-design-local.XXXXXX")
trap 'rm -rf "$SCR"' EXIT
mkdir -p "$SCR/web"
rsync -a --exclude node_modules --exclude .next --exclude design/out --exclude design/data/local "$REPO/web/" "$SCR/web/"
cp -cR "$REPO/web/node_modules" "$SCR/web/node_modules" 2>/dev/null || cp -R "$REPO/web/node_modules" "$SCR/web/node_modules"
(cd "$SCR/web" && node design/scripts/build.mjs) >>"$EV/design-build.log" 2>&1
mkdir -p "$SCR/build" && mv "$SCR/web/design/out" "$SCR/build/out"
python3 - "$SCR/build/out/manifest.json" "$(git -C "$REPO" rev-parse HEAD)" "$(git -C "$REPO" rev-parse --abbrev-ref HEAD)" <<'PY'
import json, sys
path, commit, branch = sys.argv[1:]
m = json.load(open(path)); m["source"] = {"repo": "platform", "commit": commit, "branch": branch, "dirty": True}
open(path, "w").write(json.dumps(m, indent=2) + "\n")
PY
cp "$SCR/build/out/manifest.json" "$EV/design-local-manifest.json"

# 1. The link adopted P1: the worktree is P1's leased checkout (its [cloud] names <id>.P1, the default checkout's names
#    <id>), next prints store=cloud in both and the phase checkout's is scoped to P1; no [design] table and no key in
#    either config.toml; worktree start on a new phase runs from the default checkout.
sk "$WS" next >"$EV/design-local-next.txt" 2>&1 || fail "next failed in $WS"
sk "$WT" next >"$EV/design-local-next-phase.txt" 2>&1 || fail "next failed in $WT"
for f in "$EV/design-local-next.txt" "$EV/design-local-next-phase.txt"; do
  grep -q "^store=cloud server=[^ ]* project=$PROJECT" "$f" || fail "$f prints no store=cloud for $PROJECT"
done
grep -qx 'current_phase=P1' "$EV/design-local-next-phase.txt" && grep -q '^stream=phase/P1' "$EV/design-local-next-phase.txt" \
  || fail "the phase checkout's next is not scoped to P1"
grep -q '^parallel_phases_elsewhere=P1' "$EV/design-local-next.txt" || fail "the default checkout does not list P1 elsewhere"
XDG="$XDG" API="$API" PROJECT="$PROJECT" python3 - "$WS/.sikstack/config.toml" "$WT/.sikstack/config.toml" "$EV" <<'PY' || fail "config.toml or the key file is wrong"
import json, os, re, sys, pathlib
main, wt, ev = sys.argv[1:]
key = json.load(open(os.path.join(os.environ["XDG"], "sikstack", "workspace-keys.json")))[os.environ["API"]][os.environ["PROJECT"]]["key"]
ids = {}
for f in (main, wt):
    text = open(f).read()
    assert re.search(r"(?m)^\[cloud\]$", text), f"no [cloud] in {f}"
    assert not re.search(r"(?m)^\[design\]$", text), f"a [design] table in {f}"
    assert f'project_id = "{os.environ["PROJECT"]}"' in text, f"[cloud] in {f} names another project"
    ids[f] = re.search(r'(?m)^checkout = "(.*)"$', text).group(1)
assert ids[wt] == ids[main] + ".P1", f"the phase checkout's id is {ids[wt]}, not {ids[main]}.P1"
leaks = [str(p) for p in pathlib.Path(ev).rglob("*") if p.is_file() and key.encode() in p.read_bytes()]
leaks += [f for f in (main, wt) if key in open(f).read()]
assert not leaks, f"the key appears in {leaks}"
print(f"ok   [cloud] in both config.toml, checkouts {ids[main]} and {ids[wt]}; no [design]; the key only in the 0600 key file")
PY
sk "$WS" phase new --phase P2 --name "Second" --objective "cut after the link" >/dev/null
sk "$WS" worktree start P2 --host-branch feat/p2 >"$EV/design-local-p2.txt" 2>&1 || { cat "$EV/design-local-p2.txt"; fail "worktree start P2 after the link"; }
grep -q '^host_worktree=' "$EV/design-local-p2.txt" && grep -q '^lease=' "$EV/design-local-p2.txt" || fail "worktree start P2 printed no host_worktree= or lease="
echo "ok   the link adopted P1 into its worktree's checkout; next prints store=cloud in both; worktree start P2 runs and leases after the link"

# 2. Publish from the phase checkout (cut before the link) and from the default checkout, both through [cloud]; design-builds lists both, newest first.
publish() { # checkout: design-publish the build from it; prints the build id
  local out; out=$(sk "$1" design-publish --folder "$SCR/build"); printf '%s\n' "$out" >>"$EV/publish.log"
  printf '%s\n' "$out" | sed -n 's/^published=\([a-z0-9]*\) .*/\1/p'
}
: >"$EV/publish.log"
FROM_WT=$(publish "$WT"); FROM_MAIN=$(publish "$WS")
[ -n "$FROM_WT" ] && [ -n "$FROM_MAIN" ] && [ "$FROM_WT" != "$FROM_MAIN" ] || { cat "$EV/publish.log"; fail "a publish printed no published="; }
VIEW="$WEB/projects/$PROJECT/design"
host() { # build id: its friendly host on the user-pages domain, as design-publish printed it (host=, no trailing slash)
  sed -n "s#^published=$1 .* host=\(http[^ ]*\)/\$#\1#p" "$EV/publish.log" | head -1
}
for id in "$FROM_WT" "$FROM_MAIN"; do
  grep -q "^published=$id url=$VIEW/$id " "$EV/publish.log" || fail "published=$id does not print the viewer url="
  printf '%s\n' "$(host "$id")" | grep -Eq '^http://[a-z]{2,12}-[a-z]{2,12}-[a-z0-9]{6}\.sikstackpage\.localhost:[0-9]+$' \
    || fail "published=$id does not print its friendly host= on the user-pages domain"
done
sk "$WT" design-builds >"$EV/design-local-builds.txt" || fail "design-builds failed in the worktree"
cat "$EV/design-local-builds.txt"
[ "$(sed -n 's/^\([a-z0-9]*\) url=.*/\1/p' "$EV/design-local-builds.txt" | head -2 | tr '\n' ' ')" = "$FROM_MAIN $FROM_WT " ] \
  || fail "design-builds does not list $FROM_MAIN then $FROM_WT first"
echo "ok   published $FROM_WT from the phase checkout and $FROM_MAIN from the default checkout; design-builds lists both, newest first"

# 3. The member opens the printed url= (the viewer), turns sharing on and copies the share link.
URL=$(sed -n "s/^published=$FROM_MAIN url=\([^ ]*\) .*/\1/p" "$EV/publish.log")
pw resize 1440 900
pw goto "$URL"
see "location.href === '$URL'" 'document.body.innerText.includes("Share link")' '[...document.querySelectorAll("button")].some(b => b.textContent.startsWith("Turn on"))'
playwright-cli -s="$SESSION" --raw run-code "async page => { await page.context().grantPermissions(['clipboard-read', 'clipboard-write'], { origin: '$WEB' }); return 'ok'; }" >/dev/null
pw click 'role=button[name="Turn on"]'
see 'document.querySelector(".design-share-on") !== null'
pw click 'role=button[name="Copy share link"]'
LINK=$(js '() => navigator.clipboard.readText()' | tr -d '"')
case "$LINK" in "$(host "$FROM_MAIN")/_share/"*) ;; *) fail "the copied share link is not on the build's host" ;; esac
pw screenshot --filename="$EV/design-local-viewer-shared.png"
echo "ok   the member turned sharing on in the viewer and copied the share link"

# 4. A signed-out browser holding only that link sweeps the build at 1440 and 375, by click.
sed -e "s#__LINK__#$LINK#" -e "s#__SHOTS__#$EV#" "$(dirname "$RUN")/features/design-local.sweep.js" >"$EV/design-local-sweep.js"
playwright-cli -s="$GUEST" close >/dev/null 2>&1 || true
playwright-cli -s="$GUEST" open --config="$EV/cli.config.json" >>"$EV/drive.log" 2>&1
playwright-cli -s="$GUEST" --raw run-code --filename="$EV/design-local-sweep.js" \
  | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/design-local-sweep.json"
playwright-cli -s="$GUEST" close >>"$EV/drive.log" 2>&1
python3 - "$EV/design-local-manifest.json" "$EV/design-local-sweep.json" <<'PY' || fail "the sweep fell short (see $EV/design-local-sweep.json)"
import json, sys
from urllib.parse import parse_qs, urlsplit
m, s = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
pages = {p["entry"]: p for p in m["pages"] if p["entry"] != "/"}
want_states = sum(len(p.get("states") or []) for p in pages.values())
bad = []
FRAME = s["origin"] + "/_review/?page="
first = m["pages"][0]["entry"]
asked = lambda url, key: (parse_qs(urlsplit(url).query).get(key) or [None])[0]
# The share link lands in the review frame, on the build's first page (a build with no round: the manifest's first).
if not s["landed"].startswith(FRAME) or asked(s["landed"], "page") != first:
    bad.append(f"the share link did not land in the review frame on {first}: {s['landed']}")
every = [p for p in m["pages"]]
want_list_states = [(p["entry"], x["key"]) for p in every for x in p.get("states") or []]
for size in s["sizes"]:
    w, ls = size["width"], size["list"]
    # The host's page list links each page and state into the frame (`/_review/?page=<entry>[&state=<key>]`).
    if [asked(h, "page") for h in ls["pageHrefs"]] != [p["entry"] for p in every] or not all(h.startswith("/_review/?page=") for h in ls["pageHrefs"]):
        bad.append(f"{w}: the list's pages {ls['pageHrefs'][:5]} are not the manifest's, in order, in the frame")
    if [(asked(h, "page"), asked(h, "state")) for h in ls["stateHrefs"]] != want_list_states:
        bad.append(f"{w}: the list links {len(ls['stateHrefs'])} states into the frame, not the manifest's {len(want_list_states)}")
    if ls["overflow"] > 0: bad.append(f"{w}: the list overflows sideways by {ls['overflow']} px")
    pc, sc = ls.get("pageClick"), ls.get("stateClick")
    if not pc or pc["landed"] != s["origin"] + pc["href"] or urlsplit(pc["framed"]).path != asked(pc["href"], "page"):
        bad.append(f"{w}: the list's page click landed on {pc}")
    if not sc or not sc["landed"].startswith(FRAME) or asked(sc["framed"], "state") != asked(sc["href"], "state"):
        bad.append(f"{w}: the list's state click landed on {sc}")
    print(f"seen {w}: the list holds {len(ls['pageHrefs'])} pages and {len(ls['stateHrefs'])} states, overflow {ls['overflow']} px;"
          f" page click {pc and pc['landed']}, state click {sc and sc['landed']}")
for size in s["sizes"]:
    w, seen, states, modals, busy, front = size["width"], set(), 0, [], [], 0
    for r in size["pages"]:
        p = pages.get(r["path"])
        if not p or not r["onBuild"]: bad.append(f"{w}: {r['href']} landed on {r['landed']}, no manifest page"); continue
        seen.add(r["path"])
        keys = [x["key"] for x in r["states"]]
        if sorted(keys) != sorted(x["key"] for x in p.get("states") or []) or r["stateFailures"]:
            bad.append(f"{w}: {p['name']} switched {keys}, failed {r['stateFailures']}")
        if not all(x["onBuild"] for x in r["states"]): bad.append(f"{w}: {p['name']}: a state left the build")
        if r["offBuildLinks"]: bad.append(f"{w}: {p['name']} links off the build: {r['offBuildLinks'][:3]}")
        states += len(keys); modals += [f"{p['name']}:{k}" for k in r["modalsClosed"]]
        busy += [f"{p['name']}:{k}" for k in r["modalsBusy"]]; front += sum(x["via"] == "front" for x in r["states"])
    if seen != set(pages): bad.append(f"{w}: pages not reached: {sorted(set(pages) - seen)}")
    if size["frontStateLinks"] != want_states: bad.append(f"{w}: the front page links {size['frontStateLinks']} states, not {want_states}")
    if "Feedback item:confirm-new" not in modals: bad.append(f"{w}: confirm-new was not closed by its own Cancel ({modals})")
    print(f"seen {w}: {len(seen)}/{len(pages)} pages from the front page, {states}/{want_states} states by click"
          f" from the frame's states menu; modals closed by Cancel: {modals}, left busy: {busy}")
if s["errors"]: bad.append(f"errors: {s['errors'][:3]}")
if s["badDocs"]: bad.append(f"documents >= 400: {s['badDocs'][:3]}")
print(f"seen {s['docCount']} documents, {len(s['badDocs'])} >= 400, {len(s['errors'])} console or page errors")
print(f"production's own links to outside sites (allowed): {s.get('externalLinks')}")
for b in bad: print("FAIL " + b)
sys.exit(1 if bad else 0)
PY
echo "ok   the share link landed a signed-out browser in the review frame on the build's first page; its page list (/_pages) links every manifest page and state into the frame, no sideways overflow, a page and a state clicked from it at 1440 and 375"
echo "ok   a signed-out browser on the share link reached every page (the framed front page's links) and state (the frame's states menu) at 1440 and 375, on the build's host only"
pw goto "$VIEW"
see "document.querySelector('a[href\$=\"/$FROM_WT\"]') !== null" "document.querySelector('a[href\$=\"/$FROM_MAIN\"]') !== null"
pw screenshot --filename="$EV/design-local.png"
echo "design-local: PASS"
```

**Proof:** the block ends `design-local: PASS`, each step's `ok` line above it in `feature-design-local.log`. In `$EV`: `run.log` (the install, its P1 worktree and the link), `link-page.log` (`link`'s code, its `connect page:` line, the adopt and `store=cloud`, no key asked for), `link-page-ready.png` (the connect page with New project named `verify-local-<time>`, before Connect), `design-local-next.txt` and `design-local-next-phase.txt` (both `store=cloud`; the phase checkout's scoped to P1), `design-local-p2.txt`, `publish.log` (two `published=` lines), `design-local-builds.txt` (both ids, newest first), `design-local-viewer-shared.png` (the viewer with sharing on), `design-local-sweep.json` (the list's pages, states, overflow and its page and state clicks, each page's landing, the states each bar's menu picked, the modals closed by Cancel, links off the build, errors and document statuses), `design-local-<1440|375>-list.png` (the build's page list, its links into the frame, full page), `design-local-<1440|375>-<nn>.png` (the framed front page as `00`, then each page in the frame; a modal state as `-modal-<key>`), `design-local.png` (the Design list with both builds). A run takes about three minutes, most of it the build and the sweep.
