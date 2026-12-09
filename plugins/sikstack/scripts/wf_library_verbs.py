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
imported `api.project`, else `default`."""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
from urllib.parse import quote

from wf_library import (PROG, LibraryUnreachable, library_call, note, refusal, require_credential, stored_project,
                        unreachable)
from wf_library_native import BOOK_KINDS, LibraryError, build_fields, rejected_message, split_header, warning_lines

_TAG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")  # server/documents.py: the tag charset (the slug's too)
_PROJECT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")  # server/documents.py: the project charset
PROJECT_NAME_MAX = 200  # server/project_names.py
MIN_TAGS, MAX_TAGS = 2, 5  # server/documents.py: on every write
SLUG_MAX = 80  # server/documents.py: slugify's cap
DEFAULT_PROJECT = "default"  # the org's signup-provisioned project
SHARE_STATES = ("members", "link", "public")
_MARK_RE = re.compile(r"</?mark>")
HTML_RETIRED = ('format "html" is retired: sikstack no longer accepts HTML explainers. '
                'Publish the page as a native chapter (--format native) or as markdown (--format md).')


# ---------------------------------------------------------------------------
# Where am I.

def repo_root(start=None):
    """The git working tree's root (a `.git` file counts: a worktree or submodule), or None; no git process."""
    path = os.path.abspath(start or os.getcwd())
    while True:
        if os.path.exists(os.path.join(path, ".git")):
            return path
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def default_project(args=None) -> str:
    """The knowledge CLI's default: the git repo's directory name; outside a repo, the project its `init --project`
    configured (`api.project`, imported with its key: wf_library.stored_project), else `default`."""
    root = repo_root()
    if root:
        return os.path.basename(root)
    stored = stored_project(getattr(args, "server", None), getattr(args, "data_dir", None))
    if stored and len(stored) <= PROJECT_NAME_MAX and _PROJECT_RE.match(stored):
        return stored
    return DEFAULT_PROJECT


def default_source_repo() -> str:
    return os.path.basename(repo_root() or os.getcwd())


# ---------------------------------------------------------------------------
# Input.

def _kebab(value: str) -> str:
    """slugify's charset collapse, for suggestions only (never applied silently)."""
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def parse_tags(values) -> list:
    """`--tag a --tag b` and `--tag a,b` both mean ["a", "b"]."""
    tags = []
    for value in values or []:
        tags.extend(part.strip() for part in value.split(",") if part.strip())
    return tags


def validate_tags(tags: list) -> list:
    if not MIN_TAGS <= len(tags) <= MAX_TAGS:
        got = ", ".join(repr(t) for t in tags) if tags else "none"
        raise LibraryError(
            f"a document needs {MIN_TAGS}-{MAX_TAGS} tags; you gave {len(tags)} ({got}). Tags are how you find it "
            "again — pass them with `--tag python --tag testing` or `--tag python,testing`.")
    for tag in tags:
        if not _TAG_RE.match(tag):
            suggestion = _kebab(tag)
            hint = f" — try `--tag {suggestion}`" if suggestion else ""
            raise LibraryError(f"invalid tag {tag!r}: tags are lowercase letters, digits and single dashes "
                               f"(a-z, 0-9, `-`){hint}")
    return tags


def validate_project(name: str, *, derived: bool) -> str:
    if len(name.strip()) > PROJECT_NAME_MAX:
        raise LibraryError(f"project name must be 1 to {PROJECT_NAME_MAX} characters")
    if _PROJECT_RE.match(name):
        return name
    suggestion = _kebab(name)
    fix = f" — pass `--project {suggestion}`" if suggestion else ""
    if derived:
        raise LibraryError(f"this repo's directory name ({name!r}) is not a usable project name: it must start with a "
                           f"letter or digit and hold only letters, digits, `.`, `_` and `-`{fix}")
    raise LibraryError(f"invalid project {name!r}: it must start with a letter or digit and hold only letters, digits, "
                       f"`.`, `_` and `-`{fix}")


def read_body(source: str) -> str:
    """The document body, from a file or stdin (`-`); never from an argument."""
    if source == "-":
        return sys.stdin.read()
    try:
        with open(source, encoding="utf-8") as handle:
            return handle.read()
    except OSError as exc:
        raise LibraryError(f"cannot read {source}: {exc.strerror or exc}") from None


def strip_frontmatter(text: str, source: str) -> str:
    """Drop a leading `---` fenced header, with a note: the API writes its own."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            note(f"stripped the YAML frontmatter from {source} — the API writes its own, so the body must start at "
                 "the H1")
            return "\n".join(lines[index + 1:]).lstrip("\n")
    return text


def default_slug(title: str) -> str:
    """server/documents.py's slugify, mirrored (only used to look a save up)."""
    return _kebab(title)[:SLUG_MAX].rstrip("-") or "untitled"


def slug_warning(fields: dict):
    """The one line `save` and `check` print when the default slug (no --slug) loses words of the title: slugify keeps
    only a-z, 0-9 and -, so a word with any other letter or digit (알림톡, café) is cut, or the slug is `untitled`. The
    slug rule itself never changes: a re-publish without --slug finds its document by it. None when nothing is lost,
    and None when the default slug is not the one in use: `--new-version --rel-path` names the document outright, and
    `--book` with `--chapter` finds the chapter by its key."""
    title, extra = fields["title"], fields.get("extra") or {}
    if fields.get("slug") or (extra.get("new_version") and extra.get("rel_path")) or extra.get("chapter"):
        return None
    dropped = [w for w in title.split() if any(ch.isalnum() and not ("a" <= ch <= "z" or "0" <= ch <= "9")
                                               for ch in w.lower())]
    if not dropped:
        return None
    shown = ", ".join(f'"{w}"' for w in dropped)
    made = default_slug(title)
    return (f"the default slug is \"{made}\": it keeps only a-z, 0-9 and -, so it drops {shown} from the title; pass "
            f"--slug <lowercase-kebab> to name the URL yourself (and pass the same --slug on every re-publish)")


def save_rel_path(*, project: str, title: str, date, slug) -> str:
    return f"{project}/{date or datetime.date.today().isoformat()}-{slug or default_slug(title)}.md"


def derive_title(markdown: str, explicit) -> str:
    if explicit:
        return explicit
    for line in markdown.splitlines():
        match = re.match(r"^#\s+(.+?)\s*$", line)
        if match:
            return match.group(1)
        if line.strip():
            break
    raise LibraryError("no title: the document has no `# H1` on its first content line — add one, or pass --title")


_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_H1 = re.compile(r"^ {0,3}#(?:[ \t]|$)")
_SETEXT_H1 = re.compile(r"^ {0,3}=+[ \t]*$")


def _draws_natively(body: str) -> bool:
    """Whether a headerless file reads as a native draft: it opens a `diagram` block at the top level (not one quoted
    inside another fence) and has no level-1 heading, which native refuses and a markdown note has."""
    fence = None
    diagram = False
    prev = ""
    for line in body.splitlines():
        m = _FENCE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not m.group(2).strip():
                fence = None
            prev = ""
            continue
        if m:
            fence = (m.group(1)[0], len(m.group(1)))
            info = m.group(2).split()
            diagram = diagram or (bool(info) and info[0] == "diagram")
            prev = ""
            continue
        if _H1.match(line) or (prev.strip() and _SETEXT_H1.match(line)):
            return False
        prev = line
    return diagram


def _prepare_body(args, *, native_default: bool = False) -> tuple:
    """(format, header fields, body): html is refused before anything is read; native reads and strips the header.
    With native_default (`render`, which draws only native diagrams), a file that names no format is native when it
    reads as a native draft (`_draws_natively`); a markdown note stays markdown, and render refuses it plainly."""
    if args.format == "html":
        raise LibraryError(HTML_RETIRED)
    raw = read_body(args.file)
    header, rest = split_header(raw)
    if native_default and args.format is None and header.get("format") is None and _draws_natively(rest):
        return "native", header, rest
    if args.format == "native" or header.get("format") == "native":
        if header and header.get("format") not in (None, "native"):
            raise LibraryError(f"{args.file} has a `format: {header['format']}` header, but --format native was given")
        return "native", header, rest
    return "md", {}, strip_frontmatter(raw, args.file)


def _header_tags(header: dict) -> list:
    tags = header.get("tags")
    return [str(t) for t in tags] if isinstance(tags, list) else []


def _title_for(args, fmt: str, header: dict, markdown: str) -> str:
    if args.title:
        return args.title
    if fmt == "native":
        if header.get("title"):
            return str(header["title"])
        raise LibraryError("no title: a native chapter has no # H1 — pass --title (or a `title:` header)")
    return derive_title(markdown, None)


# What `render` sends for a draft that names no title or tags: it only draws, and nothing is written.
DRAFT_TITLE = "Draft"
DRAFT_TAGS = ("draft", "render")


def publish_fields(args, *, verb: str, draft: bool = False) -> dict:
    """The fields of a publish (`save`) or its dry run (`check`), built in one place so the two never drift. A draft
    (`render`) without a title or tags gets DRAFT_TITLE and DRAFT_TAGS instead of a refusal."""
    fmt, header, markdown = _prepare_body(args, native_default=draft)
    if not markdown.strip():
        raise LibraryError(f"{args.file} is empty — nothing to {verb}")
    try:
        title = _title_for(args, fmt, header, markdown)
    except LibraryError:
        if not draft:
            raise
        title = DRAFT_TITLE
    tags = validate_tags(parse_tags(args.tag) or _header_tags(header) or (list(DRAFT_TAGS) if draft else []))
    project = validate_project(args.project or default_project(args), derived=not args.project)
    extra = build_fields(args, fmt, header)
    return {"title": title, "markdown": markdown, "project": project, "tags": tags,
            "source_repo": args.source_repo or default_source_repo(), "date": args.date, "slug": args.slug,
            "overwrite": args.overwrite, "co_authored_by": args.co_authored_by, "extra": extra, "share": args.share}


def document_body(fields: dict) -> dict:
    """The JSON body of `POST /api/documents` (and of `/api/documents/check`), as the knowledge CLI sent it."""
    body = {"title": fields["title"], "markdown": fields["markdown"], "project": fields["project"],
            "tags": fields["tags"], "source_repo": fields["source_repo"], "overwrite": fields["overwrite"],
            "commit": True}
    for key in ("date", "slug", "co_authored_by", "share"):
        if fields.get(key) is not None:
            body[key] = fields[key]
    if fields.get("extra"):
        body.update(fields["extra"])
    return body


# ---------------------------------------------------------------------------
# Output.

def emit(payload, as_json: bool) -> bool:
    """With --json, the server's payload verbatim."""
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return as_json


def _snippet_line(text: str, width: int = 100) -> str:
    flat = " ".join(_MARK_RE.sub("", text or "").split())
    return flat if len(flat) <= width else flat[: width - 1] + "…"


def _doc_line(doc: dict) -> str:
    return f"{str(doc.get('id', '?')):>5}  {doc.get('date', '?'):<10}  {doc.get('rel_path', '?')}  {doc.get('title', '')}"


def _fail(cred, verb: str, line: str) -> SystemExit:
    text = f"{PROG} {verb}: {line}"
    return SystemExit(text.replace(cred.key, "<key>") if cred is not None and cred.key else text)


def _detail_of(answer):
    payload = answer.payload if isinstance(answer.payload, dict) else {}
    return payload.get("detail")


def _json_of(cred, verb: str, answer):
    """A 2xx answer's JSON ({} for an empty body), else SystemExit."""
    if not answer.raw.strip():
        return {}
    if answer.payload is None:
        raise _fail(cred, verb, f"sikstack answered HTTP {answer.status}, but the answer was not JSON")
    return answer.payload


def _get(cred, verb: str, path: str, params=None):
    """A read: the payload, or SystemExit with the refusal or the unreachable line."""
    try:
        answer = library_call(cred, "GET", path, params=params)
    except LibraryUnreachable as exc:
        raise _fail(cred, verb, unreachable(cred, exc))
    if not 200 <= answer.status < 300:
        raise _fail(cred, verb, refusal(cred, answer))
    return _json_of(cred, verb, answer)


def _params(**values) -> dict:
    return {k: v for k, v in values.items() if v is not None}


def _by_path(rel_path: str) -> str:
    return "/api/documents/by-path/" + quote(rel_path, safe="/")


# ---------------------------------------------------------------------------
# The lost reply.

def _unconfirmed(cause, rest: str) -> str:
    return f"the save was sent to the server but no reply came back ({cause}), so it may already be saved. {rest}"


def verify_save(cred, *, rel_path: str, markdown: str, cause) -> dict:
    """After a lost reply: read the target path back. Never re-send. The body we sent is there: saved. A 404, a
    different body, or a read-back that fails too: an uncertain error that says how to settle it."""
    project = rel_path.split("/", 1)[0]
    try:
        answer = library_call(cred, "GET", _by_path(rel_path))
    except LibraryUnreachable as exc:
        raise _fail(cred, "save", _unconfirmed(
            cause, f"And the follow-up read of {rel_path} could not reach the server either ({exc}), so whether it "
                   f"landed is unknown. Do not re-run blind: check with `{PROG} read {rel_path}` once the server "
                   "answers again."))
    if answer.status == 404:
        raise _fail(cred, "save", _unconfirmed(
            cause, f"But the API has no document at {rel_path}, so it most likely did not land — a write still in "
                   f"flight would look the same. Check with `{PROG} list --project {project}`; re-running is safe once "
                   "you have seen it is absent."))
    if not 200 <= answer.status < 300 or not isinstance(answer.payload, dict):
        raise _fail(cred, "save", _unconfirmed(
            cause, f"And the follow-up read of {rel_path} failed too (HTTP {answer.status}), so whether it landed is "
                   f"unknown. Check with `{PROG} read {rel_path}` before re-running."))
    doc = answer.payload
    if (doc.get("markdown") or "").strip() != markdown.strip():
        raise _fail(cred, "save", _unconfirmed(
            cause, f"But the document at {rel_path} is not the one you just saved, so yours did not land (a plain "
                   f"create over an existing document is a 409 you never got to see). Read it with `{PROG} read "
                   f"{rel_path}`, then re-run with --overwrite to replace it, or --slug/--date to save alongside it."))
    return doc


def _conflict(detail) -> str:
    """The 409's detail (a dict) as a sentence naming the path and the fix."""
    if not isinstance(detail, dict) or "rel_path" not in detail:
        said = detail if isinstance(detail, str) else json.dumps(detail)
        return f"that document already exists — pass --overwrite to replace it ({said})"
    doc_id = detail.get("id")
    known = f" (id {doc_id}, {detail.get('existing_title')!r})" if doc_id is not None else ""
    return (f"a document already exists at {detail['rel_path']}{known} — pass --overwrite to replace it, or "
            "--slug/--date to save alongside it")


def _raw_detail(answer) -> str:
    """The 422's detail as the knowledge CLI carried it: a string as is, anything else as its JSON."""
    detail = _detail_of(answer)
    return detail if isinstance(detail, str) or detail is None else json.dumps(detail)


# ---------------------------------------------------------------------------
# The drawn layout: POST /api/documents/layout (the numbers) and .../layout/render (the page), on the web app.

WEB_ENV = "SIKSTACK_LIBRARY_WEB"  # the web app's address when it is not the server's (a local stack: two ports)
LAYOUT_PATH = "/api/documents/layout"
RENDER_PATH = "/api/documents/layout/render"
#: The columns asked for: the broad box a figure takes when it leaves the text column on a desktop window, the desktop
#: column, the phone column (a route that predates the broad box answers its own 612 and 358).
COLUMNS = (1152, 612, 358)
LAYOUT_AT = f"{LAYOUT_PATH}?widths={','.join(map(str, COLUMNS))}"
#: More crossings than this is a warning: a busy 14-node flow with 19 edges lays out with 2, so 3 leaves it one spare.
CROSSINGS_MAX = 3
_WAYS = {"rows": "wrapped into rows", "turned-down": "turned down", "stacked-groups": "stacked by group",
         "as-written": "as written", "grid": "on the author's grid", "sequence": "as a sequence", "html": "in the column"}


def layout_credential(cred):
    """The credential the layout routes are called with: the same key, at $SIKSTACK_LIBRARY_WEB when set (the web
    app's own address, as on a local stack where the API and the web app are two ports), else at the server. The key
    goes there, so the address is held to the server's own rule (`checked_server`), refused before any request."""
    from wf_library import Credential, checked_server
    web = (os.environ.get(WEB_ENV) or "").strip().rstrip("/")
    if not web:
        return cred
    if not re.match(r"^https?://[^/\s]+$", web):
        raise LibraryError(f"{WEB_ENV} must be an http(s) origin such as http://127.0.0.1:3030, not {web!r}")
    server, refused = checked_server(web, WEB_ENV)
    if refused:
        raise LibraryError(refused)
    return Credential(server, WEB_ENV, cred.key, cred.key_source, cred.entry)


def _block_name(block: dict) -> str:
    return f"#{block['id']}" if block.get("id") else f"the diagram at line {block.get('line', '?')}"


def _px(n) -> str:
    return f"{int(round(n)):,}" if isinstance(n, (int, float)) else "?"


def _outside_lines(name: str, block: dict) -> tuple:
    """(warnings, notes) for the timeline bar labels drawn outside their bar. A label the route says runs into
    something (`collides`: the drawing's edge, a bar, another label) is one warning per diagram, naming each with what
    it hits and in which columns. A label beside its bar that hits nothing reads fine: one note, for `--verbose`. A
    route that predates `collides` cannot tell the two apart, so its outside labels are only that note."""
    where = {"after": "beside it, past its end", "before": "beside it, before its start"}
    hit: dict = {}
    clear: dict = {}
    for col in block.get("columns") or []:
        for lab in col.get("outsideLabels") or []:
            key = (lab.get("lane"), lab.get("label"))
            into = hit if lab.get("collides") is True else clear
            info = into.setdefault(key, {"place": lab.get("place"), "columns": [], "hits": []})
            info["columns"].append(col.get("column"))
            info["hits"] += [h for h in lab.get("hits") or [] if h not in info["hits"]]
    warnings, notes = [], []
    if hit:
        parts = []
        for (lane, label), info in hit.items():
            how = where.get(info["place"], "under it, past its ends: no room beside it")
            into = f"; runs into {', '.join(info['hits'])}" if info["hits"] else ""
            parts.append(f"{label!r} in {lane!r} ({how}{into}; in the "
                         f"{', '.join(str(c) for c in info['columns'])} px column)")
        warnings.append(f"{name} draws {len(parts)} bar label(s) outside their bar that collide: {'; '.join(parts)}; "
                        "lengthen the bar's span or shorten the label to keep it on its bar")
    clear = {k: v for k, v in clear.items() if k not in hit}
    if clear:
        notes.append(f"{name} sets {len(clear)} bar label(s) outside their bar (longer than it): "
                     f"{', '.join(repr(label) for _, label in clear)}")
    return warnings, notes


def drawn_problems(measure: dict) -> tuple:
    """(warnings, notes) from the layout route's numbers, one line per block and column: a warning for what still does
    not draw well (it could not be laid out at all, it scrolls or goes below the 11 px floor, an author's grid wider
    than the column, more than CROSSINGS_MAX crossings, overlapping or cut labels, edges through nodes, groups drawn
    without their box, a timeline's tick labels on top of each other), with its numbers, and one per timeline naming
    each bar label drawn outside its bar that collides; a note for a layout the fit changed to fit, ticks a timeline
    thinned, or bar labels set beside their bar clear of everything (`--verbose`)."""
    warnings: list = []
    notes: list = []
    for block in measure.get("blocks") or []:
        name = _block_name(block)
        if block.get("failed"):
            warnings.append(f"{name} could not be laid out ({block['failed']}): readers see \"This block couldn't be "
                            "shown.\" in its place; split it, or use fewer edges between groups")
            continue
        outside_warnings, outside_notes = _outside_lines(name, block)
        warnings.extend(outside_warnings)
        notes.extend(outside_notes)
        for col in block.get("columns") or []:
            ticks = col.get("ticks")
            if isinstance(ticks, dict):
                c = col.get("column")
                if ticks.get("overlaps"):
                    pairs = ", ".join(f"{a!r} and {b!r}" for a, b in ticks.get("pairs") or [])
                    warnings.append(f"{name} prints {ticks['overlaps']} pair(s) of tick labels on top of each other in "
                                    f"the {c} px column (by up to {ticks.get('overlapPx')} px on a {ticks.get('axis')} px "
                                    f"axis: {pairs}): shorten the tick labels")
                if (ticks.get("shown") or 0) < (ticks.get("total") or 0):
                    notes.append(f"{name} shows {ticks['shown']} of its {ticks['total']} tick labels in the {c} px "
                                 "column, so none overlap")
            c, way = col.get("column"), col.get("way")
            if not col.get("fits"):
                if way == "grid":
                    warnings.append(f"{name} is placed on a grid (`at`) {col.get('W')} px wide: it renders "
                                    f"{col.get('drawn')} px wide in a {c} px column (min {col.get('floor')} at 11 px) "
                                    "and scrolls sideways; drop `at` to let it be fitted, or narrow the grid")
                else:
                    how = "" if way == "sequence" else f" (laid out {_WAYS.get(way, way)})"
                    warnings.append(f"{name} renders {col.get('W')} px wide in a {c} px column (min {col.get('floor')} "
                                    f"at 11 px): it scrolls sideways{how}")
            if (col.get("crossings") or 0) > CROSSINGS_MAX:
                warnings.append(f"{name} has {col['crossings']} edge crossings in the {c} px column (more than "
                                f"{CROSSINGS_MAX}): split it, or use groups")
            for key, what in (("labelOverlaps", "overlapping labels"), ("cutLabels", "labels cut at the drawing's edge"),
                              ("throughNodes", "edges drawn through a node")):
                if col.get(key):
                    warnings.append(f"{name} has {col[key]} {what} in the {c} px column")
            if col.get("undrawnGroups"):
                warnings.append(f"{name} draws {col['undrawnGroups']} group(s) without their box in the {c} px column: "
                                "the layout could not nest them; use fewer edges between groups, or split it")
            if way in ("rows", "turned-down", "stacked-groups") and col.get("fits"):
                per = f" of {col['per']}" if col.get("per") else ""
                notes.append(f"{name} {_WAYS[way]}{per} to fit {c}: {col.get('W')} px wide, {_px(col.get('H'))} tall")
    return warnings, notes


def drawn_layout(cred, body: dict, verb: str, *, verbose: bool = False) -> int:
    """`check` and `save`: ask the layout route for the body's numbers and print one warning line per drawn problem
    on stderr. Returns how many warnings were printed. A route that cannot be reached, is missing or refuses is one
    note line, and never a failure: this check only adds warnings."""
    if body.get("format") != "native":
        return 0
    try:
        web = layout_credential(cred)
    except LibraryError as exc:
        note(f"the drawn-layout check was skipped: {exc}")
        return 0
    try:
        answer = library_call(web, "POST", LAYOUT_AT, body=body)
    except LibraryUnreachable as exc:
        note(f"the drawn-layout check was skipped: {web.server} could not be reached ({exc})")
        return 0
    if answer.status in (404, 405):
        note(f"the drawn-layout check was skipped: {web.server} has no {LAYOUT_PATH} (HTTP {answer.status})"
             + ("" if os.environ.get(WEB_ENV) else f"; on a local stack, set {WEB_ENV} to the web app's address"))
        return 0
    if answer.status != 200 or not isinstance(answer.payload, dict):
        said = answer.detail()
        note(f"the drawn-layout check was skipped: {LAYOUT_PATH} answered HTTP {answer.status}"
             + (f": {said}" if isinstance(said, str) and said else ""))
        return 0
    warnings, notes = drawn_problems(answer.payload)
    for line in warnings:
        note(f"warning: {line}")
    if verbose:
        for line in notes:
            note(line)
    return len(warnings)


def _render_name(block: dict, index: int) -> str:
    """The frame (and file) name of a block: `<id>` or `dg-<n>` (`web/src/lib/native/diagram-page.tsx` frameId)."""
    return block.get("id") or f"dg-{index + 1}"


# ---------------------------------------------------------------------------
# The verbs.

def cmd_save(args) -> int:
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

