"""The parsers of every design verb (add_design_parsers), above wf_design, which runs them."""
from __future__ import annotations

from wf_design import (
    CAP_COMPRESSED, CAP_FILES, CAP_UNPACKED, design_builds, design_delete, design_link, design_publish, design_sign, _mb,
    PUBLISHES_FILE, SIGNOFF_FILE,
)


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
