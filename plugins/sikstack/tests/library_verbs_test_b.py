# tests/library_verbs_test.py's second half: run by it (library_check.run_part) in its own namespace, after its first half, inside its
# try block, so every name here (stub, run, check, ROOT, SERVER, NOTE and the rest) is the entry's. Not a script of its own.
# ruff: noqa: F821

# 13. Native chapters: the header read and stripped, a flag beating it, placement and base64 assets.
stub.reset()
ch = note_file("c.md", CHAPTER)
rc, _, _ = run("save", ch, "--lang", "en")
b = stub.calls[0]["body"] if stub.calls else {}
check(rc == 0 and b.get("format") == "native" and b.get("markdown", "").startswith("## Background")
      and b.get("title") == "Why caches work" and b.get("tags") == ["caching", "basics"]
      and b.get("summary") == "A short lede" and b.get("subject") == "Systems"
      and b.get("translated_from") == {"lang": "en", "version": 2} and b.get("lang") == "en",
      "a native chapter's header is read then stripped, and a flag beats it", str(b))
stub.reset()
image = ROOT / "arch.png"
image.write_bytes(PNG)
rc, _, _ = run("save", note_file("c2.md", "## Intro\n\n![x](asset:arch)\n"), "--format", "native", "--title", "T",
               "--tag", "a,b", "--book", "phases", "--book-kind", "codebase", "--book-title", "Demo", "--chapter", "p8",
               "--position", "8", "--chapter-title", "P8: X", "--chapter-source", "phase=P8", "--asset",
               f"arch={image}", "--new-version", "--translated-from", "en@3", "--lang", "ko")
b = stub.calls[0]["body"] if stub.calls else {}
asset = (b.get("assets") or [{}])[0]
check(rc == 0 and b.get("book") == {"slug": "phases", "kind": "codebase", "title": "Demo"}
      and b.get("chapter") == {"key": "p8", "position": 8.0, "title": "P8: X", "source": {"phase": "P8"}}
      and b.get("translated_from") == {"lang": "en", "version": 3} and b.get("new_version") is True
      and asset.get("name") == "arch" and asset.get("media_type") == "image/png"
      and base64.b64decode(asset.get("content_base64", "")) == PNG,
      "placement, new_version and a base64 asset with its sniffed type are sent as the CLI sent them", str(b)[:300])
plain = note_file("c3.md", "## Intro\n\ntext\n")
for extra, message in ((["--book", "b"], "--book and --chapter go together"), (["--position", "2"], "need --book and --chapter"),
                       (["--translated-from", "english"], "LANG@VERSION"), (["--asset", "nope"], "NAME=PATH")):
    stub.reset()
    rc, _, err = run("save", plain, "--format", "native", "--title", "T", "--tag", "a,b", *extra)
    check(rc == 1 and message in err and not stub.calls, f"{extra[0]} misused never reaches the server", repr(err))
for verb in ("save", "check"):
    stub.reset()
    rc, _, err = run(verb, note_file("p.html", "<!DOCTYPE html><html></html>"), "--format", "html", "--tag", "a,b")
    check(rc == 1 and 'format "html" is retired' in err and "--format native" in err and not stub.calls,
          f"{verb} --format html is retired before anything is sent", repr(err))
stub.reset()
rc, _, err = run("save", plain, "--format", "native", "--title", "T", "--tag", "a,b", "--asset",
                 f"a={note_file('a.png', '<html>not an image</html>')}")
check(rc == 1 and "not a png, jpeg, webp or gif" in err and not stub.calls, "an asset that is not an image is refused",
      repr(err))
stub.reset()
stub.queue[("POST", "/api/documents")] = [(422, {"detail": [
    {"line": 4, "col": 1, "code": "ref-unknown-asset", "message": "no asset 'arch'"},
    {"line": 9, "col": 3, "code": "quiz-answer", "message": "bad answer", "block": "q1"},
    {"line": 0, "col": 0, "code": "asset-format", "message": "assets need native", "asset": "arch"}]})]
rc, _, err = run("save", plain, "--format", "native", "--title", "T", "--tag", "a,b")
check(rc == 1 and "3 problems" in err and "line 4: [ref-unknown-asset] no asset 'arch'" in err
      and "line 9:3: [quiz-answer] bad answer (in block q1)" in err and "document: [asset-format]" in err
      and "{" not in err, "a 422 list prints one line per violation", repr(err))
stub.queue[("POST", "/api/documents")] = [(201, {"id": 7, "rel_path": "demo/x.md", "title": "T", "warnings": [
    {"line": 12, "code": "ref-unresolved", "message": "no chapter:x"}]})]
rc, _, err = run("save", plain, "--format", "native", "--title", "T", "--tag", "a,b")
check(rc == 0 and "note: warning: line 12: [ref-unresolved] no chapter:x" in err, "the 201's warnings are notes",
      repr(err))

# 13b. The drawn layout: after the server's check passes, check posts the same body to the web app's
# POST /api/documents/layout and prints one warning per drawing that still does not draw well, with its numbers;
# exit 0, --strict 1. A missing route is one note and never fails. save asks before it posts. render needs node.
def col(column, W, way="as-written", fits=None, crossings=0, **counts):
    floor = -(-W * 11 // 13)
    drawn = max(floor, min(column, W))
    return {"column": column, "W": W, "H": 132, "drawn": drawn, "floor": floor,
            "fits": drawn <= column if fits is None else fits, "way": way, "per": None, "crossings": crossings,
            "throughNodes": counts.get("throughNodes", 0), "labelOverlaps": counts.get("labelOverlaps", 0),
            "cutLabels": counts.get("cutLabels", 0)}

def measure(*blocks):
    return {"columns": [612, 358], "blocks": list(blocks), "violations": []}
f2_today = {"id": "f2", "line": 12, "kind": "flow", "title": "F2", "row": False,
            "columns": [col(612, 3691, crossings=2), col(358, 3691, crossings=2)]}
f1 = {"id": "f1", "line": 3, "kind": "flow", "title": "F1", "row": False,
      "columns": [col(612, 406, way="turned-down"), col(358, 406, way="turned-down")]}
grid = {"id": "grid", "line": 40, "kind": "flow", "title": "G", "row": False,
        "columns": [col(612, 1180, way="grid"), col(358, 1180, way="grid")]}
busy = {"id": None, "line": 60, "kind": "flow", "title": "B", "row": False,
        "columns": [col(612, 500, crossings=5, labelOverlaps=1, cutLabels=2, throughNodes=1),
                    col(358, 300, way="turned-down")]}
native = note_file("drawn.md", "---\nformat: native\nsyntax: 1\ntitle: Drawn\ntags: [a, b]\n---\n## X\n\ntext\n")
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f2_today))]
rc, out, err = run("check", native)
layout_calls = [c for c in stub.calls if c["path"] == "/api/documents/layout"]
check(rc == 0 and "OK — would publish" in out
      and "note: warning: #f2 renders 3691 px wide in a 612 px column (min 3124 at 11 px): it scrolls sideways "
          "(laid out as written)" in err
      and "#f2 renders 3691 px wide in a 358 px column (min 3124 at 11 px)" in err
      and stub.paths().index(("POST", "/api/documents/check")) < stub.paths().index(("POST", "/api/documents/layout"))
      and len(layout_calls) == 1 and layout_calls[0]["auth"] == f"Bearer {KEY}"
      and layout_calls[0]["body"]["format"] == "native" and layout_calls[0]["body"]["markdown"].startswith("## X"),
      "check on today's F2 warns with its numbers after the server's check, and exits 0", repr(err))
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f2_today))]
rc, _, err = run("check", native, "--strict")
check(rc == 1 and "--strict: 2 drawn-layout warning(s)" in err, "check --strict exits 1 on a drawn warning",
      repr((rc, err)))
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f1))]
rc, _, err = run("check", native, "--strict")
check(rc == 0 and "warning" not in err and "turned down" not in err,
      "check on F1 (fitted, nothing crossing) prints nothing extra, even with --strict", repr(err))
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f1))]
rc, _, err = run("check", native, "--verbose")
check(rc == 0 and "note: #f1 turned down to fit 612: 406 px wide, 132 tall" in err and "warning" not in err,
      "--verbose notes a layout the fit changed, as information", repr(err))
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, measure(grid, busy))]
rc, _, err = run("check", native)
check(rc == 0 and "#grid is placed on a grid (`at`) 1180 px wide: it renders 999 px wide in a 612 px column "
                  "(min 999 at 11 px)" in err
      and "the diagram at line 60 has 5 edge crossings in the 612 px column (more than 3)" in err
      and "the diagram at line 60 has 1 overlapping labels in the 612 px column" in err
      and "the diagram at line 60 has 2 labels cut at the drawing's edge in the 612 px column" in err
      and "the diagram at line 60 has 1 edges drawn through a node in the 612 px column" in err
      and "358 px column (more than 3)" not in err,
      "an `at` grid wider than the column, crossings over 3, overlaps, cut labels and edges through nodes warn",
      repr(err))
# A block the web app could not lay out comes back with `failed` and no columns: check warns (readers see the
# couldn't-be-shown note), and --strict refuses; groups the layout drew without their box warn per column.
broken = {"id": "map", "line": 8, "kind": "flow", "title": "M", "row": False, "columns": [],
          "failed": "Not possible to find intersection inside of the rectangle"}
unboxed = {"id": "g3", "line": 30, "kind": "state", "title": "S", "row": False,
           "columns": [dict(col(612, 400), undrawnGroups=3), dict(col(358, 340), undrawnGroups=3)]}
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, measure(broken, unboxed))]
rc, _, err = run("check", native, "--strict")
check(rc == 1 and "note: warning: #map could not be laid out (Not possible to find intersection inside of the "
                  "rectangle): readers see \"This block couldn't be shown.\" in its place" in err
      and "#g3 draws 3 group(s) without their box in the 612 px column" in err
      and "#g3 draws 3 group(s) without their box in the 358 px column" in err
      and "--strict: 3 drawn-layout warning(s)" in err,
      "a block that could not be laid out, and groups drawn without their box, warn; --strict exits 1", repr(err))
# The layout call asks for the broad box (1152) beside 612 and 358. A timeline comes back with its axis per column:
# tick labels still on top of each other warn with their numbers; a bar label drawn outside its bar warns only
# when it collides (named once, with what it hits and the columns), else it is a --verbose note; thinned ticks are
# a --verbose note.
def html(column, ticks=None, outside=()):
    return {"column": column, "W": None, "H": None, "drawn": column, "floor": None, "fits": True, "way": "html",
            "per": None, "crossings": None, "throughNodes": None, "labelOverlaps": None, "cutLabels": None,
            "undrawnGroups": None, "ticks": ticks, "outsideLabels": list(outside)}
calm = {"axis": 1065, "total": 6, "shown": 6, "overlaps": 0, "overlapPx": 0, "pairs": []}
thinned = {"axis": 358, "total": 6, "shown": 5, "overlaps": 0, "overlapPx": 0, "pairs": []}
crowded = {"axis": 358, "total": 2, "shown": 2, "overlaps": 1, "overlapPx": 128,
           "pairs": [["The kickoff meeting with the whole team", "The release to every customer at once"]]}
freeze = {"lane": "Build", "label": "Deploy freeze window", "place": "before", "collides": False, "hits": []}
schema = {"lane": "Build", "label": "Schema", "place": "after", "collides": True, "hits": ['the bar "Migrate"']}
t8 = {"id": "t8", "line": 70, "kind": "timeline", "title": "T", "failed": None,
      "columns": [html(1152, calm, [freeze]), html(612, calm, [freeze]), html(358, thinned, [freeze, schema])]}
t7x = {"id": "t7x", "line": 90, "kind": "timeline", "title": "X", "failed": None,
       "columns": [html(1152, calm), html(612, calm), html(358, crowded)]}
t9 = {"id": "t9", "line": 110, "kind": "timeline", "title": "Calm", "failed": None,
      "columns": [html(c, calm, [freeze]) for c in (1152, 612, 358)]}
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, {"columns": [1152, 612, 358], "blocks": [t8, t7x, t9],
                                                         "violations": []})]
rc, _, err = run("check", native, "--verbose")
asked = [c["query"] for c in stub.calls if c["path"] == "/api/documents/layout"]
check(rc == 0 and asked == [{"widths": ["1152,612,358"]}]
      and "note: warning: #t8 draws 1 bar label(s) outside their bar that collide: "
          "'Schema' in 'Build' (beside it, past its end; runs into the bar \"Migrate\"; in the 358 px column)" in err
      and "note: #t8 sets 1 bar label(s) outside their bar (longer than it): 'Deploy freeze window'" in err
      and "note: #t9 sets 1 bar label(s) outside their bar (longer than it): 'Deploy freeze window'" in err
      and "note: warning: #t7x prints 1 pair(s) of tick labels on top of each other in the 358 px column (by up to "
          "128 px on a 358 px axis: 'The kickoff meeting with the whole team' and 'The release to every customer "
          "at once')" in err
      and "note: #t8 shows 5 of its 6 tick labels in the 358 px column, so none overlap" in err
      and "#t9" not in "".join(l for l in err.splitlines() if "warning:" in l)
      and err.count("warning:") == 2,
      "check asks for 1152, 612 and 358; a timeline's overlapping ticks and only its colliding outside labels warn "
      "with their numbers; labels beside their bar clear of everything and thinned ticks are --verbose notes",
      repr((asked, err)))
# A server older than `collides` sends outside labels without it: no per-label warning, only the note.
old_freeze = {k: v for k, v in freeze.items() if k not in ("collides", "hits")}
old_schema = {k: v for k, v in schema.items() if k not in ("collides", "hits")}
old = {"id": "t8", "line": 70, "kind": "timeline", "title": "T", "failed": None,
       "columns": [html(1152, calm, [old_freeze]), html(612, calm, [old_freeze]),
                   html(358, calm, [old_freeze, old_schema])]}
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, {"columns": [1152, 612, 358], "blocks": [old],
                                                         "violations": []})]
rc, _, err = run("check", native, "--strict")
check(rc == 0 and "warning:" not in err and "bar label" not in err,
      "an old layout route without `collides` gives no per-label warning, and --strict passes", repr(err))
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, {"columns": [1152, 612, 358], "blocks": [old],
                                                         "violations": []})]
rc, _, err = run("check", native, "--verbose")
check(rc == 0 and "warning:" not in err
      and "note: #t8 sets 2 bar label(s) outside their bar (longer than it): 'Deploy freeze window', 'Schema'" in err,
      "with --verbose, an old route's outside labels are one note per diagram", repr(err))
stub.reset()
rc, out, err = run("check", native, "--strict")
check(rc == 0 and "OK — would publish" in out and err.count("drawn-layout check was skipped") == 1
      and "has no /api/documents/layout (HTTP 404)" in err and "SIKSTACK_LIBRARY_WEB" in err,
      "a server without the layout route is one note and never fails check, even --strict", repr(err))
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f2_today))]
rc, _, err = run("check", native, SIKSTACK_LIBRARY_WEB=f"http://127.0.0.1:{stub.port2}")
check(rc == 0 and stub.hits_elsewhere >= 1 and ("POST", "/api/documents/layout") not in stub.paths(),
      "SIKSTACK_LIBRARY_WEB sends the layout call to the web app's own address", repr(err))
# The layout calls carry the Library key, so SIKSTACK_LIBRARY_WEB follows the server's own transport rule:
# https://, or plain http:// only to a local host. A refused address is one line before any request, and check's
# and save's own verdicts still print. The proxy points at the stub's second server, so a call that did go out
# would be counted there instead of leaving loopback.
fakebin = ROOT / "fakebin"  # render looks for node first; a refused address never reaches it
fakebin.mkdir(exist_ok=True)
(fakebin / "node").write_text("#!/bin/sh\nexit 2\n")
os.chmod(fakebin / "node", 0o755)
proxied = {"http_proxy": f"http://127.0.0.1:{stub.port2}", "HTTP_PROXY": f"http://127.0.0.1:{stub.port2}",
           "PATH": f"{fakebin}{os.pathsep}{os.environ.get('PATH', '')}"}
refused = {}
for web in ("http://203.0.113.9:3030", "http://library-web.example"):
    said = (f"the server {web} (SIKSTACK_LIBRARY_WEB) must be https:// (plain http:// only to localhost, 127.0.0.1, "
            "::1 or *.localhost): nothing was sent")
    for verb, extra in (("check", ()), ("save", ()), ("render", ("--out", str(ROOT / "refused")))):
        stub.reset()
        before = stub.hits_elsewhere
        rc, out, err = run(verb, native, *extra, SIKSTACK_LIBRARY_WEB=web, **proxied)
        lines = [line for line in err.splitlines() if said in line]
        verdict = {"check": rc == 0 and "OK — would publish" in out,
                   "save": rc == 0 and "saved:" in out and ("POST", "/api/documents") in stub.paths(),
                   "render": rc == 2 and err.strip() == f"sikstack library render: {said}"}[verb]
        refused[(web, verb)] = (len(lines) == 1 and verdict and stub.hits_elsewhere == before
                                and ("POST", "/api/documents/layout") not in stub.paths()
                                and ("POST", "/api/documents/layout/render") not in stub.paths(),
                                rc, stub.hits_elsewhere - before, err)
check(all(v[0] for v in refused.values()),
      "SIKSTACK_LIBRARY_WEB with plain http:// to a host that is not local is refused in one line, in the server "
      "rule's words, before any request, by check, save and render; check's and save's own verdicts still print",
      repr({k: v[1:] for k, v in refused.items() if not v[0]}))
probe = ("import json, os, sys\nsys.path.insert(0, sys.argv[1])\nfrom wf_library import Credential\n"
         "from wf_library_native import LibraryError\nfrom wf_library_docs import layout_credential\n"
         "cred = Credential('https://sikstack.com', 'default', 'k', 'test')\nout = []\n"
         "for web in sys.argv[2:]:\n    os.environ['SIKSTACK_LIBRARY_WEB'] = web\n"
         "    try:\n        out.append(layout_credential(cred).server)\n"
         "    except LibraryError as exc:\n        out.append('refused: ' + str(exc))\nprint(json.dumps(out))\n")
webs = ["http://127.0.0.1:3030", "http://sikstack.localhost:3030", "http://[::1]:3030", "https://library-web.example",
        "http://203.0.113.9:3030", "http://library-web.example", "ftp://library-web.example"]
p = subprocess.run([sys.executable, "-c", probe, str(PLUGIN / "scripts"), *webs], capture_output=True, text=True,
                   env=env_for(), timeout=60)
got = json.loads(p.stdout) if p.returncode == 0 else p.stderr
check(isinstance(got, list) and got[:4] == webs[:4] and all(g.startswith("refused: ") for g in got[4:])
      and "must be https://" in got[4] and "must be https://" in got[5],
      "SIKSTACK_LIBRARY_WEB takes https:// and plain http:// to 127.0.0.1, ::1 and *.localhost, and refuses plain "
      "http:// to any other host", repr(got))
stub.reset()
rc, _, err = run("check", note_file("plain.md", "# Plain\n\nbody\n"), "--tag", "a,b")
check(rc == 0 and ("POST", "/api/documents/layout") not in stub.paths() and "drawn-layout" not in err,
      "a markdown document is not laid out", repr(err))
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f2_today))]
rc, _, err = run("save", native)
check(rc == 0 and "#f2 renders 3691 px wide" in err
      and stub.paths().index(("POST", "/api/documents/layout")) < stub.paths().index(("POST", "/api/documents")),
      "save warns the same, before it posts, and still saves", repr((rc, stub.paths())))
stub.reset()
rc, _, err = run("render", native, "--out", str(ROOT / "pngs"), PATH="/nonexistent")
check(rc == 2 and "render needs Node.js" in err and len(err.strip().splitlines()) == 1 and not stub.calls,
      "render on a machine without Node says so in one line", repr(err))
stub.reset()
rc, _, err = run("render", note_file("plain2.md", "# Plain\n\nbody\n"), "--format", "md", "--tag", "a,b",
                 "--out", str(ROOT / "p"))
check(rc == 1 and "render draws a native document's diagrams" in err and not stub.calls,
      "render refuses a document given as markdown before any request", repr(err))
rc, _, err = run("render", note_file("plain3.md", "# A note\n\nSome text, and no drawing.\n"),
                 "--out", str(ROOT / "p3"))
check(rc == 1 and "this file is markdown" in err and not stub.calls,
      "render refuses a headerless markdown note (no diagram fence) as markdown, before any request", repr(err))
for name, text, why in (
    ("h1draft.md", "# A note\n\n```diagram #f\nkind: flow\nnodes:\n  - {id: a, label: A}\n```\n", "a level-1 heading"),
    ("setext.md", "A note\n======\n\n```diagram #f\nkind: flow\nnodes:\n  - {id: a, label: A}\n```\n",
     "an underlined level-1 heading"),
    ("quoted.md", "## How to draw\n\n````md\n```diagram #f\nkind: flow\n```\n````\n", "a diagram fence quoted in another"),
    ("other.md", "## Code\n\n```diagram-notes\nnot a drawing\n```\n", "a `diagram-notes` fence"),
):
    rc, _, err = run("render", note_file(name, text), "--out", str(ROOT / "p4"))
    check(rc == 1 and "this file is markdown" in err and not stub.calls,
          f"render reads a headerless file with {why} as markdown, before any request", repr(err))
# A draft needs no flags: no header is native, and no title or tags is "Draft", tagged draft, render (render only
# draws; nothing is written). fakebin's node exits 2, so the run stops at the driver, after both routes answered.
stub.reset()
stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f1))]
stub.queue[("POST", "/api/documents/layout/render")] = [(200, {"page": "<html></html>"})]
draft = note_file("draft.md", "## Flow {#flow}\n\n```diagram #f1\nkind: flow\nnodes:\n  - {id: a, label: A}\n```\n")
rc, _, err = run("render", draft, "--out", str(ROOT / "draft-pngs"),
                 PATH=f"{fakebin}{os.pathsep}{os.environ.get('PATH', '')}")
posted = [c["body"] for c in stub.calls if c["path"] == "/api/documents/layout"]
check(rc == 2 and "WebKit driver failed" in err and posted and posted[0]["title"] == "Draft"
      and posted[0]["tags"] == ["draft", "render"] and posted[0]["format"] == "native"
      and posted[0]["markdown"].startswith("## Flow"),
      "render draws a draft with no header, title or tags: native, \"Draft\", tagged draft, render",
      repr((rc, err, posted[:1])))
# The page is asked at the columns the numbers came back at: the broad box too, or only 612 and 358 from a route
# that predates it.
for answered, want in (([1152, 612, 358], "1152,612,358"), ([612, 358], "612,358")):
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, {"columns": answered, "blocks": [
        {**f1, "columns": [col(c, 406) for c in answered]}], "violations": []})]
    stub.queue[("POST", "/api/documents/layout/render")] = [(200, {"page": "<html></html>"})]
    run("render", draft, "--out", str(ROOT / "draft-pngs"), PATH=f"{fakebin}{os.pathsep}{os.environ.get('PATH', '')}")
    pages = [c["query"] for c in stub.calls if c["path"] == "/api/documents/layout/render"]
    check(pages == [{"widths": [want]}], f"render asks for the page at the columns measured ({want})", repr(pages))
stub.reset()
rc, _, err = run("check", draft)
check(rc == 1 and "no title" in err, "check still needs a title for the same draft", repr((rc, err)))

# 14. The guide names only flags the verbs register.
rc, guide, _ = run("guide", cwd=NOWHERE)
flags = set(re.findall(r"(?<![\w-])(--[a-z][a-z-]+)", guide))
registered = set()
for v in ("login", "init", "signup", "logout", "whoami", "config", "guide", "save", "check", "render", "search", "list",
          "read", "share", "projects", "usage"):
    registered |= set(re.findall(r"(?<![\w-])(--[a-z][a-z-]+)", run(v, "--help", cwd=NOWHERE)[1]))
shares = re.findall(r"sikstack library share (\S+) (\S+)", guide)
check(rc == 0 and flags <= registered and shares and all(s in ("members", "link", "public") for _, s in shares),
      "every flag the guide names is registered, and its share example is TARGET STATE",
      f"unregistered={sorted(flags - registered)} shares={shares}")
check("/@<org>/<project>/books/<book>/<chapter>" in guide and "book_url" in guide and "chapter_url" in guide,
      "the guide names the book reader's URL pattern and that save returns book_url and chapter_url",
      str([line for line in guide.splitlines() if "books/" in line]))

# 15. The key never appears in any output of this run.
check(not any(KEY in o or ENVKEY in o for o in OUTPUTS), "no output line, error or --json payload holds the key",
      str([o[:80] for o in OUTPUTS if KEY in o or ENVKEY in o][:2]))
