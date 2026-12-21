"""`sikstack mirror <folder>`: a local, unlinked copy of every record of this workspace, which any engine (a branch
engine among them) can run on without touching the source. Imports the store's modules, wf_cold and wf_cloud.

The copy is `<folder>/.sikstack/`, its own git repo with one commit, in local mode:
- linked: every path sikstack holds at its head (base.json's files, then the manifest's changes since the base's
  head) at sikstack's bytes: the disk's when its sha256 is sikstack's, else the cache's checked copy, else fetched
  (checked against sikstack's sha256); the event log is sikstack's whole log plus this disk's lines not yet sent (what
  the engine reads). An edit on disk not yet sent whose bytes sikstack does not hold is left out and counted. Beside
  them, the workflow repo's other files as they stand (templates, generated files, the nested marker,
  .gitattributes), config.toml without its [cloud] table; when sikstack is ahead of the source, the generated files are
  the source's until a command that rebuilds them (such as `next` or `check`) runs in the copy.
- local: the workflow repo's files (tracked, and untracked but not ignored) as they stand on disk.
A marker file, `.sikstack/mirror.json`, marks the copy: `link` refuses it on the file's existence alone, in one line.
What it holds (source, store, head, taken_at) is for a reader.

Mirror writes only the target and sends nothing, under any engine verdict (a branch engine on a linked checkout too):
linked, it runs outside the cloud boundary (wf_cloud_boundary.CLOUD_OWN: no pull, no commit step, no eviction) and,
under the checkout's lock, asks sikstack only reads (head, manifest, fetch), keeping nothing in `.sikstack/cache/`
and no refused-key note. The source's records, its bookkeeping, its cache and its git repo stay as they are; the
copy's one commit runs through plain git, never wf_gitio (which crosses the engine's write guard)."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

import wf_cold  # noqa: E402
from wf_store import HOST_ROOT, NESTED_MARKER, ROOT, STATE_DIR  # noqa: E402
from wf_model import now_iso  # noqa: E402
from wf_cloud import (  # noqa: E402
    CLOUD_COLD_FILES, CLOUD_COLD_PREFIXES, CLOUD_DIR, cloud_cold, cloud_cold_top, cloud_drop_link_lines, cloud_kind,
    cloud_linked, cloud_read_link, cloud_truth_rel, CloudError, CloudLock, MIRROR_MARKER, _sha,
)
from wf_cloud_session import CloudSession  # noqa: E402

ENGINE_REL = "works/engine.json"
_SKIP_TOPS = (CLOUD_DIR + "/", wf_cold.CACHE_DIR + "/", ".git/")
_GIT_ENV_DROP = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR")


def _real(path) -> Path:
    return Path(os.path.realpath(str(path)))


def _under(path: Path, top: Path) -> bool:
    return path == top or top in path.parents


def _target(raw: str) -> Path:
    """The folder `raw` names, checked: absent or an empty folder, and (every symlink followed) neither inside this
    workspace nor inside its host (the repo or host folder that holds `.sikstack/`). A refusal writes nothing."""
    text = (raw or "").strip()
    if not text:
        raise SystemExit("mirror: name a folder to write the copy into (absent or empty, outside this workspace's host)")
    path = Path(os.path.abspath(os.path.expanduser(text)))
    real = _real(path)
    host = _real(HOST_ROOT if HOST_ROOT is not None else ROOT.parent)
    for top, what in ((_real(ROOT), "this workspace"), (host, f"this workspace's host ({host})")):
        if _under(real, top):
            raise SystemExit(f"mirror: {path} is inside {what}: the copy goes outside it (a scratch folder), so no engine "
                             "run there can reach the source -- nothing was written")
    if os.path.lexists(str(path)) and not path.is_dir():
        raise SystemExit(f"mirror: {path} is a file, not a folder -- nothing was written")
    if path.is_dir() and any(path.iterdir()):
        raise SystemExit(f"mirror: {path} is not empty: name an absent or empty folder -- nothing was written")
    return path


def _git_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in _GIT_ENV_DROP}


def _repo_files() -> list:
    """The workflow repo's files, tracked and untracked but not ignored (plain git, read only), minus the sync's
    bookkeeping and the cache; sorted."""
    proc = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                          capture_output=True, env=_git_env())
    if proc.returncode != 0:
        why = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise SystemExit(f"mirror: git cannot list {ROOT}'s files ({why[-1] if why else 'exit ' + str(proc.returncode)}) "
                         "-- nothing was written")
    rels = {r for r in proc.stdout.decode("utf-8", "surrogateescape").split("\0") if r}
    return sorted(r for r in rels if not r.startswith(_SKIP_TOPS) and (ROOT / r).is_file() and not (ROOT / r).is_symlink())


def _head_local() -> str:
    proc = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, env=_git_env())
    head = proc.stdout.strip() if proc.returncode == 0 else ""
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=normal"],
                           capture_output=True, text=True, env=_git_env()).stdout.strip()
    return (head[:12] or "no commit") + (" plus uncommitted changes" if dirty else "")


def _config_text() -> str:
    """config.toml without its [cloud] table."""
    try:
        text = (ROOT / "config.toml").read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    lines = cloud_drop_link_lines(text.splitlines())
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines) + "\n" if lines else ""


def _marker(source: str, store: str, head: str) -> bytes:
    """The marker file: its existence marks the copy (link refuses it); what it holds is for a reader only."""
    return (json.dumps({"note": "A copy `sikstack mirror` wrote: local mode, never linked (link refuses it).",
                        "source": source, "store": store, "head": head, "taken_at": now_iso()}, indent=2) + "\n").encode("utf-8")


def _held_now(session: CloudSession) -> tuple:
    """({rel: {rev, sha256, kind}} sikstack holds at its head, that head): base.json's files as this checkout last synced
    them, then the manifest's changes since the base's head, in memory only (nothing is pulled into the source)."""
    info = session._ask("GET", "head")
    if str(info.get("project_id")) != session.link.project:
        raise CloudError(f"sikstack answered for project {info.get('project_id')}, not {session.link.project}: this "
                         "checkout's link is broken, and nothing was changed")
    base = session.base
    held = {rel: dict(entry) for rel, entry in base["files"].items() if isinstance(entry, dict)}
    head = info.get("head")
    if isinstance(head, int) and head != base["head"]:
        manifest = session._ask("GET", f"manifest?since={base['head']}")
        head, changes = manifest.get("head"), manifest.get("changes")
        if not isinstance(head, int) or not isinstance(changes, list):
            raise session._unreachable("a malformed manifest")
        for change in changes:
            rel = change.get("path") if isinstance(change, dict) else None
            if not cloud_truth_rel(rel):
                continue
            if change.get("deleted"):
                held.pop(rel, None)
            else:
                kind = "append" if cloud_kind(rel) == "append" or change.get("kind") == "append" else "file"
                held[rel] = {"rev": change.get("rev"), "sha256": change.get("sha256"), "kind": kind}
    return held, head if isinstance(head, int) else base["head"]


def _linked_files(session: CloudSession) -> tuple:
    """({rel: bytes}, head line, where, counts) of every path sikstack holds at its head, at its bytes, plus the repo's
    other files. Reads only: the disk, the cache, and sikstack (head, manifest, fetch)."""
    held, head_no = _held_now(session)
    synced = session.base["files"]
    out, need = {}, []
    took = {"disk": 0, "cache": 0, "fetched": 0}
    for rel, entry in sorted(held.items()):
        if cloud_kind(rel) != "file" or not isinstance(entry.get("sha256"), str):
            continue
        sha = entry["sha256"]
        disk = ROOT / rel
        data = disk.read_bytes() if disk.is_file() else None
        if data is not None and _sha(data) == sha:
            out[rel] = data
            took["disk"] += 1
            continue
        cached = wf_cold.CACHE / rel
        data = cached.read_bytes() if cloud_cold(rel) and cached.is_file() else None
        if data is not None and _sha(data) == sha:
            out[rel] = data
            took["cache"] += 1
        else:
            need.append(rel)
    got = session.fetch(need) if need else {}
    for rel in need:
        data = got.get(rel, (None, None))[1]
        if data is None or _sha(data) != held[rel]["sha256"]:
            raise SystemExit(f"mirror: sikstack holds {rel} at r{head_no} but sent no copy of it at those bytes: run "
                             "mirror again -- nothing was written")
        out[rel] = data
        took["fetched"] += 1
    for rel, entry in held.items():
        if cloud_kind(rel) == "append":
            out[rel] = wf_cold.event_log(cache=False)
    repo = _repo_files()
    # Left out: an edit not yet sent whose bytes the copy lacks -- a truth file on disk at other bytes than both the
    # base's and sikstack's (or one neither holds), or a file the base holds (never a cold one, which leaves the disk by
    # design) that is gone from it while sikstack still holds it.
    def differs(rel: str, entry) -> bool:
        return (entry or {}).get("sha256") != _sha((ROOT / rel).read_bytes())
    left = sum(1 for rel in repo if cloud_truth_rel(rel) and cloud_kind(rel) == "file"
               and differs(rel, synced.get(rel)) and differs(rel, held.get(rel)))
    left += sum(1 for rel, entry in synced.items() if isinstance(entry, dict) and entry.get("kind") == "file"
                and cloud_kind(rel) == "file" and not cloud_cold(rel) and not (ROOT / rel).is_file() and rel in held)
    for rel in repo:
        if not cloud_truth_rel(rel) and rel != "config.toml" and rel not in out:
            out[rel] = (ROOT / rel).read_bytes()
    engine = ROOT / ENGINE_REL
    if engine.is_file():
        out[ENGINE_REL] = engine.read_bytes()  # as it stands
    try:
        link = cloud_read_link() or {}
    except (OSError, ValueError):
        link = {}
    head = f"r{head_no}"
    where = f"{head} of project {link.get('project_id', '?')} on {link.get('server', '?')}"
    return out, head, where, dict(took, left=left)


def _linked_copy() -> tuple:
    """_linked_files under the checkout's lock, with a read-only session of its own (never the boundary's): a stop is
    one line, with nothing written."""
    try:
        with CloudLock():
            session = CloudSession(["mirror"])
            session.read_only = True
            return _linked_files(session)
    except CloudError as exc:
        raise SystemExit(f"mirror: {exc}")


def _kinds(files: dict) -> list:
    """The copy's counts, by kind, as one line each."""
    def folders(prefix: str) -> int:
        return len({r[len(prefix):].split("/", 1)[0] for r in files if r.startswith(prefix) and "/" in r[len(prefix):]})
    events = files.get("works/events.jsonl", b"").count(b"\n")
    tasks = sum(1 for r in files if r.startswith("works/tasks/") and r.endswith(".json") and r.count("/") == 2)
    rows = [f"{folders('works/phases/active/')} active phase(s), {folders('works/phases/archived/')} archived phase(s), "
            f"{folders('works/agenda/')} agenda item(s), {tasks} task(s), {events} event line(s)"]
    for top in CLOUD_COLD_PREFIXES + tuple(f for f in CLOUD_COLD_FILES if cloud_kind(f) == "file"):
        rows.append(f"{top} {sum(1 for r in files if cloud_cold(r) and cloud_cold_top(r) == top)} file(s)")
    return rows


def _git_steps(where: Path, steps: list) -> None:
    git = ["git", "-C", str(where), "-c", "user.name=sikstack mirror", "-c", "user.email=mirror@sikstack.invalid",
           "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
    for step in steps:
        proc = subprocess.run(git + step, capture_output=True, text=True, env=_git_env())
        if proc.returncode != 0:
            why = (proc.stderr.strip().splitlines() or [f"exit {proc.returncode}"])[-1]
            raise SystemExit(f"mirror: git {step[0]} in the copy failed ({why}) -- nothing was kept")


def _write_copy(target: Path, files: dict, message: str) -> None:
    """Every file under <target>/.sikstack/ (built beside it, then renamed), its own git repo with one commit. A nested
    install's copy gets a host too: <target> becomes a git repo with one empty commit that excludes .sikstack/, as an
    install's host does, and each repo the marker registers an empty git repo (excluded there too) on its default branch at its path, so the
    copy's engine finds the work trees it expects (no product file is copied). A failure removes all it wrote: the
    target was absent or empty."""
    made = not target.exists()
    target.mkdir(parents=True, exist_ok=True)
    work = target / (STATE_DIR + ".partial")
    try:
        for rel, data in files.items():
            path = work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        _git_steps(work, [["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "--no-verify", "-m", message]])
        os.replace(str(work), str(target / STATE_DIR))
        if NESTED_MARKER in files:
            repos = _marker_repos(files[NESTED_MARKER])
            _git_steps(target, [["init", "-q", "-b", "main"]])
            exclude = target / ".git" / "info" / "exclude"
            exclude.parent.mkdir(parents=True, exist_ok=True)
            with open(exclude, "a", encoding="utf-8") as f:
                f.write("".join(f"/{rel}/\n" for rel in [STATE_DIR] + [path for path, _ in repos]))
            _git_steps(target, [["commit", "-q", "--no-verify", "--allow-empty", "-m", "chore: the mirror's host"]])
            for path, branch in repos:
                (target / path).mkdir(parents=True, exist_ok=True)
                _git_steps(target / path, [["init", "-q", "-b", branch],
                                           ["commit", "-q", "--no-verify", "--allow-empty", "-m", "chore: an empty stand-in"]])
    except BaseException:
        if made:
            shutil.rmtree(str(target), ignore_errors=True)
        else:
            for leftover in list(target.iterdir()):
                if leftover.is_dir() and not leftover.is_symlink():
                    shutil.rmtree(str(leftover), ignore_errors=True)
                else:
                    leftover.unlink()
        raise


def _marker_repos(data: bytes) -> list:
    """[(host-relative path, default branch)] of the repos the nested marker registers, plain relative paths only."""
    try:
        repos = json.loads(data.decode("utf-8")).get("repos") or []
    except (ValueError, AttributeError):
        return []
    out = []
    for repo in repos if isinstance(repos, list) else []:
        path = repo.get("path") if isinstance(repo, dict) else None
        branch = repo.get("default_branch") if isinstance(repo, dict) else None
        parts = path.strip("/").split("/") if isinstance(path, str) else []
        if parts and not any(p in ("", ".", "..") for p in parts) and not path.startswith("/") and isinstance(branch, str) and branch:
            out.append(("/".join(parts), branch))
    return out


def cmd_mirror(args: argparse.Namespace) -> None:
    """`mirror <folder>`: the copy, then what it holds and where it was taken from."""
    target = _target(args.folder)
    if cloud_linked():
        files, head, where, took = _linked_copy()
        store = "cloud"
    else:
        files = {rel: (ROOT / rel).read_bytes() for rel in _repo_files() if rel != "config.toml"}
        head = _head_local()
        where, store, took = f"commit {head}", "local", None
    files["config.toml"] = _config_text().encode("utf-8")
    files[MIRROR_MARKER] = _marker(str(ROOT), store, head)
    _write_copy(target, dict(sorted(files.items())), f"sikstack mirror of {ROOT} at {where}")
    print(f"mirror: {target / STATE_DIR} (local mode, its own git repo, one commit; `link` refuses it)")
    print(f"taken at: {where} (store={store})")
    print(f"files: {len(files)}")
    for row in _kinds(files):
        print(f"  {row}")
    if took is not None:
        print(f"read: {took['disk']} from disk, {took['cache']} from .sikstack/{wf_cold.CACHE_DIR}/, "
              f"{took['fetched']} fetched from sikstack")
        if took["left"]:
            print(f"left out: {took['left']} edit(s) on disk not yet sent, at bytes sikstack does not hold: "
                  "they stay in the source, unsent, and the copy holds what sikstack holds")
    print(f"run any engine there: cd {target} && sikstack next")


def add_mirror_parsers(sub) -> None:
    """mirror, registered by the entry's build_parser."""
    p = sub.add_parser("mirror", help="Write a local, unlinked copy of every record of this workspace into FOLDER/.sikstack/ "
                       "(its own git repo, one commit), so any engine, a branch engine too, can run there without "
                       "touching the source. Linked: every path sikstack holds at its head, at sikstack's bytes (the disk's "
                       "when equal, else the cache's checked copy, else fetched), the whole event log, and the workflow "
                       "repo's other files, config.toml without [cloud]; edits not yet sent are left out and counted; "
                       "when sikstack is ahead, the copy's generated files are the source's until a command that "
                       "rebuilds them (such as next or check) runs in the copy. "
                       "Local: the workflow repo's files as they stand. FOLDER must be absent or empty and outside this "
                       "workspace and its host. Writes only FOLDER and sends nothing (no pull, no push, no eviction, "
                       "whichever engine runs it). A marker file, .sikstack/mirror.json, marks the copy; `link` refuses it")
    p.add_argument("folder", help="where to write the copy (absent or empty, outside this workspace's host)")
    p.set_defaults(func=cmd_mirror)
