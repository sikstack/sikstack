"""`phase scope` and the pathspecs (single repo, nested, multi-repo)."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path

from wf_caps import READ
from wf_store import HOST_ROOT, NESTED, ROOT
from wf_model import _git_work_tree_root, nested_repo_path, nested_repos, read_json
from wf_ids import phase_execution
from wf_gitio import _branch_exists, _git, _git_available, _rev_parse
from wf_select import git_current_branch

from wf_repo_base import (
    _active_set_repos, _default_branch, _diff_product_files, EMPTY_TREE, _find_phase_dir, NOT_IN_SET,
    _phase_creation_commit, _phase_repo_path, _phase_repo_store, _phase_review_commit, PRODUCT_PATHSPEC,
    _repo_current_branch, resolve_repo_base, _resolve_store_ref, SCOPE_HINT, _status_product_files, _store_branch_tip,
)
from wf_repos import _nested_dir_name
from wf_diffkind import diff_kind, diff_line


def phase_scope(args: argparse.Namespace) -> None:
    """Read-only: the phase's boundary -- its creation commit, the base..head range and the
    product files that range changed (works/ and docs/ excluded) -- printed for the review and a
    fidelity slice to re-run the regression checklist inside.

    Default stream: base = the creation commit's parent (so a creation commit batched with product
    edits still counts), head = HEAD, or the commit that recorded a passing review on a done phase.
    Parallel mode: base = the merge-base with the default branch, measured on the phase branch.
    Advisory everywhere: no git means one explanatory line and exit 0; an uncommitted phase lists
    the working tree instead; `--base` / `--head` override either end verbatim, and then a `diff=` line (per repo on a
    multi-repo host) says words or code for that range (`wf_diffkind`).
    """
    if getattr(args, "pathspec", False):  # an in-engine caller builds its own Namespace
        _phase_scope_pathspec_only(args)
        return
    if not args.phase:
        raise SystemExit("phase scope: name the phase (phase scope <P>), or print the product pathspec alone with phase scope --pathspec")
    pdir, archived = _find_phase_dir(args.phase)
    data = read_json(pdir / "phase.json")
    spec = product_pathspec()  # at root; the nested readers take theirs from the same function
    out = {"phase": args.phase, "status": data.get("status"), "archived": archived, "mode": "default",
           "creation_commit": None, "base": None, "base_kind": None, "head": None, "head_kind": None,
           "range": None, "commits": 0, "pathspec": spec, "files": [], "uncommitted": [], "notes": [], "hint": SCOPE_HINT}

    def emit(lines):
        if args.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            for ln in lines:
                print(ln)

    header = [f"phase={args.phase} status={data.get('status')} archived={str(archived).lower()}"]
    if NESTED is None and args.repo:
        raise SystemExit("phase scope --repo: refused -- a multi-repo host only; an at-root workspace's repo is its one product repo")
    if NESTED is not None:
        _phase_scope_nested(args, data, out, header, emit)
        return
    if not _git_available():
        out["mode"] = "no-git"
        out["hint"] = "phase scope: no git history readable here -- derive the boundary from the slices' result.md files"
        emit([out["hint"]])
        return

    creation = _phase_creation_commit(args.phase, pdir, archived)
    out["creation_commit"] = creation
    execution = phase_execution(data)
    tip, base, base_kind = "HEAD", None, None
    if args.base:
        base = _rev_parse(args.base)
        if not base:
            raise SystemExit(f"--base {args.base}: not a commit")
        base_kind = f"from --base {args.base}"
    elif execution and execution.get("branch"):
        out["mode"] = "parallel"
        branch = execution["branch"]
        default = _default_branch()
        if default is None:
            out["notes"].append("cannot find the default branch (no origin/HEAD, no main/master) -- measured from the creation commit; pass --base <ref> to narrow")
        else:
            if git_current_branch() == branch:
                ref = "HEAD"
            elif _branch_exists(branch):
                ref = branch
            elif _rev_parse(f"origin/{branch}"):
                ref = f"origin/{branch}"
            else:
                ref = None
                out["notes"].append(f"branch {branch} is gone (merged and torn down?) -- measured on this stream from the creation commit; concurrent default-stream work may appear; pass --base to narrow")
            if ref:
                mb = _git(["merge-base", default, ref], check=False)
                if mb.returncode == 0 and mb.stdout.strip():
                    base, tip, base_kind = mb.stdout.strip(), ref, f"merge-base with {default}"
                    if ref != "HEAD":
                        out["notes"].append(f"read from branch {ref}, not this checkout")
    if base is None:
        if creation is None:
            out["uncommitted"] = _status_product_files(pathspec=spec)
            lines = header + [f"mode={out['mode']}",
                              f"creation_commit=none (works/phases/active/{args.phase}/phase.json has no commit yet -- uncommitted phase, or a shallow clone)",
                              *pathspec_lines(spec),
                              f"uncommitted_product_files={len(out['uncommitted'])} (working tree; works/ and docs/ excluded)"]
            lines += [f"  {f['status']} {f['path']}" for f in out["uncommitted"]]
            lines += [f"note: {n}" for n in out["notes"]] + [SCOPE_HINT]
            emit(lines)
            return
        base = _rev_parse(f"{creation}^")
        if base:
            base_kind = "parent of the creation commit, so that commit's own product edits count"
        else:
            base, base_kind = EMPTY_TREE, "the empty tree: the creation commit has no readable parent (root commit, or a shallow clone)"
    if args.head:
        head = _rev_parse(args.head)
        if not head:
            raise SystemExit(f"--head {args.head}: not a commit")
        head_kind = f"from --head {args.head}"
    else:
        head, head_kind = None, None
        if (data.get("review") or {}).get("status") == "pass":
            head = _phase_review_commit(args.phase, base, tip)
            if head:
                head_kind = "the commit that recorded review.status=pass; pass --head HEAD to read to the tip"
        if not head:
            head, head_kind = _rev_parse(tip), f"the tip of {tip}"
    if not head:
        raise SystemExit(f"cannot resolve {tip} to a commit")
    rng = head if base == EMPTY_TREE else f"{base}..{head}"
    count = _git(["rev-list", "--count", rng], check=False).stdout.strip() or "0"
    files = _diff_product_files(base, head, pathspec=spec)
    out["notes"] += size_notes(base, head, files)
    uncommitted = _status_product_files(pathspec=spec) if head == _rev_parse("HEAD") else []
    out.update({"base": base, "base_kind": base_kind, "head": head, "head_kind": head_kind,
                "range": f"{base[:7]}..{head[:7]}", "commits": int(count), "files": files, "uncommitted": uncommitted})

    tally = {k: sum(1 for f in files if f["status"] == k) for k in ("A", "M", "D", "R")}
    subject = _git(["log", "-1", "--format=%s", creation], check=False).stdout.strip() if creation else ""
    lines = header + [f"mode={out['mode']}"]
    lines.append(f"creation_commit={creation}  {subject}" if creation else "creation_commit=none (measured from --base)")
    lines.append(f"base={base} ({base_kind})")
    lines.append(f"head={head} ({head_kind})")
    lines.append(f"range={out['range']} commits={count}")
    lines += pathspec_lines(spec)
    lines.append(f"product_files={len(files)} (added {tally['A']}, modified {tally['M']}, deleted {tally['D']}, renamed {tally['R']}; works/ and docs/ excluded)")
    for f in files:
        lines.append(f"  {f['status']} {f['from']} -> {f['path']}" if f.get("from") else f"  {f['status']} {f['path']}")
    if args.base or args.head:
        out["diff"] = diff_kind(base, head, cwd=ROOT, pathspec=spec)
        lines.append(diff_line(out["diff"]))
    if uncommitted:
        lines.append(f"uncommitted_product_files={len(uncommitted)} (working tree, not in the range above)")
        lines += [f"  {f['status']} {f['path']}" for f in uncommitted]
    lines += [f"note: {n}" for n in out["notes"]] + [SCOPE_HINT]
    emit(lines)


# Size advice (P153): files a reader never splits by hand -- lock files by name, generated or vendored by git's
# attributes, minified, source maps, binaries -- get no line.
LOCK_FILES = frozenset({
    "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb", "uv.lock",
    "poetry.lock", "Pipfile.lock", "Cargo.lock", "Gemfile.lock", "composer.lock", "go.sum",
})


_C_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}
BLOB_HEAD = 8000  # bytes read of a flagged blob to look for a NUL (a binary): never the whole blob


def _unquote(path: str) -> str:
    """A path as git prints it without -z back to the name itself: git C-quotes a name holding a byte above 0x7f
    (core.quotePath), a quote, a backslash or a control character (`"src/\\355..."`); any other path is returned as is."""
    if len(path) < 2 or path[0] != '"' or path[-1] != '"':
        return path
    body, raw, i = path[1:-1], bytearray(), 0
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body):
            octal = body[i + 1:i + 4]
            if body[i + 1] in _C_ESCAPES:
                raw.append(_C_ESCAPES[body[i + 1]])
                i += 2
                continue
            if len(octal) == 3 and all(c in "01234567" for c in octal):
                raw.append(int(octal, 8) & 0xFF)
                i += 4
                continue
        raw += body[i].encode("utf-8", "surrogateescape")
        i += 1
    return raw.decode("utf-8", "surrogateescape")


def _blobs(ref: str, paths: list, cwd) -> dict:
    """`{path: (oid, size)}` for each path that is a blob at `ref` (the names themselves, relative to `cwd`); others
    are absent. Read by `git ls-tree -z -l` with literal pathspecs, so every character of a name is itself."""
    if not paths or not ref or ref == EMPTY_TREE:
        return {}
    want, found = set(paths), {}
    for at in range(0, len(paths), 500):  # a bounded command line
        try:
            proc = subprocess.run(["git", "--literal-pathspecs", "ls-tree", "-z", "-l", ref, "--", *paths[at:at + 500]],
                                  cwd=str(cwd or ROOT), capture_output=True)
        except FileNotFoundError:
            return found
        for rec in proc.stdout.split(b"\0") if proc.returncode == 0 else []:
            meta, tab, name = rec.partition(b"\t")
            parts, p = meta.split(), name.decode("utf-8", "surrogateescape")
            if tab and len(parts) == 4 and parts[1] == b"blob" and parts[3].isdigit() and p in want:
                found[p] = (parts[2].decode(), int(parts[3]))
    return found


def _blob_head(oid: str, cwd) -> bytes:
    """The first BLOB_HEAD bytes of blob `oid` (empty on any failure): git is stopped there, never read whole."""
    try:
        proc = subprocess.Popen(["git", "cat-file", "blob", oid], cwd=str(cwd or ROOT), stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)
    except OSError:
        return b""
    try:
        return proc.stdout.read(BLOB_HEAD)
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()


def _attr_marked(ref: str, paths: list, cwd) -> set:
    """The paths git marks `linguist-generated` or `linguist-vendored` (read at `ref`, else the working tree)."""
    if not paths:
        return set()
    attrs = ["linguist-generated", "linguist-vendored"]
    raw = b""
    for source in (["--source", ref], []):
        proc = subprocess.run(["git", "check-attr", "-z", *source, *attrs, "--", *paths], cwd=str(cwd or ROOT), capture_output=True)
        if proc.returncode == 0:
            raw = proc.stdout
            break
    fields = raw.decode("utf-8", "surrogateescape").split("\0")
    return {fields[i] for i in range(0, len(fields) - 2, 3) if fields[i + 2] in ("set", "true")}


def size_notes(base: str, head: str, files: list, cwd=None, prefix: str = "") -> list:
    """Advice, never a failure (P153): one line per changed product file present at `head` over the read cap's near
    line (split it, or cut it to the soft cap) or its hard cap, and one for a file above near at `base` left between
    the soft cap and near at `head` (trimmed, not cut). Deleted files and the excluded kinds (LOCK_FILES above) are
    skipped; `files` is `_diff_product_files`' list (git's quoting kept: each name is unquoted here), its paths
    relative to `cwd`; `prefix` goes before each printed path, the name itself when printable, else git's quoting."""
    shown = {}
    for f in files:
        real = _unquote(f["path"])
        name = real.rsplit("/", 1)[-1]
        if f.get("status") != "D" and name not in LOCK_FILES and ".min." not in name and not real.endswith(".map"):
            shown[real] = real if real.isprintable() else f["path"]
    at_head = {p: v for p, v in _blobs(head, list(shown), cwd).items() if v[1] > READ.soft}
    if not at_head:
        return []
    origin = {_unquote(f["path"]): _unquote(f.get("from", f["path"])) for f in files}
    at_base = _blobs(base, [origin[p] for p in at_head], cwd)
    flagged = {}
    for p, (oid, size) in at_head.items():
        before = at_base.get(origin[p], (None, 0))[1]
        if size > READ.hard:
            flagged[p] = f"over the hard cap {READ.hard:,} B of one Read: split it, or cut it to the soft cap {READ.soft:,} B"
        elif size > READ.near:
            flagged[p] = f"over the near line {READ.near:,} B: split it, or cut it to the soft cap {READ.soft:,} B"
        elif before > READ.near:
            flagged[p] = (f"{before:,} B at the base: trimmed under the near line {READ.near:,} B, not cut to the soft cap "
                          f"{READ.soft:,} B: split it, or cut it to the soft cap")
    marked = _attr_marked(head, list(flagged), cwd)
    notes = []
    for p in flagged:
        if p in marked or b"\0" in _blob_head(at_head[p][0], cwd):
            continue
        notes.append(f"size: {prefix}{shown[p]} is {at_head[p][1]:,} B at the head, {flagged[p]} (advice, never a failure)")
    return notes


def _host_pathspec() -> list:
    """The host's product: everything but the nested workflow repo. Unlike at root, the host's own
    works/ or docs/ ARE product, so only the nested repo's folder is excluded."""
    return [".", f":(exclude){Path(os.path.relpath(ROOT, HOST_ROOT)).as_posix()}"]


REPO_PATHSPEC = ["."]  # a registered repo on a multi-repo host: the whole repo is product


def product_pathspec(repos=None) -> list:
    """THE pathspec phase scope reads product files with, for the folder it reads (the workspace root
    at root, the host root nested): at root `PRODUCT_PATHSPEC`, nested `_host_pathspec()`, and on a
    multi-repo host the host's own, with every registered repo's folder excluded too (each repo
    itself reads `REPO_PATHSPEC`). `phase scope` diffs with it and prints it, so the printed line is
    the one the file list was computed with (F2)."""
    if NESTED is None:
        return list(PRODUCT_PATHSPEC)
    return _host_pathspec() + [f":(exclude){r['path']}" for r in (repos or [])]


def pathspec_text(spec: list) -> str:
    """A pathspec as one POSIX-shell line, paste-ready after `--` (`shlex.join`: `:!` and `:(...)` quoted)."""
    return shlex.join(spec)


def pathspec_lines(spec, repos=None) -> list:
    """The `pathspec=` line(s) `phase scope` prints, the value being everything after `pathspec=`.
    `spec` is the pathspec the root or host read used (None: the host was not read, a `--repo`
    filter). At root and on a single-repo host (`repos` None) one line; on a multi-repo host one
    per repo read (`repo=<name> pathspec=.`, i.e. `REPO_PATHSPEC`) and then the host's
    (`repo=. (host) pathspec=...`), each relative to that repo's own folder."""
    if repos is None:
        return [f"pathspec={pathspec_text(spec)}"]
    lines = [f"repo={r['name']} pathspec={pathspec_text(REPO_PATHSPEC)}" for r in repos]
    if spec is not None:
        lines.append(f"repo=. (host) pathspec={pathspec_text(spec)}")
    return lines


def _phase_scope_pathspec_only(args: argparse.Namespace) -> None:
    """`phase scope --pathspec [<P>]`: print only the product pathspec, phase or no phase (the
    `read-code` skill runs outside one). The same functions `phase scope <P>` diffs with, so the same value."""
    if args.base or args.head:
        raise SystemExit("phase scope --pathspec: refused -- the pathspec has no range; drop --base/--head")
    repos = nested_repos() if NESTED is not None else []
    if args.repo and not repos:
        raise SystemExit("phase scope --repo: refused -- a multi-repo host only; drop --repo")
    wanted = list(dict.fromkeys(args.repo or []))
    names = [r["name"] for r in repos]
    unknown = [n for n in wanted if n not in names]
    if unknown:
        raise SystemExit(f"phase scope --repo: refused -- no registered repo is named {', '.join(unknown)} (registered: {', '.join(names)})")
    selected = [r for r in repos if not wanted or r["name"] in wanted]
    spec = None if wanted else product_pathspec(repos)
    out = {"mode": "default" if NESTED is None else ("nested-multi" if repos else "nested"), "pathspec": spec}
    if repos:
        out["repos"] = [{"name": r["name"], "path": r["path"], "pathspec": list(REPO_PATHSPEC)} for r in selected]
    lines = pathspec_lines(spec, selected if repos else None)
    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        for ln in lines:
            print(ln)


def _phase_scope_nested(args: argparse.Namespace, data: dict, out: dict, header: list, emit) -> None:
    """phase scope in a nested install: the same answer in the same format, read from the HOST repo.

    The nested repo holding works/ never sees the host's commits, so the range comes from the host
    anchors `phase new` and the passing review stamped into phase.json: base = `--base`, else
    `host_anchors.created` (the host HEAD at creation, so base..head with no `^`); head = `--head`,
    else `host_anchors.review_pass` once the review passed, else the host HEAD. A phase with no
    usable anchor lists the host working tree only, mirroring the uncommitted-phase path at root.

    P40: with no `--base` and no passing review, the base rule (`resolve_repo_base`) runs on the
    host; it changes the answer only for a rebased branch (rules 4-5, D35). A multi-repo host reads
    one range per registered repo instead (`_phase_scope_multi`)."""
    repos = nested_repos()
    if repos:
        _phase_scope_multi(args, data, out, header, emit, repos)
        return
    if args.repo:
        raise SystemExit("phase scope --repo: refused -- single-repo install: the host is the one repo; drop --repo")
    host = HOST_ROOT
    spec = product_pathspec()
    out["pathspec"] = spec
    nested_dir = spec[1].split(")", 1)[1]
    out["mode"] = "nested"
    if not _git_available(cwd=host):
        out["mode"] = "no-git"
        out["hint"] = f"phase scope: no git history readable in the host {host} -- derive the boundary from the slices' result.md files"
        emit([out["hint"]])
        return
    anchors = data.get("host_anchors") if isinstance(data.get("host_anchors"), dict) else {}
    created = anchors.get("created")
    out["creation_commit"] = created
    base = base_kind = None
    missing = None
    if args.base:
        base = _rev_parse(args.base, cwd=host)
        if not base:
            raise SystemExit(f"--base {args.base}: not a commit in the host repo {host}")
        base_kind = f"from --base {args.base}"
    elif created:
        passed = (data.get("review") or {}).get("status") == "pass"
        frozen = anchors.get("review_base") if passed else None
        if frozen:  # P40: the base the rule resolved at the passing review (written only when != created)
            base = _rev_parse(frozen, cwd=host)
            if base:
                base_kind = "the base the rule resolved when the review passed (the branch moved past the anchor, by a rebase onto or a merge of a newer default): phase.json host_anchors.review_base"
            else:
                out["notes"].append(f"host_anchors.review_base {frozen} is not a commit in the host repo -- measured from host_anchors.created instead")
        if base is None:
            base = _rev_parse(created, cwd=host)
            rule = None
            if not passed:
                # P40 (D35): the base rule. Rules 2-3 resolve to `created`, the output is exactly
                # today's; only a rebased branch (rules 4-5) moves the base.
                rule = resolve_repo_base(host, created, None, "host_anchors.created", _repo_current_branch(host), "--base <host-sha>")
            if rule is not None and rule["rule"] in (4, 5) and rule["base"]:
                base, base_kind = rule["base"], rule["kind"]
                if rule["note"]:
                    out["notes"].append(rule["note"])
            elif base:
                base_kind = "the host HEAD when the phase was created (or the host worktree's base after worktree start): phase.json host_anchors.created"
            else:
                missing = f"host_anchors.created {created} is not a commit in the host repo (rewritten history, or a shallow clone)"
    elif "created" in anchors:  # recorded as null: the host had no commit yet when the phase was created
        if _rev_parse("HEAD", cwd=host):
            base, base_kind = EMPTY_TREE, "the empty tree: the host had no commit when the phase was created"
        else:
            missing = "the host had no commit when the phase was created, and still has none"
    else:
        missing = "phase.json carries no host_anchors.created (a phase created at root, or before the nested engine)"
    if base is None:
        out["uncommitted"] = _status_product_files(cwd=host, pathspec=spec)
        lines = header + [f"mode={out['mode']}",
                          f"creation_commit=none ({missing} -- pass --base <host-sha> to measure a range)",
                          *pathspec_lines(spec),
                          f"uncommitted_product_files={len(out['uncommitted'])} (host working tree; {nested_dir}/ excluded)"]
        lines += [f"  {f['status']} {f['path']}" for f in out["uncommitted"]]
        lines += [f"note: {n}" for n in out["notes"]] + [SCOPE_HINT]
        emit(lines)
        return
    host_head = _rev_parse("HEAD", cwd=host)
    if args.head:
        head = _rev_parse(args.head, cwd=host)
        if not head:
            raise SystemExit(f"--head {args.head}: not a commit in the host repo {host}")
        head_kind = f"from --head {args.head}"
    else:
        head, head_kind = None, None
        passed = anchors.get("review_pass")
        if (data.get("review") or {}).get("status") == "pass" and passed:
            head = _rev_parse(passed, cwd=host)
            if head:
                head_kind = "the host HEAD when the review passed: phase.json host_anchors.review_pass; pass --head HEAD to read to the tip"
            else:
                out["notes"].append(f"host_anchors.review_pass {passed} is not a commit in the host repo -- read to the host's tip instead")
        if not head:
            head, head_kind = host_head, "the tip of the host's HEAD"
    if not head:
        raise SystemExit(f"cannot resolve the host's HEAD to a commit in {host}")
    rng = head if base == EMPTY_TREE else f"{base}..{head}"
    count = _git(["rev-list", "--count", rng], cwd=host, check=False).stdout.strip() or "0"
    files = _diff_product_files(base, head, cwd=host, pathspec=spec)
    out["notes"] += size_notes(base, head, files, cwd=host)
    uncommitted = _status_product_files(cwd=host, pathspec=spec) if head == host_head else []
    out.update({"base": base, "base_kind": base_kind, "head": head, "head_kind": head_kind,
                "range": f"{base[:7]}..{head[:7]}", "commits": int(count), "files": files, "uncommitted": uncommitted})
    tally = {k: sum(1 for f in files if f["status"] == k) for k in ("A", "M", "D", "R")}
    lines = header + [f"mode={out['mode']}"]
    if created:
        lines.append(f"creation_commit={created}  (the host HEAD at phase new, or the host worktree's base after worktree start)")
    elif "created" in anchors and not args.base:
        lines.append("creation_commit=none (the host had no commit at phase new)")
    else:
        lines.append("creation_commit=none (measured from --base)")
    lines.append(f"base={base} ({base_kind})")
    lines.append(f"head={head} ({head_kind})")
    lines.append(f"range={out['range']} commits={count}")
    lines += pathspec_lines(spec)
    lines.append(f"product_files={len(files)} (added {tally['A']}, modified {tally['M']}, deleted {tally['D']}, renamed {tally['R']}; read from the host repo, {nested_dir}/ excluded)")
    for f in files:
        lines.append(f"  {f['status']} {f['from']} -> {f['path']}" if f.get("from") else f"  {f['status']} {f['path']}")
    if args.base or args.head:
        out["diff"] = diff_kind(base, head, cwd=host, pathspec=spec)
        lines.append(diff_line(out["diff"]))
    if uncommitted:
        lines.append(f"uncommitted_product_files={len(uncommitted)} (host working tree, not in the range above)")
        lines += [f"  {f['status']} {f['path']}" for f in uncommitted]
    lines += [f"note: {n}" for n in out["notes"]] + [SCOPE_HINT]
    emit(lines)


def _scope_file_lines(files: list, prefix: str = "", indent: str = "  ") -> list:
    return [f"{indent}{f['status']} {prefix}{f['from']} -> {prefix}{f['path']}" if f.get("from") else f"{indent}{f['status']} {prefix}{f['path']}"
            for f in files]


def _prefixed(files: list, prefix: str) -> list:
    """Scope file entries with `prefix` (`<repo path>/`) on every path, for the union and the JSON."""
    out = []
    for f in files:
        g = dict(f, path=prefix + f["path"])
        if f.get("from"):
            g["from"] = prefix + f["from"]
        out.append(g)
    return out


def _phase_scope_multi(args: argparse.Namespace, data: dict, out: dict, header: list, emit, repos: list) -> None:
    """phase scope on a multi-repo host (P40 S1 §8): the phase's boundary is its commits in EACH
    registered repo, so one block per repo, read through `_phase_repo_path`.

    Per repo: base = per-repo `--base` (with exactly one `--repo`), else `repo_anchors.<name>.review_base`
    once the review passed, else the base rule; head = per-repo `--head`, else `review_pass` once the
    review passed, else the repo's HEAD. A repo with no anchor prints `base=none` and its working tree
    only -- never the empty tree, which would list the whole repo. The host's own block (every registered
    path excluded from its pathspec) prints only when it has a product file; without `--repo`,
    `--base`/`--head` still mean the host."""
    host = HOST_ROOT
    names = [r["name"] for r in repos]
    wanted = list(dict.fromkeys(args.repo or []))
    unknown = [n for n in wanted if n not in names]
    if unknown:
        raise SystemExit(f"phase scope --repo: refused -- no registered repo is named {', '.join(unknown)} (registered: {', '.join(names)})")
    if wanted and (args.base or args.head) and len(wanted) != 1:
        raise SystemExit("phase scope: refused -- with --repo, --base/--head set ONE repo's range, so they need exactly one --repo "
                         f"(got {len(wanted)}: {', '.join(wanted)}); without --repo they set the host's range")
    per_repo_override = bool(wanted)
    selected = [r for r in repos if not wanted or r["name"] in wanted]
    passed = (data.get("review") or {}).get("status") == "pass"
    anchors = data.get("repo_anchors") if isinstance(data.get("repo_anchors"), dict) else {}
    out["mode"] = "nested-multi"
    blocks, union, union_unc, total_commits, touched = [], [], [], 0, 0

    for repo in selected:
        name, rel = repo["name"], repo["path"]
        prefix = f"{rel}/"
        entry = {"name": name, "path": rel, "branch": None, "base": None, "base_kind": None, "head": None, "head_kind": None,
                 "range": None, "commits": 0, "pathspec": list(REPO_PATHSPEC), "files": [], "uncommitted": [], "notes": []}
        out.setdefault("repos", []).append(entry)
        path, why = _phase_repo_path(repo, data)
        store_only = False
        set_entry = _active_set_repos(data).get(name)
        if path is None and why.startswith(NOT_IN_SET) and per_repo_override and (args.base or args.head):
            # P40.S6: the explicit override S2 §17 names -- `--repo <name> --base/--head` reads a repo
            # outside this set from its main checkout, said so in a note (Decision 27).
            main = nested_repo_path(repo)
            if _git_work_tree_root(main):
                path, why = main, None
                entry["notes"].append(f"{name}: read from its main checkout {main} ({NOT_IN_SET}): another stream's working state, "
                                      f"measured only because --repo {name} --base/--head asked for it")
        elif path is None and not why.startswith(NOT_IN_SET) and isinstance(set_entry, dict):
            # An in-set repo whose worktree folder was removed on disk: read its committed range from the
            # shared git store by explicit frozen commit / set branch ref only (never store HEAD or status).
            store_path, _ = _phase_repo_store(repo, data)
            if store_path is not None:
                path, store_only = store_path, True
        if path is None:
            if why.startswith(NOT_IN_SET):
                line = f"repo={name} path={prefix} {why} -- pass --repo {name} --base/--head to read it"
                entry["notes"].append(line)
                blocks.append([line])
                continue
            entry["notes"].append(f"{name} skipped: {why}")
            blocks.append([f"repo={name} path={prefix} skipped ({why})"])
            continue
        anchor = anchors.get(name) if isinstance(anchors.get(name), dict) else None
        if store_only:
            branch_now, repo_head, tip_ref = _store_branch_tip(path, set_entry)
        else:
            branch_now = _repo_current_branch(path)
            repo_head = _rev_parse("HEAD", cwd=path)
            tip_ref = branch_now
        entry["branch"] = branch_now
        branch_txt = branch_now or "(detached)"
        if per_repo_override and args.head:
            if store_only:
                head, refused = _resolve_store_ref(args.head, path)
                if refused:
                    raise SystemExit(
                        f"--head {args.head} cannot be used for {name}: its worktree is missing and the shared git "
                        f"store's HEAD belongs to another stream; pass --head {tip_ref or '<commit>'}")
            else:
                head = _rev_parse(args.head, cwd=path)
            if not head:
                raise SystemExit(f"--head {args.head}: not a commit in {name} ({path})")
            head_kind = f"from --head {args.head}"
        else:
            head = head_kind = None
            frozen_head = anchor.get("review_pass") if (anchor and passed) else None
            if frozen_head:
                head = _rev_parse(frozen_head, cwd=path)
                if head:
                    if store_only:
                        tip_hint = f"; pass --repo {name} --head {tip_ref} to read to the tip" if tip_ref else ""
                        head_kind = f"{name}'s HEAD when the review passed: repo_anchors.{name}.review_pass{tip_hint}"
                    else:
                        head_kind = f"{name}'s HEAD when the review passed: repo_anchors.{name}.review_pass; pass --repo {name} --head HEAD to read to the tip"
                else:
                    entry["notes"].append(f"repo_anchors.{name}.review_pass {frozen_head} is not a commit in {name} -- read to its tip instead")
            if not head:
                if store_only:
                    head = repo_head
                    head_kind = f"the tip of {name}'s branch {tip_ref}" if head and tip_ref else None
                else:
                    head, head_kind = repo_head, f"the tip of {name}'s HEAD"
                    recorded = anchor.get("branch") if anchor else None
                    if recorded and branch_now != recorded:
                        entry["notes"].append(f"{name} is on {branch_txt}, the phase recorded {recorded} -- pass --repo {name} --head {recorded}")
        if store_only and not head:
            entry["notes"].append(f"{name} skipped: {why}")
            blocks.append([f"repo={name} path={prefix} skipped ({why})"])
            continue
        base = base_kind = None
        why_none = None
        if per_repo_override and args.base:
            if store_only:
                base, refused = _resolve_store_ref(args.base, path)
                if refused:
                    raise SystemExit(
                        f"--base {args.base} cannot be used for {name}: its worktree is missing and the shared git "
                        f"store's HEAD belongs to another stream; pass --base {tip_ref or '<commit>'}")
            else:
                base = _rev_parse(args.base, cwd=path)
            if not base:
                raise SystemExit(f"--base {args.base}: not a commit in {name} ({path})")
            base_kind = f"from --base {args.base}"
        elif anchor is None:
            why_none = f"no repo_anchors.{name} -- pass --repo {name} --base <sha>"
        else:
            frozen = anchor.get("review_base") if passed else None
            if frozen:
                base = _rev_parse(frozen, cwd=path)
                if base:
                    base_kind = f"frozen at the passing review: repo_anchors.{name}.review_base"
                else:
                    entry["notes"].append(f"repo_anchors.{name}.review_base {frozen} is not a commit in {name} -- the base rule decides instead")
            if base is None:
                res = resolve_repo_base(path, anchor.get("created"), repo.get("default_branch"), f"repo_anchors.{name}.created",
                                        branch_now, f"--repo {name} --base <sha>", head=head if store_only else None)
                base, base_kind = res["base"], res["kind"]
                if res["note"] and base:
                    entry["notes"].append(f"{name}: {res['note']}")
                elif not base:
                    why_none = f"{res['note']} -- pass --repo {name} --base <sha>"
        if base is None:
            unc = [] if store_only else _prefixed(_status_product_files(cwd=path, pathspec=REPO_PATHSPEC), prefix)
            entry["uncommitted"] = unc
            union_unc += unc
            touched += bool(unc)
            block = [f"repo={name} path={prefix} branch={branch_txt} base=none ({why_none})"]
            if unc:
                block.append(f"  uncommitted_product_files={len(unc)} (working tree)")
                block += _scope_file_lines(unc, indent="    ")
            blocks.append(block)
            out["notes"] += entry["notes"]
            continue
        if not head:
            raise SystemExit(f"cannot resolve {name}'s HEAD to a commit in {path}")
        if store_only:
            entry["notes"].append(f"{name}: {why}; read committed range from shared git store {path}")
        rng = head if base == EMPTY_TREE else f"{base}..{head}"
        count = int(_git(["rev-list", "--count", rng], cwd=path, check=False).stdout.strip() or "0")
        files = _diff_product_files(base, head, cwd=path, pathspec=REPO_PATHSPEC)
        entry["notes"] += size_notes(base, head, files, cwd=path, prefix=prefix)
        uncommitted = [] if store_only else (_status_product_files(cwd=path, pathspec=REPO_PATHSPEC) if head == repo_head else [])
        pfiles, punc = _prefixed(files, prefix), _prefixed(uncommitted, prefix)
        entry.update({"base": base, "base_kind": base_kind, "head": head, "head_kind": head_kind,
                      "range": f"{base[:7]}..{head[:7]}", "commits": count, "files": pfiles, "uncommitted": punc})
        union += pfiles
        union_unc += punc
        total_commits += count
        out["notes"] += entry["notes"]
        kind_line = []
        if per_repo_override and (args.base or args.head):
            entry["diff"] = diff_kind(base, head, cwd=path, pathspec=REPO_PATHSPEC)
            kind_line = [diff_line(entry["diff"], prefix, "  ")]
        if not (count or files or uncommitted):
            blocks.append([f"repo={name} path={prefix} commits=0 product_files=0 (untouched)"] + kind_line)
            continue
        touched += 1
        tally = {k: sum(1 for f in files if f["status"] == k) for k in ("A", "M", "D", "R")}
        block = [f"repo={name} path={prefix} branch={branch_txt} base={base[:7]} ({base_kind}) head={head[:7]} ({head_kind}) commits={count}",
                 f"  product_files={len(files)} (added {tally['A']}, modified {tally['M']}, deleted {tally['D']}, renamed {tally['R']})"]
        block += _scope_file_lines(pfiles, indent="    ") + kind_line
        if uncommitted:
            block.append(f"  uncommitted_product_files={len(uncommitted)} (working tree, not in the range above)")
            block += _scope_file_lines(punc, indent="    ")
        blocks.append(block)

    # The host's own block: never with a --repo filter; printed only when it has a product file
    # (a multi-repo host tracks nothing), or when --base/--head asked for its range.
    host_block = []
    host_anchors = data.get("host_anchors") if isinstance(data.get("host_anchors"), dict) else {}
    out["creation_commit"] = host_anchors.get("created")
    spec = None if wanted else product_pathspec(repos)  # every registered repo's folder excluded
    out["pathspec"] = spec
    if not wanted and host is not None and _git_available(cwd=host):
        base = base_kind = None
        if args.base:
            base = _rev_parse(args.base, cwd=host)
            if not base:
                raise SystemExit(f"--base {args.base}: not a commit in the host repo {host}")
            base_kind = f"from --base {args.base}"
        elif passed and host_anchors.get("review_base") and _rev_parse(host_anchors["review_base"], cwd=host):
            base, base_kind = _rev_parse(host_anchors["review_base"], cwd=host), "frozen at the passing review: host_anchors.review_base"
        elif "created" in host_anchors:
            res = resolve_repo_base(host, host_anchors.get("created"), None, "host_anchors.created", _repo_current_branch(host), "--base <host-sha>")
            base, base_kind = res["base"], res["kind"]
        host_head = _rev_parse("HEAD", cwd=host)
        head, head_kind = None, None
        if args.head:
            head = _rev_parse(args.head, cwd=host)
            if not head:
                raise SystemExit(f"--head {args.head}: not a commit in the host repo {host}")
            head_kind = f"from --head {args.head}"
        elif passed and host_anchors.get("review_pass"):
            head = _rev_parse(host_anchors["review_pass"], cwd=host)
            head_kind = "the host HEAD when the review passed: host_anchors.review_pass" if head else None
        if not head:
            head, head_kind = host_head, "the tip of the host's HEAD"
        files, count = [], 0
        if base and head:
            rng = head if base == EMPTY_TREE else f"{base}..{head}"
            count = int(_git(["rev-list", "--count", rng], cwd=host, check=False).stdout.strip() or "0")
            files = _diff_product_files(base, head, cwd=host, pathspec=spec)
            out["notes"] += size_notes(base, head, files, cwd=host)
            out.update({"base": base, "base_kind": base_kind, "head": head, "head_kind": head_kind, "range": f"{base[:7]}..{head[:7]}"})
        uncommitted = _status_product_files(cwd=host, pathspec=spec) if head == host_head else []
        union += files
        union_unc += uncommitted
        if files or uncommitted or args.base or args.head:
            total_commits += count
            tally = {k: sum(1 for f in files if f["status"] == k) for k in ("A", "M", "D", "R")}
            if base and head:
                host_block.append(f"repo=. (host) base={base[:7]} ({base_kind}) head={head[:7]} ({head_kind}) commits={count}")
            else:
                host_block.append("repo=. (host) base=none (no usable host_anchors.created -- pass --base <host-sha>)")
            host_block.append(f"  product_files={len(files)} (added {tally['A']}, modified {tally['M']}, deleted {tally['D']}, renamed {tally['R']}; "
                              f"{_nested_dir_name()}/ and the {len(repos)} repos excluded)")
            host_block += _scope_file_lines(files, indent="    ")
            if base and head and (args.base or args.head):
                out["diff"] = diff_kind(base, head, cwd=host, pathspec=spec)
                host_block.append(diff_line(out["diff"], indent="  "))
            if uncommitted:
                host_block.append(f"  uncommitted_product_files={len(uncommitted)} (host working tree, not in the range above)")
                host_block += _scope_file_lines(uncommitted, indent="    ")
            if files or uncommitted:
                out["notes"].append("the multi-repo host has product files of its own -- product belongs in the repos")

    out.update({"commits": total_commits, "files": union, "uncommitted": union_unc})
    lines = header + [f"mode=nested-multi repos={len(selected)} touched={touched}"]
    for block in blocks:
        lines += block
    lines += host_block
    if not union:
        lines.append(f"product_files=0 across {len(selected)} repos")
    lines += pathspec_lines(spec, selected)
    lines += [f"note: {n}" for n in out["notes"]] + [SCOPE_HINT]
    emit(lines)
