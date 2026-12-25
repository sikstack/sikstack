# Design review frame

**Reach it:** every page of a published design build opens inside sikstack's review frame, served by the design origin itself at `/_review/` on the build's own host (`<name>.sikstackpage.localhost:<design port>`), so the frame and the build's pages share one origin (`server/design_serve.py`, `server/design/review.py`; the frame is `web/review`, a static export `up` builds in a scratch copy of `web/` into the home and hands the design origin as `KB_DESIGN_FRAME_DIR`). The ways in land on it: a member's open from the viewer (`/api/design/open?…&path=<entry>`, which lands at `/_review/?page=<entry>`), a share link (the first page of the round, in review order), the page list's links (`/_pages`), and a top-level visit to one of the frame's pages (a 303 into the frame). The frame reads `/_review/api/build` (the build's pages, its round, title and the design's versions) and frames `<entry>?state=<key>`; the page's own state widget (`[data-design-states]`) is hidden by a style the frame puts into the framed page. Nobody writes there: the design host answers `GET` and `HEAD` alone. A publish that names the build it revises (`design-publish --slice <S>` revises the slice's last build; `--revises <build>`) is that design's next version: the bar's `Version N / M` menu lists them, choosing another goes through the host's step route (`/_review/api/version?build=…`) to that build's own host at the same page.

`run.sh workspace <dir> --project review-<time>` makes the linked checkout that publishes (as `design-service`, in a project of its own each run); the builds are made in a scratch copy of `web/` (deleted when the block ends): platform's own `web/design`, published as a round of three pages named against the manifest's order (`--page /feedback --page '/projects/[projectId]/workspace' --page '/projects/[projectId]/design'`), the round again naming three of its Feedback page's 15 states (`--page /feedback --state resolved --state filed --state none --page '/projects/[projectId]/workspace'`), a two-page build with no stub pages of its own (a link to `/library/`, which its host answers 404, and one off the host), the round again built with its state widget picking by `router.push` (`nextpush`), and a script build whose widget pushes on `/` (`history.pushState`) and replaces on `/replace/` (`push`). The walk is `design-review.walk.js` beside this file.

**Drive it:** the member opens the round's Feedback page from the app's open route; then a signed-out browser opens each build's share link. Then the versions: a phase and a slice in the scratch checkout, a publish of a round with `--slice`, then a second (it revises the first); the member opens the second version, reads `Version 2 / 2`, opens the menu (newest first), steps to version 1 (its own host, the same page, `Earlier`), shoots it at 390 and goes back by `Open version 2`; `design-feedback`, as an older plugin's stop runs it, is one line and exit 0. Sharing turned off on the round, a visitor on its link gets the host's 403. On each build, member and visitor alike, at 1440: the bar (one row, 45 px, its end `Hide` alone), no request to a notes address, and a write to the design host a 405; the page's states as one dropdown (its menu lists them, the one on screen current), the third state picked from the menu (the framed page moves to `?state=<key>`, the frame's address too, and the control names it: `States of <page>: <state>, 3 of <n>`, `3 / <n>`), the drawer (the round's pages in review order, the open one marked; the second page opened, the mark follows), a click on a link to a page the build does not draw (`Not in this design`, the same words in both builds), to a manifest page outside the round (`Not in this round`), and off the host (`Outside the design`), the framed page staying where it was; at 390 the bar (two rows, no sideways scroll) and the drawer; Hide and its tab; a top-level visit to the first page lands framed. No console error, and no second state control (the framed page's widget is `display: none`). A round that names none of a page's states keeps its menu one list; on the round that names three of Feedback's (a visitor by its share link), the menu lists "This round" (Resolved, Filed, No feedback yet, numbered 1-3, the frame opened on Resolved) then "Not in this round" (the other 12, unnumbered); the count is `1 / 3` with Previous off, Next twice reaches `3 / 3` with Next off, and a pick of the second section's first row moves the framed page and the frame's address to its `?state=`, the count's place says `Not in this round` and Previous is off. The state switch (`design-review.switch.js`, a visitor by share link): on the round's first page each step on from the first state to the last and a pick of the first from the menu moves the framed page in place, through its own hidden widget: no `load` on the frame, no document request, the same framed document (a tag set on its window stays), `data-design-current` straight from the old state to the new one (sampled each animation frame), the frame's address, the framed page's `?state=` and its `data-design-current` agreeing, one history step, the widget's list closed again, the focus on the bar's control; then two clicks on step on 25 ms apart (on `push` the second move starts while the first waits; elsewhere they may run one after the other) add two history steps with no load, and Back and Forward twice land in place; three picks, a page switch to the page with the most states (one load) and one pick there add five history steps, and Back and Forward five times each land where the address says (in place within a page, one load across the switch); the same on `nextpush` and on `push`, whose widgets push (`push`'s 80 ms after the click; a pick still adds the one history step); on the bare build (a widget with no buttons) a pick reloads the page to `?state=second` within the switch's 1 s limit. Last, what changed alone (`design-review.changed.js`): a third version published with `--changed-page` / `--changed-state` and no `--page` keeps the round and takes the changed page outside it; the frame lands on the first change with `Changed` on, `Next change` goes to the other page, `All` lists the round's three pages, a page with no change is `All` in the bar and the sheet, `Changed` goes on to the next change, and stepping onto a change from an unchanged state stays `All`.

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
    ends = {s["end"] for s in d["steps"] if s.get("end") is not None}
    if ends != {"Hide"}: bad.append(f"{name}: the bar ends in {ends}")
    if d["notes"]: bad.append(f"{name}: asked for notes: {d['notes']}")
    if len(d["writes"]) != 4 or set(d["writes"].values()) != {405}: bad.append(f"{name}: writes {d['writes']}")
    print(f"ok   {name}: landed {d['landed']}, drawer {[p['name'] for p in drawer['pages']]}, notices {[steps[f'click {k}']['notice'] for k in kinds]}, the bar ends in {ends}, no request for notes, {len(d['writes'])} writes refused")
check("member-plat", "%2Ffeedback%2F", True, {"lacks": "Not in this design", "round": "Not in this round"})
check("guest-plat", "%2Ffeedback%2F", True, {"lacks": "Not in this design", "round": "Not in this round"})
check("guest-bare", "%2F", False, {"lacks": "Not in this design", "out": "Outside the design"})
# The round that names its states: two sections, the round's first, numbered in its order, then the page's others,
# unnumbered; the count and the steps are the round's; a pick from the second section moves the page and the address.
d = json.load(open(f"{ev}/review-guest-round-states.json"))
steps = {s["step"]: s for s in d["steps"]}
menu, first, last, out = (steps.get(k) for k in ("states menu", "round first", "round last", "round out"))
if not menu or [p["title"] for p in menu["parts"]] != ["This round", "Not in this round"]:
    bad.append(f"round-states: the sections {menu and [p['title'] for p in menu['parts']]}")
else:
    rnd, rest = menu["parts"]
    if rnd["rows"] != ["Resolved", "Filed", "No feedback yet"] or rnd["numbers"] != ["1", "2", "3"]: bad.append(f"round-states: the round's rows {rnd}")
    if len(rest["rows"]) != 12 or any(n is not None for n in rest["numbers"]): bad.append(f"round-states: the others {rest}")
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
# Versions: two publishes of one round from a slice; the member's walk; the retired pull's one line.
sk phase new --phase P1 --name "Review versions" --objective "two versions of one round" >>"$EV/publish.log" 2>&1
sk slice new --phase P1 --slice P1.S1 --name "design" --kind co-work >>"$EV/publish.log" 2>&1
ROUND=(--page /feedback --page '/projects/[projectId]/workspace')
V1=$(sk design-publish --folder "$SCR/plat" "${ROUND[@]}" --slice P1.S1 | tee -a "$EV/publish.log" | published)
[ -n "$V1" ] || fail "the first version's publish failed (see $EV/publish.log)"
# The revise pass's publish: the next version of the slice's last build.
V2=$(sk design-publish --folder "$SCR/plat" "${ROUND[@]}" --slice P1.S1 | tee -a "$EV/publish.log" | published)
[ -n "$V2" ] && grep -q "^revises=$V1 slice=P1.S1 publishes=2 " "$EV/publish.log" \
  || fail "the second version's publish failed (see $EV/publish.log)"
python3 -c 'import sys; s=open(sys.argv[1]).read().replace("__START__", sys.argv[2]).replace("__SHOTS__", sys.argv[3]).replace("__NAME__", "review-versions"); open(sys.argv[4], "w").write(s)' \
  "$(dirname "$RUN")/features/design-review.versions.js" "$WEB/api/design/open?project=$PROJECT&build=$V2&path=%2Ffeedback%2F" "$EV" "$EV/review-versions.js"
playwright-cli -s="$SESSION" --raw run-code --filename="$EV/review-versions.js" \
  | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-versions.json"
sk design-feedback "$V1" >"$EV/design-feedback.log" 2>&1 || fail "design-feedback failed (see $EV/design-feedback.log)"
[ "$(cat "$EV/design-feedback.log")" = "design-feedback: design builds take no reviewer notes any more, so there is nothing to pull and nothing is waiting" ] \
  && [ ! -e "$WS/.sikstack/works/phases/active/P1/slices/P1.S1/feedback.md" ] || fail "design-feedback is not one quiet line (see $EV/design-feedback.log)"
python3 - "$EV" <<'PY' || fail "the versions walk fell short (see $EV/review-versions.json)"
import json, sys
ev = sys.argv[1]
d = json.load(open(f"{ev}/review-versions.json"))
steps = {s["step"]: s for s in d["steps"]}
new, menu, old, back = steps["newest"], steps["menu"]["rows"], steps["earlier"], steps["back"]
bad = []
if new["version"] != "Versions: version 2 of 2" or new["earlier"]: bad.append(f"newest: {new['version']} earlier={new['earlier']}")
if [r["name"].split()[1] for r in menu] != ["2", "1"] or any(r["end"] for r in menu) or menu[0]["current"] != "true":
    bad.append(f"menu: {menu}")
if old["host"] == new["host"] or not old["url"].startswith("/_review/?page=%2Ffeedback%2F"): bad.append(f"earlier at {old['host']}{old['url']}")
if old["version"] != "Versions: version 1 of 2" or not old["earlier"]: bad.append(f"earlier: {old['version']} earlier={old['earlier']}")
if {s["end"] for s in (new, old, back)} != {"Hide"}: bad.append(f"the bar ends in {new['end']} / {old['end']} / {back['end']}")
if back["host"] != new["host"] or back["version"] != "Versions: version 2 of 2": bad.append(f"back: {back['host']} {back['version']}")
if d["errors"]: bad.append(f"errors {d['errors']}")
if bad:
    print("\n".join(bad)); sys.exit(1)
print(f"ok   versions: {new['version']} -> {old['version']} at {old['host']} -> {back['version']}; design-feedback: one line, exit 0")
PY
"$RUN" api POST "/app/projects/$PROJECT/design/builds/$P/share" '{"on": false}' >>"$EV/publish.log"
# A visitor on the round's share link, now off: the host's refusal, never the frame.
printf 'async page => { const r = await page.goto("%s"); await page.waitForTimeout(500); return JSON.stringify({ status: r.status(), frame: await page.locator(".rf-bar").count() }); }\n' "$PSHARE" >"$EV/review-unshared-guest.js"
playwright-cli -s="$GUEST" --raw run-code --filename="$EV/review-unshared-guest.js" \
  | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()))' >"$EV/review-unshared-guest.json"
python3 -c 'import json,sys; g=json.load(open(sys.argv[1])); sys.exit(g if g["status"] != 403 or g["frame"] else 0)' "$EV/review-unshared-guest.json" \
  || fail "a visitor on a link that is off was not refused"
# What changed alone: a third version that names no page and flags one state of a page in the round and the whole of one
# outside it. The version keeps the round, the frame opens on the first change and steps to the other page. It comes
# last: the versions walk above needs version 2 to be the newest.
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
playwright-cli -s="$GUEST" close >/dev/null 2>&1 || true
cp "$EV/review-guest-bare-1440-away-lacks.png" "$EV/design-review.png"
echo "design-review: PASS"
```

**Proof:** the block ends `design-review: PASS` with one `ok` line a walk, one for the switch (`review-switch-<plat|nextpush|push|bare>.json`: each move's readout, and `review-switch-<plat|nextpush|push>-1440-<switch|history>.png`), one for the versions and one for what changed alone. In `$EV`: `review-<member-plat|guest-plat|guest-bare|guest-round-states>.json` (each step's bar height and whether it scrolls sideways, the states control's name and count, the menu's rows and current one, the frame's and the framed page's addresses, the framed page's state widgets' `display`, the drawer's rows and mark, each notice and whether the page stayed, the requests to a notes address, the four writes' statuses, page and console errors), the shots `review-<name>-1440-<landed|states-open|state3|round-last|round-out|drawer|moved|drawer-moved|away-lacks|away-round|away-out|hidden>.png` and `review-<name>-390[-drawer].png`, `design-review.png` (the build with no stubs saying `Not in this design`), `publish.log`; the versions: `review-versions.json` and `review-versions-<1440-newest|1440-menu|1440-earlier|390-earlier|1440-back>.png`, `design-feedback.log`; what changed alone: `review-changed.json`, `publish-changed.log` and `review-changed-<landed|next|sheet>.png`; the link that is off: `review-unshared-guest.json`. Not covered here: a visitor stepping between versions (pytest), WebKit (`run.sh webkit` takes one page, not a walk).
