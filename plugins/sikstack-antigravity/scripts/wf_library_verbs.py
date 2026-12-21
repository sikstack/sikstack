"""The Library's nine verbs under `sikstack library`: `save`, `check`, `render`, `search`, `list`, `read`, `share`, `projects`
and `usage`. The knowledge CLI's knowledge.py (cli/src/knowledge_cli/), ported in behaviour onto wf_library's
credential and transport (`require_credential`, `library_call`), so it needs only the standard library and no
workspace.

Two output contracts. stdout is the answer: with `--json` the server's payload verbatim, else a short human rendering.
Errors are never JSON: one line (a 422's list: one line per violation) on stderr and a non-zero exit, so an agent
branches on the exit code.

The write rule (`save`, the only verb that changes anything): a failure before the connection's set-up finished is
"not sent" and is the truth; any later failure means the request may have landed, so the target path is read back
(`verify_save`) and the save is reported as saved when its body is there, never as "cannot reach", and never re-sent.
A 3xx is never followed (wf_library), and a move to another origin names it.

Tags (2-5, lowercase-kebab) and the project name are checked before sending, so neither arrives as a raw 422; the
project defaults to the git repo's directory name (the same default `/sikstack:explain` uses), else the knowledge CLI's
imported `api.project`, else `default`. Those rules, the body's preparation and the layout check are
wf_library_docs.py's."""
from __future__ import annotations

import argparse
import json
import os
import sys

from wf_library_core import PROG, LibraryUnreachable, note
from wf_library import library_call, refusal, require_credential, unreachable
from wf_library_native import BOOK_KINDS, LibraryError, rejected_message, warning_lines

from wf_library_docs import (
    _block_name, _by_path, _conflict, default_project, _detail_of, _doc_line, document_body, drawn_layout, emit, _fail,
    _get, _json_of, LAYOUT_AT, layout_credential, MAX_TAGS, MIN_TAGS, _params, publish_fields, _raw_detail,
    _render_name, RENDER_PATH, save_rel_path, SHARE_STATES, slug_warning, _snippet_line, _unconfirmed,
    validate_project, verify_save, WEB_ENV,
)


# ---------------------------------------------------------------------------
# The verbs.

def cmd_save(args, cred=None) -> int:
    """Save a document to the Library.

The body comes from a file (or - for stdin) and starts at its # H1: the API writes the frontmatter itself. Tags are
required, 2-5 of them, in lowercase-kebab. The project defaults to this git repo's directory name, the same default
/sikstack:explain uses, so both file a repo's notes together.

The only verb that writes, and so the only one careful about not being answered: a failure before the connection was
set up is reported as not sent; if the request went out and the reply was lost, the document may be saved, so the
target path is read back and reported as it is, never as a failure to reach the server, and never re-sent."""
    try:
        fields = publish_fields(args, verb="save")
    except LibraryError as exc:
        raise _fail(None, "save", str(exc))
    slug_line = slug_warning(fields)
    if slug_line:
        note(f"warning: {slug_line}")
    if cred is None:
        cred = require_credential(args, "save")
    drawn_layout(cred, document_body(fields), "save")  # warnings only: a save is never held back by a drawing
    lost_reply = None
    try:
        answer = library_call(cred, "POST", "/api/documents", body=document_body(fields))
    except LibraryUnreachable as exc:
        if not exc.sent:
            raise _fail(cred, "save", f"{unreachable(cred, exc)}: nothing was sent")
        if fields["extra"]:
            raise _fail(cred, "save", _unconfirmed(
                exc, f"This publish cannot be read back by {PROG}. Check with `{PROG} list --project "
                     f"{fields['project']}` before re-running; re-sending blind can add an unwanted version."))
        rel = save_rel_path(project=fields["project"], title=fields["title"], date=args.date, slug=args.slug)
        payload = verify_save(cred, rel_path=rel, markdown=fields["markdown"], cause=exc)
        lost_reply = str(exc)
    else:
        if answer.status == 409:
            raise _fail(cred, "save", _conflict(_detail_of(answer)))
        if answer.status == 422:
            rejected = rejected_message(_raw_detail(answer))
            if rejected:
                raise _fail(cred, "save", rejected)
        if not 200 <= answer.status < 300:
            raise _fail(cred, "save", refusal(cred, answer))
        payload = _json_of(cred, "save", answer)
    if lost_reply:
        note(f"the server never answered the save ({lost_reply}), but the document IS there — verified by reading "
             f"{payload.get('rel_path')} back. Nothing was re-sent, so there is no duplicate and no extra version. The "
             "write is durable. What follows is that read-back document, not the lost write response, so it carries "
             "no `url` or `share` field.")
    for line in warning_lines(payload):
        note(f"warning: {line}")
    if emit(payload, args.json):
        return 0
    print(f"saved: {payload.get('title')}")
    print(f"  id:   {payload.get('id')}")
    print(f"  path: {payload.get('rel_path')}")
    if payload.get("url"):
        print(f"  url:  {payload.get('url')}")
    for key, label in (("book_url", "book"), ("chapter_url", "chapter")):  # a chapter's place in its book's reader
        if isinstance(payload.get(key), str) and payload[key]:
            print(f"  {label}: {payload[key]}")
    if payload.get("share"):
        print(f"  share: {payload.get('share')}  (change it: {PROG} share {payload.get('rel_path')} members|link|public)")
    print(f"  read: {PROG} read {payload.get('id')}")
    if payload.get("assigned_ids"):
        print(f"  ids assigned by the server: {len(payload['assigned_ids'])}")
    return 0


def cmd_check_publish(args) -> int:
    """Check a document as save would publish it, without publishing anything.

Same file, same flags, same body as save; the server validates it exactly as a publish (POST /api/documents/check)
and writes nothing: no document, no version, no project, no usage.

Exit codes, for an agent to branch on:
  0  ok: it would publish (one line: the rel_path and version it would make)
  1  it would be refused: a 422 (every violation, with line and column) or a 409 (the conflict, and the fix), or a
     local check like the tag rule
  2  no verdict: no key or the key refused, the server could not be reached, or it answered something else (a server
     without check included)

With --json, an ok prints the server's 200 verbatim; a refusal stays on stderr, like every error.

A native document's diagrams are then laid out as the reader lays them out (POST /api/documents/layout, on the web
app: $SIKSTACK_LIBRARY_WEB when it is not the server) and each one that still does not draw well gets one warning line
on stderr, with its numbers, in the 1152 px broad box (a figure out of the text column on a desktop window), the
612 px desktop column and the 358 px phone column:
  #f2 renders 3691 px wide in a 612 px column (min 3124 at 11 px), as written: it scrolls sideways
  (also: an `at` grid wider than the column, more than 3 edge crossings, overlapping or cut labels, edges through a
  node, a timeline's tick labels on top of each other, and each timeline bar label drawn outside its bar). Warnings
  keep exit 0; --strict makes them exit 1. A layout the fit changed to fit (wrapped into rows, turned down, stacked by
  group) and a timeline's thinned ticks are notes only with --verbose. A layout route that cannot be reached is one
  note line."""
    try:
        fields = publish_fields(args, verb="check")
    except LibraryError as exc:
        raise _fail(None, "check", str(exc))
    slug_line = slug_warning(fields)
    if slug_line:
        note(f"warning: {slug_line}")
    try:
        cred = require_credential(args, "check")
    except SystemExit as exc:
        print(exc.code, file=sys.stderr)
        return 2

    def no_verdict(line: str) -> int:
        print(f"{PROG} check: {line}".replace(cred.key, "<key>"), file=sys.stderr)
        return 2
    try:
        answer = library_call(cred, "POST", "/api/documents/check", body=document_body(fields))
    except LibraryUnreachable as exc:
        return no_verdict(unreachable(cred, exc))  # a check writes nothing: a lost reply is simply no verdict
    if answer.status in (409, 422):
        detail = _detail_of(answer)
        if answer.status == 422:
            message = rejected_message(_raw_detail(answer), dry_run=True) or \
                f"the server would reject this publish: {answer.detail() or 'HTTP 422'}"
        elif isinstance(detail, dict) and detail.get("message"):
            message = f"a publish would be refused: {detail['message']}"
            if detail.get("hint"):
                message += f"\n  {detail['hint']}"
        else:
            message = f"a publish would be refused: {answer.detail() or 'HTTP 409'}"
        print(f"{PROG} check: {message}", file=sys.stderr)
        return 1
    if answer.status in (404, 405):
        return no_verdict(f"{cred.server} has no /api/documents/check (HTTP {answer.status}): the server predates "
                          "check, so nothing was checked")
    if not 200 <= answer.status < 300:
        return no_verdict(refusal(cred, answer) + ": no verdict")
    if answer.payload is None and answer.raw.strip():
        return no_verdict(f"sikstack answered HTTP {answer.status}, but the answer was not JSON: no verdict")
    payload = answer.payload or {}
    for line in warning_lines(payload):
        note(f"warning: {line}")
    drawn = drawn_layout(cred, document_body(fields), "check", verbose=args.verbose)
    if not emit(payload, args.json):
        print(f"OK — would publish {payload.get('rel_path')} (v{payload.get('version')})")
    if drawn and args.strict:
        print(f"{PROG} check: --strict: {drawn} drawn-layout warning(s) above", file=sys.stderr)
        return 1
    return 0


def cmd_render(args) -> int:
    """Draw a native document's diagrams as the reader draws them, into PNGs, without publishing anything.

Writes <block-id>-1152.png, <block-id>-612.png and <block-id>-358.png into --out for every diagram block (a block
without an id is dg-<n>, its place among the diagrams): the broad box, the desktop column and the phone column, each
at the width the reader draws it (the drawn widths `check` reports). Same file and flags as check, but a draft needs none of them: a file that
names no format, opens a diagram block and has no level-1 heading is native (a markdown note is refused as markdown),
and one with no title or tags is sent as "Draft" tagged draft, render. The body is admitted
by the server's own check (the Library key; nothing is written), laid out by the web app (POST /api/documents/layout/render, at
$SIKSTACK_LIBRARY_WEB when it is not the server) and shot here in WebKit 18.2 by the design check's driver
(templates/design/render.mjs: playwright-core 1.49.1, installed on first use into the user's cache or
$SIKSTACK_WEBKIT_HOME, about 250 MB on disk). No web sign-in. Needs Node.js (node on PATH).

Exit 0: every PNG written. 1: the document would be refused, or a block could not be shot. 2: no key, the server or
the web app unreachable, no Node, or the WebKit driver failing."""
    import shutil
    import subprocess
    import tempfile
    from pathlib import Path
    try:
        fields = publish_fields(args, verb="render", draft=True)
    except LibraryError as exc:
        raise _fail(None, "render", str(exc))
    body = document_body(fields)
    if body.get("format") != "native":
        raise _fail(None, "render", "render draws a native document's diagrams: this file is markdown (pass --format "
                                    "native, or give it a `format: native` header)")
    if not body.get("new_version"):
        body["overwrite"] = True  # a render of a document already published is not a conflict: nothing is written
    node = shutil.which("node")
    if not node:
        print(f"{PROG} render: render needs Node.js to drive WebKit, and there is no `node` on PATH", file=sys.stderr)
        return 2
    try:
        cred = require_credential(args, "render")
        web = layout_credential(cred)
    except LibraryError as exc:
        print(f"{PROG} render: {exc}", file=sys.stderr)
        return 2
    except SystemExit as exc:
        print(exc.code, file=sys.stderr)
        return 2

    def call(path):
        """The route's 200, else (exit code, line)."""
        try:
            answer = library_call(web, "POST", path, body=body)
        except LibraryUnreachable as exc:
            return None, (2, f"{web.server} could not be reached ({exc})")
        if answer.status == 422:
            return None, (1, rejected_message(_raw_detail(answer), dry_run=True) or
                          f"the server would reject this document: {answer.detail() or 'HTTP 422'}")
        if answer.status == 409:
            return None, (1, f"a publish would be refused: {answer.detail() or 'HTTP 409'}")
        if answer.status in (404, 405):
            hint = "" if os.environ.get(WEB_ENV) else f"; on a local stack, set {WEB_ENV} to the web app's address"
            return None, (2, f"{web.server} has no {path} (HTTP {answer.status}){hint}")
        if answer.status != 200:
            return None, (2, refusal(web, answer))
        return answer, None
    measured, failed = call(LAYOUT_AT)
    if not failed:
        # the page draws every column the numbers came back at (a route that predates the broad box: 612 and 358)
        widths = [c for c in (measured.payload or {}).get("columns") or [] if isinstance(c, int)] or [612, 358]
        page, failed = call(f"{RENDER_PATH}?widths={','.join(map(str, widths))}")
    if failed:
        print(f"{PROG} render: {failed[1]}".replace(cred.key, "<key>"), file=sys.stderr)
        return failed[0]
    blocks = (measured.payload or {}).get("blocks") or []
    if not blocks:
        print("no diagram blocks: nothing to render")
        return 0
    failed = [f"{_block_name(b)}: not drawn: it could not be laid out ({b['failed']})" for b in blocks if b.get("failed")]
    frames = []
    for i, block in enumerate(blocks):
        for col in block.get("columns") or []:
            frames.append({"frame": f"{_render_name(block, i)}-{col['column']}", "width": col["column"],
                           "drawn": col.get("drawn"), "name": _block_name(block)})
    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    driver = Path(__file__).resolve().parent.parent / "templates" / "design" / "render.mjs"
    with tempfile.TemporaryDirectory(prefix="sikstack-render-") as scratch:
        html, listed = Path(scratch) / "page.html", Path(scratch) / "frames.json"
        html.write_bytes(page.raw)
        listed.write_text(json.dumps(frames), encoding="utf-8")
        run = subprocess.run([node, str(driver), "--html", str(html), "--frames", str(listed), "--out", str(out)],
                             capture_output=True, text=True)
    for line in (run.stderr or "").splitlines():
        if line.strip():
            print(line, file=sys.stderr)
    result = None
    for line in reversed((run.stdout or "").splitlines()):
        try:
            result = json.loads(line)
            break
        except ValueError:
            continue
    if run.returncode == 2 or not isinstance(result, dict):
        print(f"{PROG} render: the WebKit driver failed (exit {run.returncode}): nothing was drawn", file=sys.stderr)
        return 2
    shots = {s["frame"]: s for s in result.get("shots") or []}
    if args.json:
        print(json.dumps({"out": str(out), "engine": result.get("engine"), "not_drawn": failed, "frames": [
            {**f, "file": shots[f["frame"]]["file"] if f["frame"] in shots else None,
             "png_width": shots[f["frame"]]["width"] if f["frame"] in shots else None,
             "png_height": shots[f["frame"]]["height"] if f["frame"] in shots else None} for f in frames]}, indent=2))
    else:
        print(f"rendered {len(shots)} of {len(frames)} drawing(s) into {out} ({result.get('engine')})")
        for line in failed:
            print(f"  {line}")
        for f in frames:
            s = shots.get(f["frame"])
            if s:
                print(f"  {f['frame']}.png  {round(s['width'])} x {round(s['height'])}  ({f['name']}, drawn "
                      f"{f['drawn']} px in the {f['width']} px column)")
            else:
                print(f"  {f['frame']}.png  not drawn: the page has no such frame")
    return 0 if run.returncode == 0 else 1


def cmd_search(args) -> int:
    """Full-text and semantic search across the Library. Any query is safe to type: the server quotes every token."""
    cred = require_credential(args, "search")
    payload = _get(cred, "search", "/api/search", _params(q=args.query, project=args.project, tag=args.tag,
                                                          limit=args.limit))
    if emit(payload, args.json):
        return 0
    results = payload.get("results") or []  # `results`, not `items`: search's shape
    if not results:
        print(f"no results for {args.query!r}")
        return 0
    print(f"{payload.get('total', len(results))} result(s) for {args.query!r} ({payload.get('mode', 'bm25')}):")
    for result in results:
        print(_doc_line(result))
        snippet = _snippet_line(result.get("snippet", ""))
        if snippet:
            print(f"       {snippet}")
    return 0


def cmd_list(args) -> int:
    """List documents, newest first."""
    cred = require_credential(args, "list")
    payload = _get(cred, "list", "/api/documents", _params(project=args.project, tag=args.tag, limit=args.limit,
                                                           offset=args.offset))
    if emit(payload, args.json):
        return 0
    items = payload.get("items") or []  # `items`, not `results`: list's shape
    total = payload.get("total", len(items))
    if not items:
        print("no documents" + (" match that filter" if args.project or args.tag else " yet"))
        return 0
    for doc in items:
        print(_doc_line(doc))
    if len(items) < total:
        print(f"\n{len(items)} of {total} — pass --offset {args.offset + len(items)} for more")
    return 0


def cmd_read(args) -> int:
    """Print a document as saved, ready to edit and save again.

Takes an id or a rel_path. A native document (a book chapter included) prints its stored source: the `---` header,
the `{#id}` block and section ids, `chapter:` and `doc:` links, the blocks, exactly as published, so
`sikstack library read 42 > chapter.md` is the file to refresh and save back. A markdown document prints the body
the API stored (no frontmatter, starting at the H1), so `sikstack library read 42 > doc.md` and
`sikstack library save doc.md` round-trip. --source is kept as an alias (a markdown document has no source: refused)."""
    cred = require_credential(args, "read")
    target = args.id_or_path
    path = f"/api/documents/{target}" if target.isdigit() else _by_path(target)  # a rel_path is never all digits
    try:
        answer = library_call(cred, "GET", path)
    except LibraryUnreachable as exc:
        raise _fail(cred, "read", unreachable(cred, exc))
    if answer.status == 404:
        raise _fail(cred, "read", f"{answer.detail() or f'no document {target!r}'} — `{PROG} list` shows the ids and "
                                  "rel_paths you can read")
    if not 200 <= answer.status < 300:
        raise _fail(cred, "read", refusal(cred, answer))
    payload = _json_of(cred, "read", answer)
    if emit(payload, args.json):
        return 0
    markdown = payload.get("markdown") or ""
    if payload.get("source"):  # a native document: its stored file, never the flattened search text
        markdown = payload["source"]
    elif args.source:
        raise _fail(cred, "read", f"{target} is not a native document — it has no source (drop --source)")
    print(markdown, end="" if markdown.endswith("\n") else "\n")
    return 0


def cmd_share(args) -> int:
    """Set who reads one document or one book: members, link or public.

TARGET is a document's rel_path (as `sikstack library list` prints it, with its / and extension) or a book's slug (in
--project, else this repo's project). A chapter has no sharing of its own: naming one sets its book's. link prints the
link anyone can read signed out; turning it off (members or public) kills that link, and turning it on again makes a
new one. public is the org owner's act."""
    target = args.target
    is_document = "/" in target
    body = {"state": args.state}
    if is_document:
        body["document"] = target
    else:
        try:
            project = validate_project(args.project or default_project(args), derived=not args.project)
        except LibraryError as exc:
            raise _fail(None, "share", str(exc))
        body.update({"book": target, "project": project})
    cred = require_credential(args, "share")
    try:
        answer = library_call(cred, "POST", "/api/share", body=body)
    except LibraryUnreachable as exc:
        if not exc.sent:
            raise _fail(cred, "share", f"{unreachable(cred, exc)}: nothing was sent")
        raise _fail(cred, "share", f"{unreachable(cred, exc)}: the request was sent, so the share may have changed; "
                                   f"setting it again is safe (`{PROG} share {target} {args.state}`)")
    if not 200 <= answer.status < 300:
        raise _fail(cred, "share", refusal(cred, answer))
    payload = _json_of(cred, "share", answer)
    if emit(payload, args.json):
        return 0
    share = payload.get("share") or {}
    what = "book" if share.get("kind") == "book" else "document"
    print(f"{what} {payload.get('key')} ({payload.get('project')}): {share.get('state')}")
    if share.get("url"):
        print(f"  link: {share['url']}")
    return 0


def cmd_projects(args) -> int:
    """List the projects you have saved documents under, with counts."""
    cred = require_credential(args, "projects")
    payload = _get(cred, "projects", "/api/projects")
    if emit(payload, args.json):
        return 0
    projects = payload.get("projects") or []
    if not projects:
        # A GROUP BY over documents, not a registry: a project with no document yet is absent.
        print("no documents yet — projects appear here once you save one")
        return 0
    width = max(len(str(p.get("project", ""))) for p in projects)
    for project in projects:
        print(f"{str(project.get('project', '?')):<{width}}  {project.get('count', 0):>4} document(s)  "
              f"latest {project.get('latest_date', '-')}")
    return 0


def cmd_usage(args) -> int:
    """Show your org's usage totals, with the same Library key (GET /api/usage): no session needed."""
    cred = require_credential(args, "usage")
    payload = _get(cred, "usage", "/api/usage", _params(days=args.days))
    if emit(payload, args.json):
        return 0
    # Totals only: daily_counts is the web chart's zero-filled series; --json has it.
    totals = payload.get("totals") or {}
    print(f"usage, last {args.days} day(s):")
    print(f"  documents saved:   {totals.get('documents_created', 0)}")
    print(f"  documents deleted: {totals.get('documents_deleted', 0)}")
    print(f"  searches:          {totals.get('searches', 0)}")
    print(f"  total events:      {totals.get('total', 0)}")
    return 0


# ---------------------------------------------------------------------------
# The parser: the knowledge CLI's flags (its --base-url is --server, from wf_library's common flags).

def _add_json(p) -> None:
    p.add_argument("--json", action="store_true",
                   help="print the server's response verbatim as JSON (errors stay on stderr)")


def _add_publish_args(p) -> None:
    """save's arguments, shared with check (its dry run) so the two never drift."""
    p.add_argument("file", metavar="FILE", help="the file to publish, or - for stdin")
    p.add_argument("--title", help="document title (default: the body's first # H1)")
    p.add_argument("--tag", action="append", metavar="TAG",
                   help=f"a tag, lowercase-kebab. {MIN_TAGS}-{MAX_TAGS} required. Repeatable, and comma-separated values "
                        "are split (--tag python,testing)")
    p.add_argument("--project", help="project to file it under (default: this git repo's directory name)")
    p.add_argument("--source-repo", help="where it came from (default: this git repo's directory name)")
    p.add_argument("--slug", help="url slug, lowercase-kebab (default: from the title)")
    p.add_argument("--date", metavar="YYYY-MM-DD", help="document date (default: today)")
    p.add_argument("--overwrite", action="store_true", help="replace an existing document at the same path")
    p.add_argument("--share", choices=SHARE_STATES,
                   help="who reads it: members (your org), link (anyone with its link) or public; a chapter sets its "
                        "book's. Default: a new item starts at its project's default, an existing one keeps its state")
    p.add_argument("--format", choices=("md", "native", "html"),
                   help="md (default) or native (a native chapter; a file whose header says `format: native` is "
                        "detected without it). html is retired: sikstack no longer accepts HTML explainers")
    p.add_argument("--co-authored-by", metavar="NAME <EMAIL>",
                   help="the bare attribution of the model that did the work; the API prepends `Co-Authored-By: `")
    p.add_argument("--summary", help="a native chapter's one-line lede (default: the header's)")
    p.add_argument("--lang", help="the chapter's language, e.g. en or ko (default: the header's)")
    p.add_argument("--translated-from", metavar="LANG@V", help="this is a translation of that language's version, e.g. en@2")
    p.add_argument("--subject", help="a loose document's by-subject label (general-learning mode); default: the header's")
    p.add_argument("--book", metavar="SLUG", help="place this as a chapter of that book (needs --chapter)")
    p.add_argument("--chapter", metavar="KEY", help="the chapter key within the book (needs --book)")
    p.add_argument("--position", type=float, help="where a NEW chapter goes in the book (default: appended at the end)")
    p.add_argument("--book-title", help="a NEW book's title (default: its slug)")
    p.add_argument("--book-kind", choices=BOOK_KINDS, help="a NEW book's kind (required when the book does not exist yet)")
    p.add_argument("--book-subject", help="a NEW subject book's subject label")
    p.add_argument("--chapter-title", help="a NEW chapter's title in the book's table of contents")
    p.add_argument("--chapter-source", action="append", metavar="KEY=VALUE",
                   help="where a NEW chapter came from, e.g. phase=P8 or slice=P8.S2 (repeatable)")
    p.add_argument("--asset", action="append", metavar="NAME=PATH",
                   help="attach an image the chapter references as asset:NAME (repeatable; png, jpeg, webp or gif, "
                        "sniffed from the file's first bytes)")
    p.add_argument("--new-version", action="store_true",
                   help="publish as the next version of the existing document (matched by project and slug)")
    p.add_argument("--rel-path", help=f"with --new-version: the document to supersede, as `{PROG} list` prints it")


def register_verbs(verb) -> None:
    """Add the nine verbs through wf_library's verb(name, help, func)."""

    def described(p, func):
        p.description = func.__doc__
        p.formatter_class = argparse.RawDescriptionHelpFormatter
        return p

    p = described(verb("save", "Save a document (2-5 tags required)", cmd_save), cmd_save)
    _add_publish_args(p)
    _add_json(p)
    p = described(verb("check", "Check a document as save would publish it, writing nothing (exit 0 ok, 1 refused, "
                       "2 no verdict)", cmd_check_publish), cmd_check_publish)
    _add_publish_args(p)
    _add_json(p)
    p.add_argument("--strict", action="store_true",
                   help="exit 1 when a diagram still does not draw well (the drawn-layout warnings)")
    p.add_argument("--verbose", action="store_true",
                   help="also note each diagram the fit laid out again (wrapped, turned down, stacked), and each "
                        "timeline's thinned ticks")
    p = described(verb("render", "Draw a native document's diagrams into PNGs at 1152, 612 and 358 px, publishing nothing",
                       cmd_render), cmd_render)
    _add_publish_args(p)
    p.add_argument("--out", required=True, metavar="DIR", help="the folder the PNGs go to (made when missing)")
    _add_json(p)
    p = described(verb("search", "Search the Library", cmd_search), cmd_search)
    p.add_argument("query", metavar="QUERY", help="what to look for")
    p.add_argument("--project", help="only this project")
    p.add_argument("--tag", help="only documents with this tag")
    p.add_argument("--limit", type=int, help="how many results (1-50, default 10)")
    _add_json(p)
    p = described(verb("list", "List documents, newest first", cmd_list), cmd_list)
    p.add_argument("--project", help="only this project")
    p.add_argument("--tag", help="only documents with this tag")
    p.add_argument("--limit", type=int, help="how many (1-200, default 50)")
    p.add_argument("--offset", type=int, default=0, help="skip this many")
    _add_json(p)
    p = described(verb("read", "Print a document as saved: a native one's source, a markdown one's body", cmd_read),
                  cmd_read)
    p.add_argument("id_or_path", metavar="ID_OR_PATH",
                   help=f"a document id, or the rel_path that `{PROG} list` prints (project/YYYY-MM-DD-slug.md — the "
                        "full path, not a bare slug)")
    p.add_argument("--source", action="store_true",
                   help="the default for a native document (its whole stored file: header, ids, links); kept as "
                        "an alias, refused for a markdown document")
    _add_json(p)
    p = described(verb("share", "Set who reads a document or book: members, link or public", cmd_share), cmd_share)
    p.add_argument("target", metavar="TARGET", help="a document's rel_path (project/YYYY-MM-DD-slug.md) or a book's slug")
    p.add_argument("state", choices=SHARE_STATES, help="members, link or public")
    p.add_argument("--project", help="a book's project (default: this repo's)")
    _add_json(p)
    p = described(verb("projects", "List projects you have saved under, with document counts", cmd_projects),
                  cmd_projects)
    _add_json(p)
    p = described(verb("usage", "Show your org's usage totals (the same Library key)", cmd_usage), cmd_usage)
    p.add_argument("--days", type=int, default=30, help="window in days (1-365, default 30)")
    _add_json(p)

