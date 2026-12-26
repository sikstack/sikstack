# Design review frame

**Reach it:** every page of a published design build opens inside sikstack's review frame, served by the design origin itself at `/_review/` on the build's own host (`<name>.sikstackpage.localhost:<design port>`), so the frame and the build's pages share one origin (`server/design_serve.py`, `server/design/review.py`; the frame is `web/review`, a static export `up` builds in a scratch copy of `web/` into the home and hands the design origin as `KB_DESIGN_FRAME_DIR`). The ways in land on it: a member's open from the viewer (`/api/design/open?…&path=<entry>`, which lands at `/_review/?page=<entry>`; clicked on another site, the same address first answers a page of the app's with that one action, `web/tests/design-open.test.ts`), a share link (the first page of the round, in review order), the page list's links (`/_pages`), and a top-level visit to one of the frame's pages (a 303 into the frame). The frame reads `/_review/api/build` (the build's pages, its round, title, sharing, who looks and the design's versions) and frames `<entry>?state=<key>`; the page's own state widget (`[data-design-states]`) is hidden by a style the frame puts into the framed page. Feedback is on for any member on the newest version of a build (shared, unshared or private recordings alike) and for a visitor on a shared newest build (pins and notes, `design-service` and S5's walks prove it); any member removes any note on any build or version, while a visitor removes none and is refused once sharing is off. A publish that names the build it revises (`design-publish --slice <S>` revises the slice's last build; `--revises <build>`) is that design's next version: the bar's `Version N / M` menu lists them, choosing another goes through the host's step route (`/_review/api/version?build=…`) to that build's own host at the same page, and an earlier version shows its notes read only (the host refuses its new notes and pins; a member may remove its notes).

`run.sh workspace <dir> --project review-<time>` makes the linked checkout that publishes (as `design-service`, in a project of its own each run); the builds are made in a scratch copy of `web/` (deleted when the block ends): platform's own `web/design`, published as a round of three pages named against the manifest's order (`--page /feedback --page '/projects/[projectId]/workspace' --page '/projects/[projectId]/design'`), the round again naming three of its Feedback page's 15 states (`--page /feedback --state resolved --state filed --state none --page '/projects/[projectId]/workspace'`), a two-page build with no stub pages of its own (a link to `/library/`, which its host answers 404, and one off the host), the round again built with its state widget picking by `router.push` (`nextpush`), and a script build whose widget pushes on `/` (`history.pushState`) and replaces on `/replace/` (`push`). The walk is `design-review.walk.js` beside this file.

**Drive it:** the member opens the round's Feedback page from the app's open route; then a signed-out browser opens each build's share link. Then the versions: a phase and a slice in the scratch checkout, a publish of a round with `--slice`, shared; a signed-out reviewer (by its share link) pins Feedback's heading and sends a note on `@1`, the member another on `@1`; a second publish from the slice (it revises the first); the member opens the second version, reads `Version 2 / 2`, opens the menu (newest first, the first with its 2 notes), steps to version 1 (its own host, the same page, `Earlier`, both notes, no compose, a Remove on each, `Version 1 takes no new notes.`), shoots it at 390 and goes back by `Open version 2`; `design-feedback <first build>` pulls both notes into the slice's `feedback.md`, `@1` listed as a decision. Then the unshared, private, and removals walks: a visitor's note on pin 1 and the member's on pin 2 on the round, its sharing and the bare build's turned off; the member on the unshared round sees both notes with Remove alongside an active composer and Add a pin (no `Not shared`, no closed foot), Remove on the visitor's asks once and takes the note and pin 1 off (the host's read agrees; pin 2 stays), and the member pins and posts a new note (`@3 @4`) that persists across reload; the bare build (0 notes, sharing off) shows enabled Feedback with composer and Add a pin (no `Not shared`), and on version 2 (never shared, 0 prior notes) the member pins and posts `@1 @2` through the frame UI and sees it persist across reload; a private-recording build (`recording.file` under `design/data/local/`, share refused 409) admits the member to `/_review/`, takes a pinned note (`@1 @2`) through the UI, `design-feedback` pulls that note into the slice's `feedback.md`, and the member removes it cleanly; on version 1 a visitor sees no Remove and the member removes one note (pin 1 stays: the other note mentions it); a visitor on the round's link, now off, gets the host's 403. On each, at 1440: the bar (one row, 45 px), the page's states as one dropdown (its menu lists them, the one on screen current), the third state picked from the menu (the framed page moves to `?state=<key>`, the frame's address too, and the control names it: `States of <page>: <state>, 3 of <n>`, `3 / <n>`), the drawer (the round's pages in review order, the open one marked; the second page opened, the mark follows), a click on a link to a page the build does not draw (`Not in this design`, the same words in both builds), to a manifest page outside the round (`Not in this round`), and off the host (`Outside the design`), the framed page staying where it was; at 390 the bar (two rows, no sideways scroll) and the drawer; Hide and its tab; a top-level visit to the first page lands framed. No console error, and no second state control (the framed page's widget is `display: none`). A round that names none of a page's states keeps its menu one list; on the round that names three of Feedback's (a visitor by its share link), the menu lists "This round" (Resolved, Filed, No feedback yet, numbered 1-3, the frame opened on Resolved) then "Not in this round" (the other 12, numbered 4-15); the count is `1 / 3` with Previous off, Next twice reaches `3 / 3` with Next off, and a pick of the second section's first row moves the framed page and the frame's address to its `?state=`, the count's place says `Not in this round` and Previous is off. The state switch (`design-review.switch.js`, a visitor by share link): on the round's first page each step on from the first state to the last and a pick of the first from the menu moves the framed page in place, through its own hidden widget: no `load` on the frame, no document request, the same framed document (a tag set on its window stays), `data-design-current` straight from the old state to the new one (sampled each animation frame), the frame's address, the framed page's `?state=` and its `data-design-current` agreeing, one history step, the widget's list closed again, the focus on the bar's control; then two clicks on step on 25 ms apart (on `push` the second move starts while the first waits; elsewhere they may run one after the other) add two history steps with no load, and Back and Forward twice land in place; three picks, a page switch to the page with the most states (one load) and one pick there add five history steps, and Back and Forward five times each land where the address says (in place within a page, one load across the switch); the same on `nextpush` and on `push`, whose widgets push (`push`'s 80 ms after the click; a pick still adds the one history step); on the bare build (a widget with no buttons) a pick reloads the page to `?state=second` within the switch's 1 s limit. Last, what changed alone (`design-review.changed.js`): a third version published with `--changed-page` / `--changed-state` and no `--page` keeps the round and takes the changed page outside it; the frame lands on the first change with `Changed` on, `Next change` goes to the other page, `All` lists the round's three pages, a page with no change is `All` in the bar and the sheet, `Changed` goes on to the next change, and stepping onto a change from an unchanged state stays `All`. Then the page's width (`design-review.widths.js`): a fourth version published from the checkout's committed `web/design` and signed with `design-sign`, and a fifth; in a window that stays 1440 wide the member, then a visitor by the fifth's share link, reads `Signed` on version 4 alone in the version menu (the visitor's read holds no `signed_at`), lays the page out at the tablet's width (768) and the phone's (375) with no history entry added, and at the phone's goes over the next state, another page, Back, Forward, a reload and another version on its own host; the member pins the page's heading there and sends the note, and the pin's box stands on the heading at the phone's, the tablet's and the desktop's width; the desktop choice gives the page the whole window and takes `width` out of the address; an address with a width the frame does not know opens on the desktop choice. Last, each state of the menu and each page of the sheet is opened: the number beside it is the one the bar then shows. Last, a screen's link clicked on another site (`design-review.link.js`): a build whose page is `/주문/`, its states `usual`, `q&a`, `100% a#b=c` and `빈 목록`, each link written by the command in `design-cowork/reference/publish.md` and held by a page at the API's own address; a frame of it there gets a 403, the click a page in the sign-in card's look, `Open this design build?` over one `Open the build`, that does not move on by itself, and the press there lands the member in the review frame on that page and state, and a signed-out person on the sign-in page, whose `next` is the same address.

```bash drive
REPO=$(cd "$(dirname "$RUN")/../../.." && pwd)
GUEST="$SESSION-guest"
fail() { echo "FAIL $*"; exit 1; }
"$RUN" signin
# The checkout and the builds live in a scratch folder (deleted when the block ends), never under $EV: an evidence
# folder inside another repository's tree would refuse the checkout's `sikstack init`.
SCR=$(mktemp -d "${TMPDIR:-/tmp}/sikstack-verify-review.XXXXXX")
trap 'rm -rf "$SCR"' EXIT
# Its own project each run: the versions' phase and slice live in the project's workspace, which a second run would find.
eval "$("$RUN" workspace "$SCR/ws" --project "review-$(date +%Y%m%d-%H%M%S)")"
[ -n "${WS:-}" ] || fail "run.sh workspace made no checkout (see $EV/run.log)"
sk() { (cd "$WS" && env -u SIKSTACK_ROOT XDG_CONFIG_HOME="$XDG" SIKSTACK_NO_OFFER=1 "$SK" "$@"); }
mkdir -p "$SCR/web"
rsync -a --exclude node_modules --exclude .next --exclude design/out --exclude design/data/local --exclude review/out "$REPO/web/" "$SCR/web/"
cp -cR "$REPO/web/node_modules" "$SCR/web/node_modules" 2>/dev/null || cp -R "$REPO/web/node_modules" "$SCR/web/node_modules"
(cd "$SCR/web" && node design/scripts/build.mjs) >>"$EV/design-build.log" 2>&1
mkdir -p "$SCR/plat" && mv "$SCR/web/design/out" "$SCR/plat/out"
# The same build again with its state widget picking by `router.push` (Next commits a push through the window's
# `history.pushState`), as another product's widget may.
python3 -c 'import pathlib,sys; p=pathlib.Path(sys.argv[1]); s=p.read_text(); a="router.replace(q ?"; sys.exit("no router.replace in states.tsx") if a not in s else p.write_text(s.replace(a, "router.push(q ?"))' \
  "$SCR/web/design/lib/states.tsx" || fail "the pushing variant of the build could not be made"
(cd "$SCR/web" && node design/scripts/build.mjs) >>"$EV/design-build.log" 2>&1
mkdir -p "$SCR/nextpush" && mv "$SCR/web/design/out" "$SCR/nextpush/out"
python3 - "$SCR" "$(git -C "$REPO" rev-parse HEAD)" <<'PY'
import json, pathlib, sys
scr, commit = pathlib.Path(sys.argv[1]), sys.argv[2]
for name in ("plat", "nextpush"):
    m = json.loads((scr / f"{name}/out/manifest.json").read_text())
    m["source"] = {"repo": "platform" if name == "plat" else name, "commit": commit, "branch": "verify", "dirty": True}
    (scr / f"{name}/out/manifest.json").write_text(json.dumps(m))
# A build whose widget is plain script: on "/" a pick pushes the address (`history.pushState`) 80 ms after the click
# (more than the switch's 16 ms tick, as a push that waits on a fetch), on "/replace/" it replaces it after 5 ms; the
# page draws its state again on popstate.
push = scr / "push/out"
(push / "replace").mkdir(parents=True)
keys = ["first", "second", "third", "fourth"]
(push / "widget.js").write_text("""(function () {
  var push = document.documentElement.getAttribute("data-mode") === "push", keys = %s, open = false;
  var root = document.querySelector("[data-design-states]"), pill = root.firstElementChild;
  function current() { var k = new URLSearchParams(location.search).get("state"); return keys.indexOf(k) >= 0 ? k : keys[0]; }
  function draw() {
    var k = current();
    root.setAttribute("data-design-current", k);
    document.querySelector("h1").textContent = document.title + ": " + k;
    pill.setAttribute("aria-expanded", String(open));
    root.querySelectorAll("[data-design-state]").forEach(function (b) { b.remove(); });
    if (open) keys.forEach(function (key) {
      var b = document.createElement("button");
      b.setAttribute("data-design-state", key);
      b.setAttribute("aria-pressed", String(key === k));
      b.textContent = key;
      b.addEventListener("click", function () {
        var url = location.pathname + "?state=" + key;
        setTimeout(function () { history[push ? "pushState" : "replaceState"](null, "", url); draw(); }, push ? 80 : 5);
      });
      root.appendChild(b);
    });
  }
  pill.addEventListener("click", function () { open = !open; draw(); });
  window.addEventListener("popstate", draw);
  draw();
})();
""" % json.dumps(keys))
for path, title, mode in (("index.html", "Push", "push"), ("replace/index.html", "Replace", "replace")):
    (push / path).write_text(f"<!doctype html><html data-mode='{mode}'><head><meta charset='utf-8'><link rel='icon' href='data:,'><title>{title}</title></head><body><main><h1>{title}</h1></main><div data-design-states><button type='button'>States</button></div><script src='/widget.js'></script></body></html>")
(push / "404.html").write_text("<!doctype html><title>Not found</title><h1>404</h1>")
states = [{"order": n, "key": k, "label": k.title()} for n, k in enumerate(keys, 1)]
(push / "manifest.json").write_text(json.dumps({
    "$design": "sikstack-design-build",
    "source": {"repo": "push", "commit": commit, "branch": "verify", "dirty": True},
    "recording": {"file": "design/data/sample/recording.json", "name": "sample"},
    "pages": [
        {"order": 1, "name": "Push", "route": "/", "entry": "/", "states": states},
        {"order": 2, "name": "Replace", "route": "/replace", "entry": "/replace/", "states": states},
    ],
}))
bare = scr / "bare/out"
(bare / "notes").mkdir(parents=True)
nav = '<nav><a href="/">Home</a> <a href="/notes/">Notes</a> <a href="/library/">Library</a> <a href="https://example.com/elsewhere">Elsewhere</a></nav>'
widget = "<div data-design-states>In-page state pill</div>"
for path, title in (("index.html", "home"), ("notes/index.html", "notes")):
    (bare / path).write_text(f"<!doctype html><html><head><meta charset='utf-8'><link rel='icon' href='data:,'><title>Bare {title}</title></head><body>{nav}<h1>Bare build: {title}</h1>{widget}</body></html>")
(bare / "404.html").write_text("<!doctype html><title>Not found</title><h1>404</h1>")
(bare / "manifest.json").write_text(json.dumps({
    "$design": "sikstack-design-build",
    "source": {"repo": "bare", "commit": commit, "branch": "verify", "dirty": True},
    "recording": {"file": "design/data/sample/recording.json", "name": "sample"},
    "pages": [
        {"order": 1, "name": "Home", "route": "/", "entry": "/", "states": [{"order": 1, "key": "first", "label": "First"}, {"order": 2, "key": "second", "label": "Second"}]},
        {"order": 2, "name": "Notes", "route": "/notes", "entry": "/notes/"},
    ],
}))
priv = scr / "priv/out"
priv.mkdir(parents=True)
(priv / "index.html").write_text(
    "<!doctype html><html><head><meta charset='utf-8'><link rel='icon' href='data:,'><title>Private</title></head>"
    "<body><main><h1>Private round</h1><p>Only org members see this.</p></main></body></html>"
)
(priv / "404.html").write_text("<!doctype html><title>Not found</title><h1>404</h1>")
(priv / "manifest.json").write_text(json.dumps({
    "$design": "sikstack-design-build",
    "source": {"repo": "priv", "commit": commit, "branch": "verify", "dirty": True},
    "recording": {"file": "design/data/local/acme.json", "name": "acme"},
    "pages": [{"order": 1, "name": "Home", "route": "/", "entry": "/"}],
}))
PY
published() { sed -n 's/^published=\([a-z0-9]*\) .*/\1/p'; }
P=$(sk design-publish --folder "$SCR/plat" --page /feedback --page '/projects/[projectId]/workspace' --page '/projects/[projectId]/design' | tee -a "$EV/publish.log" | published)
B=$(sk design-publish --folder "$SCR/bare" | tee -a "$EV/publish.log" | published)
N=$(sk design-publish --folder "$SCR/nextpush" --page /feedback --page '/projects/[projectId]/workspace' | tee -a "$EV/publish.log" | published)
S=$(sk design-publish --folder "$SCR/push" | tee -a "$EV/publish.log" | published)
# The round again, naming three of its Feedback page's 15 states (`--state` after its `--page`), in an order of its own.
RS=$(sk design-publish --folder "$SCR/plat" --page /feedback --state resolved --state filed --state none \
  --page '/projects/[projectId]/workspace' | tee -a "$EV/publish.log" | published)
[ -n "$P" ] && [ -n "$B" ] && [ -n "$N" ] && [ -n "$S" ] && [ -n "$RS" ] || fail "a publish failed (see $EV/publish.log)"
share() { "$RUN" api POST "/app/projects/$PROJECT/design/builds/$1/share" '{"on": true}' | sed 1d \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["build"]["share"]["url"])'; }
PSHARE=$(share "$P"); BSHARE=$(share "$B"); NSHARE=$(share "$N"); SSHARE=$(share "$S"); RSSHARE=$(share "$RS")
walk() { # session start name: the walk's JSON into $EV/review-<name>.json
  python3 -c 'import sys; s=open(sys.argv[1]).read().replace("__START__", sys.argv[2]).replace("__SHOTS__", sys.argv[3]).replace("__NAME__", sys.argv[4]); open(sys.argv[5], "w").write(s)' \
    "$(dirname "$RUN")/features/design-review.walk.js" "$2" "$EV" "review-$3" "$EV/review-$3.js"
  playwright-cli -s="$1" --raw run-code --filename="$EV/review-$3.js" \
    | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-$3.json"
}
walk "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$P&path=%2Ffeedback%2F" member-plat
playwright-cli -s="$GUEST" open about:blank >/dev/null 2>&1
walk "$GUEST" "$PSHARE" guest-plat
walk "$GUEST" "$BSHARE" guest-bare
walk "$GUEST" "$RSSHARE" guest-round-states
python3 - "$EV" <<'PY' || fail "the walk fell short (see $EV/review-*.json)"
import json, sys
ev = sys.argv[1]
bad = []
def check(name, first, round_, kinds):
    d = json.load(open(f"{ev}/review-{name}.json"))
    steps = {s["step"]: s for s in d["steps"]}
    landed = steps["landed"]
    if not d["landed"].endswith(f"/_review/?page={first}"): bad.append(f"{name}: landed {d['landed']}")
    if landed["bar"] != 45: bad.append(f"{name}: the bar is {landed['bar']} px at 1440")
    for s in d["steps"]:
        if s.get("widgets") and any(w != "none" for w in s["widgets"]): bad.append(f"{name}: a state widget shows at {s['step']}")
    if "states menu" in steps:
        menu = steps["states menu"]
        if not menu["rows"] or menu["current"] not in menu["rows"]: bad.append(f"{name}: the states menu marks no current state")
        # A round that names none of the page's states keeps the one list.
        if menu["parts"]: bad.append(f"{name}: the states menu is in sections: {[p['title'] for p in menu['parts']]}")
        if len(menu["rows"]) > 2:
            s3, n = steps.get("state 3"), len(menu["rows"])
            if not s3 or "state=" not in s3["src"] or "state=" not in s3["url"] or not (s3["states"] or "").endswith(f": {menu['rows'][2]}, 3 of {n}") or s3["count"] != f"3 / {n}":
                bad.append(f"{name}: the pick did not move the page: {s3 and (s3['states'], s3['count'], s3['url'])}")
    drawer, after = steps["drawer"], steps["drawer after move"]
    want_heading = (d["read"].get("title") or "").strip() or ("This round" if round_ else "Pages")
    if drawer["heading"] != want_heading: bad.append(f"{name}: drawer heading {drawer['heading']}")
    if [p["current"] for p in drawer["pages"]][0] != "page" or [p["current"] for p in after["pages"]][1] != "page":
        bad.append(f"{name}: the drawer's mark did not follow")
    for kind, word in kinds.items():
        s = steps.get(f"click {kind}")
        if not s or not s["stays"] or not (s["notice"] or "").startswith(word): bad.append(f"{name}: click {kind}: {s and s['notice']}")
    if steps["390"]["bar"] not in (66, 110): bad.append(f"{name}: the bar at 390 is {steps['390']['bar']} px")
    if steps["390"]["sideways"]: bad.append(f"{name}: the bar scrolls sideways at 390")
    if steps["hidden"]["bar"]: bad.append(f"{name}: Hide left the bar")
    if "/_review/?page=" not in steps["top-level visit"]["url"]: bad.append(f"{name}: a top-level visit was not framed")
    if d["errors"]: bad.append(f"{name}: errors {d['errors']}")
    print(f"ok   {name}: landed {d['landed']}, drawer {[p['name'] for p in drawer['pages']]}, notices {[steps[f'click {k}']['notice'] for k in kinds]}")
check("member-plat", "%2Ffeedback%2F", True, {"lacks": "Not in this design", "round": "Not in this round"})
check("guest-plat", "%2Ffeedback%2F", True, {"lacks": "Not in this design", "round": "Not in this round"})
check("guest-bare", "%2F", False, {"lacks": "Not in this design", "out": "Outside the design"})
# The round that names its states: two sections, the round's first, numbered in its order, then the page's others,
# numbered on from there; the count and the steps are the round's; a pick from the second section moves the page and the address.
d = json.load(open(f"{ev}/review-guest-round-states.json"))
steps = {s["step"]: s for s in d["steps"]}
menu, first, last, out = (steps.get(k) for k in ("states menu", "round first", "round last", "round out"))
if not menu or [p["title"] for p in menu["parts"]] != ["This round", "Not in this round"]:
    bad.append(f"round-states: the sections {menu and [p['title'] for p in menu['parts']]}")
else:
    rnd, rest = menu["parts"]
    if rnd["rows"] != ["Resolved", "Filed", "No feedback yet"] or rnd["numbers"] != ["1", "2", "3"]: bad.append(f"round-states: the round's rows {rnd}")
    if len(rest["rows"]) != 12 or rest["numbers"] != [str(n) for n in range(4, 16)]: bad.append(f"round-states: the others {rest}")
    if menu["current"] != rnd["rows"][0]: bad.append(f"round-states: opened on {menu['current']}, not the round's first")
    if not first or first["count"] != "1 / 3" or first["previousOff"] != "true" or first["nextOff"] != "false":
        bad.append(f"round-states: the first {first and (first['count'], first['previousOff'], first['nextOff'])}")
    if not last or last["count"] != "3 / 3" or last["nextOff"] != "true" or not (last["states"] or "").endswith(f": {rnd['rows'][2]}, 3 of 3"):
        bad.append(f"round-states: the last {last and (last['count'], last['nextOff'], last['states'])}")
    if not out or out["count"] != "Not in this round" or not (out["states"] or "").endswith(f": {out['picked']}, not in this round") \
            or "state=" not in out["src"] or "state=" not in out["url"] or out["previousOff"] != "true":
        bad.append(f"round-states: the pick outside {out and (out['count'], out['states'], out['url'], out['src'])}")
    if d["errors"]: bad.append(f"round-states: errors {d['errors']}")
    print(f"ok   guest-round-states: {rnd['rows']} then {len(rest['rows'])} others; {last['count']} at the round's last; {out['picked']}: {out['count']} at {out['url']}")
if bad:
    print("\n".join(bad)); sys.exit(1)
PY
# The state switch in place: a visitor on the round steps through its first page's states and picks one far, then
# picks three, switches page and picks once, then goes Back and Forward five times; the same on the round's variant
# whose widget picks by `router.push`, and on the script build (a widget that pushes, then one that replaces); on the
# bare build (a widget with no buttons) a pick reloads the page instead, at once.
switch() { # session start name: the switch walk's JSON into $EV/review-switch-<name>.json
  python3 -c 'import sys; s=open(sys.argv[1]).read().replace("__START__", sys.argv[2]).replace("__SHOTS__", sys.argv[3]).replace("__NAME__", sys.argv[4]); open(sys.argv[5], "w").write(s)' \
    "$(dirname "$RUN")/features/design-review.switch.js" "$2" "$EV" "review-switch-$3" "$EV/review-switch-$3.js"
  playwright-cli -s="$1" --raw run-code --filename="$EV/review-switch-$3.js" \
    | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-switch-$3.json"
}
switch "$GUEST" "$PSHARE" plat
switch "$GUEST" "$NSHARE" nextpush
switch "$GUEST" "$SSHARE" push
switch "$GUEST" "$BSHARE" bare
python3 - "$EV" <<'PY' || fail "the state switch fell short (see $EV/review-switch-*.json)"
import json, sys
from urllib.parse import parse_qs, urlsplit
ev = sys.argv[1]
bad = []
def load(name):
    d = json.load(open(f"{ev}/review-switch-{name}.json"))
    if d["errors"]: bad.append(f"{name}: errors {d['errors']}")
    return d
def at(url):
    q = parse_qs(urlsplit(url).query)
    return q.get("page", [None])[0], q.get("state", [None])[0]
def framed(m): return parse_qs(urlsplit(m["framedAt"]).query).get("state", [None])[0]
def in_place(name, m, focus):
    page, state = at(m["url"])
    why = []
    if m["loadsAdded"] or m["docRequests"] or m["tag"] != "kept" or not m["watched"]: why.append(f"reloaded: loads +{m['loadsAdded']} {m['docRequests']} tag={m['tag']}")
    if not (state == framed(m) == m["current"]): why.append(f"disagree: {state} {framed(m)} {m['current']}")
    # A widget that moves into or out of a page's modal dialog is re-placed: for a moment no mark (None), never a state.
    if [v for v in m["seen"] if v is not None] != [m["from"], m["current"]]: why.append(f"drew {m['seen']}")
    if m["lengthAdded"] != 1: why.append(f"history +{m['lengthAdded']}")
    if m["listOpen"] or any(w != "none" for w in m["widgets"]): why.append(f"widget open={m['listOpen']} {m['widgets']}")
    if m["focusInFrame"] or focus not in (m["focus"] or ""): why.append(f"focus {m['focus']}")
    if why: bad.append(f"{name} {m['move']}: " + "; ".join(why))
def walked(name, least):
    p = load(name)
    steps = [m for m in p["moves"] if m["move"].startswith("step")]
    if len(steps) < least: bad.append(f"{name}: {len(steps)} steps on the first page")
    for m in p["moves"]: in_place(name, m, "rf-pick-step" if m["move"].startswith("step") else "rf-pick-btn")
    # The double step: two clicks 25 ms apart (overlapping on push's 80 ms widget), two history steps, no load; Back and Forward twice in place.
    d = p.get("double") or []
    if len(d) != 5: bad.append(f"{name}: double step walk {[m['move'] for m in d]}")
    for m, added in zip(d, (2, 0, 0, 0, 0)):
        if m["lengthAdded"] != added or m["loadsAdded"] or m["docRequests"] or m["tag"] != "kept" or not (at(m["url"])[1] == framed(m) == m["current"]):
            bad.append(f"{name} {m['move']}: history +{m['lengthAdded']}, loads +{m['loadsAdded']} {m['docRequests']}, at {m['url']}, framed {m['framedAt']} drawing {m['current']}")
    h, a = {m["move"]: m for m in p["history"]}, p.get("addresses", [])
    if len(a) != 6:
        bad.append(f"{name}: history walk addresses {a}")
        return len(steps), None
    for n in ("pick 2", "pick 3", "pick 4", "pick 3 there"): in_place(name, h[n], "rf-pick-btn")
    switched = next(m for m in p["history"] if m["move"].startswith("page "))
    if switched["loadsAdded"] != 1 or switched["lengthAdded"] != 1: bad.append(f"{name} page switch: loads +{switched['loadsAdded']} history +{switched['lengthAdded']}")
    for i in range(1, 6):
        for kind, frm, to in (("back", 6 - i, 5 - i), ("forward", i - 1, i)):
            m = h[f"{kind} {i}"]
            crosses = at(a[frm])[0] != at(a[to])[0]
            if m["url"] != a[to] or m["lengthAdded"] or m["loadsAdded"] != (1 if crosses else 0) or not (at(m["url"])[1] == framed(m) == m["current"]):
                bad.append(f"{name} {kind} {i}: at {m['url']} (want {a[to]}), loads +{m['loadsAdded']}, framed {m['framedAt']} drawing {m['current']}")
    return len(steps), sum(m["lengthAdded"] for m in p["history"][:5])
n_steps, added = walked("plat", 10)
walked("nextpush", 10)
walked("push", 3)
b = load("bare")
first = b["moves"][0] if b["moves"] else None
if not first or at(first["url"])[1] != "second" or framed(first) != "second" or first["loadsAdded"] != 1 or first["ms"] > 1000:
    bad.append(f"bare: {first and (first['url'], first['framedAt'], first['loadsAdded'], first['ms'])}")
if bad:
    print("\n".join(bad)); sys.exit(1)
print(f"ok   switch: {n_steps} steps and a far pick in place (0 loads, 0 document requests, one document, no first state between), a double step +2 with Back and Forward x2 in place, history +{added} for 5 moves, Back and Forward x5 agreeing; the same where the widget picks by router.push and by history.pushState or replaceState; bare build reloaded to ?state=second in {first['ms']} ms")
PY
# Pins travel with their note: on a fresh round a member and a visitor each pin two elements through the frame's own
# controls at once (both frames guess @1 and @2, and the host holds no pin while they write), then send in turn; the
# host numbers each note's pins at Send, and the reload shows the build's numbers (the visitor's note says @3 @4).
R=$(sk design-publish --folder "$SCR/plat" --page /feedback --page '/projects/[projectId]/workspace' | tee -a "$EV/publish.log" | published)
[ -n "$R" ] || fail "the pins round's publish failed (see $EV/publish.log)"
RSHARE=$(share "$R")
pins() { # session start name mode pick: the pins walk's JSON into $EV/review-pins-<name>-<mode>.json
  python3 -c 'import sys; s=open(sys.argv[1]).read().replace("__START__", sys.argv[2]).replace("__SHOTS__", sys.argv[3]).replace("__NAME__", sys.argv[4]).replace("__MODE__", sys.argv[5]).replace("__PICK__", sys.argv[6]); open(sys.argv[7], "w").write(s)' \
    "$(dirname "$RUN")/features/design-review.pins.js" "$2" "$EV" "review-pins-$3" "$4" "$5" "$EV/review-pins-$3-$4.js"
  playwright-cli -s="$1" --raw run-code --filename="$EV/review-pins-$3-$4.js" \
    | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-pins-$3-$4.json"
}
PINNER="$SESSION-pins"
playwright-cli -s="$PINNER" open about:blank >/dev/null 2>&1
pins "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$R&path=%2Ffeedback%2F" member draft "[0, 1]"
pins "$PINNER" "$RSHARE" guest draft "[2, 3]"
pins "$SESSION" "" member send "[]"
pins "$PINNER" "" guest send "[]"
playwright-cli -s="$PINNER" close >/dev/null 2>&1 || true
python3 - "$EV" <<'PY' || fail "the pins walk fell short (see $EV/review-pins-*.json)"
import json, sys
ev = sys.argv[1]
bad = []
def step(name, mode):
    d = json.load(open(f"{ev}/review-pins-{name}-{mode}.json"))
    if d["errors"]: bad.append(f"{name} {mode}: errors {d['errors']}")
    return {s["step"]: s for s in d["steps"]}
md, gd = step("member", "draft")["draft"], step("guest", "draft")["draft"]
for who, d in (("member", md), ("guest", gd)):
    if d["drafts"] != [1, 2] or not (d["text"] or "").startswith("@1 @2 these two") or d["host"]["pins"] != []:
        bad.append(f"{who} draft: drafts={d['drafts']} text={d['text']!r} host pins={d['host']['pins']}")
ms, gs = step("member", "send"), step("guest", "send")
m, g = ms["reloaded"], gs["reloaded"]
if ms["sent"]["problem"] or gs["sent"]["problem"]: bad.append(f"send refused: {ms['sent']['problem']} / {gs['sent']['problem']}")
if [n.split(" these")[0] for n in g["host"]["notes"]] != ["@1 @2", "@3 @4"]: bad.append(f"notes: {g['host']['notes']}")
if [n for n, _css in g["host"]["pins"]] != [1, 2, 3, 4] or [n for n, _css in m["host"]["pins"]] != [1, 2]:
    bad.append(f"pins: member saw {m['host']['pins']}, then {g['host']['pins']}")
if sorted(g["pins"]) != [1, 2, 3, 4] or g["drafts"] or g["text"] != "": bad.append(f"guest reloaded: pins={g['pins']} drafts={g['drafts']} text={g['text']!r}")
if bad:
    print("\n".join(bad)); sys.exit(1)
print(f"ok   pins: member and visitor drafted {md['drafts']} and {gd['drafts']} at once (host held {md['host']['pins']}), sent: {g['host']['notes']}, pins {[n for n, _c in g['host']['pins']]}")
PY
# The draft's guards, on a fresh round (its pins count from 1): an element too deep for a pin's path is refused at the
# click (the note never fails whole at Send), and a reread that moves the draft's @9 to @10 moves the caret with it, so
# the next pin's mention lands after the moved one and Send stores `@10 @11`.
G=$(sk design-publish --folder "$SCR/plat" --page /feedback --page '/projects/[projectId]/workspace' | tee -a "$EV/publish.log" | published)
[ -n "$G" ] || fail "the guards round's publish failed (see $EV/publish.log)"
share "$G" >/dev/null
pins "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$G&path=%2Ffeedback%2F" member guard "[0, 1]"
python3 - "$EV" <<'PY' || fail "the draft's guards fell short (see $EV/review-pins-member-guard.json)"
import json, sys
ev = sys.argv[1]
d = json.load(open(f"{ev}/review-pins-member-guard.json"))
s = {x["step"]: x for x in d["steps"]}
bad = [f"errors {d['errors']}"] if d["errors"] else []
deep, c = s["deep"], s["caret"]
if deep["problem"] != "This element sits too deep in the page to pin. Pin the block around it." or deep["drafts"] or deep["text"] or deep["host"] != deep["before"]:
    bad.append(f"deep: problem={deep['problem']!r} drafts={deep['drafts']} text={deep['text']!r} host {deep['before']['pins']} -> {deep['host']['pins']}")
if c.get("failed"): print(f"caret walk stopped: {c['failed']} at {c['at']}"); sys.exit(1)
if c["seed"].get("status") != 201 or c["theirs"]["status"] != 201: bad.append(f"seed {c['seed']} theirs {c['theirs']}")
if c["drafted"]["text"] != "@9 too big" or c["drafted"]["drafts"] != [9]: bad.append(f"drafted: {c['drafted']}")
if c["moved"]["text"] != "@10 too big" or c["moved"]["drafts"] != [10]: bad.append(f"moved: {c['moved']}")
if c["placed"]["text"] != "@10 @11 too big" or c["placed"]["drafts"] != [10, 11]: bad.append(f"placed: {c['placed']}")
if c["sent"]["problem"] or c["host"]["notes"][-1] != "@10 @11 too big": bad.append(f"sent: {c['sent']['problem']} {c['host']['notes'][-1:]}")
if bad:
    print("\n".join(bad)); sys.exit(1)
print(f"ok   draft guards: deep pin refused ({deep['problem']!r}), {c['drafted']['text']!r} -> {c['moved']['text']!r} -> {c['placed']['text']!r}, sent {c['host']['notes'][-1]!r}")
PY
# Versions (and the stop's pull): two publishes of one round from a slice; notes on the first; the member's walk.
sk phase new --phase P1 --name "Review versions" --objective "two versions of one round" >>"$EV/publish.log" 2>&1
sk slice new --phase P1 --slice P1.S1 --name "design" --kind co-work >>"$EV/publish.log" 2>&1
ROUND=(--page /feedback --page '/projects/[projectId]/workspace')
V1=$(sk design-publish --folder "$SCR/plat" "${ROUND[@]}" --slice P1.S1 | tee -a "$EV/publish.log" | published)
[ -n "$V1" ] || fail "the first version's publish failed (see $EV/publish.log)"
V1SHARE=$(share "$V1")
note() { # session start text name: one pin (a visitor's) or none, then one note, through the frame's host
  python3 -c 'import json,sys; open(sys.argv[1], "w").write(open(sys.argv[2]).read().replace("__START__", sys.argv[3]).replace("__TEXT__", json.dumps(sys.argv[4])).replace("__PIN__", sys.argv[5]))' \
    "$EV/review-note-$4.js" /dev/stdin "$2" "$3" "$5" <<'JS'
async page => {
  await page.goto("__START__");
  await page.waitForSelector(".rf-bar", { timeout: 20000 });
  return JSON.stringify(await page.evaluate(async ({ text, pin }) => {
    const send = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const read = await (await fetch("/_review/api/build")).json();
    const state = read.pages.find((p) => p.entry === "/feedback/")?.states?.[0]?.key ?? null;
    // A pin travels with its note: the draft's @1 is the frame's guess, and the host answers the build's number.
    const body = { text: text.replace("@N", "@1"), name: "Mina Park" };
    if (pin) body.pins = [{ n: 1, entry: "/feedback/", state, anchor: { css: "main h1", text: "Feedback" } }];
    const res = await send("/_review/api/notes", body);
    const got = await res.json();
    return { pin: pin ? got.pins?.[0]?.n : 1, status: res.status, text: got.note?.text ?? null };
  }, { text: __TEXT__, pin: __PIN__ }));
}
JS
  playwright-cli -s="$1" --raw run-code --filename="$EV/review-note-$4.js" \
    | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-note-$4.json"
}
note "$GUEST" "$V1SHARE" "@N 이건 별로고, 나머지는 그대로 괜찮네요." guest true
note "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$V1&path=%2Ffeedback%2F" "@N keep this heading as it is" member false
python3 -c 'import json,sys; [sys.exit(f"{f}: {d}") for f in sys.argv[1:] for d in [json.load(open(f))] if d.get("status") != 201 or d.get("pin") != 1]' \
  "$EV/review-note-guest.json" "$EV/review-note-member.json" || fail "the notes on version 1 were not sent"
# The revise pass's publish: the next version of the slice's last build. Version 1 takes no new notes from here on.
V2=$(sk design-publish --folder "$SCR/plat" "${ROUND[@]}" --slice P1.S1 | tee -a "$EV/publish.log" | published)
[ -n "$V2" ] && grep -q "^revises=$V1 slice=P1.S1 publishes=2 " "$EV/publish.log" \
  || fail "the second version's publish failed (see $EV/publish.log)"
python3 -c 'import sys; s=open(sys.argv[1]).read().replace("__START__", sys.argv[2]).replace("__SHOTS__", sys.argv[3]).replace("__NAME__", "review-versions"); open(sys.argv[4], "w").write(s)' \
  "$(dirname "$RUN")/features/design-review.versions.js" "$WEB/api/design/open?project=$PROJECT&build=$V2&path=%2Ffeedback%2F" "$EV" "$EV/review-versions.js"
playwright-cli -s="$SESSION" --raw run-code --filename="$EV/review-versions.js" \
  | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-versions.json"
sk design-feedback "$V1" >"$EV/design-feedback.log" 2>&1 || fail "design-feedback failed (see $EV/design-feedback.log)"
cp "$WS/.sikstack/works/phases/active/P1/slices/P1.S1/feedback.md" "$EV/feedback.md"
python3 - "$EV" <<'PY' || fail "the versions walk fell short (see $EV/review-versions.json, $EV/feedback.md)"
import json, sys
ev = sys.argv[1]
d = json.load(open(f"{ev}/review-versions.json"))
steps = {s["step"]: s for s in d["steps"]}
new, menu, old, back = steps["newest"], steps["menu"]["rows"], steps["earlier"], steps["back"]
fb = open(f"{ev}/feedback.md", encoding="utf-8").read()
bad = []
if new["version"] != "Versions: version 2 of 2" or new["earlier"]: bad.append(f"newest: {new['version']} earlier={new['earlier']}")
if [r["name"].split()[1] for r in menu] != ["2", "1"] or menu[1]["notes"] != "2 notes" or menu[0]["current"] != "true":
    bad.append(f"menu: {menu}")
if old["host"] == new["host"] or not old["url"].startswith("/_review/?page=%2Ffeedback%2F"): bad.append(f"earlier at {old['host']}{old['url']}")
if old["version"] != "Versions: version 1 of 2" or not old["earlier"]: bad.append(f"earlier: {old['version']} earlier={old['earlier']}")
if len(old["notes"]) != 2 or not old["closed"] or old["compose"] or old["removes"] != 2 or "Version 1 takes no new notes." not in (old["foot"] or ""):
    bad.append(f"earlier's Feedback: {old['notes']} closed={old['closed']} compose={old['compose']} removes={old['removes']} foot={old['foot']}")
if back["host"] != new["host"] or back["version"] != "Versions: version 2 of 2": bad.append(f"back: {back['host']} {back['version']}")
if d["errors"]: bad.append(f"errors {d['errors']}")
if "### Decisions for the operator" not in fb or "Mina Park (Guest)" not in fb or "> @1 이건 별로고, 나머지는 그대로 괜찮네요." not in fb \
        or "> @1 keep this heading as it is" not in fb:
    bad.append("feedback.md lacks the batch")
if bad:
    print("\n".join(bad)); sys.exit(1)
print(f"ok   versions: {new['version']} -> {old['version']} at {old['host']} ({len(old['notes'])} notes, read only) -> {back['version']}; feedback.md: {open(f'{ev}/design-feedback.log').read().strip()}")
PY
# Unshared, private, and removals walks: the round build with a visitor's note on pin 1 and a member's on pin 2, then
# its sharing and the bare build's turned off; member writes on unshared builds (with and without prior notes) and on a
# private-recording build (+ design-feedback pull); earlier version 1 stays read only (member removal kept); visitor
# refused once sharing is off.
note "$GUEST" "$PSHARE" "@N pinned by the visitor, on the round" round-guest true
note "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$P&path=%2Ffeedback%2F" "@N pinned by the member, on the round" round-member true
python3 -c 'import json,sys; [sys.exit(f"{f}: {d}") for f, n in zip(sys.argv[1:], (1, 2)) for d in [json.load(open(f))] if d.get("status") != 201 or d.get("pin") != n]' \
  "$EV/review-note-round-guest.json" "$EV/review-note-round-member.json" || fail "the notes on the round were not sent"
"$RUN" api POST "/app/projects/$PROJECT/design/builds/$P/share" '{"on": false}' >>"$EV/publish.log"
"$RUN" api POST "/app/projects/$PROJECT/design/builds/$B/share" '{"on": false}' >>"$EV/publish.log"
removal() { # session start name words: the removals walk (removing the note with `words`, if any) into $EV/review-<name>.json
  python3 -c 'import json,sys; s=open(sys.argv[1]).read().replace("__START__", sys.argv[2]).replace("__SHOTS__", sys.argv[3]).replace("__NAME__", sys.argv[4]).replace("__REMOVE__", json.dumps(sys.argv[5])); open(sys.argv[6], "w").write(s)' \
    "$(dirname "$RUN")/features/design-review.remove.js" "$2" "$EV" "review-$3" "$4" "$EV/review-$3.js"
  playwright-cli -s="$1" --raw run-code --filename="$EV/review-$3.js" \
    | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-$3.json"
}
removal "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$P&path=%2Ffeedback%2F" unshared-member "pinned by the visitor"
pins "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$P&path=%2Ffeedback%2F" unshared-member draft "[0, 1]"
pins "$SESSION" "" unshared-member send "[]"
removal "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$B&path=%2F" unshared-empty ""
pins "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$V2&path=%2Ffeedback%2F" unshared-empty draft "[0, 1]"
pins "$SESSION" "" unshared-empty send "[]"
PR=$(sk design-publish --folder "$SCR/priv" | tee -a "$EV/publish.log" | published)
[ -n "$PR" ] || fail "the private build's publish failed (see $EV/publish.log)"
PR_SHARE_STATUS=$("$RUN" api POST "/app/projects/$PROJECT/design/builds/$PR/share" '{"on": true}' | head -n 1)
[ "$PR_SHARE_STATUS" = "status=409" ] || fail "private build share was not 409 ($PR_SHARE_STATUS)"
pins "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$PR&path=%2F" private-member draft "[0, 1]"
pins "$SESSION" "" private-member send "[]"
sk design-feedback "$PR" --slice P1.S1 >"$EV/design-feedback-private.log" 2>&1 || fail "design-feedback on private build failed (see $EV/design-feedback-private.log)"
cp "$WS/.sikstack/works/phases/active/P1/slices/P1.S1/feedback.md" "$EV/feedback-private.md"
removal "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$PR&path=%2F" private-member "these two, from review-pins-private-member"
removal "$GUEST" "$V1SHARE" earlier-guest ""
removal "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$V1&path=%2Ffeedback%2F&exact=1" earlier-member "keep this heading"
# A visitor on the round's share link, now off: the host's refusal, never the frame.
printf 'async page => { const r = await page.goto("%s"); await page.waitForTimeout(500); return JSON.stringify({ status: r.status(), frame: await page.locator(".rf-bar").count() }); }\n' "$PSHARE" >"$EV/review-unshared-guest.js"
playwright-cli -s="$GUEST" --raw run-code --filename="$EV/review-unshared-guest.js" \
  | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-unshared-guest.json"
python3 - "$EV" "$PR" <<'PY' || fail "the removals walk fell short (see $EV/review-<unshared|private|earlier>-*.json)"
import json, sys
ev, pr = sys.argv[1], sys.argv[2]
bad = []
def steps(name):
    d = json.load(open(f"{ev}/review-{name}.json"))
    if d["errors"]: bad.append(f"{name}: errors {d['errors']}")
    return {s["step"]: s for s in d["steps"]}
def pin_steps(name, mode):
    d = json.load(open(f"{ev}/review-pins-{name}-{mode}.json"))
    if d["errors"]: bad.append(f"pins-{name} {mode}: errors {d['errors']}")
    return {s["step"]: s for s in d["steps"]}
def read_only(name, s, removes, foot):
    if not s["panel"] or s["view"] != "closed" or s["compose"] or s["addPin"] or s["removes"] != removes \
            or not s["closed"] or foot not in (s["foot"] or ""):
        bad.append(f"{name} {s['step']}: panel={s['panel']} view={s['view']} compose={s['compose']} addPin={s['addPin']} removes={s['removes']} foot={s['foot']}")
def writable(name, s, removes):
    if s["feedbackOff"] is not False or not s["panel"] or s["view"] == "closed" or not s["compose"] or not s["addPin"] \
            or s["removes"] != removes or s["closed"] or "Not shared" in (s["end"] or ""):
        bad.append(f"{name} {s['step']}: end={s['end']!r} off={s['feedbackOff']} panel={s['panel']} view={s['view']} compose={s['compose']} addPin={s['addPin']} removes={s['removes']} closed={s['closed']}")
# 1: a member on the unshared round (after sharing turned off): writable with active composer + Add a pin and a Remove
# on each note (no Not shared); Remove asks, then the visitor's note and pin 1 leave; then member pins & posts @3 @4.
u = steps("unshared-member")
if not (u["1440"]["end"] or "").startswith("Feedback 2"): bad.append(f"unshared-member: bar end {u['1440']['end']!r}")
writable("unshared-member", u["1440"], 2)
if sorted(u["1440"]["pins"]) != [1, 2]: bad.append(f"unshared-member: pins {u['1440']['pins']}")
if u["ask"]["ask"] != "Remove this note? Keep Remove" or u["ask"]["removes"] != 1: bad.append(f"unshared-member: ask {u['ask']['ask']}")
r = u["removed"]
if len(r["notes"]) != 1 or "pinned by the member" not in r["notes"][0] or r["pins"] != [2] or r["host"] != {"notes": 1, "pins": [2]}:
    bad.append(f"unshared-member: after Remove notes={r['notes']} pins={r['pins']} host={r['host']}")
writable("unshared-member", r, 1)
writable("unshared-member", u["390"], 1)
umd = pin_steps("unshared-member", "draft")["draft"]
ums = pin_steps("unshared-member", "send")
umr = ums["reloaded"]
if umd["drafts"] != [3, 4] or ums["sent"]["problem"] or len(umr["host"]["notes"]) != 2 \
        or not umr["host"]["notes"][1].startswith("@3 @4 these two, from review-pins-unshared-member") \
        or [n for n, _c in umr["host"]["pins"]] != [2, 3, 4] or sorted(umr["pins"]) != [2, 3, 4]:
    bad.append(f"unshared-member post: draft={umd['drafts']} problem={ums['sent']['problem']} host={umr['host']} pins={umr['pins']}")
# 2: a member on unshared builds with 0 prior notes (bare build + never-shared V2): enabled Feedback, no Not shared,
# composer + Add a pin; pinning + sending on V2 persists across reload.
for at in ("1440", "390"):
    e = steps("unshared-empty")[at]
    if not (e["end"] or "").startswith("Feedback"): bad.append(f"unshared-empty {at}: bar end {e['end']!r}")
    writable("unshared-empty", e, 0)
ued = pin_steps("unshared-empty", "draft")["draft"]
ues = pin_steps("unshared-empty", "send")
uer = ues["reloaded"]
if ued["drafts"] != [1, 2] or ues["sent"]["problem"] or uer["host"]["notes"] != ["@1 @2 these two, from review-pins-unshared-empty"] \
        or [n for n, _c in uer["host"]["pins"]] != [1, 2] or sorted(uer["pins"]) != [1, 2]:
    bad.append(f"unshared-empty post: draft={ued['drafts']} problem={ues['sent']['problem']} host={uer['host']} pins={uer['pins']}")
# 3: a member on a private-recording newest build (private=true, share refused 409): pins & posts @1 @2, design-feedback
# pulls it into feedback.md, and member removes it cleanly.
prd = pin_steps("private-member", "draft")["draft"]
prs = pin_steps("private-member", "send")
prr = prs["reloaded"]
if prd["drafts"] != [1, 2] or prs["sent"]["problem"] or prr["host"]["notes"] != ["@1 @2 these two, from review-pins-private-member"] \
        or [n for n, _c in prr["host"]["pins"]] != [1, 2] or sorted(prr["pins"]) != [1, 2]:
    bad.append(f"private-member post: draft={prd['drafts']} problem={prs['sent']['problem']} host={prr['host']} pins={prr['pins']}")
pr_log = open(f"{ev}/design-feedback-private.log", encoding="utf-8").read()
pr_fb = open(f"{ev}/feedback-private.md", encoding="utf-8").read()
if f"pulled={pr}" not in pr_log or "notes=1" not in pr_log or "these two, from review-pins-private-member" not in pr_fb:
    bad.append(f"private-member design-feedback: log={pr_log!r}")
prm = steps("private-member")
writable("private-member", prm["1440"], 1)
if prm["removed"]["notes"] or prm["removed"]["pins"] or prm["removed"]["host"] != {"notes": 0, "pins": []}:
    bad.append(f"private-member remove: {prm['removed']}")
# 4: a member on version 1: read only with a Remove on each; removing one keeps pin 1, which the other note mentions.
m = steps("earlier-member")
read_only("earlier-member", m["1440"], 2, "Version 1 takes no new notes.")
if "Open version 2" not in (m["1440"]["foot"] or ""): bad.append(f"earlier-member: foot {m['1440']['foot']}")
if len(m["removed"]["notes"]) != 1 or m["removed"]["host"] != {"notes": 1, "pins": [1]} or m["removed"]["pins"] != [1]:
    bad.append(f"earlier-member: after Remove {m['removed']['notes']} host={m['removed']['host']}")
read_only("earlier-member", m["390"], 1, "Version 1 takes no new notes.")
# 5: a visitor on version 1: read only, no Remove; a visitor on the unshared round's link: the host's refusal.
for at in ("1440", "390"):
    read_only("earlier-guest", steps("earlier-guest")[at], 0, "Version 1 takes no new notes.")
g = json.load(open(f"{ev}/review-unshared-guest.json"))
if g["status"] != 403 or g["frame"]: bad.append(f"unshared-guest: {g}")
if bad:
    print("\n".join(bad)); sys.exit(1)
print(f"ok   removals: unshared round {len(u['1440']['notes'])} -> {len(r['notes'])} -> {len(umr['host']['notes'])} notes (pins {sorted(umr['pins'])}); unshared empty writable + posted {uer['host']['notes']}; private build posted + pulled + removed; version 1 member {m['1440']['removes']} Removes -> {len(m['removed']['notes'])} note; visitor 0 Removes; share off {g['status']}")
PY
# What changed alone: a third version that names no page and flags one state of a page in the round and the whole of one
# outside it. The version keeps the round, the frame opens on the first change and steps to the other page. It comes
# last: the walks above need version 2 to be the newest, since only the newest takes notes.
V3=$(sk design-publish --folder "$SCR/plat" --changed-page /feedback --changed-state none --changed-page '/projects/[projectId]/design' --slice P1.S1 --revises "$V2" \
  | tee -a "$EV/publish.log" "$EV/publish-changed.log" | published)
[ -n "$V3" ] && grep -q "^note: no --page: this version keeps the round of $V2 (3 pages)\$" "$EV/publish-changed.log" \
  || fail "the third version did not keep the round (see $EV/publish-changed.log)"
python3 -c 'import sys; s=open(sys.argv[1]).read().replace("__START__", sys.argv[2]).replace("__SHOTS__", sys.argv[3]); open(sys.argv[4], "w").write(s)' \
  "$(dirname "$RUN")/features/design-review.changed.js" "$WEB/api/design/open?project=$PROJECT&build=$V3" "$EV" "$EV/review-changed.js"
playwright-cli -s="$SESSION" --raw run-code --filename="$EV/review-changed.js" \
  | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-changed.json"
python3 - "$EV" <<'PY' || fail "the changed-alone walk fell short (see $EV/review-changed.json)"
import json, sys
d = json.load(open(f"{sys.argv[1]}/review-changed.json"))
s, bad = d["steps"], []
def want(name, **w):
    got = {k: s[name][k] for k in w}
    if got != w: bad.append(f"{name}: {got}, not {w}")
first = {"entry": "/feedback/", "state": "none", "on": "Changed", "menu": 1}
want("landed", **first, sheet=2)
n = s["landed"]["changed"]
if s["landed"]["count"] != f"1 / {n}" or s["landed"]["all"] <= n: bad.append(f"counts: {s['landed']}")
if s["next"]["entry"] == "/feedback/" or s["next"]["count"] != f"2 / {n}" or s["next"]["on"] != "Changed": bad.append(f"next: {s['next']}")
want("all", entry="/feedback/", on="All", sheet=3)
want("unchanged", on="All")
want("again", entry=s["next"]["entry"], on="Changed")
want("landed unchanged", entry="/feedback/", on="All", sheet=3)
want("stepped onto a change", entry="/feedback/", state="none", on="All")
if d["errors"]: bad.append(f"errors {d['errors']}")
if bad:
    print("\n".join(bad)); sys.exit(1)
print(f"ok   changed alone: v3 kept a round of 3 pages, landed on {first['entry']}?state=none 1 / {n} of {s['landed']['all']}, stepped to {s['next']['entry']}; All stays until Changed is picked")
PY
# The page's width, and Signed: a fourth version published from the checkout's own design folder, committed, so
# `design-sign` can mark it, and a fifth, shared, with two states of Feedback changed. It comes last too: it needs its
# versions to be the newest.
DF="$WS/web/design"; mkdir -p "$DF/out"
( cd "$WS" && printf 'out/\n' >web/design/.gitignore && echo page >web/design/page.txt && git add web \
  && git -c user.name=verify -c user.email=verify@example.invalid commit -qm "design: the folder" ) >>"$EV/run.log" 2>&1
cp -R "$SCR/plat/out/." "$DF/out/"
python3 -c 'import json,pathlib,sys; p=pathlib.Path(sys.argv[1]); m=json.loads(p.read_text()); m["source"].update(commit=sys.argv[2], branch="main", dirty=False); p.write_text(json.dumps(m))' \
  "$DF/out/manifest.json" "$(git -C "$WS" rev-parse HEAD)"
V4=$(sk design-publish --folder web/design --slice P1.S1 | tee -a "$EV/publish.log" | published)
[ -n "$V4" ] || fail "the fourth version's publish failed (see $EV/publish.log)"
sk design-sign --slice P1.S1 --words "approved: this one" --folder web/design >"$EV/design-sign.txt" 2>&1 || true
grep -q "^marked=$V4 " "$EV/design-sign.txt" || fail "design-sign did not mark the fourth version (see $EV/design-sign.txt)"
V5=$(sk design-publish --folder web/design --changed-page /feedback --changed-state none --changed-state filed --slice P1.S1 | tee -a "$EV/publish.log" | published)
[ -n "$V5" ] || fail "the fifth version's publish failed (see $EV/publish.log)"
V5SHARE=$(share "$V5")
widths() { # session start name to pin: the widths walk's JSON into $EV/review-widths-<name>.json
  python3 -c 'import sys; s=open(sys.argv[1]).read().replace("__START__", sys.argv[2]).replace("__SHOTS__", sys.argv[3]).replace("__NAME__", sys.argv[4]).replace("__TO__", sys.argv[5]).replace("__PIN__", sys.argv[6]); open(sys.argv[7], "w").write(s)' \
    "$(dirname "$RUN")/features/design-review.widths.js" "$2" "$EV" "review-widths-$3" "$4" "$5" "$EV/review-widths-$3.js"
  playwright-cli -s="$1" --raw run-code --filename="$EV/review-widths-$3.js" \
    | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-widths-$3.json"
}
widths "$SESSION" "$WEB/api/design/open?project=$PROJECT&build=$V5&path=%2Ffeedback%2F" member 4 true
widths "$GUEST" "$V5SHARE" guest 1 false
printf 'async page => { await page.goto("%s"); await page.waitForSelector(".rf-bar", { timeout: 20000 }); return await page.evaluate(async () => (await fetch("/_review/api/build", { cache: "no-store" })).text()); }\n' "$V5SHARE" >"$EV/review-signed-guest.js"
playwright-cli -s="$GUEST" --raw run-code --filename="$EV/review-signed-guest.js" \
  | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-signed-guest.json"
python3 - "$EV" <<'PY' || fail "the widths walk fell short (see $EV/review-widths-<member|guest>.json)"
import json, sys
from urllib.parse import parse_qs, urlsplit
ev, bad = sys.argv[1], []
for who in ("member", "guest"):
    d = json.load(open(f"{ev}/review-widths-{who}.json"))
    s = d["steps"]
    if d["errors"]: bad.append(f"{who}: errors {d['errors']}")
    if [r for r in s["menu"] if "Signed" in r] != ["Version 4 Signed"] or len(s["menu"]) != 5: bad.append(f"{who}: menu {s['menu']}")
    def at(name, device, px):
        g = s[name]
        width = parse_qs(urlsplit(g["url"]).query).get("width", [None])[0]
        if (g["window"], g["page"], g["laid"], g["on"], width) != (1440, px, px, [device], None if device == "desktop" else device):
            bad.append(f"{who}: {name}: {g}")
    for name in ("phone", "next state", "another page", "back", "forward", "back again", "reload", "version"): at(name, "phone", 375)
    at("tablet", "tablet", 768)
    for name in ("desktop", "desktop again"): at(name, "desktop", 1440)
    # A width the frame does not know: the address stays as it was asked, the page has the whole window.
    odd = s["unknown width"]
    if (odd["page"], odd["on"]) != (1440, ["desktop"]) or odd["framed"].split("?")[0] != s["desktop again"]["framed"].split("?")[0]:
        bad.append(f"{who}: unknown width: {odd}")
    if s["tablet"]["history"] != s["desktop"]["history"] or s["phone"]["history"] != s["desktop"]["history"]: bad.append(f"{who}: a width added a step back")
    if len({s[n]["framed"] for n in ("phone", "next state", "another page")}) != 3 or s["back"]["framed"] != s["next state"]["framed"] \
            or s["forward"]["framed"] != s["another page"]["framed"] or s["reload"]["framed"] != s["next state"]["framed"]:
        bad.append(f"{who}: the pages {[(n, s[n]['framed']) for n in ('phone', 'next state', 'another page', 'back', 'forward', 'reload')]}")
    if s["version"]["host"] == s["reload"]["host"] or s["version"]["framed"] != s["reload"]["framed"]: bad.append(f"{who}: version {s['version']}")
    n = d["numbers"]
    if len(n["states"]) < 10 or len(n["pages"]) != 3 or any(not bar.startswith(f"{said} / ") for said, bar in n["states"] + n["pages"]):
        bad.append(f"{who}: numbers {n}")
m = json.load(open(f"{ev}/review-widths-member.json"))["steps"]
for name, px in (("pinned", 375), ("pin at tablet", 768), ("pin at desktop", None), ("pin at phone", 375)):
    g = m[name]
    box, el = g["pin"]["box"], g["pin"]["element"]
    if not box or any(abs(a - b) > 8 for a, b in zip(box[:2], el[:2])) or any(abs(a - b) > 16 for a, b in zip(box[2:], el[2:])) \
            or g["page"] != (px or g["stage"]) or (px and g["stage"] <= px):
        bad.append(f"member: {name}: {g}")
if m["pinned"]["notes"] != ["@1 seen at the phone's width"]: bad.append(f"member: notes {m['pinned']['notes']}")
read = open(f"{ev}/review-signed-guest.json").read()
rows = json.loads(read)["versions"]["list"]
if [v["signed"] for v in rows] != [False, False, False, True, False] or "signed_at" in read: bad.append(f"guest's read: {rows}")
if bad:
    print("\n".join(bad)); sys.exit(1)
print(f"ok   widths: 768 then 375 in a 1440 window, kept over a state, a page, Back, a reload and version 4 at {m['version']['host']}; the pin on its heading at all three; Signed on version 4 for both; {len(n['states'])} states and {len(n['pages'])} pages numbered as the bar")
PY
# A screen's link clicked on another site, written by the command `design-cowork/reference/publish.md` gives: a build whose
# page is `/주문/` and whose state keys an address must escape. Last, since a publish may remove the project's oldest builds.
python3 - "$SCR" "$(git -C "$REPO" rev-parse HEAD)" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1]) / "links/out"
(out / "주문").mkdir(parents=True)
(out / "주문/index.html").write_text(
    "<!doctype html><html><head><meta charset='utf-8'><link rel='icon' href='data:,'><title>Orders</title></head><body><h1></h1>"
    "<script>document.querySelector('h1').textContent = 'Orders: ' + new URLSearchParams(location.search).get('state')</script></body></html>")
(out / "404.html").write_text("<!doctype html><title>Not found</title><h1>404</h1>")
keys = ["usual", "q&a", "100% a#b=c", "빈 목록"]
(out / "manifest.json").write_text(json.dumps({
    "$design": "sikstack-design-build",
    "source": {"repo": "links", "commit": sys.argv[2], "branch": "verify", "dirty": True},
    "recording": {"file": "design/data/sample/recording.json", "name": "sample"},
    "pages": [{"order": 1, "name": "Orders", "route": "/주문", "entry": "/주문/",
               "states": [{"order": n, "key": k, "label": k} for n, k in enumerate(keys, 1)]}],
}))
PY
L=$(sk design-publish --folder "$SCR/links" | tee -a "$EV/publish.log" | published)
[ -n "$L" ] || fail "the links build's publish failed (see $EV/publish.log)"
RECIPE=$(sed -n "s/ '<entry>' '<key>'\$//p" "$REPO/plugins/sikstack/skills/design-cowork/reference/publish.md")
case "$RECIPE" in "python3 -c '"*) ;; *) fail "publish.md gives no command for a screen's link" ;; esac
link_walk() { # session name key: the link walk's JSON into $EV/review-link-<name>.json
  python3 -c 'import sys; s=open(sys.argv[1]).read().replace("__LINK__", sys.argv[2]).replace("__ELSEWHERE__", sys.argv[3]).replace("__SHOTS__", sys.argv[4]).replace("__NAME__", sys.argv[5]); open(sys.argv[6], "w").write(s)' \
    "$(dirname "$RUN")/features/design-review.link.js" "$WEB/api/design/open?project=$PROJECT&build=$L&path=$(eval "$RECIPE \"/주문/\" \"\$3\"")" \
    "$SIKSTACK_SERVER/healthz" "$EV" "review-link-$2" "$EV/review-link-$2.js"
  playwright-cli -s="$1" --raw run-code --filename="$EV/review-link-$2.js" \
    | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-link-$2.json"
}
link_walk "$SESSION" member-1 usual
link_walk "$SESSION" member-2 'q&a'
link_walk "$SESSION" member-3 '100% a#b=c'
link_walk "$SESSION" member-4 '빈 목록'
link_walk "$GUEST" guest 'q&a'
python3 - "$EV" <<'PY' || fail "a screen's link from another site fell short (see $EV/review-link-<member-1..4|guest>.json)"
import json, sys
from urllib.parse import parse_qs, urlsplit
ev, bad = sys.argv[1], []
keys = {"member-1": "usual", "member-2": "q&a", "member-3": "100% a#b=c", "member-4": "빈 목록", "guest": "q&a"}
asks = lambda address: parse_qs(urlsplit(address).query, keep_blank_values=True)
for name, key in keys.items():
    d = json.load(open(f"{ev}/review-link-{name}.json"))
    # Before the press: the frame refused, the click answered with the page, which stays; no 303, so no ticket.
    before = sorted((r["status"], r["site"], r["mode"], r["dest"]) for r in d["before"])
    if before != [(200, "cross-site", "navigate", "document"), (403, "cross-site", "navigate", "iframe")]: bad.append(f"{name}: before {before}")
    p = d["press"]
    if asks(p["url"]) != asks(d["link"]) or [asks(a) for a in p["links"]] != [asks(d["link"])] \
            or (p["heading"], p["action"], p["face"]) != ("Open this design build?", "Open the build", True): bad.append(f"{name}: page {p}")
    if [(r["status"], r["site"]) for r in d["pressed"]] != [(303, "same-origin")]: bad.append(f"{name}: pressed {d['pressed']}")
    at = d["landed"]
    if name == "guest":
        if at["path"] != "/login" or asks(at["next"] or "") != asks(d["link"]): bad.append(f"guest: {at}")
    elif (at["path"], at["page"], at["state"], at["drawn"]) != ("/_review/", "/주문/", key, f"Orders: {key}"): bad.append(f"{name}: {at}")
if bad:
    print("\n".join(bad)); sys.exit(1)
print(f"ok   a screen's link from another site: a page to press, then the frame on /주문/ in each of {len(keys) - 1} states; signed out, the sign-in page with the way back")
PY
playwright-cli -s="$GUEST" close >/dev/null 2>&1 || true
cp "$EV/review-guest-bare-1440-away-lacks.png" "$EV/design-review.png"
echo "design-review: PASS"
```

**Proof:** the block ends `design-review: PASS` with one `ok` line a walk, one for the switch (`review-switch-<plat|nextpush|push|bare>.json`: each move's readout, and `review-switch-<plat|nextpush|push>-1440-<switch|history>.png`), one for the pins, one for the draft's guards, one for the versions, one for what changed alone, one for the removals and one each for the member's and the visitor's widths (`review-widths-<member|guest>.json` and `review-widths-<member|guest>-<desktop|versions|tablet|phone|phone-pin|phone-version>.png`). In `$EV`: `review-<member-plat|guest-plat|guest-bare|guest-round-states>.json` (each step's bar height and whether it scrolls sideways, the states control's name and count, the menu's rows and current one, the frame's and the framed page's addresses, the framed page's state widgets' `display`, the drawer's rows and mark, each notice and whether the page stayed, page and console errors), the shots `review-<name>-1440-<landed|states-open|state3|round-last|round-out|drawer|moved|drawer-moved|away-lacks|away-round|away-out|hidden>.png` and `review-<name>-390[-drawer].png`, `design-review.png` (the build with no stubs saying `Not in this design`), `publish.log`; the versions: `review-versions.json` and `review-versions-<1440-newest|1440-menu|1440-earlier|390-earlier|1440-back>.png`, `review-note-<guest|member>.json`, `design-feedback.log` and the pulled `feedback.md`; what changed alone: `review-changed.json`, `publish-changed.log` and `review-changed-<landed|next|sheet>.png`; the removals (`design-review.remove.js`): `review-<unshared-member|unshared-empty|private-member|earlier-guest|earlier-member>.json` and their shots `review-<name>-<1440|1440-ask|1440-removed|390>.png`, `review-pins-<unshared-member|unshared-empty|private-member>-1440-<draft|reloaded>.png`, `design-feedback-private.log`, `feedback-private.md`, `review-unshared-guest.json`; the draft's guards: `review-pins-member-guard.json` and `review-pins-member-1440-<deep|caret>.png`. The links from another site: `review-link-<member-1|member-2|member-3|member-4|guest>.json` (each request the open route got, with its status and `Sec-Fetch-*`) and `review-link-<…>-<press|landed>.png`. Not covered here: writing notes through the frame's own controls (S5's walks, `design-service`), a visitor stepping between versions (pytest), WebKit (`run.sh webkit` takes one page, not a walk).
