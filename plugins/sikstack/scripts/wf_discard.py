"""The discard rule (P105, P140): which ignored, worktree-only paths the paired teardown deletes without
--discard-ignored -- known caches, generated build output, empty folders and symlinks -- and the listing it judges
(`_ignored_worktree_files`). Imported by wf_teardown and wf_close; it imports nothing above wf_gitio."""
from __future__ import annotations

import os
from pathlib import Path

from wf_gitio import _git


# P105: the regenerable caches the paired teardown discards without --discard-ignored: an ignored directory by one of
# these exact names, at any depth (and whatever lies inside one). A symlink is discarded too: `git worktree remove`
# unlinks it and never follows it, so its target survives. P140: so are generated build output and empty folders
# (`_discardable_ignored`). Any other ignored path still stops the teardown.
DISCARDABLE_CACHE_DIRS = (".pytest_cache", ".ruff_cache", ".mypy_cache", "__pycache__", ".venv", "node_modules", ".next",
                          ".turbo", ".playwright-cli")
# P140: Next.js's config names (its docs list these four; .cjs and .cts are unsupported), beside which an `out/` is its
# static export; and the generated files by exact name (next-env.d.ts) or suffix (TypeScript's incremental cache).
NEXT_CONFIGS = ("next.config.js", "next.config.mjs", "next.config.ts", "next.config.mts")
GENERATED_FILES = ("next-env.d.ts",)
GENERATED_SUFFIXES = (".tsbuildinfo",)
GENERATED_CLASSES = ("generated build output (next-env.d.ts, *.tsbuildinfo, a Next export out/ beside its next.config.*), "
                     "empty folders and symlinks")
TEARDOWN_DISCARD_ADVICE = (f"teardown discards known caches, {GENERATED_CLASSES} itself; for anything else it lists, {{cmd}} worktree teardown {{P}} "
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
    """The directory `parts[:i + 1]` is a known cache by name, or an `out/` beside a Next config (its static export)."""
    if parts[i] in DISCARDABLE_CACHE_DIRS:
        return True
    return parts[i] == "out" and any(os.path.isfile(os.path.join(str(where), *parts[:i], name)) for name in NEXT_CONFIGS)


def _discardable_ignored(where, entry: str) -> bool:
    """True for one `_ignored_worktree_files` entry of the checkout at `where` that teardown deletes without asking
    (P105, P140): a symlink (unlinked by `git worktree remove`, never followed); a directory named in
    DISCARDABLE_CACHE_DIRS, or an `out/` whose parent holds a NEXT_CONFIGS file, or a path inside either; a file named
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
