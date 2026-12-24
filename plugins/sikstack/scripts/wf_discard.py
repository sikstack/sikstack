"""The discard rule (P105, P140): which ignored, worktree-only paths the paired teardown deletes without
--discard-ignored -- known caches, generated build output, empty folders and symlinks -- and the listing it judges
(`_ignored_worktree_files`); P156: an untracked entry wholly of caches and generated output is discarded by the same
rule (`_worktree_dirt`); `discard_counts` words what is discarded, a count per kind. Imported by wf_teardown and
wf_close; it imports nothing above wf_gitio."""
from __future__ import annotations

import fnmatch
import os
from pathlib import Path

from wf_gitio import _git


# P105: the regenerable caches the paired teardown discards without --discard-ignored: an ignored directory by one of
# these exact names, at any depth (and whatever lies inside one). A symlink is discarded too: `git worktree remove`
# unlinks it and never follows it, so its target survives. P140: so are generated build output and empty folders
# (`_discardable_ignored`). Any other ignored path still stops the teardown.
# P156: Vite's and Vitest's caches (.vite; .vitest, Vitest's old cache folder) join them.
DISCARDABLE_CACHE_DIRS = (".pytest_cache", ".ruff_cache", ".mypy_cache", "__pycache__", ".venv", "node_modules", ".next",
                          ".turbo", ".playwright-cli", ".vite", ".vitest")
# P156: Playwright's run output, by what Playwright writes in it, never by the folder's (generic) name alone:
# `name: marks`, the folder holding a regular file matching one mark, nothing else in it checked (OS files such as
# Finder's .DS_Store land beside a report). Read in Playwright's source (packages/playwright/src): lastRun.ts
# `LastRunReporter.onEnd` writes `.last-run.json` at a run's end; html.ts `HtmlReporter.onEnd` empties the report
# folder and always writes `index.html`; blob.ts names its zip `report[-<command hash>][-<shard>].zip`.
PLAYWRIGHT_OUTPUT = {"test-results": (".last-run.json",), "playwright-report": ("index.html",),
                     "blob-report": ("report.zip", "report-*.zip")}
# P140: Next.js's config names (its docs list these four; .cjs and .cts are unsupported), beside which an `out/` is its
# static export; and the generated files by exact name (next-env.d.ts) or suffix (TypeScript's incremental cache).
# P156: an `out/` holding a real `_next/` folder (the export's own assets) is one too, its config there or not (a later
# commit may remove the design folder's source and config, leaving the export).
NEXT_CONFIGS = ("next.config.js", "next.config.mjs", "next.config.ts", "next.config.mts")
NEXT_EXPORT_ASSETS = "_next"
GENERATED_FILES = ("next-env.d.ts",)
GENERATED_SUFFIXES = (".tsbuildinfo",)
# Pinned by Test 17 (e); the `_next/` export (P156) and the untracked entries teardown discards fall under the same words.
GENERATED_CLASSES = ("generated build output (next-env.d.ts, *.tsbuildinfo, a Next export out/ beside its next.config.*), "
                     "empty folders and symlinks")
TEARDOWN_DISCARD_ADVICE = (f"teardown discards known caches, Playwright's output by what it holds, {GENERATED_CLASSES} itself; for anything else it lists, {{cmd}} worktree teardown {{P}} "
                           "--discard-ignored, only on the operator's word or when you know what each one is")


def _real_dir(path: str) -> bool:
    return os.path.isdir(path) and not os.path.islink(path)


def _empty_tree(path: str) -> bool:
    """True when the real directory at `path` holds no file and no symlink anywhere under it (links never followed; an
    unreadable folder counts as not empty)."""
    unreadable = []
    for root, dirs, files in os.walk(path, followlinks=False, onerror=unreadable.append):
        if files or any(os.path.islink(os.path.join(root, name)) for name in dirs):
            return False
    return not unreadable


def _known_dir(where, parts, i: int) -> bool:
    """The directory `parts[:i + 1]` is a known cache by name, Playwright's output by what it holds (PLAYWRIGHT_OUTPUT),
    or a Next static export: an `out/` beside a Next config, or one holding a real `_next/` folder (P156)."""
    if parts[i] in DISCARDABLE_CACHE_DIRS:
        return True
    if parts[i] in PLAYWRIGHT_OUTPUT:
        return _playwright_output(os.path.join(str(where), *parts[:i + 1]), PLAYWRIGHT_OUTPUT[parts[i]])
    return parts[i] == "out" and (any(os.path.isfile(os.path.join(str(where), *parts[:i], name)) for name in NEXT_CONFIGS)
                                  or _real_dir(os.path.join(str(where), *parts[:i + 1], NEXT_EXPORT_ASSETS)))


def _playwright_output(folder: str, marks) -> bool:
    """True when the real folder holds a regular file (no link) whose name matches one of PLAYWRIGHT_OUTPUT's `marks`."""
    try:
        names = os.listdir(folder) if _real_dir(folder) else []
    except OSError:
        return False
    return any(any(fnmatch.fnmatchcase(n, mark) for mark in marks) and os.path.isfile(os.path.join(folder, n))
               and not os.path.islink(os.path.join(folder, n)) for n in names)


def teardown_stop(lines: list, cmd: str, P: str, limit: int = 1200) -> str:
    """close's teardown stop for a refused teardown's printed `lines`: whole lines (stripped) up to `limit` characters,
    so a path is never cut, then how many lines it left out and the command printing them all, then the advice."""
    shown = []
    for line in (line.strip() for line in lines):
        if shown and len(" ".join(shown + [line])) > limit:
            break
        shown.append(line)
    left = len(lines) - len(shown)
    more = f" [{left} more line(s) left out; {cmd} worktree teardown {P} prints them all]" if left else ""
    return f"{' '.join(shown)}{more} -- {TEARDOWN_DISCARD_ADVICE.format(cmd=cmd, P=P)}"


def _discardable_ignored(where, entry: str) -> bool:
    """True for one `_ignored_worktree_files` entry of the checkout at `where` that teardown deletes without asking
    (P105, P140): a symlink (unlinked by `git worktree remove`, never followed); a directory named in
    DISCARDABLE_CACHE_DIRS, Playwright's output by what it holds (PLAYWRIGHT_OUTPUT), a Next export `out/`
    (`_known_dir`), or a path inside one; a file named
    in GENERATED_FILES or ending in GENERATED_SUFFIXES; an empty folder (`_empty_tree`). Judged by exact name on disk,
    without following a link, a matched directory real; anything else is False."""
    full = os.path.join(str(where), entry.rstrip("/"))
    if os.path.islink(full):
        return True
    parts = Path(entry.rstrip("/")).parts
    if not parts:
        return False
    inside = [i for i in range(len(parts) - 1) if _known_dir(where, parts, i)]
    if inside:  # a path inside a known directory: that directory must be a real one, not a link to elsewhere
        return _real_dir(os.path.join(str(where), *parts[:inside[0] + 1]))
    if entry.endswith("/"):
        return _real_dir(full) and (_known_dir(where, parts, len(parts) - 1) or _empty_tree(full))
    return os.path.isfile(full) and (parts[-1] in GENERATED_FILES or parts[-1].endswith(GENERATED_SUFFIXES))


def _discardable_untracked(where, entry: str) -> bool:
    """True for one untracked entry of the checkout at `where` (`git status`'s `?? <entry>`, a folder wholly untracked
    collapsed to `<dir>/`) when everything in it is a known cache or generated output by `_discardable_ignored`'s rule
    (P156): the entry itself is, or it is a real folder whose every untracked file (`ls-files --others`, its ignored
    files left to the ignored listing) is. Narrower than the ignored rule on purpose: a symlink, or an entry holding one
    outside a known cache folder, is not discarded (a link the operator made and has not committed yet), nor a
    repository of its own outside one (git lists it as `<dir>/`, a folder no rule knows). A mix is False, so the whole
    entry is kept and named."""
    if not _cache_or_generated(where, entry):
        full = os.path.join(str(where), entry.rstrip("/"))
        if not entry.endswith("/") or not _real_dir(full):
            return False
        proc = _git(["ls-files", "-z", "--others", "--exclude-standard", "--", f":(literal){entry}"], cwd=where, check=False)
        files = [name for name in proc.stdout.split("\0") if name]
        if proc.returncode != 0 or not files or not all(_cache_or_generated(where, name) for name in files):
            return False
    return True


def _cache_or_generated(where, entry: str) -> bool:
    """`_discardable_ignored` without its symlink and empty-folder cases: a real directory `_known_dir` knows (a cache
    by name, Playwright's output, a Next export) or a path inside one, or a generated file that is no link."""
    full = os.path.join(str(where), entry.rstrip("/"))
    parts = Path(entry.rstrip("/")).parts
    if not parts:
        return False
    inside = [i for i in range(len(parts) - 1) if _known_dir(where, parts, i)]
    if inside:
        return _real_dir(os.path.join(str(where), *parts[:inside[0] + 1]))
    if os.path.islink(full):
        return False
    if entry.endswith("/") or os.path.isdir(full):
        return _real_dir(full) and _known_dir(where, parts, len(parts) - 1)
    return os.path.isfile(full) and (parts[-1] in GENERATED_FILES or parts[-1].endswith(GENERATED_SUFFIXES))


def _worktree_dirt(where) -> tuple:
    """`(lines, discardable)` for the checkout at `where`: the uncommitted-work lines teardown refuses (`XY path`, a
    rename `XY old -> new`, as `git status --porcelain --untracked-files=normal` prints them), and the untracked entries
    it discards instead (`_discardable_untracked`), each relative to `where` (P156). The paths come NUL-separated, so a
    name with a space or a quote is judged and shown as it is."""
    fields = _git(["status", "--porcelain", "-z", "--untracked-files=normal"], cwd=where).stdout.split("\0")
    lines, discardable, i = [], [], 0
    while i < len(fields):
        record, i = fields[i], i + 1
        if len(record) < 4:
            continue
        xy, path = record[:2], record[3:]
        if ("R" in xy or "C" in xy) and i < len(fields):  # -z: a rename's source follows its target, in either column
            lines.append(f"{xy} {fields[i]} -> {path}")
            i += 1
        elif xy == "??" and _discardable_untracked(where, path):
            discardable.append(path)
        else:
            lines.append(f"{xy} {path}")
    return lines, discardable


def _discarded_things(where, entry: str) -> set:
    """The `(kind, path)` pairs one discardable `entry` of the checkout at `where` stands for: the outermost known folder
    it is or lies in, by its name; else a symlink, a generated file or an empty folder; an untracked folder of several
    (`_discardable_untracked`) gives each one it holds."""
    full = os.path.join(str(where), entry.rstrip("/"))
    parts = Path(entry.rstrip("/")).parts
    for i in range(len(parts)):
        folder = os.path.join(str(where), *parts[:i + 1])
        if _real_dir(folder) and _known_dir(where, parts, i):
            return {(parts[i], folder)}
    if os.path.islink(full):
        return {("symlink", full)}
    if not _real_dir(full):
        return {("generated file", full)}
    if _empty_tree(full):
        return {("empty folder", full)}
    proc = _git(["ls-files", "-z", "--others", "--exclude-standard", "--", f":(literal){entry}"], cwd=where, check=False)
    return {thing for name in proc.stdout.split("\0") if name and name.rstrip("/") != entry.rstrip("/")
            for thing in _discarded_things(where, name)}


def discard_counts(entries) -> tuple:
    """`(total, words)` for discardable `(where, entry)` pairs, read before they are removed: `98 __pycache__, 1 .venv,
    2 symlinks`, the most first, each cache counted once however many entries name it, never a path."""
    kinds = {}
    for kind, _path in {thing for where, entry in entries for thing in _discarded_things(where, entry)}:
        kinds[kind] = kinds.get(kind, 0) + 1
    words = [f"{n} {kind}{'s' if n > 1 and kind in ('symlink', 'generated file', 'empty folder') else ''}"
             for kind, n in sorted(kinds.items(), key=lambda item: (-item[1], item[0]))]
    return sum(kinds.values()), ", ".join(words)


def untracked_discard_step(where, entries: list) -> tuple:
    """The teardown step deleting `_worktree_dirt`'s discardable untracked `entries` of the checkout at `where`, run just
    before its `git worktree remove` (which refuses any untracked file): `(label, git args, cwd)`. `git clean -f -d`
    on exactly those literal paths, so nothing else untracked goes and the ignored files inside stay for the remove (they
    passed the ignored rule); a repository of its own inside one is left (no second -f), and the remove then fails
    loudly. The label counts them by kind; the args, printed only as a failed step's by-hand command, name each."""
    return (f"the untracked caches and generated output in {where} (git clean: {discard_counts([(where, entry) for entry in entries])[1]})",
            ["clean", "-f", "-d", "-q", "--", *(f":(literal){entry}" for entry in entries)], where)


def _ignored_worktree_files(path, skip=()) -> list:
    """The ignored, worktree-only files and directories in the checkout at `path`, as git lists them
    (`ls-files --others --ignored --exclude-standard --directory`), minus the entries in `skip`.
    `git worktree remove` deletes these without asking, so the paired teardown lists them first.
    git also lists a directory holding only ignored entries beside those entries; the directory
    line is dropped then, so each path is named once."""
    proc = _git(["ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory"], cwd=path)
    entries = [entry for entry in proc.stdout.split("\0") if entry and entry not in skip]
    return [entry for entry in entries
            if not (entry.endswith("/") and any(other != entry and other.startswith(entry) for other in entries))]
