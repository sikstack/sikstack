"""The design part: `design-sign`, and (2.1.0) `design-publish`, `design-builds` and `design-delete`, (0.33.0)
`design-feedback`, and the retired `design-link` (0.7.0, a stub since 0.14.0). Imports wf_store; the publish verbs import wf_cloud when they run,
for the link, the key and the transport.

A product's design lives in its own repo, in the design folder its rules file declares (platform's is web/design/,
built and served by the repo's own commands); the engine reads it only through git, and design-publish only its
built out/ folder. `design-sign` records the
operator's literal sign-off words for a slice's design, with where the design stood in the product repo: its HEAD
commit, the folder's own last commit and the folder's uncommitted paths. The record is the slice folder's
design-signoff.json; a later sign-off of the same slice is appended, never replacing the earlier one.

Records of the retired canvas flow (.sikstack/docs/reference/design/: design.json, jobs/, rounds/) stay on disk as
plain files that nothing reads."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path, PurePosixPath

from wf_store import (  # noqa: E402
    ACTIVE, HOST_ROOT, MAIN_HOST, nested_repos, now_iso, read_json, require_slice, ROOT, shown, write_json,
    write_text,
)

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
    the design folder's last commit and its uncommitted paths. Refuses empty words and a folder that is not there."""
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
    path = sdir / SIGNOFF_FILE
    record = read_json(path) if path.is_file() else {"schema": SIGNOFF_SCHEMA, "slice": args.slice, "signoffs": []}
    record.setdefault("signoffs", []).append(entry)
    write_json(path, record)
    print(f"signed={args.slice} repo={name} folder={rel} commit={head[:12]} folder_commit={(folder_commit or 'none')[:12]} "
          f"uncommitted={len(uncommitted)} signoffs={len(record['signoffs'])} record={shown(path)}")


# -- publish: the design folder's build to the linked project's Design service ----------------------------------
# The three verbs talk to the design API (`/api/design/<project>/builds`) with this checkout's link and its workspace
# key, read by wf_cloud.CloudLink from the key file (never argv, never printed), over wf_cloud's own transport (its
# stall rules, no redirect followed, no proxy for a local server). There is one link (0.14.0): the [cloud] table, in
# the default checkout and in a leased phase's checkout alike (each holds its own [cloud] naming the same project).
# design-link is retired to a one-line stub. A local workspace that an older engine gave a design link, config.toml's
# [design] table (server and project_id, never the key), keeps publishing through it until the checkout links, with
# one note saying so; `link` then offers that table's project and drops the table in its config commit. [design] is not
# cloud mode: cloud_linked() reads only [cloud]. The verbs touch no workspace truth, so they run outside the cloud
# boundary (no pull, no batch, no lock): workflow.run asks design_api_only, which answers DESIGN_API_COMMANDS, the
# stub among them, but for a design-publish --slice (0.33.0), which records the publish in the slice's folder and so
# crosses it, as design-feedback (it writes the slice's feedback.md) and design-sign always do.
DESIGN_API_COMMANDS = ("design-publish", "design-builds", "design-delete", "design-link")
PUBLISHES_FILE = "design-publishes.json"
PUBLISHES_SCHEMA = 1
FEEDBACK_FILE = "feedback.md"
BUILD_ID = re.compile(r"b[a-z2-7]{25}")


def design_api_only(args: argparse.Namespace) -> bool:
    """Whether this command is a design API verb that touches no workspace truth (outside the cloud boundary)."""
    if args.cmd not in DESIGN_API_COMMANDS:
        return False
    return not (args.cmd == "design-publish" and getattr(args, "slice", None))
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
    from wf_store import _git, _git_available, _worktree_entries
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
    if wf_cloud.cloud_linked():
        return wf_cloud.api_link(prog, nothing)  # the link every API verb shares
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
    `idle` and `unsure` as wf_cloud.api_call's (the upload's own idle limit, and its unreachable line's end)."""
    from urllib.parse import quote
    import wf_cloud
    return wf_cloud.api_call(link, prog, nothing, method, f"/api/design/{quote(link.project, safe='')}/builds{suffix}",
                             body=body, content_type="application/gzip", fallback=fallback, idle=idle, unsure=unsure)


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


def design_publish(args: argparse.Namespace) -> None:
    """Publish the design folder's build (out/, manifest.json at its root) to the linked project: refused unmarked,
    over a cap or unlinked before anything is sent; prints the build's URL to open (`url=`, its viewer on sikstack, as
    the server names it: the build's own host admits only a ticket or a share link, so it is `host=`, last) and
    whether it is private."""
    import io
    import tarfile
    import tempfile
    prog, nothing = "design-publish", "nothing was published"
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
    round_pages = _round_pages(manifest, getattr(args, "page", None) or [], prog, nothing)
    sdir = require_slice(args.slice) if getattr(args, "slice", None) else None
    asked = (getattr(args, "revises", None) or "").strip() or None
    if asked is not None and asked != "none" and not BUILD_ID.fullmatch(asked):
        raise SystemExit(f"{prog}: refused -- --revises {asked!r} is not a build id (design-builds lists them) or "
                         f"none ({nothing})")
    stale = _stale_line(manifest, folder, prog, nothing)
    size, files = _measure(out, prog)
    if files > CAP_FILES:
        raise SystemExit(f"{prog}: refused -- the build holds {files:,} files: the cap is {CAP_FILES:,} files ({nothing})")
    if size > CAP_UNPACKED:
        raise SystemExit(f"{prog}: refused -- the build is {size:,} bytes ({_mb(size)}) unpacked: the cap is "
                         f"{_mb(CAP_UNPACKED)} unpacked ({nothing})")
    link = _design_link(prog, nothing)
    with tempfile.TemporaryFile(prefix="sikstack-design-") as tmp:
        with tarfile.open(fileobj=tmp, mode="w:gz", compresslevel=6) as tar:
            for child in sorted(out.iterdir()):
                if child.name == "manifest.json" and round_pages:
                    # The round goes into the packed manifest only: out/manifest.json on disk stays as built.
                    data = json.dumps({**manifest, "round": {"pages": round_pages}}, ensure_ascii=False).encode("utf-8")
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
    # The key first, by one small request: the server refuses a key before it reads a body, so a refused key on a
    # megabytes upload would reach this checkout as a broken pipe instead of the server's one line. Its list of the
    # project's builds also says which build this publish may revise.
    held = _design_call(link, prog, nothing, "GET").get("builds")
    held = {b.get("id") for b in held if isinstance(b, dict)} if isinstance(held, list) else set()
    record = _publishes(sdir, args.slice) if sdir is not None else None
    revises, gone = _revises(asked, record, held, prog, nothing)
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
    if record is not None:
        record["publishes"].append({"build": build.get("id"), "url": _open_url(build, answer), "published_at": now_iso(),
                                    "revises": revises, "pages": round_pages})
        path = sdir / PUBLISHES_FILE
        write_json(path, record)
        print(f"revises={revises or 'none'} slice={args.slice} publishes={len(record['publishes'])} record={shown(path)}")
    elif revises:
        print(f"revises={revises}")
    if gone:
        print(f"note: {gone}")
    if stale:
        print(stale)
    if private:
        print(f"private: made from a private recording ({build.get('recording') or 'design/data/local/'}), so its "
              "share link cannot be turned on")


def _publishes(sdir: Path, slice_id: str) -> dict:
    """The slice's publish record (design-publishes.json): every publish made with --slice, oldest first, each
    {build, url, published_at, revises, pages}; a new one when the slice has none."""
    path = sdir / PUBLISHES_FILE
    record = read_json(path) if path.is_file() else {}
    if not isinstance(record, dict) or not isinstance(record.get("publishes"), list):
        record = {"schema": PUBLISHES_SCHEMA, "slice": slice_id, "publishes": []}
    return record


def _revises(asked, record, held: set, prog: str, nothing: str) -> tuple:
    """(the build this publish revises, or None; a note line, or None). --revises none: none. --revises <build>:
    that build, refused before the upload when the project does not hold it. Else, with --slice, the slice's last
    recorded publish the project still holds (a note says so when the slice's earlier builds are all gone)."""
    if asked == "none":
        return None, None
    if asked is not None:
        if asked not in held:
            raise SystemExit(f"{prog}: refused -- --revises {asked} is no build of this project (design-builds lists "
                             f"them) ({nothing})")
        return asked, None
    if not record or not record["publishes"]:
        return None, None
    for entry in reversed(record["publishes"]):
        if isinstance(entry, dict) and entry.get("build") in held:
            return entry["build"], None
    return None, ("the slice's earlier builds are not found in this project (deleted, pruned, or another project's "
                  "builds): this publish is its design's first version")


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
        print(f"{b.get('id')} url={_open_url(b)} published_at={b.get('published_at')} "
              f"commit={str(b.get('commit') or 'none')[:12]} branch={b.get('branch') or 'none'} size={b.get('size')} "
              f"files={b.get('files')} private={'yes' if b.get('private') else 'no'} "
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
                       f"{SIGNOFF_FILE} (a later sign-off is appended); refuses empty --words",
                       description="Run only on the operator's literal words in the session. The design folder is the one the "
                       "product repo's rules file declares (e.g. web/design); --repo names the repo on a multi-repo host.")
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
    p.add_argument("--page", action="append", default=None, metavar="ENTRY_OR_ROUTE",
                   help="a page the round made (repeatable, in the order given: the review order): a manifest page's "
                   "entry (exact) or route (a route selects every page with it), or the options page's entry "
                   "(options.entry, exact) when the round made the options; quote each value (a bracketed route is a "
                   "shell glob). The packed manifest.json (never out/ on disk) gains round: {pages: [entries]} in the "
                   "order given (a route's pages at its place, in manifest order; a repeat keeps its first place), the "
                   "options entry last, and the build's viewer and its share list (/_pages) show only those pages in "
                   "that order, the options only when named; a round may name only the "
                   "options page. A value no page has is refused before anything is sent. No --page: no round, every "
                   "page and the options listed")
    p.add_argument("--slice", default=None, help="the slice this publish is a stop of: the publish is recorded in its "
                   f"folder's {PUBLISHES_FILE} (build, url, when, revises, pages), and it revises that slice's last "
                   "recorded build the project still holds (the next version of the same design); the command then "
                   "crosses the cloud boundary, as design-sign does")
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
                       "open (its viewer on sikstack), when, commit, branch, size, files, private, share and its host")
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
