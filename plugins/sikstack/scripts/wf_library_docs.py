"""What the Library's verbs (wf_library_verbs) share about a document, below them: the project and tag rules, the
body's preparation (frontmatter, title, the drawn-layout markers), the answer lines, a save's verification, and the
layout check's server and its drawn problems."""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
from urllib.parse import quote

from wf_library_core import PROG, LibraryUnreachable, note
from wf_library import library_call, refusal, stored_project, unreachable
from wf_library_native import LibraryError, build_fields, split_header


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
    from wf_library_core import Credential, checked_server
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
