"""The design part: `design-sign`, and (2.1.0) `design-publish`, `design-builds` and `design-delete`, (0.33.0)
`design-feedback`, and the retired `design-link` (0.7.0, a stub since 0.14.0). Imports the store's modules; the publish verbs import wf_cloud(_lease) when they run,
for the link, the key and the transport.

A product's design lives in its own repo, in the design folder its rules file declares (platform's is web/design/,
built and served by the repo's own commands); the engine reads it only through git, and design-publish only its
built out/ folder. `design-sign` records the
operator's literal sign-off words for a slice's design, with where the design stood in the product repo: its HEAD
commit, the folder's own last commit and the folder's uncommitted paths. The record is the slice folder's
design-signoff.json; a later sign-off of the same slice is appended, never replacing the earlier one. Then it marks
the build those words approve (the slice's last recorded publish) on sikstack, so no later publish removes it.

Records of the retired canvas flow (.sikstack/docs/reference/design/: design.json, jobs/, rounds/) stay on disk as
plain files that nothing reads. `design-feedback` and every design verb's parser are wf_design_feedback.py's."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path, PurePosixPath

from wf_store import HOST_ROOT, NESTED, ROOT, shown
from wf_model import ACTIVE, MAIN_HOST, nested_repos, now_iso, read_json
from wf_stamp import write_json
from wf_ids import _meter_ts, all_active_phases
from wf_select import current_stream, stream_phases
from wf_phases import require_slice
from wf_repos import _host_tracked_count


SIGNOFF_FILE = "design-signoff.json"
SIGNOFF_SCHEMA = 1


def _design_git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"design-sign: git {' '.join(args)} failed in {repo}: {(proc.stderr or proc.stdout).strip()}")
    return proc.stdout


def _uncommitted(repo: Path, rel: PurePosixPath) -> tuple[list[str], list[dict]]:
    """The folder's uncommitted paths as they are on disk, from `git status --porcelain=v1 -z`: NUL-separated and
    never quoted, so a name with spaces or non-ASCII letters is kept as it is. A rename or copy is its new path, and
    is also listed in `renamed` with the path it came `from`."""
    proc = subprocess.run(["git", "-C", str(repo), "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", str(rel)],
                          capture_output=True)
    if proc.returncode != 0:
        raise SystemExit(f"design-sign: git status failed in {repo}: {proc.stderr.decode('utf-8', 'replace').strip()}")
    fields = proc.stdout.decode("utf-8", "replace").split("\0")
    paths, renames, i = set(), [], 0
    while i < len(fields):
        rec = fields[i]
        i += 1
        if len(rec) < 4:
            continue
        xy, path = rec[:2], rec[3:]
        paths.add(path)
        if "R" in xy or "C" in xy:  # -z writes the new path, then the old one as its own field
            renames.append({"path": path, "from": fields[i] if i < len(fields) else ""})
            i += 1
    return sorted(paths), sorted(renames, key=lambda r: r["path"])


def _product_repo(name, prog="design-sign"):
    """(name, path) of the product repo the design folder lives in: a registry entry on a multi-repo host (its
    worktree in a parallel set when it has one there), else the one product repo around the workspace."""
    repos = nested_repos()
    if repos:
        names = [r.get("name") for r in repos]
        if name is None:
            if len(repos) != 1:
                raise SystemExit(f"{prog}: this host holds {len(repos)} repos; name the design's with --repo "
                                 f"({', '.join(map(str, names))})")
            name = names[0]
        found = [r for r in repos if r.get("name") == name]
        if not found:
            raise SystemExit(f"{prog}: no registered repo {name!r} (registered: {', '.join(map(str, names))})")
        in_set = HOST_ROOT / found[0]["path"]
        return name, in_set if in_set.is_dir() else (MAIN_HOST or HOST_ROOT) / found[0]["path"]
    if name is not None:
        raise SystemExit(f"{prog}: --repo names a repo of a multi-repo host; this workspace has one product repo")
    path = HOST_ROOT if HOST_ROOT is not None else ROOT.parent
    return path.name, path


def design_sign(args: argparse.Namespace) -> None:
    """Record the operator's literal sign-off of a slice's design: the words, the time, the product repo's HEAD,
    the design folder's last commit, its uncommitted paths and the slice's last recorded build; then mark that build
    on sikstack (_mark_signed). Refuses empty words and a folder that is not there. The words are on disk before
    anything is sent, and nothing about the mark refuses. The same command again (the same words, at the same
    commit, for the same build) appends nothing and only sends the mark."""
    if not args.words.strip():
        raise SystemExit("design-sign: --words must carry the operator's literal words")
    sdir = require_slice(args.slice)
    rel = PurePosixPath(args.folder.strip().strip("/"))
    if not str(rel) or rel.is_absolute() or ".." in rel.parts or str(rel) == ".":
        raise SystemExit(f"design-sign: --folder {args.folder!r} must be the design folder's path inside the product repo (e.g. web/design)")
    name, repo = _product_repo(args.repo)
    if not (repo / rel).is_dir():
        raise SystemExit(f"design-sign: refused -- no design folder {rel} in {name} ({repo})")
    head = _design_git(repo, "rev-parse", "HEAD").strip()
    folder_commit = _design_git(repo, "log", "-1", "--format=%H", "--", str(rel)).strip() or None
    uncommitted, renames = _uncommitted(repo, rel)
    entry = {"words": args.words, "signed_at": now_iso(), "repo": name, "folder": str(rel), "commit": head,
             "folder_commit": folder_commit, "uncommitted": uncommitted}
    if renames:
        entry["renamed"] = renames
    publishes = _publishes(sdir, args.slice)["publishes"]
    published = publishes[-1] if publishes and isinstance(publishes[-1], dict) else {}
    if published.get("build"):
        entry["build"] = published["build"]
    path = sdir / SIGNOFF_FILE
    record = read_json(path) if path.is_file() else {"schema": SIGNOFF_SCHEMA, "slice": args.slice, "signoffs": []}
    signoffs = record.setdefault("signoffs", [])
    same = ("words", "repo", "folder", "commit", "uncommitted", "build")
    again = next((e for e in reversed(signoffs) if all(e.get(k) == entry.get(k) for k in same)), None)
    if again is not None:
        entry = again
    else:
        signoffs.append(entry)
        write_json(path, record)
    print(f"signed={args.slice} repo={name} folder={rel} commit={head[:12]} folder_commit={(folder_commit or 'none')[:12]} "
          f"uncommitted={len(uncommitted)} signoffs={len(signoffs)} record={shown(path)}")
    if again is not None:
        print("note: these words are recorded already: nothing is added but the build's mark")
    if not entry.get("build"):
        print("note: no build is marked as signed: this slice has no recorded publish (design-publish --slice records one)")
        return
    try:
        _mark_signed(record, entry, published, repo)
    except (Exception, SystemExit, KeyboardInterrupt) as exc:  # noqa: BLE001 - the words are recorded, whatever stops the mark
        why = re.sub(r"^design-sign: ", "", str(exc)) or exc.__class__.__name__
        print(f"note: build {entry['build']} is not marked as signed yet: {why}. The same command again sends only the mark")
        return
    write_json(path, record)


def _mark_signed(record: dict, entry: dict, published: dict, repo: Path) -> None:
    """Mark `entry`'s build on sikstack, where a marked build is never removed by a later publish, and write what came
    of it into the record: `marked_at`, or `unmarked`, why this build cannot be shown to be the one these words approve.
    An earlier sign-off of the same build whose mark was never sent (sikstack was away) marks it as well as this one:
    each is judged by where the design stood when it was signed. Raises when sikstack cannot be asked or cannot mark."""
    from urllib.parse import quote
    prog, nothing, bid = "design-sign", "the words are recorded", entry["build"]
    link = _design_link(prog, nothing)
    held = _design_call(link, prog, nothing, "GET").get("builds")
    held = [b for b in held if isinstance(b, dict)] if isinstance(held, list) else []
    build = next((b for b in held if b.get("id") == bid), None)
    if build is not None and "signed_at" not in build:
        raise SystemExit("this sikstack server is older and marks no build")
    entry.pop("unmarked", None)
    why = _not_the_signed_one(entry, build, held, published, repo)
    waiting = [e for e in record["signoffs"] if e.get("build") == bid and not e.get("marked_at") and not e.get("unmarked")]
    shown_by = entry if why is None else next(
        (e for e in waiting if e is not entry and _not_the_signed_one(e, build, held, published, repo) is None), None)
    if why is not None:
        entry["unmarked"] = why
    if shown_by is not None:
        marked = _design_call(link, prog, nothing, "POST", suffix=f"/{quote(bid, safe='')}/sign").get("signed_at")
        shown_by["marked_at"] = marked or now_iso()
        print(f"marked={bid} url={_open_url(build)} (later publishes no longer remove it)")
        if shown_by is not entry:
            print(f"note: it is marked by the sign-off of {shown_by.get('signed_at')}, not by this one: {why}")
    else:
        print(f"note: build {bid} was not marked as signed: {why}. A later publish may remove it: to keep the approved "
              "design, build and publish it again and sign that build")


def _not_the_signed_one(entry: dict, build, held: list, published: dict, repo: Path):
    """Why nothing shows that `build` (sikstack's row, None when it holds none) is the design `entry` signed, or None
    when it is: the design folder held the same files at the build's commit and at the sign-off, both committed, and no
    later version of the build was out by then."""
    if build is None:
        return "the project holds no such build any more"
    rel, commit = entry.get("folder"), str(build.get("commit") or "")
    if published.get("folder") not in (None, _folder_in_repo(repo / rel)):
        return f"it was published from {published['folder']}, not from {rel}"
    if build.get("dirty"):
        return "it was made from uncommitted changes"
    if not re.fullmatch(r"[0-9a-fA-F]{7,64}", commit):
        return "it names no source commit"
    if entry.get("uncommitted"):
        return f"{rel} had uncommitted changes at the sign-off ({entry['uncommitted'][0]})"
    trees = [subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{c}:./{rel}"],
                            capture_output=True, text=True).stdout.strip() for c in (commit, entry.get("commit"))]
    if not trees[0]:
        return f"its commit {commit[:7]} is not in {entry.get('repo')}, or has no {rel}"
    if trees[0] != trees[1]:
        return f"{rel} changed between the build's commit {commit[:7]} and the sign-off"
    newer = next((b for b in held if b.get("revises") == build.get("id")
                  and (_meter_ts(b.get("published_at")) or 0) < (_meter_ts(entry.get("signed_at")) or 0)), None)
    if newer is not None:
        return f"its next version {newer.get('id')} was out by then, and this slice has no record of it"
    return None


# -- publish: the design folder's build to the linked project's Design service ----------------------------------
# The three verbs talk to the design API (`/api/design/<project>/builds`) with this checkout's link and its workspace
# key, read by wf_cloud.CloudLink from the key file (never argv, never printed), over wf_cloud's own transport (its
# stall rules, no redirect followed, no proxy for a local server). There is one link (0.14.0): the [cloud] table, in
# the default checkout and in a leased phase's checkout alike (each holds its own [cloud] naming the same project).
# design-link is retired to a one-line stub. A local workspace that an older engine gave a design link, config.toml's
# [design] table (server and project_id, never the key), keeps publishing through it until the checkout links, with
# one note saying so; `link` then offers that table's project and drops the table in its config commit. [design] is not
# cloud mode: cloud_linked() reads only [cloud]. `design-builds`, `design-delete` and `design-link` touch no workspace
# truth, so they run outside the cloud boundary (no pull, no batch, no lock): workflow.run asks DESIGN_API_COMMANDS.
# Every `design-publish` crosses it, `--revises` or not, so `project_facts_fold` and `resolve_design_slice` read freshly
# pulled cloud truth and `design-publishes.json` syncs when a slice matches (sending zero batches when none does): a
# publish the record misses would leave `design-sign` marking the build before it. `design-feedback` and `design-sign` cross it always.
# Before `cloud_run`, `workflow.run` calls `design_publish(args,
# prepare_only=True)`: pure CLI argument checks always run pre-cloud (0 HTTP requests), and when `_needs_cloud_repos`
# is False, folder/manifest/round/stale/cap checks and tar packing also run pre-cloud and cache `_design_prepared`
# (invalidated if `project_facts_fold` changes `nested_repos()`). Whenever `design-publish` writes no workspace truth
# (`cloud_scan == session.pre`), `cloud_boundary` clears the journal without pushing dirty `.sikstack/` edits
# (`wf_cloud_boundary.py`).
DESIGN_API_COMMANDS = ("design-builds", "design-delete", "design-link")
PUBLISHES_FILE = "design-publishes.json"
PUBLISHES_SCHEMA = 1
FEEDBACK_FILE = "feedback.md"
BUILD_ID = re.compile(r"b[a-z2-7]{25}")
TITLE_MAX = 120
_BAD_TITLE_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_TITLE_WS = re.compile(r"[\s\u2028\u2029]+")


def resolve_design_slice(args: argparse.Namespace) -> None:
    """After the cloud pull (in `cloud_boundary`, before `cloud_lease_refusal`) or in local mode: when `design-publish`
    omits `--slice` (with `--revises` or without), infer the single `in_progress` `co-work` slice in the current stream
    (`stream_phases(phases, current_stream(phases))`). Idempotent: silent on 0 matches; records `_ambiguous_slices` on >1."""
    if getattr(args, "cmd", None) != "design-publish":
        return
    if getattr(args, "slice", None):
        return
    try:
        phases = all_active_phases()
    except (OSError, ValueError):
        return
    scoped = stream_phases(phases, current_stream(phases))
    matches = [
        s["id"]
        for p in scoped
        if p.get("status") != "done"
        for s in p.get("slices", [])
        if isinstance(s, dict) and s.get("kind") == "co-work" and s.get("status") == "in_progress" and s.get("id")
    ]
    if len(matches) == 1:
        args.slice = matches[0]
        args._inferred_slice = True
    elif len(matches) > 1:
        args._ambiguous_slices = matches


def _is_multi_repo_host() -> bool:
    """True on a nested install that holds registered repos or tracks 0 files (`wf_repos.py`)."""
    if NESTED is None:
        return False
    if nested_repos():
        return True
    base = MAIN_HOST if MAIN_HOST is not None else HOST_ROOT
    return base is not None and _host_tracked_count(base) == 0


def _needs_cloud_repos(args: argparse.Namespace) -> bool:
    """True when `design-publish` resolves a relative `--folder` on a multi-repo host (depends on cloud `repos`)."""
    return not Path(args.folder).expanduser().is_absolute() and _is_multi_repo_host()


DESIGN_TABLE = "design"
MANIFEST_MARK = "sikstack-design-build"
CAP_UNPACKED = 100 * 1024 * 1024  # the server's caps (server/design/settings.py), checked here before anything is sent
CAP_FILES = 10_000
CAP_COMPRESSED = 32 * 1024 * 1024
LINK_COMMAND = "/sikstack:link (in a terminal: sikstack link)"
UNLINKED_LINE = (f"this checkout is not linked to sikstack (no [cloud] table in config.toml): run {LINK_COMMAND} to "
                 "publish design builds")
RETIRED_LINE = ("retired: there is one link now. Run /sikstack:link (in a terminal: sikstack link "
                "[<server>/projects/<project-id>]); it publishes design builds too, and it offers the project of an old "
                "[design] table (nothing was written)")


def _mb(value: int) -> str:
    """`16 MB` for a whole number of MiB, else one decimal, as the server names its caps."""
    whole = value / (1024 * 1024)
    return f"{whole:.0f} MB" if value % (1024 * 1024) == 0 else f"{whole:.1f} MB"


def _main_config() -> Path:
    """The workflow repo's main worktree's config.toml: the first entry of `git worktree list` from this checkout (never
    found by a branch name), the file every phase worktree cut later inherits; this checkout's own when ROOT is not a
    git repo of its own."""
    from wf_gitio import _git, _git_available, _worktree_entries
    own = ROOT / "config.toml"
    try:
        if not _git_available():
            return own
        top = _git(["rev-parse", "--show-toplevel"], check=False)
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != ROOT.resolve():
            return own  # ROOT sits inside another repo: that repo's worktrees are not the workflow repo's
        entries = _worktree_entries()
    except (OSError, SystemExit):
        return own
    return Path(entries[0][0]) / "config.toml" if entries else own


def design_read_link() -> tuple:
    """(the old design link as a dict, the config.toml it came from), or (None, None): the retired [design] table of
    the workflow repo's main worktree's config.toml, else this checkout's. The main worktree's comes first because an
    older design-link wrote it there: a local-mode phase worktree cut before it has no table of its own, and one cut
    after holds only a copy. A table that cannot be read raises ValueError. `link` reads it too, to offer its project."""
    import wf_cloud
    seen = []
    for path in (_main_config(), ROOT / "config.toml"):
        if path.resolve() in seen:
            continue
        seen.append(path.resolve())
        link = wf_cloud.config_read_table(path, DESIGN_TABLE)
        if link is not None:
            return link, path
    return None, None


class Unlinked(SystemExit):
    """_design_link's refusal when this checkout has no link at all (no [cloud], no old [design] table)."""


def _design_link(prog: str, nothing: str, unlinked: str = UNLINKED_LINE):
    """This checkout's CloudLink (server, project, key): the [cloud] link when linked (a phase checkout's own too);
    else an old [design] table, built from it with the same key file, after one note on stderr that it is retired;
    else the unlinked line (`unlinked`, the verb's own), raised as Unlinked before any request."""
    import sys
    import wf_cloud
    import wf_cloud_lease
    if wf_cloud.cloud_linked():
        return wf_cloud_lease.api_link(prog, nothing)  # the link every API verb shares
    try:
        link, path = design_read_link()
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{prog}: the old [{DESIGN_TABLE}] table is unreadable ({exc}): run {LINK_COMMAND} ({nothing})")
    if link is None:
        raise Unlinked(f"{prog}: {unlinked} ({nothing})")
    if not isinstance(link.get("server"), str) or not link.get("project_id"):
        raise SystemExit(f"{prog}: {path}'s old [{DESIGN_TABLE}] table lacks its server or project_id: run "
                         f"{LINK_COMMAND} ({nothing})")
    server, project = link["server"].rstrip("/"), str(link["project_id"])
    print(f"note: the [{DESIGN_TABLE}] table in {path} is retired: run /sikstack:link to link this checkout (it offers "
          f"project {project} and drops the table); publishing through it until then", file=sys.stderr)
    sys.stderr.flush()
    again = f"/sikstack:link (in a terminal: sikstack link {server}/projects/{project})"  # links that same project
    try:
        return wf_cloud.CloudLink({"server": server, "project_id": project}, again=again)
    except wf_cloud.CloudError as exc:
        raise SystemExit(f"{prog}: {exc}")


def design_link(args: argparse.Namespace) -> int:
    """design-link, retired (0.14.0): one line naming /sikstack:link, exit 2. It reads nothing, writes nothing (no
    config.toml, no key, no install id) and sends no request, whatever its flags (--release included)."""
    import sys
    print(f"design-link: {RETIRED_LINE}", file=sys.stderr)
    return 2


def _design_call(link, prog: str, nothing: str, method: str, suffix: str = "", body=None, fallback: bool = False,
                 idle=None, unsure=None) -> dict:
    """One request to the design API; the 2xx answer's JSON, else one line (the server's own, with its status).
    `idle` and `unsure` as wf_cloud_lease.api_call's (the upload's own idle limit, and its unreachable line's end)."""
    from urllib.parse import quote
    import wf_cloud_lease
    return wf_cloud_lease.api_call(link, prog, nothing, method,
                                   f"/api/design/{quote(link.project, safe='')}/builds{suffix}", body=body,
                                   content_type="application/gzip", fallback=fallback, idle=idle, unsure=unsure)


def _build_folder(args, prog: str) -> Path:
    """The design folder: an absolute path as given, else a path inside the product repo (--repo on a multi-repo host)."""
    raw = Path(args.folder).expanduser()
    if raw.is_absolute():
        folder = raw
    else:
        rel = PurePosixPath(args.folder.strip().strip("/"))
        if not str(rel) or ".." in rel.parts or str(rel) == ".":
            raise SystemExit(f"{prog}: --folder {args.folder!r} must be the design folder's path inside the product "
                             "repo (e.g. web/design) or an absolute path")
        name, repo = _product_repo(args.repo, prog)
        folder = repo / rel
    if not folder.is_dir():
        raise SystemExit(f"{prog}: refused -- no design folder at {folder} (nothing was published)")
    return folder


def _measure(out: Path, prog: str) -> tuple:
    """(bytes, files) of the build folder, refusing a link or a special file (a build holds only files and folders)."""
    import os
    total = files = 0
    for here, dirs, names in os.walk(out):
        for name in sorted(dirs + names):
            path = Path(here) / name
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise SystemExit(f"{prog}: refused -- {path.relative_to(out)} in {out} is a link or a special file: "
                                 "a build holds only files and folders (nothing was published)")
        for name in names:
            files += 1
            total += (Path(here) / name).stat().st_size
    return total, files


def _round_pages(manifest: dict, values: list, prog: str, nothing: str) -> list:
    """The round's pages (`--page`, repeatable): each value is a manifest page's `entry` (exact) or `route` (a route
    selects every page with it), or the options page's entry (`options.entry`, exact); the matched entries, unique,
    in the order the values are given (the review order): a route's pages sit at that value's place, in the
    manifest's order; an entry named again keeps its first place; the options entry is always last. A round may name
    only the options page. A value that matches nothing is refused before anything is sent. No value: no round."""
    if not values:
        return []
    pages = [p for p in manifest.get("pages") or [] if isinstance(p, dict) and isinstance(p.get("entry"), str)]
    options = manifest.get("options") if isinstance(manifest.get("options"), dict) else {}
    options_entry = options.get("entry") if isinstance(options.get("entry"), str) and options.get("entry") else None
    order = []
    for value in values:
        hits = [p["entry"] for p in pages if p["entry"] == value or (p.get("route") is not None and p.get("route") == value)]
        if value == options_entry:
            hits.append(options_entry)
        if not hits:
            raise SystemExit(f"{prog}: refused -- --page {value!r} is no page of the build: name a page's entry or route "
                             f"from its manifest.json, or its options page's entry ({nothing})")
        order.extend(e for e in hits if e not in order)
    if options_entry in order:
        order.remove(options_entry)
        order.append(options_entry)
    return order


def _round_states(manifest: dict, seq: list, pages: list, prog: str, nothing: str) -> dict:
    """The round's states (`--state`, repeatable): each key names a state of the page(s) the `--page` value given most
    recently before it selected, kept per entry in the order given, a repeat dropped; the result follows `pages`' order.
    Refused before anything is sent: a `--state` before any `--page`, one on the options page, and a key a selected
    page's manifest `states` lacks (a route's pages: each must have it). A state is a {key, label} object, the only
    shape the host keeps (server/design/share_list.py); any other entry is no state. No `--state`: {}."""
    by_entry = {p["entry"]: p for p in manifest.get("pages") or [] if isinstance(p, dict) and isinstance(p.get("entry"), str)}
    options = manifest.get("options") if isinstance(manifest.get("options"), dict) else {}
    options_entry = options.get("entry") if isinstance(options.get("entry"), str) and options.get("entry") else None
    states: dict = {}
    value = None
    for kind, item in seq:
        if kind == "page":
            value = item
            continue
        if kind != "state":
            continue
        if value is None:
            raise SystemExit(f"{prog}: refused -- --state {item!r} comes before any --page: give the page first, then "
                             f"its states ({nothing})")
        if value == options_entry:
            raise SystemExit(f"{prog}: refused -- --state {item!r} follows --page {value!r}, the options page "
                             f"{options_entry!r}, which has no states ({nothing})")
        hits = [e for e, p in by_entry.items() if e == value or (p.get("route") is not None and p.get("route") == value)]
        for entry in hits:
            listed = by_entry[entry].get("states")
            keys = [s["key"] for s in (listed if isinstance(listed, list) else [])
                    if isinstance(s, dict) and isinstance(s.get("key"), str) and s["key"] and isinstance(s.get("label"), str)]
            if item not in keys:
                has = f"its states are {', '.join(keys)}" if keys else "it has no states"
                raise SystemExit(f"{prog}: refused -- --state {item!r} is no state of the page {entry!r} (--page "
                                 f"{value!r}): {has} in the build's manifest.json (a state is a {{key, label}} "
                                 f"object) ({nothing})")
            kept = states.setdefault(entry, [])
            if item not in kept:
                kept.append(item)
    return {e: states[e] for e in pages if e in states}


def _round_title(raw, prog: str, nothing: str) -> str | None:
    """Validate and normalize `--title` before anything is sent: no disallowed control chars, collapsed whitespace to
    single spaces, non-empty, at most TITLE_MAX (120) chars. None when `--title` was omitted."""
    if raw is None:
        return None
    if not isinstance(raw, str) or _BAD_TITLE_CTRL.search(raw):
        raise SystemExit(f"{prog}: refused -- --title contains a disallowed control character ({nothing})")
    title = _TITLE_WS.sub(" ", raw).strip()
    if not title:
        raise SystemExit(f"{prog}: refused -- --title must not be empty ({nothing})")
    if len(title) > TITLE_MAX:
        raise SystemExit(f"{prog}: refused -- --title is {len(title)} characters: the cap is {TITLE_MAX} characters ({nothing})")
    return title


def _round_changes(manifest: dict, seq: list, pages: list, prog: str, nothing: str) -> dict | None:
    """The round's explicit changes (`--changed-page` / `--changed-state`): validated pre-upload against manifest.json.
    `--changed-state` attaches to the most recently preceding `--changed-page` or `--page` and automatically adds that
    page to `changes.pages`. Returns `{"pages": [...], "states": {...}}` in round-then-given order (options last), or
    None when neither flag was given."""
    if not any(kind in ("changed_page", "changed_state") for kind, _ in seq):
        return None
    by_entry = {p["entry"]: p for p in manifest.get("pages") or [] if isinstance(p, dict) and isinstance(p.get("entry"), str)}
    options = manifest.get("options") if isinstance(manifest.get("options"), dict) else {}
    options_entry = options.get("entry") if isinstance(options.get("entry"), str) and options.get("entry") else None
    changed_pages: list = []
    changed_states: dict = {}
    last_page = None  # (flag_name, value)
    for kind, item in seq:
        if kind == "page":
            last_page = ("--page", item)
            continue
        if kind == "changed_page":
            hits = [e for e, p in by_entry.items() if e == item or (p.get("route") is not None and p.get("route") == item)]
            if item == options_entry and options_entry not in hits:
                hits.append(options_entry)
            if not hits:
                raise SystemExit(f"{prog}: refused -- --changed-page {item!r} is no page of the build: name a page's "
                                 f"entry or route from its manifest.json, or its options page's entry ({nothing})")
            if pages:
                outside = [e for e in hits if e not in pages]
                if outside:
                    raise SystemExit(f"{prog}: refused -- --changed-page {item!r} ({', '.join(outside)}) is outside "
                                     f"this round's --page list ({', '.join(pages)}): add it with --page first ({nothing})")
            changed_pages.extend(e for e in hits if e not in changed_pages)
            last_page = ("--changed-page", item)
            continue
        if kind != "changed_state":
            continue
        if last_page is None:
            raise SystemExit(f"{prog}: refused -- --changed-state {item!r} comes before any --changed-page or --page: "
                             f"give the page first, then its changed states ({nothing})")
        flag, value = last_page
        if value == options_entry:
            raise SystemExit(f"{prog}: refused -- --changed-state {item!r} follows {flag} {value!r}, the options page "
                             f"{options_entry!r}, which has no states ({nothing})")
        hits = [e for e, p in by_entry.items() if e == value or (p.get("route") is not None and p.get("route") == value)]
        for entry in hits:
            listed = by_entry[entry].get("states")
            keys = [s["key"] for s in (listed if isinstance(listed, list) else [])
                    if isinstance(s, dict) and isinstance(s.get("key"), str) and s["key"] and isinstance(s.get("label"), str)]
            if item not in keys:
                has = f"its states are {', '.join(keys)}" if keys else "it has no states"
                raise SystemExit(f"{prog}: refused -- --changed-state {item!r} is no state of the page {entry!r} "
                                 f"({flag} {value!r}): {has} in the build's manifest.json (a state is a {{key, label}} "
                                 f"object) ({nothing})")
            if entry not in changed_pages:
                changed_pages.append(entry)
            kept = changed_states.setdefault(entry, [])
            if item not in kept:
                kept.append(item)
    ordered = [e for e in pages if e in changed_pages] + [e for e in changed_pages if e not in pages]
    if options_entry in ordered:
        ordered.remove(options_entry)
        ordered.append(options_entry)
    return {"pages": ordered, "states": {e: changed_states[e] for e in ordered if e in changed_states}}


def _stale_line(manifest: dict, folder: Path, prog: str, nothing: str):
    """The stale-commit check, when the manifest names its source commit and the folder sits in a git repo: a build
    made from another commit than the repo's HEAD is refused before anything is sent (rebuild after the commit); a
    build made from uncommitted changes publishes, and this returns its one `stale:` line. Else None."""
    source = manifest.get("source") if isinstance(manifest.get("source"), dict) else {}
    commit = source.get("commit")
    if not isinstance(commit, str) or not commit.strip():
        return None
    proc = subprocess.run(["git", "-C", str(folder), "rev-parse", "HEAD"], capture_output=True, text=True)
    head = proc.stdout.strip() if proc.returncode == 0 else ""
    if not head:
        return None
    commit = commit.strip().lower()
    if not (head.startswith(commit) or commit.startswith(head)):
        raise SystemExit(f"{prog}: refused -- the build was made from commit {commit[:7]}, but its repo is at {head[:7]}: "
                         f"build the design folder again after the commit, then publish ({nothing})")
    if source.get("dirty") is True:
        return (f"stale: the build was made from uncommitted changes on {commit[:7]}; the published build is not that "
                "commit's design")
    return None


def validate_design_publish_args(
    args: argparse.Namespace,
    prog: str = "design-publish",
    nothing: str = "nothing was published",
) -> tuple[str | None, str | None]:
    """Pure CLI argument validation for `design-publish` (zero disk I/O): relative `--folder` syntax,
    `--state`/`--changed-state` pairing (before any `--page` / `--changed-page`), `--title`, and `--revises`.
    Runs before `cloud_run` so invalid flags refuse with zero HTTP requests, online or offline."""
    raw = Path(args.folder).expanduser()
    if not raw.is_absolute():
        rel = PurePosixPath(args.folder.strip().strip("/"))
        if not str(rel) or ".." in rel.parts or str(rel) == ".":
            raise SystemExit(f"{prog}: --folder {args.folder!r} must be the design folder's path inside the product "
                             "repo (e.g. web/design) or an absolute path")
    seq = getattr(args, "round", None) or []
    seen_page = False
    seen_any_page = False
    for kind, item in seq:
        if kind == "page":
            seen_page = True
            seen_any_page = True
        elif kind == "state" and not seen_page:
            raise SystemExit(f"{prog}: refused -- --state {item!r} comes before any --page: give the page first, then "
                             f"its states ({nothing})")
        elif kind == "changed_page":
            seen_any_page = True
        elif kind == "changed_state" and not seen_any_page:
            raise SystemExit(f"{prog}: refused -- --changed-state {item!r} comes before any --changed-page or --page: "
                             f"give the page first, then its changed states ({nothing})")
    round_title = _round_title(getattr(args, "title", None), prog, nothing)
    asked = (getattr(args, "revises", None) or "").strip() or None
    if asked is not None and asked != "none" and not BUILD_ID.fullmatch(asked):
        raise SystemExit(f"{prog}: refused -- --revises {asked!r} is not a build id (design-builds lists them) or "
                         f"none ({nothing})")
    return round_title, asked


def design_publish(args: argparse.Namespace, *, prepare_only: bool = False) -> None:
    """Publish the design folder's build (out/, manifest.json at its root) to the linked project: refused unmarked,
    over a cap or unlinked before anything is sent; prints the build's URL (`url=`, viewer on sikstack) and `host=`
    last. With `prepare_only=True`, pure CLI checks always run pre-cloud (0 HTTP requests); when `_needs_cloud_repos`
    is False, folder, manifest, round, stale-commit, and cap checks also run pre-cloud and cache the packed build
    (invalidated if `project_facts_fold()` changes `nested_repos()` for a relative `--folder`)."""
    import io
    import tarfile
    import tempfile
    prog, nothing = "design-publish", "nothing was published"
    prepared = getattr(args, "_design_prepared", None)
    if prepared is not None:
        delattr(args, "_design_prepared")
        prep_repos, folder, round_pages, match_pages, asked, stale, packed, body = prepared
        if not Path(args.folder).expanduser().is_absolute() and prep_repos != nested_repos():
            prepared = None
    if prepared is None:
        round_title, asked = validate_design_publish_args(args, prog, nothing)
        if prepare_only and _needs_cloud_repos(args):
            return
        prep_repos = list(nested_repos())
        folder = _build_folder(args, prog)
        out = folder / "out"
        manifest_path = out / "manifest.json"
        if not manifest_path.is_file():
            raise SystemExit(f"{prog}: refused -- {folder} has no build: {manifest_path} is missing (build the folder with "
                             f"its own build command first) ({nothing})")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            raise SystemExit(f"{prog}: refused -- {manifest_path} cannot be read ({exc.__class__.__name__}) ({nothing})")
        if not isinstance(manifest, dict) or manifest.get("$design") != MANIFEST_MARK:
            raise SystemExit(f"{prog}: refused -- {manifest_path} is not a design build's manifest (no "
                             f"\"$design\": \"{MANIFEST_MARK}\") ({nothing})")
        seq = getattr(args, "round", None) or []
        round_pages = _round_pages(manifest, [v for k, v in seq if k == "page"], prog, nothing)
        round_states = _round_states(manifest, seq, round_pages, prog, nothing)
        round_changes = _round_changes(manifest, seq, round_pages, prog, nothing)
        # What a sibling slice's round is matched on: the round, or on a revise pass that names none, what it changed.
        match_pages = round_pages or (round_changes or {}).get("pages") or []
        stale = _stale_line(manifest, folder, prog, nothing)
        size, files = _measure(out, prog)
        if files > CAP_FILES:
            raise SystemExit(f"{prog}: refused -- the build holds {files:,} files: the cap is {CAP_FILES:,} files ({nothing})")
        if size > CAP_UNPACKED:
            raise SystemExit(f"{prog}: refused -- the build is {size:,} bytes ({_mb(size)}) unpacked: the cap is "
                             f"{_mb(CAP_UNPACKED)} unpacked ({nothing})")
        packed_round = {}
        if round_pages:
            packed_round["pages"] = round_pages
        if round_states:
            packed_round["states"] = round_states
        if round_title is not None:
            packed_round["title"] = round_title
        if round_changes is not None:
            packed_round["changes"] = round_changes
        with tempfile.TemporaryFile(prefix="sikstack-design-") as tmp:
            with tarfile.open(fileobj=tmp, mode="w:gz", compresslevel=6) as tar:
                for child in sorted(out.iterdir()):
                    if child.name == "manifest.json" and packed_round:
                        # The round goes into the packed manifest only: out/manifest.json on disk stays as built.
                        data = json.dumps({**manifest, "round": packed_round}, ensure_ascii=False).encode("utf-8")
                        info = tar.gettarinfo(str(child), arcname=child.name)
                        info.size = len(data)
                        tar.addfile(info, io.BytesIO(data))
                    else:
                        tar.add(str(child), arcname=child.name)
            packed = tmp.tell()
            if packed > CAP_COMPRESSED:
                raise SystemExit(f"{prog}: refused -- the build is {packed:,} bytes ({_mb(packed)}) compressed: the cap is "
                                 f"{_mb(CAP_COMPRESSED)} compressed ({nothing})")
            tmp.seek(0)
            body = tmp.read()
        if prepare_only:
            args._design_prepared = (prep_repos, folder, round_pages, match_pages, asked, stale, packed, body)
            return
    sdir = require_slice(args.slice) if getattr(args, "slice", None) else None
    link = _design_link(prog, nothing)
    # The key first, by one small request: the server refuses a key before it reads a body, so a refused key on a
    # megabytes upload would reach this checkout as a broken pipe instead of the server's one line. Its list of the
    # project's builds also says which build this publish may revise.
    held = _design_call(link, prog, nothing, "GET").get("builds")
    held = {b.get("id") for b in held if isinstance(b, dict)} if isinstance(held, list) else set()
    record = _publishes(sdir, args.slice) if sdir is not None else None
    revises, gone = _revises(asked, record, held, prog, nothing, sdir=sdir, round_pages=match_pages)
    suffix = f"?revises={revises}" if revises else ""
    # The connect (with the TLS handshake) waits up to 10 s. Once connected, the upload waits up to
    # wf_net.CLOUD_UPLOAD_IDLE (90 s) with no byte moving, from sending the body through to the answer. A connection
    # lost or silent before the whole request is handed to the socket published nothing; one lost or silent after it
    # may have published the build, so its line says how to see. An HTTP error answer keeps its own line.
    import wf_net
    answer = _design_call(link, prog, nothing, "POST", suffix=suffix, body=body, idle=wf_net.CLOUD_UPLOAD_IDLE,
                          unsure="the build may still have been published: design-builds lists the project's builds")
    build = answer.get("build") if isinstance(answer.get("build"), dict) else {}
    private = bool(build.get("private"))
    print(f"published={build.get('id')} url={_open_url(build, answer)} private={'yes' if private else 'no'} "
          f"commit={str(build.get('commit') or 'none')[:12]} branch={build.get('branch') or 'none'} "
          f"size={build.get('size')} files={build.get('files')} compressed={packed} "
          f"host={answer.get('url') or build.get('url')}")
    # The round as sikstack stored it: a revision that names no --page keeps its parent's (an older server answers none).
    stored = answer.get("round")
    shown_pages = stored if isinstance(stored, list) and all(isinstance(e, str) for e in stored) else round_pages
    if record is not None:
        record["publishes"].append({"build": build.get("id"), "url": _open_url(build, answer), "published_at": now_iso(),
                                    "revises": revises, "pages": shown_pages, "folder": _folder_in_repo(folder)})
        path = sdir / PUBLISHES_FILE
        write_json(path, record)
        print(f"revises={revises or 'none'} slice={args.slice} publishes={len(record['publishes'])} record={shown(path)}")
    elif revises:
        print(f"revises={revises}")
    if gone:
        print(f"note: {gone}")
    if shown_pages and not round_pages:
        print(f"note: no --page: this version keeps the round of {revises} ({len(shown_pages)} page"
              f"{'' if len(shown_pages) == 1 else 's'})")
    flagged = any(kind in ("changed_page", "changed_state") for kind, _ in getattr(args, "round", None) or [])
    if flagged and not revises:
        print("note: a first version marks nothing as changed: this publish revises no build (--revises <build> names one)")
    if revises and not flagged:
        print("note: no --changed-page or --changed-state: this version marks as changed only the pages and states it "
              "adds, so say in the report what else changed, and name it with those flags on the next publish")
    ambiguous = getattr(args, "_ambiguous_slices", None)
    if ambiguous:
        print(f"note: multiple active co-work slices ({', '.join(ambiguous)}): pass --slice <id> to record and chain this publish")
    if stale:
        print(stale)
    if private:
        print(f"private: made from a private recording ({build.get('recording') or 'design/data/local/'}), so its "
              "share link cannot be turned on")


def _folder_in_repo(folder: Path):
    """The design folder's path inside its git repo (`web/design`), or None outside one."""
    proc = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-prefix"], capture_output=True, text=True)
    return proc.stdout.strip().rstrip("/") or None if proc.returncode == 0 else None


def _publishes(sdir: Path, slice_id: str) -> dict:
    """The slice's publish record (design-publishes.json): every publish of the slice, oldest first, each
    {build, url, published_at, revises, pages, folder}; a new one when the slice has none."""
    path = sdir / PUBLISHES_FILE
    record = read_json(path) if path.is_file() else {}
    if not isinstance(record, dict) or not isinstance(record.get("publishes"), list):
        record = {"schema": PUBLISHES_SCHEMA, "slice": slice_id, "publishes": []}
    return record


def _sibling_revises(sdir: Path | None, held: set, round_pages: list | None) -> tuple:
    """When the current slice has no held publishes and the publish names pages (`--page`, else `--changed-page`), scan
    sibling slices under `sdir.parent` for held publishes whose recorded `pages` overlap `round_pages`; return `(newest_build, note)` or `(None, None)`."""
    if sdir is None or not round_pages or not sdir.parent.is_dir():
        return None, None
    want = set(round_pages)
    candidates = []
    for sib in sorted(sdir.parent.iterdir()):
        if sib == sdir or not sib.is_dir():
            continue
        path = sib / PUBLISHES_FILE
        if not path.is_file():
            continue
        try:
            rec = read_json(path)
        except (OSError, ValueError):
            continue
        entries = rec.get("publishes") if isinstance(rec, dict) else None
        if not isinstance(entries, list):
            continue
        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict) or entry.get("build") not in held:
                continue
            pages = entry.get("pages") if isinstance(entry.get("pages"), list) else []
            if want.intersection(pages):
                candidates.append((str(entry.get("published_at") or ""), idx, sib.name, entry["build"]))
    if not candidates:
        return None, None
    _, _, sib_name, bid = max(candidates)
    return bid, f"revising {bid} from sibling slice {sib_name} (matching pages); pass --revises none to start a new chain"


def _revises(asked, record, held: set, prog: str, nothing: str, sdir: Path | None = None,
             round_pages: list | None = None) -> tuple:
    """(the build this publish revises, or None; a note line, or None). --revises none: none. --revises <build>:
    that build, refused before the upload when the project does not hold it. Else, with --slice, the slice's last
    recorded publish the project still holds; if none, a sibling slice's newest held publish with overlapping pages
    (with a note naming `--revises none`); else a first version (noting when this slice's earlier builds are all gone)."""
    if asked == "none":
        return None, None
    if asked is not None:
        if asked not in held:
            raise SystemExit(f"{prog}: refused -- --revises {asked} is no build of this project (design-builds lists "
                             f"them) ({nothing})")
        return asked, None
    if record and record["publishes"]:
        for entry in reversed(record["publishes"]):
            if isinstance(entry, dict) and entry.get("build") in held:
                return entry["build"], None
    sib_build, sib_note = _sibling_revises(sdir, held, round_pages)
    if sib_build is not None:
        return sib_build, sib_note
    if record and record["publishes"]:
        return None, ("the slice's earlier builds are not found in this project (deleted, pruned, or another project's "
                      "builds): this publish is its design's first version")
    return None, None


def _open_url(build: dict, answer: dict | None = None):
    """The address a person opens a build at: the server's `viewer` (the build's viewer on sikstack), else (a server
    from before it named one) the build's host. Composed by the server, never here."""
    answer = answer or {}
    return answer.get("viewer") or build.get("viewer") or answer.get("url") or build.get("url")


def design_builds(args: argparse.Namespace) -> None:
    """The linked project's design builds, newest first, one line each: the id, then the URL to open (`url=`)."""
    prog, nothing = "design-builds", "nothing was read"
    link = _design_link(prog, nothing)
    builds = _design_call(link, prog, nothing, "GET").get("builds")
    builds = [b for b in builds if isinstance(b, dict)] if isinstance(builds, list) else []
    print(f"builds={len(builds)} project={link.project}")
    for b in builds:
        share = b.get("share") if isinstance(b.get("share"), dict) else {}
        extra = ""
        ver = b.get("version") if isinstance(b.get("version"), dict) else None
        if ver and isinstance(ver.get("n"), int) and isinstance(ver.get("total"), int):
            extra += f" version=v{ver['n']}/{ver['total']}"
        title = b.get("title")
        if isinstance(title, str) and title:
            safe_title = title.replace("\\", "\\\\").replace('"', '\\"')
            extra += f' title="{safe_title}"'
        if b.get("signed_at"):
            extra += " signed=yes"
        print(f"{b.get('id')} url={_open_url(b)} published_at={b.get('published_at')} "
              f"commit={str(b.get('commit') or 'none')[:12]} branch={b.get('branch') or 'none'} size={b.get('size')} "
              f"files={b.get('files')}{extra} private={'yes' if b.get('private') else 'no'} "
              f"share={'on' if share.get('on') else 'off'} host={b.get('url')}")


def design_delete(args: argparse.Namespace) -> None:
    """Delete one design build of the linked project: its row, then its files; its host answers 404 and its viewer
    says it is gone."""
    from urllib.parse import quote
    prog = "design-delete"
    nothing = "nothing was deleted"
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", args.build or ""):
        raise SystemExit(f"{prog}: {args.build!r} is not a build id (design-builds lists them) ({nothing})")
    link = _design_link(prog, nothing)
    answer = _design_call(link, prog, nothing, "DELETE", suffix="/" + quote(args.build, safe=""))
    print(f"deleted={answer.get('deleted') or args.build}")


def _slice_of(build: str) -> str | None:
    """The active slice whose publish record names this build (the latest such slice when two do), or None."""
    found = []
    for path in sorted(ACTIVE.glob(f"*/slices/*/{PUBLISHES_FILE}")):
        try:
            record = read_json(path)
        except (OSError, ValueError):
            continue
        entries = record.get("publishes") if isinstance(record, dict) else None
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and entry.get("build") == build:
                found.append((str(entry.get("published_at") or ""), path.parent.name))
    return max(found)[1] if found else None
