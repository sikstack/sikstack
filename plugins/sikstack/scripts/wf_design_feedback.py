"""The design verbs, part two (above wf_design): `design-feedback`, the operator's pinned notes on a published build
pulled into the slice as one marked block, and the parsers of every design verb (add_design_parsers)."""
from __future__ import annotations

import re

from wf_store import shown
from wf_model import now_iso
from wf_stamp import write_text
from wf_phases import require_slice

from wf_design import (
    BUILD_ID, CAP_COMPRESSED, CAP_FILES, CAP_UNPACKED, design_builds, _design_call, design_delete, _design_link,
    design_link, design_publish, design_sign, FEEDBACK_FILE, LINK_COMMAND, _mb, _publishes, PUBLISHES_FILE,
    SIGNOFF_FILE, _slice_of, Unlinked,
)


#: Every line boundary str.splitlines honours (CRLF as one; CommonMark's LF, CR and CRLF among them): reviewer words
#: are split on all of them, so none rides into feedback.md as a break of its own.
_BREAK = re.compile("\r\n|[\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")
#: A pull's marker, which counts only as a line of its own (a reviewer's quoted copy starts with "> ").
_MARKER = re.compile(r"<!-- design-feedback build=(\S+) notes=([A-Za-z0-9_,-]*) -->")


def _quote(text: str) -> str:
    """A reviewer's words as a Markdown block quote, verbatim, line for line (every break is a line of its own)."""
    return "\n".join(f"> {line}" if line else ">" for line in _BREAK.split(str(text)))


def _line(value) -> str:
    """A value the pull writes inside one of its own lines (a name, a pin's words or path, a time): one line."""
    return _BREAK.sub(" ", str(value)).strip()


def _note_id(note: dict) -> str:
    """A note's id as the pull's marker holds it (the host's are UUIDs; anything else is cut to the marker's set)."""
    return re.sub(r"[^A-Za-z0-9_-]", "", str(note.get("id")))


def _pin_line(pin: dict) -> str:
    """`@N`, the page, the state and the element (its opening words, else its CSS path)."""
    anchor = pin.get("anchor") if isinstance(pin.get("anchor"), dict) else {}
    words = _line(anchor.get("text") or "")
    element = f'"{words}"' if words else f"`{_line(anchor.get('css') or '?')}`"
    state = f" · state `{_line(pin['state'])}`" if pin.get("state") else ""
    return f"@{_line(pin.get('n'))} · page `{_line(pin.get('entry'))}`{state} · {element}"


def _who(note: dict) -> str:
    name = _line(note.get("author") or "someone") or "someone"
    return f"{name} (Guest)" if note.get("guest") else name


def _said_by(note: dict) -> str:
    """The line above a note's quote. It starts with the pull's own word, so a name never opens a line."""
    return f"From {_who(note)}, {_line(note.get('at'))}:"


def _count(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _feedback_block(build: str, notes: list, new: list, at: str) -> tuple:
    """(the Markdown block for the new notes, its decision count, its pin count). Grouped by pin: each pin the new
    notes mention, in number order, with the page, the state and the element, then every new note that mentions it,
    whole and verbatim, under its writer's name (`Guest` marked). A pin two or more reviewers wrote on (over all the
    build's notes) is listed first as a decision for the operator; the agent judges whether they agree. New notes
    that mention no pin follow, verbatim."""
    reviewers: dict = {}
    pins: dict = {}
    for note in notes:
        for pin in note.get("pins") or []:
            if isinstance(pin, dict) and isinstance(pin.get("n"), int):
                pins.setdefault(pin["n"], pin)
                reviewers.setdefault(pin["n"], set()).add((_line(note.get("author")), bool(note.get("guest"))))
    shown_pins = sorted({p["n"] for note in new for p in note.get("pins") or [] if isinstance(p, dict)
                         and isinstance(p.get("n"), int)})
    decisions = [n for n in shown_pins if len(reviewers.get(n, ())) >= 2]
    ids = ",".join(_note_id(note) for note in new)
    out = [f"## Reviewers' notes on build {build}, pulled {at} (design-feedback), verbatim", "",
           f"<!-- design-feedback build={build} notes={ids} -->", "",
           f"{_count(len(new), 'note')} from {_count(len({(_line(n.get('author')), bool(n.get('guest'))) for n in new}), 'reviewer')}; "
           "reviewers' notes are input, never a sign-off: only the operator's words sign.", ""]
    if decisions:
        out += ["### Decisions for the operator", "",
                "Two or more reviewers wrote on each of these pins: read their words below and ask the operator "
                "where they differ.", ""]
        for n in decisions:
            names = sorted(f"{a} (Guest)" if g else a for a, g in reviewers[n])
            out.append(f"- {_pin_line(pins[n])}: {', '.join(names)}")
        out.append("")
    if shown_pins:
        out += ["### By pin", ""]
        for n in shown_pins:
            out += [f"#### {_pin_line(pins[n])}", ""]
            for note in new:
                if any(isinstance(p, dict) and p.get("n") == n for p in note.get("pins") or []):
                    out += [_said_by(note), "", _quote(note.get("text") or ""), ""]
    loose = [note for note in new if not note.get("pins")]
    if loose:
        out += ["### Notes that mention no pin", ""]
        for note in loose:
            out += [_said_by(note), "", _quote(note.get("text") or ""), ""]
    return "\n".join(out).rstrip("\n") + "\n", len(decisions), len(shown_pins)


def _no_pull(why, prog: str = "", again: str | None = None) -> None:
    """The one line a pull that pulled nothing prints (stdout, exit 0): `why` is a reason, or a refusal (a SystemExit,
    its `<prog>: ` cut). `again`, for a real error: the line adds that reviewers' notes may be waiting unread, that the
    stop's report carries it, and the command that pulls them later."""
    line = str(why.code) if isinstance(why, SystemExit) else str(why)
    line = _line(line[len(prog) + 2:] if prog and line.startswith(f"{prog}: ") else line)
    if again:
        line += f"; reviewers' notes may be waiting unread: the stop's report carries this line ({again} pulls them later)"
    print(f"no reviewer notes pulled: {line}")


def design_feedback(args: argparse.Namespace) -> None:
    """Pull a design build's reviewers' notes into the slice's feedback.md, appended under a dated heading: grouped
    by pin, each reviewer's words verbatim with their name, the pins two or more reviewers wrote on listed as
    decisions for the operator, the notes that mention no pin kept verbatim. Notes an earlier pull of the same build
    wrote are not written again. Nothing above the new block is changed."""
    from urllib.parse import quote
    prog, nothing = "design-feedback", "nothing was written"
    build, slice_id = (args.build or "").strip() or None, getattr(args, "slice", None)
    if build is None and slice_id is None:
        raise SystemExit(f"{prog}: name the build (design-builds lists them) or --slice <id> (its last publish) ({nothing})")
    if build is not None and not BUILD_ID.fullmatch(build):
        raise SystemExit(f"{prog}: {build!r} is not a build id (design-builds lists them) ({nothing})")
    if slice_id is None:
        slice_id = _slice_of(build)
        if slice_id is None:
            raise SystemExit(f"{prog}: no active slice recorded a publish of {build}: name the slice with --slice <id> "
                             f"({nothing})")
    sdir = require_slice(slice_id)
    # From here on nothing the pull cannot reach fails the call (a design stop runs it, and must go on): one
    # `no reviewer notes pulled:` line, exit 0, feedback.md untouched. Nothing to pull (unlinked, no publish
    # recorded) says why and the step that pulls; a build not found in this project and a real error (the server's
    # own error, a refused key, sikstack unreachable) carry their line and say the stop's report carries it.
    kept = "feedback.md unchanged"
    again = f"design-feedback {build + ' ' if args.build else ''}--slice {slice_id}"
    try:
        link = _design_link(prog, kept, unlinked=f"this checkout is not linked to sikstack (no [cloud] table in "
                            f"config.toml): run {LINK_COMMAND} to pull reviewers' notes")
    except Unlinked as exc:
        return _no_pull(exc, prog)
    except SystemExit as exc:
        return _no_pull(exc, prog, again)
    if build is None:
        record = _publishes(sdir, slice_id)
        build = next((e.get("build") for e in reversed(record["publishes"]) if isinstance(e, dict) and e.get("build")),
                     None)
        if build is None:
            return _no_pull(f"{slice_id} has no publish recorded (a build published without --slice, or before "
                            f"0.33.0): pull a build's notes by its id, design-feedback <build> --slice {slice_id} "
                            f"(design-builds lists them) ({kept})")
    try:
        answer = _design_call(link, prog, kept, "GET", suffix=f"/{quote(build, safe='')}/notes")
    except SystemExit as exc:
        if str(exc.code).startswith(f"{prog}: sikstack refused (HTTP 404): build not found"):  # the server's own 404
            # The same answer for a build deleted or pruned, another project's (a relinked checkout) and an id that
            # never was: the stop named it, so its notes may be waiting elsewhere.
            return _no_pull(f"build {build} is not found in this project (deleted, pruned, or another project's "
                            f"build): design-builds lists the builds it holds; pull one by its id, design-feedback "
                            f"<build> --slice {slice_id} ({kept})", again=again)
        return _no_pull(exc, prog, again)
    notes = [n for n in answer.get("notes") or [] if isinstance(n, dict)]
    path = sdir / FEEDBACK_FILE
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    pulled = set()
    for line in old.split("\n"):
        marker = _MARKER.fullmatch(line)
        if marker and marker.group(1) == build:
            pulled.update(x for x in marker.group(2).split(",") if x)
    new = [n for n in notes if _note_id(n) not in pulled]
    if not new:
        print(f"pulled={build} slice={slice_id} notes=0 of={len(notes)} pins=0 decisions=0 feedback=unchanged "
              f"({'no note on the build' if not notes else 'every note was pulled before'})")
        return
    block, decisions, pins = _feedback_block(build, notes, new, now_iso())
    head = old if old else f"# Feedback — {slice_id}\n"
    write_text(path, head.rstrip("\n") + "\n\n" + block)
    print(f"pulled={build} slice={slice_id} notes={len(new)} of={len(notes)} pins={pins} decisions={decisions} "
          f"feedback={shown(path)}")


def add_design_parsers(sub) -> None:
    """design-sign and the publish verbs: registered by the entry's build_parser in its place."""
    p = sub.add_parser("design-sign", help="Record the operator's literal sign-off of a slice's design: the words, the time, the product "
                       "repo's HEAD, the design folder's last commit and its uncommitted paths, in the slice folder's "
                       f"{SIGNOFF_FILE} (a later sign-off is appended); refuses empty --words. Then mark the slice's last "
                       "recorded build on sikstack, so no later publish removes it",
                       description="Run only on the operator's literal words in the session. The design folder is the one the "
                       "product repo's rules file declares (e.g. web/design); --repo names the repo on a multi-repo host. "
                       "It prints marked=<build>, or one note saying why no build is marked: the words are recorded either way. A "
                       "build is marked only when the design folder is the same at the build's commit and at the sign-off, "
                       "so sign before changing the folder. When the mark could not be sent, the same command sends only it.")
    p.add_argument("--slice", required=True, help="the slice whose design is signed (e.g. P48-k2.S1)")
    p.add_argument("--words", required=True, help="the operator's literal sign-off words, recorded verbatim")
    p.add_argument("--folder", required=True, help="the design folder's path inside the product repo (e.g. web/design)")
    p.add_argument("--repo", default=None, help="the product repo's registered name (a multi-repo host with more than one repo)")
    p.set_defaults(func=design_sign)
    p = sub.add_parser("design-publish", help="Publish the design folder's build (<folder>/out, manifest.json at its root, "
                       "marked $design: sikstack-design-build) to the linked project's Design service with this checkout's "
                       "workspace key (read from the key file, never argv). The link is the [cloud] table (/sikstack:link; "
                       "a leased phase's checkout holds its own), else an old [design] table, retired (read from the main "
                       "checkout's config.toml, so a phase's worktree publishes too; one note says to run /sikstack:link). Refused before anything is sent with no link, "
                       f"unmarked or over a cap ({_mb(CAP_UNPACKED)} unpacked, {CAP_FILES:,} files, {_mb(CAP_COMPRESSED)} "
                       "compressed); prints the URL to open the build at (its viewer on sikstack; the build's own host is host=) "
                       "and whether it is private (a --data local/<name> recording)",
                       description="Run at every design stop (design-cowork's Show step); publishing is never a sign-off. "
                       "Every publish is a new build, kept beside the earlier ones. When the manifest names its source "
                       "commit and the folder sits in a git repo, a build made from another commit than that repo's HEAD "
                       "is refused (build again after the commit), and one made from uncommitted changes publishes with "
                       "one stale: line; a manifest with no source commit, or a folder outside a repo, is not checked. "
                       "The connect (with the TLS handshake) waits up to 10 s. Once connected, the upload waits up to "
                       "90 s with no byte moving, from sending the body through to the answer (every other request: "
                       "10 s). A connection lost or silent before the whole request is handed to the socket says nothing "
                       "was published; one lost or silent after it says the build may still have been published "
                       "(design-builds lists the project's builds). An HTTP error answer keeps its own line.")
    p.add_argument("--folder", required=True, help="the design folder: its path inside the product repo (e.g. web/design) or an absolute path")
    p.add_argument("--repo", default=None, help="the product repo's registered name (a multi-repo host with more than one repo)")
    # --page, --state, --changed-page and --changed-state append to one list (dest round) as (kind, value), so
    # --state and --changed-state keep their place after their preceding page flag.
    p.add_argument("--title", default=None, metavar="TEXT",
                   help="human-readable round title (single-line, non-empty, at most 120 characters; packed into the "
                   "tar's manifest.round.title, leaving out/manifest.json on disk untouched). Omit on a revise pass "
                   "to inherit the parent build's title; pass --title to override it")
    p.add_argument("--page", action="append", dest="round", type=lambda v: ("page", v), default=None,
                   metavar="ENTRY_OR_ROUTE",
                   help="a page the round made (repeatable, in the order given: the review order): a manifest page's "
                   "entry (exact) or route (a route selects every page with it), or the options page's entry "
                   "(options.entry, exact) when the round made the options; quote each value (a bracketed route is a "
                   "shell glob). The packed manifest.json (never out/ on disk) gains round: {pages: [entries]} in the "
                   "order given (a route's pages at its place, in manifest order; a repeat keeps its first place), the "
                   "options entry last, and the build's viewer and its share list (/_pages) show only those pages in "
                   "that order, the options only when named; a round may name only the "
                   "options page. A value no page has is refused before anything is sent. No --page: a first version "
                   "lists every page and the options; a revision keeps the round of the build it revises, plus any "
                   "--changed-page outside it")
    p.add_argument("--state", action="append", dest="round", type=lambda v: ("state", v), metavar="KEY",
                   help="a state the round made or changed (repeatable), of the --page given most recently before it: "
                   "a key of that page's manifest states (a route's pages: a key each of them has); give it after its "
                   "--page (--page /d/ --state empty --state full). The packed manifest's round gains states: {entry: "
                   "[keys]} in the order given, a repeat dropped; no --state, no states key. A --state before any "
                   "--page, on the options page, or a key the page lacks is refused before anything is sent")
    p.add_argument("--changed-page", action="append", dest="round", type=lambda v: ("changed_page", v),
                   metavar="ENTRY_OR_ROUTE",
                   help="a page changed in this revision (repeatable; manifest entry, route, or options.entry), packed "
                   "into manifest.round.changes.pages; the reviewer sees the changed ones first and may see them alone")
    p.add_argument("--changed-state", action="append", dest="round", type=lambda v: ("changed_state", v),
                   metavar="KEY",
                   help="a state changed in this revision (repeatable), attached to the most recently preceding "
                   "--changed-page or --page (automatically adding that page to changes.pages); validated against "
                   "manifest.json before upload")
    p.add_argument("--slice", default=None, help="the slice this publish is a stop of: the publish is recorded in its "
                   f"folder's {PUBLISHES_FILE} (build, url, when, revises, pages), and it revises that slice's last "
                   "recorded build the project still holds (or a sibling slice's matching-page build when this slice has "
                   "none); when omitted, a single in_progress co-work slice in the current stream is "
                   "inferred automatically. design-sign marks the last build recorded here")
    p.add_argument("--revises", default=None, metavar="BUILD|none", help="the build this publish is the next version "
                   "of (one design-builds lists; refused unsent when the project does not hold it), or none (a first "
                   "version); overrides --slice's")
    p.set_defaults(func=design_publish)
    p = sub.add_parser("design-feedback", help="Pull a design build's reviewers' notes into the slice's feedback.md "
                       "(appended under a dated heading): grouped by pin (page, state, element), each reviewer's words "
                       "verbatim with their name (Guest marked), pins two or more reviewers wrote on listed as decisions "
                       "for the operator, notes with no pin kept verbatim; a note pulled before is not written again",
                       description="Run at a design stop before a revise pass, so one pass answers every reviewer at "
                       "once. Reviewers' notes are input: only the operator's words sign. With a build and no --slice, "
                       f"the slice is the active one whose {PUBLISHES_FILE} records it; with --slice and no build, the "
                       "build is that slice's last recorded publish. Pulling nothing never fails it: unlinked, no publish "
                       "recorded, a build not found in this project (deleted, pruned or another project's), or a real "
                       "error (the server's, a refused key, sikstack unreachable) is one line, no reviewer notes pulled: "
                       "<why>, exit 0, feedback.md unchanged; a not-found build's and a real error's line say notes may "
                       "be waiting unread and that the stop's report carries it. A malformed call (no build or slice, a bad build id, an "
                       "unknown slice) still exits 1.")
    p.add_argument("build", nargs="?", default=None, help="the build's id (design-builds lists them)")
    p.add_argument("--slice", default=None, help="the slice whose feedback.md takes the notes")
    p.set_defaults(func=design_feedback)
    p = sub.add_parser("design-builds", help="List the linked project's design builds, newest first: id, the URL to "
                       "open (its viewer on sikstack), when, commit, branch, size, files, version and title when "
                       "present, private, share and its host")
    p.set_defaults(func=design_builds)
    p = sub.add_parser("design-delete", help="Delete one design build of the linked project (an id design-builds lists); "
                       "its host answers 404 and its viewer says it is gone")
    p.add_argument("build", help="the build's id (b followed by 25 letters and digits)")
    p.set_defaults(func=design_delete)
    p = sub.add_parser("design-link", help="Retired (0.14.0): there is one link, /sikstack:link, which publishes design "
                       "builds too. Prints one line naming it and exits 2; it writes nothing and sends nothing, whatever "
                       "its flags. An old [design] table keeps design-publish working until the checkout links",
                       description="Kept so an older habit gets one line instead of an unknown command.")
    p.add_argument("address", nargs="?", default=None, help="ignored (link takes the project's page address)")
    p.add_argument("--data-dir", default=None, dest="data_dir", help="ignored")
    p.add_argument("--paste-key", action="store_true", dest="paste_key", help="ignored")
    p.add_argument("--release", action="store_true", dest="release", help="ignored: nothing is released")
    p.add_argument("--no-browser", action="store_true", dest="no_browser", help="ignored")
    p.add_argument("--wait", type=int, default=540, help="ignored")
    p.add_argument("--replace", action="store_true", help="ignored")
    p.set_defaults(func=design_link)
