"""`pr check`: size, components, body budgets, leaks, heading order and commit lines; `components_of`;
`nested_next_lines`."""
from __future__ import annotations

import json
import os
import posixpath
import re
import shlex
import subprocess
from pathlib import Path

import wf_release
import wf_setup
from wf_store import HOST_ROOT, NESTED, PLUGIN_ROOT, ROOT, WORKFLOW_CMD
from wf_model import _one_line, nested_repos, read_json
from wf_gitio import _git, _rev_parse
from wf_phases import require_phase
import wf_components

from wf_repo_base import _phase_repo_store, _repo_current_branch, _repo_default_branch
from wf_repos import effective_repo_convention, _repo_conventions_line, single_repo_commit_style_line
from wf_pr import (
    phase_pr, _pr_base_branch, PR_BODY_BUDGETS, _pr_branch_tip, _pr_default_base, PR_DEFAULT_HEADINGS, _pr_diff_ref,
    _pr_label, PR_LOCKFILES, _pr_read_base, _pr_shown_base, _pr_target, PR_TEMPLATE_DIRS, PR_TEMPLATE_MULTI_DIR,
    PR_TEMPLATE_NAME, branch_key, topic_file,
)
from wf_pr_rules import load_pr_rules, pr_rule_omits_review


# --- pr check: size, body budgets, leaks and heading order --------------------------------------

_PR_FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*([^\s`]*)")
_PR_FENCE_CLOSE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*$")
_PR_H2 = re.compile(r"^ {0,3}##(?!#)[ \t]+(.*?)[ \t]*#*[ \t]*$")
_PR_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
_PR_DETAILS_TAG = re.compile(r"<(/?)details\b[^>]*>", re.I)
_PR_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_PR_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_PR_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>")
# Leaks fail the check. Phase ids are case-sensitive on purpose: a percentile written `p95` passes, while
# `P95`, or a version like `P5`, fails even inside a code span -- authors write those another way (pr skill).
# A bare `S<n>` counts only in an ID position (after "slice", or in a run like `S6-S12` / `S6, S7`), so an
# `S3 bucket` passes; `DECOMP` always counts; a bare `REVIEW` counts only with its phase prefix.
_PR_LEAKS = (
    ("slice_id", re.compile(r"(?<![\w&])P\d+(?:-[a-z0-9]+)?\.(?:S\d+|F\d+|C\d+|K\d+|DECOMP\d*|REVIEW)\b")),
    ("slice_id", re.compile(r"\bDECOMP\d*\b")),
    ("slice_id", re.compile(r"(?i:\bslices?)[ \t]+S\d+\b")),
    ("slice_id", re.compile(r"\bS\d+[ \t]*(?:[\u2013\u2014/,-]|\band\b|\bto\b)[ \t]*S\d+\b")),
    ("phase_id", re.compile(r"(?<![\w&])P\d+(?:-[a-z0-9]{2,4})?\b")),
    ("phase_id", re.compile(r"(?<![\w&])P-[a-z0-9]{4}\b")),
    # The workspace's own folder, today's `.sikstack/` (bare or as a path) and the old installer's `workflow/`; a
    # domain (`*.sikstack.com`: a dot and a letter after it) is not the folder.
    ("workspace_path", re.compile(r"(?<![\w./-])(?:workflow/|\.sikstack(?![\w-]|\.[A-Za-z]))")),
    ("workspace_file", re.compile(r"(?<![\w.-])(?:phase|result|plan|intent)\.md\b|(?<![\w.-])(?:slice|phase)\.json\b")),
)
# Workspace vocabulary: a warning, never a fail ("slice" is also an ordinary word, a Go slice).
_PR_LEAK_WARNINGS = (
    ("orchestrator", re.compile(r"\borchestrators?\b", re.I)),
    ("executor", re.compile(r"\bexecutors?\b", re.I)),
    ("phase notebook", re.compile(r"\bphase notebooks?\b", re.I)),
    ("slice", re.compile(r"\bslices?\b", re.I)),
)
PR_LEAKS_SHOWN = 10
# A branch's commit messages (0.24.0): the same ids and workspace path as a body, plus an agenda id; a file name such as
# plan.md may be the product's own, so it is not read there.
_PR_COMMIT_LEAKS = tuple(k for k in _PR_LEAKS if k[0] != "workspace_file") + (
    ("agenda_id", re.compile(r"\bA\d+-[a-z0-9]{2,4}(?:/[a-z0-9]+)?\b")),)
_PR_TRAILER = re.compile(r"^co-authored-by:", re.I | re.M)
WORKSPACE_DIR = ".sikstack"  # wf_store.STATE_DIR: a product branch's tree never holds it


def _pr_fenced(lines: list) -> list:
    """`[(line, in_fence, mermaid)]`: each line with whether it sits inside a fenced code block (the
    fence lines included) and whether that block is Mermaid source."""
    out, fence = [], None
    for ln in lines:
        if fence is None:
            m = _PR_FENCE_OPEN.match(ln)
            if m:
                fence = (m.group(1)[0], len(m.group(1)), m.group(2).lower().startswith("mermaid"))
                out.append((ln, True, fence[2]))
            else:
                out.append((ln, False, False))
            continue
        out.append((ln, True, fence[2]))
        m = _PR_FENCE_CLOSE.match(ln)
        if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]:
            fence = None
    return out


def _pr_h2(text: str) -> list:
    """The H2 headings of a markdown text, in order: outside fenced code and HTML comments."""
    lines = _PR_COMMENT.sub("", text).split("\n")
    return [m.group(1) for ln, fenced, _mm in _pr_fenced(lines) if not fenced for m in [_PR_H2.match(ln)] if m]


def _pr_norm(heading: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", heading.lower()).split())


def _pr_drop_details(text: str) -> str:
    """`text` without its <details>...</details> blocks (nested ones included; an unclosed one runs to the end)."""
    out, depth, pos = [], 0, 0
    for m in _PR_DETAILS_TAG.finditer(text):
        if m.group(1):  # </details>
            if depth:
                depth -= 1
                if depth == 0:
                    pos = m.end()
            continue
        if depth == 0:
            out.append(text[pos:m.start()])
        depth += 1
    if depth == 0:
        out.append(text[pos:])
    return "".join(out)


def _pr_reading_chars(lines: list) -> int:
    """Reading chars of markdown lines (comments and Mermaid fences already gone): <details> blocks
    dropped, link and image URLs dropped (their text kept), HTML tags dropped (their text kept), and
    each whitespace run counted as one char."""
    text = _pr_drop_details("\n".join(lines))
    text = _PR_IMAGE.sub(r"\1", text)
    text = _PR_LINK.sub(r"\1", text)
    text = _PR_TAG.sub("", text)
    return len(" ".join(text.split()))


def pr_body_measure(text: str) -> dict:
    """The body's three budgeted counts: `whole` (raw source chars), `visible` (reading chars outside
    <details>) and `first_screen` (the visible reading chars before the first H2 after `## Review` -- the
    series line, Summary and Review; with no `## Review`, through the first H2 section)."""
    lines = [ln for ln, _fenced, mermaid in _pr_fenced(_PR_COMMENT.sub("", text).split("\n")) if not mermaid]
    heads = [i for i, (ln, fenced, _mm) in enumerate(_pr_fenced(lines)) if not fenced and _PR_H2.match(ln)]
    review = next((i for i in heads if _pr_norm(_PR_H2.match(lines[i]).group(1)) == "review"), None)
    after = [i for i in heads if i > (review if review is not None else (heads[0] if heads else len(lines)))]
    cut = after[0] if after else len(lines)
    return {"first_screen": _pr_reading_chars(lines[:cut]), "visible": _pr_reading_chars(lines), "whole": len(text)}


def pr_leaks(text: str, where: str) -> tuple:
    """`(fails, warns)`: each fail `(kind, match, where:line)`, each warning `(term, where:line)`."""
    fails, warns = [], []
    for n, line in enumerate(text.split("\n"), 1):
        taken = []
        for kind, rx in _PR_LEAKS:
            for m in rx.finditer(line):
                if any(m.start() < e and s < m.end() for s, e in taken):
                    continue
                taken.append((m.start(), m.end()))
                fails.append((kind, m.group(0), f"{where}:{n}"))
        for term, rx in _PR_LEAK_WARNINGS:
            for _m in rx.finditer(line):
                warns.append((term, f"{where}:{n}"))
    return fails, warns


def pr_commit_lines(path: Path, base: str, tip: str, branch: str, trailers) -> tuple:
    """`(lines, failed)` for a branch's own commits (`git log <base>..<tip>`): `commits=<n> read`, a `leak=` per id or
    workspace path in a subject or body (naming the commit), `trailer=forbidden` per commit carrying a Co-Authored-By
    line when `trailers` (the repo's convention) is `forbidden`, and `tracked_workspace=` when the branch's tree holds
    anything under `.sikstack`. Read-only."""
    lines, failed = [], False
    log = _git(["log", "--format=%H%x00%B%x1e", f"{base}..{tip}"], cwd=path, check=False)
    if log.returncode != 0:
        return [f"commits=unknown (git log {base}..{tip} failed)"], False
    commits = [c.strip("\n").split("\0", 1) for c in log.stdout.split("\x1e") if c.strip("\n")]
    lines.append(f"commits={len(commits)} read")
    leaks = []
    for sha, message in ((c[0], c[1] if len(c) > 1 else "") for c in commits):
        short = sha[:7]
        taken = []
        for kind, rx in _PR_COMMIT_LEAKS:
            for m in rx.finditer(message):
                if any(m.start() < e and st < m.end() for st, e in taken):
                    continue
                taken.append((m.start(), m.end()))
                leaks.append(f"leak={kind}:{m.group(0)} (commit {short})")
        if trailers == "forbidden" and _PR_TRAILER.search(message):
            lines.append(f"trailer=forbidden (commit {short}): the repo's convention forbids Co-Authored-By trailers")
            failed = True
    lines += leaks[:PR_LEAKS_SHOWN] + ([f"leak=+{len(leaks) - PR_LEAKS_SHOWN} more (commits)"] if len(leaks) > PR_LEAKS_SHOWN else [])
    failed = failed or bool(leaks)
    tracked = [t for t in _git(["ls-tree", "-r", "--name-only", tip, "--", WORKSPACE_DIR], cwd=path, check=False).stdout.split("\n") if t]
    if tracked:
        lines.append(f"tracked_workspace={WORKSPACE_DIR} ({len(tracked)} path(s) in {branch}'s tree, first {tracked[0]}) "
                     "-- the workspace never enters a product branch")
        failed = True
    return lines, failed


# A branch changing this engine's own pr check rules (P148) is judged here by the installed, older rules: these files,
# under a plugin folder whose .claude-plugin/plugin.json names the running plugin, make pr check print pr_check_self=
# (information: the verdict and exit stay the installed run's) with the branch's own engine and the same arguments.
PR_CHECK_RULE_FILES = ("scripts/wf_pr_check.py", "scripts/wf_components.py")


def pr_check_self(path: Path, base: str, tip: str):
    """`(plugin folder, [rule files])` when `<base>...<tip>` changes a rule file (PR_CHECK_RULE_FILES) of a plugin
    folder whose `.claude-plugin/plugin.json` at `tip` names the running plugin ('' is the repo root), else None.
    Read-only; no repo or plugin name is written here."""
    name = wf_setup.plugin_meta().get("name")
    names = _git(["diff", "--name-only", "-z", "-M", f"{base}...{tip}"], cwd=path, check=False)
    if not name or names.returncode != 0:
        return None
    found = {}
    for n in (t for t in names.stdout.split("\0") if t):
        for rule in PR_CHECK_RULE_FILES:
            if n == rule or n.endswith("/" + rule):
                found.setdefault(n[:-len(rule)].rstrip("/"), []).append(n)
    for folder in sorted(found):
        meta = _git(["show", f"{tip}:{folder + '/' if folder else ''}.claude-plugin/plugin.json"], cwd=path, check=False)
        try:
            ok = meta.returncode == 0 and json.loads(meta.stdout).get("name") == name
        except (ValueError, AttributeError):
            ok = False
        if ok:
            return folder, sorted(found[folder])
    return None


def pr_check_self_cmd(where: Path, folder: str, argv: list) -> str:
    """The command running the branch's own engine (`<where>/<folder>/scripts/workflow.py`) with `argv`."""
    engine = Path(where) / folder / "scripts" / "workflow.py" if folder else Path(where) / "scripts" / "workflow.py"
    return shlex.join(["python3", str(engine), *argv])


def _pr_check_argv(entry: dict, data: dict, body_arg, limit, title, by_hand) -> list:
    """This run's `pr check` arguments, for one entry, as the branch's engine takes them."""
    argv = ["pr", "check"] + ([] if by_hand else [data.get("id") or ""])
    for flag, value in (("--repo", entry.get("repo")), ("--branch", entry.get("branch")), ("--body", body_arg),
                        ("--base", entry.get("base") if by_hand else None), ("--limit", limit), ("--title", title)):
        if value is not None:
            argv += [flag, str(value)]
    return argv


def _pr_repo_trailers(repo):
    """The repo's Co-Authored-By rule (`allowed`, `forbidden`, `unknown`), or None outside a nested install."""
    if NESTED is None:
        return None
    if repo is not None:
        reg = next((r for r in nested_repos() if r["name"] == repo), None)
        return effective_repo_convention(reg)["coauthor_trailers"] if reg else None
    conv = NESTED.get("commit_convention")
    return conv.get("coauthor_trailers") if isinstance(conv, dict) else None


def pr_team_template(path: Path):
    """`(relpath, [H2 headings])` of the repo's PR template, first hit wins (PR_TEMPLATE_DIRS, the file
    name read case-insensitively, then a lone file in .github/PULL_REQUEST_TEMPLATE/), or `(None, None)`.
    `(<dir>, None)` names a template directory holding several files: no single template applies."""
    for d in PR_TEMPLATE_DIRS:
        base = path / d
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for name in names:
            if name.lower() == PR_TEMPLATE_NAME and (base / name).is_file():
                rel = name if d == "." else f"{d}/{name}"
                try:
                    return rel, _pr_h2((base / name).read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    continue
    multi = path / PR_TEMPLATE_MULTI_DIR
    try:
        files = sorted(f for f in os.listdir(multi) if (multi / f).is_file() and not f.startswith("."))
    except OSError:
        files = []
    if len(files) == 1:
        return f"{PR_TEMPLATE_MULTI_DIR}/{files[0]}", _pr_h2((multi / files[0]).read_text(encoding="utf-8", errors="replace"))
    if len(files) > 1:
        return f"{PR_TEMPLATE_MULTI_DIR}/", None
    return None, None


def pr_heading_problems(body_heads: list, expected) -> list:
    """`missing:<h>` / `order:<h>` for each expected H2 the body lacks, or holds out of order; extra H2s
    anywhere are fine."""
    norm = [_pr_norm(h) for h in body_heads]
    problems, pos = [], -1
    for h in expected:
        n = _pr_norm(h)
        idx = next((i for i in range(pos + 1, len(norm)) if norm[i] == n), None)
        if idx is None:
            problems.append(f"{'order' if n in norm else 'missing'}:{h}")
        else:
            pos = idx
    return problems


def _pr_generated_paths(path: Path, tip: str, paths: list) -> set:
    """The paths `git check-attr linguist-generated` marks set or true, read at the branch tip's
    attributes (`--source`, git >= 2.40), else the working tree's."""
    if not paths:
        return set()
    stdin = "\0".join(paths) + "\0"
    for cmd in (["check-attr", "--source", tip, "-z", "--stdin", "linguist-generated"], ["check-attr", "-z", "--stdin", "linguist-generated"]):
        try:
            proc = subprocess.run(["git", *cmd], cwd=str(path), input=stdin, capture_output=True, text=True, timeout=60)
        except Exception:  # noqa: BLE001 - no attributes readable: nothing is excluded as generated
            return set()
        if proc.returncode == 0:
            break
    else:
        return set()
    toks = proc.stdout.split("\0")
    return {toks[i] for i in range(0, len(toks) - 2, 3) if toks[i + 2] in ("set", "true")}


def pr_size(path: Path, base: str, branch: str):
    """`(size, None)` or `(None, why)`: the changed hand-written lines (added + deleted) of
    `git diff --numstat <base>...<branch>`, excluding linguist-generated paths, lockfiles and whole-file
    deletions; binary rows are excluded and counted. Tests and migrations count."""
    tip = _pr_branch_tip(path, branch)
    if tip is None:
        return None, f"branch {branch} is not in {path} (no local branch, no origin/{branch})"
    if not _rev_parse(base, cwd=path):
        return None, f"base {base} is not a commit in {path}"
    rng = f"{base}...{tip}"
    num = _git(["diff", "--numstat", "-z", "-M", rng], cwd=path, check=False)
    if num.returncode != 0:
        return None, f"git diff {rng} failed: {(num.stderr or '').strip()}"
    deleted = set(t for t in _git(["diff", "--name-only", "-z", "-M", "--diff-filter=D", rng], cwd=path, check=False).stdout.split("\0") if t)
    rows, toks, i = [], num.stdout.split("\0"), 0
    while i < len(toks):
        tok = toks[i]
        i += 1
        if not tok:
            continue
        parts = tok.split("\t")
        if len(parts) < 3:
            continue
        added, removed, p = parts[0], parts[1], parts[2]
        if not p:  # a rename or copy: the old path, then the new one, as their own tokens
            p = toks[i + 1] if i + 1 < len(toks) else ""
            i += 2
        rows.append((added, removed, p))
    generated = _pr_generated_paths(path, tip, [p for _a, _r, p in rows])
    size = {"lines": 0, "files": 0, "generated": 0, "lockfiles": 0, "deleted": 0, "binary": 0, "tip": tip}
    for added, removed, p in rows:
        if p in deleted:
            size["deleted"] += 1
        elif p in generated:
            size["generated"] += 1
        elif posixpath.basename(p) in PR_LOCKFILES:
            size["lockfiles"] += 1
        elif added == "-" or removed == "-":
            size["binary"] += 1
        else:
            size["lines"] += int(added) + int(removed)
            size["files"] += 1
    return size, None


# Components with no record: a changed file's component is its top-level folder when that folder holds a build file at
# the branch tip (wf_components.component_folders, the proposal's own rule; the root is never one here); a branch
# touching COMPONENT_WARN_AT or more of them warns (one branch per component).
COMPONENT_WARN_AT = 2


def _components_at(path: Path, base: str, tip: str) -> list:
    """The sorted components the changes `<base>...<tip>` touch (see wf_components.component_folders). Read-only;
    paths are read NUL-separated and never executed."""
    names = _git(["diff", "--name-only", "-z", "-M", f"{base}...{tip}"], cwd=path, check=False)
    tree = _git(["ls-tree", "-r", "-z", "--name-only", tip], cwd=path, check=False)
    if names.returncode != 0 or tree.returncode != 0:
        return []
    homes = set(wf_components.component_folders([t for t in tree.stdout.split("\0") if t]))
    return sorted({n.split("/", 1)[0] for n in names.stdout.split("\0") if "/" in n} & homes)


def components_of(path, base: str, branch: str) -> list:
    """The components (folder paths, sorted) branch `branch` touches against `base` (a commit-ish, e.g. `origin/main`)
    in the repo at `path`; [] when the branch or the base does not resolve."""
    path = Path(path)
    tip = _pr_branch_tip(path, branch)
    if tip is None or not _rev_parse(base, cwd=path):
        return []
    return _components_at(path, base, tip)


def pr_component_lines(path: Path, base: str, tip: str) -> tuple:
    """`(lines, warn)`: `components=<n> <dirs>`, and `component_warn=` at COMPONENT_WARN_AT or more."""
    comps = _components_at(path, base, tip)
    lines = [f"components={len(comps)}" + (f" {', '.join(comps)}" if comps else "")]
    if len(comps) >= COMPONENT_WARN_AT:
        lines.append(f"component_warn={len(comps)} components in one branch: consider one branch per component "
                     "(DECOMP can plan them)")
    return lines, len(comps) >= COMPONENT_WARN_AT


def _pr_where(path: Path, pdir) -> str:
    if pdir is None:
        return str(path)
    try:
        return path.resolve().relative_to(pdir.resolve()).as_posix()
    except ValueError:
        return str(path)


def _pr_check_one(pdir, data: dict, entry: dict, body_arg, limit=None, title=None) -> tuple:
    """`(lines, status)` for one recorded branch: size, body budgets, leaks, headings. status is
    pass, warn or fail. A missing body is never a pass: a missing `--body` file fails, a missing default
    body warns (the size read still runs). `pdir` is None on the by-hand route (no phase, `--body`).
    The size is information (`size_status=info`) unless the team set a limit (`limit`, from `--limit`):
    then it is `ok` within it, and `over` past it, a warning answered by a split or a named exception."""
    repo = entry.get("repo")
    lines = [f"pr_check={_pr_label(entry)} base={_pr_shown_base(entry, data)}"]
    if entry.get("note"):
        lines.append(f"note={entry['note']}")
    status = {"v": "pass"}

    def mark(level):
        order = ("pass", "warn", "fail")
        if order.index(level) > order.index(status["v"]):
            status["v"] = level

    if repo is not None:
        reg = next((r for r in nested_repos() if r["name"] == repo), None)
        path, why = _phase_repo_store(reg, data) if reg else (None, f"{repo} is not a registered repo")
    else:
        path, why = (HOST_ROOT if NESTED is not None else ROOT), None
    # Size: against origin/<base> when it exists (what GitHub diffs), else the local <base>
    diff_full = None
    if path is None:
        size, why_size = None, why
    else:
        diff_full, diff_shown = _pr_diff_ref(path, entry.get("base"))
        if diff_full is None:
            name = _pr_read_base(path, entry.get("base"))
            size, why_size = None, f"base {name} is neither origin/{name} nor a local branch in {path}"
        else:
            lines.append(f"diff_base={diff_shown}")
            size, why_size = pr_size(path, diff_full, entry.get("branch"))
    if size is None:
        lines.append(f"size=unknown ({why_size})")
        mark("warn")
    else:
        n = size["lines"]
        if limit is None:
            lines.append(f"size={n} size_status=info")
        else:
            lines.append(f"size={n} limit={limit} size_status={'ok' if n <= limit else 'over'}")
        excluded = size["generated"] + size["lockfiles"] + size["deleted"] + size["binary"]
        lines.append(f"size_excluded={excluded} files (generated {size['generated']}, lockfiles {size['lockfiles']}, "
                     f"deleted {size['deleted']}, binary {size['binary']}; counted {size['files']} files)")
        lines.append(f"size_binary={size['binary']}")
        if limit is not None and n > limit:
            lines.append(f"size_over={n - limit} changed lines over the team's limit of {limit} -- split it into a stack "
                         "(pr branch --base) or a series, or name the exception in ## Review")
            mark("warn")
        record = wf_components.component_record(repo)  # P144: the confirmed record, else the top-level rule
        strict_fail = False
        if record is not None:
            got, wide, strict_fail = wf_components.record_check_lines(record, path, diff_full, size["tip"], title, "--title" if title else None,
                                                                      data.get("id"))
        else:
            got, wide = pr_component_lines(path, diff_full, size["tip"])
        lines += got
        if wide:
            mark("warn")
        if strict_fail:
            mark("fail")
    # A release-version clash with the base (0.33.0) is information: `pr base-in` settles it, so it never warns.
    if size is not None and diff_full is not None:
        for pair in wf_release.detect(path, size["tip"]):
            got = wf_release.clash(path, pair, diff_full, size["tip"])
            if got:
                lines.append(f"release_clash={pair['version_file']} branch={got[0]} base={got[1]} new={got[2]} status=info -- "
                             f"{WORKFLOW_CMD} pr base-in {data.get('id') or '<P>'}"
                             f"{' --repo ' + repo if repo else ''} settles it (to new=, above the base)")
    # The branch's own commits (0.24.0): their messages leak like a body, and the tree never holds the workspace
    commit_failed = False
    if size is not None and diff_full is not None:
        got, commit_failed = pr_commit_lines(path, diff_full, size["tip"], entry.get("branch"), _pr_repo_trailers(repo))
        lines += got
        if commit_failed:
            mark("fail")
    if size is not None and diff_full is not None:
        own = pr_check_self(path, diff_full, size["tip"])
        from wf_merge import _live_worktree, _pr_checkout_of  # read here: wf_merge sits above this module (wf_git's order)
        where = _live_worktree(_pr_checkout_of(path, entry.get("branch"))) if own is not None else None
        if own is not None and (where is None or (where / own[0]).resolve() != PLUGIN_ROOT.resolve()):  # not the branch's own run
            name, version = wf_setup.plugin_meta().get("name"), wf_setup.plugin_version()
            cmd = pr_check_self_cmd(where or path, own[0], _pr_check_argv(entry, data, body_arg, limit, title, pdir is None))
            lines.append(f"pr_check_self={entry.get('branch')} changes this engine's own pr check rules ({', '.join(own[1])}), "
                         f"which this engine ({name} {version}) judges by its older ones: keep a case the fix accepts "
                         f"out of commit messages and the body, or judge it by the branch's own rule"
                         f"{'' if where else ' (check ' + str(entry.get('branch')) + ' out there first)'}: {cmd} -- that "
                         "command's pr_check=pass counts for this close")
    # Body
    key = branch_key(data, entry)  # P144: a repo recording two or more branches reads one body per branch
    body = Path(body_arg) if body_arg else topic_file(pdir, "pr-body", repo, key)
    details = topic_file(pdir, "pr-details", repo, key) if pdir is not None else None
    text = None
    if not body.is_file():
        lines.append(f"body=missing ({_pr_where(body, pdir)})")
        mark("fail" if body_arg else "warn")  # never a pass: the pr skill loops until pass
    else:
        text = body.read_text(encoding="utf-8", errors="replace")
        lines.append(f"body={_pr_where(body, pdir)}")
        measured = pr_body_measure(text)
        for key, budget in PR_BODY_BUDGETS:
            over = measured[key] > budget
            lines.append(f"{key}={measured[key]}/{budget} {'over' if over else 'ok'}")
            if over:
                mark("fail")
    # Leaks: the body and the details file
    fails, warns = [], []
    for f in (body, details):
        if f is not None and f.is_file():
            got = pr_leaks(f.read_text(encoding="utf-8", errors="replace"), _pr_where(f, pdir))
            fails += got[0]
            warns += got[1]
    for kind, match, at in fails[:PR_LEAKS_SHOWN]:
        lines.append(f"leak={kind}:{match} ({at})")
    if len(fails) > PR_LEAKS_SHOWN:
        lines.append(f"leak=+{len(fails) - PR_LEAKS_SHOWN} more")
    if fails:
        mark("fail")
    terms = {}
    for term, at in warns:
        terms.setdefault(term, []).append(at)
    for term, ats in terms.items():
        lines.append(f"leak_warn={term} x{len(ats)} (first {ats[0]})")
        mark("warn")
    if not fails and not warns and not commit_failed and (body.is_file() or (details is not None and details.is_file())):
        lines.append("leaks=none")
    # Headings
    if text is not None:
        body_heads = _pr_h2(text)
        body_norm = [_pr_norm(h) for h in body_heads]
        rel, team = pr_team_template(path) if path is not None else (None, None)
        no_review = pr_rule_omits_review(repo)
        expected = team if team is not None else (
            tuple(h for h in PR_DEFAULT_HEADINGS if _pr_norm(h) != "review") if no_review else PR_DEFAULT_HEADINGS
        )
        problems = pr_heading_problems(body_heads, expected)
        lines.append(f"headings={'ok' if not problems else ','.join(problems)}")
        lines.append(f"template={rel if team is not None else 'default'}" + (f" (ambiguous: {rel} holds several templates)" if rel and team is None else ""))
        if problems:
            mark("fail")
        if "review" not in body_norm:
            if no_review and (team is None or "review" not in [_pr_norm(h) for h in team]):
                lines.append(f"review_heading=omitted (pr rule: {_one_line(no_review)})")
            elif team is not None:
                lines.append("review_heading=missing -- ours fills the team template's gap: add ## Review after its first heading")
                mark("warn")
    return lines, status["v"]


def cmd_pr_check(args: argparse.Namespace) -> int:
    """Read-only: measure each recorded PR branch (size, body budgets, leaks, heading order) and print
    key=value lines. Exit 1 on a fail; 0 on a pass or a warning. A missing body is never a pass. The size
    warns only past a team's limit (`--limit <n>`, either route); with none it is information. With no
    phase it is the by-hand route (`pr check --body <file> [--base <b>] [--branch <b>]`): the checked-out
    branch (or `--branch`) against `--base`, else the repo's default branch."""
    args.limit = _pr_size_limit(args.limit)
    if not args.phase:
        return _pr_check_by_hand(args)
    if args.base:
        raise SystemExit(f"pr check {args.phase} --base: refused -- --base belongs to the by-hand route (no phase); "
                         f"a phase's branch is measured against its recorded base (pr branch {args.phase} --base <branch> records one)")
    pdir = require_phase(args.phase)
    data = read_json(pdir / "phase.json")
    repos = nested_repos()
    names = [r["name"] for r in repos]
    if args.repo and not repos:
        raise SystemExit("pr check --repo: refused -- a multi-repo host only; a single-repo host or a root install has one repo: drop --repo")
    if args.repo and args.repo not in names:
        raise SystemExit(f"pr check --repo {args.repo}: no registered repo has that name (registered: {', '.join(names)})")
    block = phase_pr(data)
    entries = [dict(e) for e in (block["branches"] if block else [])
               if (args.repo is None or e.get("repo") == args.repo) and (args.branch is None or e.get("branch") == args.branch)]
    if args.body and len({e.get("repo") for e in entries}) > 1:
        raise SystemExit("pr check --body names one body, but several repos' branches match: add --repo <name>")
    if not entries:
        if repos and not args.repo:
            print(f"pr_branches=none recorded for phase {args.phase} -- record them (pr branch {args.phase} --repo <name> --name <branch>) or pass --repo")
            print(f"pr_rules={len(load_pr_rules())} decided")
            print("pr_check=warn")  # nothing measured and no body checked: never a pass
            return 0
        target = _pr_target(data, args.repo, "pr check")
        branch = args.branch or _repo_current_branch(target["path"])
        if not branch:
            raise SystemExit(f"pr check: no recorded PR branch, and {target['path']} has no branch checked out (detached HEAD); pass --branch")
        base = _pr_default_base(target["path"], target["default"]) or "main"
        entries = [{"repo": target["repo"], "branch": branch, "base": base,
                    "note": f"no recorded PR branch -- measured {branch} against the default base {base}"}]
    return _pr_check_print(pdir, data, entries, args.body, bool(repos), args.limit, args.title)


def _pr_size_limit(raw):
    """`--limit`'s value: None when absent, else a positive whole number of changed lines (the team's
    own limit, read live from their rules); anything else is refused in one line."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text.isdigit() or int(text) <= 0:
        raise SystemExit(f"pr check --limit {text or repr(raw)}: refused -- a team's size limit is a positive whole number "
                         "of changed lines; with no team limit, drop --limit (the size is then information)")
    return int(text)


def _pr_check_print(pdir, data: dict, entries: list, body_arg, multi: bool, limit=None, title=None) -> int:
    """Print each entry's pr check lines, then `pr_rules=` and the worst `pr_check=`; the exit code."""
    worst = "pass"
    order = ("pass", "warn", "fail")
    if title and len(entries) > 1:
        raise SystemExit("pr check --title names one PR's title, but several branches match: add --branch <b> (and --repo)")
    for entry in entries:
        lines, status = _pr_check_one(pdir, data, entry, body_arg, limit, title)
        prefix = f"repo={entry['repo']} " if multi else ""
        for ln in lines:
            print(prefix + ln)
        if order.index(status) > order.index(worst):
            worst = status
    print(f"pr_rules={len(load_pr_rules())} decided")
    print(f"pr_check={worst}")
    return 1 if worst == "fail" else 0


def _pr_check_by_hand(args: argparse.Namespace) -> int:
    """`pr check --body <file> [--base <b>] [--branch <b>] [--repo <name>]` with no phase: the pr skill's
    by-hand route (asked in words, for a change made outside a phase). Measures the checked-out branch (or `--branch`)
    against `--base` (a branch, recorded as its name, as `pr branch` does), else the repo's default branch,
    and checks the body; there is no details file. Writes nothing."""
    if not args.body:
        raise SystemExit("pr check: name a phase (pr check <P> [--repo <name>] [--branch <b>] [--body <file>]) "
                         "or, by hand outside a phase, a body (pr check --body <file> [--base <branch>] [--branch <b>])")
    target = _pr_target({}, args.repo, "pr check")
    path = target["path"]
    branch = args.branch or _repo_current_branch(path)
    if not branch:
        raise SystemExit(f"pr check --body: {path} has no branch checked out (detached HEAD); pass --branch")
    if args.base:
        base, why = _pr_base_branch(path, args.base)
        if base is None:
            raise SystemExit(f"pr check --base {args.base.strip()}: {why}")
    else:
        base = _pr_default_base(path, target["default"]) or _repo_default_branch(path, target["default"]) or "main"
    entry = {"repo": target["repo"], "branch": branch, "base": base,
             "note": f"by hand (no phase) -- measured {branch} against {'--base' if args.base else 'the default branch'} {base}"}
    return _pr_check_print(None, {}, [entry], args.body, bool(nested_repos()), args.limit, args.title)


def nested_next_lines() -> list:
    """`next`'s nested-install lines. A multi-repo host: the host, and the host conventions' state (commits, branches,
    PRs) -- loud while it is unconfirmed, because the first product commit must wait for the operator -- then the
    repos' summary. A single-repo install (no registry): one plain `commit_style=` line with the same hold
    (`single_repo_commit_style_line`). Empty at root, so an at-root `next` prints exactly what it always printed."""
    if NESTED is None:
        return []
    conv = NESTED.get("commit_convention") if isinstance(NESTED.get("commit_convention"), dict) else {}
    repos = nested_repos()
    if not repos:  # 0.20.0: a single-repo install hears plain words, one line; a multi-repo host keeps the lines below
        return [single_repo_commit_style_line(conv)]
    lines = [f"nested_host={HOST_ROOT}"]
    if conv.get("confirmed") is True:
        lines.append(f"host_commit_convention=confirmed (coauthor_trailers={conv.get('coauthor_trailers')}) "
                     f"-- follow it for host commits, branches and pull requests; read it with: {WORKFLOW_CMD} repo convention")
    else:
        inferred = _one_line(conv.get("inferred")) if conv.get("inferred") else "nothing"
        lines.append(f"host_commit_convention=UNCONFIRMED (inferred: {inferred}) -- confirm the host's conventions (commits, branches and pull requests) with the operator before the first product commit, "
                     f"then: {WORKFLOW_CMD} repo convention --confirm --text \"<conventions>\" --trailers allowed|forbidden")
    lines.append(_repo_conventions_line(repos))  # P40 multi-repo: one summary line
    return lines
