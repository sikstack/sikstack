"""The repo lines of a multi-repo host's `CLAUDE.local.md` block, kept to the registry.

The managed block (`<!-- BEGIN agentic-workspace (nested) -->` ... END) lists one line per registered repo under its
"- The product repos" line, in the old installer's shape: `  - \\`<path>/\\` (default branch \\`<b>\\`; rules: ...)`.
`refresh_host_block` rewrites only those lines, the ones in that shape (REPO_LINE) among the indented lines right
after that anchor, from the registry, and writes only on a difference: a registered repo's line is rewritten in place,
one for a repo no longer registered goes (all of them when the registry is empty), a newly registered repo's is added
at the span's end. Any other line there (a note the operator indented under a repo), text outside the markers, every
other line of the block (the "Records from before" lines are top-level bullets and end the span) and the file's mode
stay byte for byte. No file, no block or no anchor line: nothing is written. It writes the file of the host this engine runs in (a worktree host's
own copy there). Called after each registry write (`repo add`, `remove`, `rules --set`, `detect-rules`), after the
project facts fold writes the marker, and at every rebuild (`check`). A failed write never fails a command: it is
kept in PROBLEMS, which `check` prints as a warning. Imports wf_store and wf_stamp (wf_stamp's fold reaches it through
its SEAMS)."""
from __future__ import annotations

import os
import re
import stat
import sys
import tempfile
from pathlib import Path

from wf_store import HOST_ROOT, shown
from wf_stamp import engine_mutation

LOCAL_FILE = "CLAUDE.local.md"
LOCAL_BEGIN, LOCAL_END = "<!-- BEGIN agentic-workspace (nested) -->", "<!-- END agentic-workspace (nested) -->"
REPOS_ANCHOR = "- The product repos"
REPO_LINE = re.compile(r"  - `([^`]+)/`(?: \(.*\))?")  # the shape repo_line writes, matched whole: the engine's lines
# This process's failed reads and writes of the file, one line each: `check` prints them as warnings.
PROBLEMS: list = []


def _problem(line: str) -> None:
    if line not in PROBLEMS:
        PROBLEMS.append(line)


def repo_line(repo: dict) -> str:
    """One registry entry as the block's line (the installer's `_multi_repo_local_block` shape)."""
    rules = [x for x in repo.get("rules") or [] if isinstance(x, str) and x]
    branch = repo.get("default_branch")
    facts = [f"default branch `{branch}`"] if isinstance(branch, str) and branch else []
    facts += ["rules: " + ", ".join(f"`{x}`" for x in rules)] if rules else []
    return f"  - `{repo['path']}/`" + (f" ({'; '.join(facts)})" if facts else "")


def regenerate(text: str, repos: list):
    """`text` with the block's repo lines rebuilt from `repos`, or None when it holds no block or no anchor line. Only
    lines in REPO_LINE's shape are the engine's; every other line of the span is kept where it is."""
    lines = text.split("\n")
    bare = [line[:-1] if line.endswith("\r") else line for line in lines]
    try:
        begin = bare.index(LOCAL_BEGIN)
        end = bare.index(LOCAL_END, begin + 1)
    except ValueError:
        return None
    anchor = next((k for k in range(begin + 1, end) if bare[k].startswith(REPOS_ANCHOR)), None)
    if anchor is None:
        return None
    stop = anchor + 1
    while stop < end and bare[stop][:1] in (" ", "\t") and bare[stop].strip():
        stop += 1
    eol = "\r" if lines[anchor].endswith("\r") else ""
    want = {r["path"]: repo_line(r) for r in repos}
    span, done = [], set()
    for k in range(anchor + 1, stop):
        hit = REPO_LINE.fullmatch(bare[k])
        if hit is None:
            span.append(lines[k])  # not the engine's line: kept as it is
        elif hit.group(1) in want and hit.group(1) not in done:
            span.append(want[hit.group(1)] + ("\r" if lines[k].endswith("\r") else ""))
            done.add(hit.group(1))
    span += [want[r["path"]] + eol for r in repos if r["path"] not in done]
    return "\n".join(lines[:anchor + 1] + span + lines[stop:])


def refresh_host_block(repos: list, host=None) -> bool:
    """Rewrite the host's block's repo lines from `repos` when they differ; True when it wrote. Never raises."""
    host = host if host is not None else HOST_ROOT
    if host is None:
        return False
    path = Path(host) / LOCAL_FILE
    try:
        if not path.is_file():
            return False
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _problem(f"{path} could not be read, so its repo lines were not checked against the registry ({exc})")
        return False
    new = regenerate(text, [r for r in repos if isinstance(r, dict) and isinstance(r.get("path"), str)])
    if new is None or new == text:
        return False
    tmp = None
    try:
        target = path.resolve()
        engine_mutation(target)  # every writer's guard; a host file is outside the workspace, so it never raises the stamp
        mode = stat.S_IMODE(target.stat().st_mode)
        fd, tmp = tempfile.mkstemp(prefix=f".{LOCAL_FILE}.", dir=str(target.parent))
        with os.fdopen(fd, "wb") as fh:
            fh.write(new.encode("utf-8"))
        os.chmod(tmp, mode)
        os.replace(tmp, target)
        tmp = None
    except OSError as exc:
        _problem(f"{path}'s repo lines differ from the registry and could not be rewritten ({exc}); "
                 f"`sikstack repo list` holds the current default branches and rules files")
        return False
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    print(f"note: {shown(path)}: the managed block's repo lines now follow the registry ({len(repos)} repo(s))", file=sys.stderr)
    return True
