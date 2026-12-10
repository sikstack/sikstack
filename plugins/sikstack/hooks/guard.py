#!/usr/bin/env python3
"""The plugin's guard, a PreToolUse hook on Bash, Read, Grep and Glob (a plugin's settings.json permissions are ignored,
R5). For everyone it denies a force push (`--force`, `-f`, `--force-with-lease`, `--force-if-includes`, a `+refspec`)
and an `rm -rf` / `rm -fr` (any rm with both a recursive and a force flag) that reaches outside a temp folder, each
with a one-line reason, and allows `playwright-cli` and its pinned install when that is the whole command.

A recursive force delete passes when every path it names resolves strictly inside a temp folder (TEMP_ROOTS: `/tmp`,
`/var/tmp`, `/var/folders` and their macOS real paths under `/private`, written out so a decision is the same on every
host; `$TMPDIR`; a session's scratchpad lives there), or inside a Claude Code transcript folder of a session started in
one (`~/.claude/projects/-private-tmp-...`). A path is read as the shell would: from the hook's `cwd`, after a literal
`cd` and `NAME=value` earlier in the same command, `~`, `$HOME` and `$TMPDIR`; symlinks are resolved. A path the guard
cannot read (another variable, a command substitution, targets from `xargs`) is denied. For these two checks the
command is read as the shell reads it: quoted text is one word (a commit message or a search pattern that names rm is
not a command), a heredoc body is data unless a shell reads it, and `$(...)`, backticks, `bash -c` and `eval` are read
as the commands they run.

The executor class (0.24.0): a subagent's hook input carries `agent_type` (a plugin agent as `sikstack:<name>`). For
the agents in EXECUTOR_CLASS it denies, in the session's own repos (judged by the repository a git call names:
`--git-dir`, `--work-tree`, `GIT_DIR`/`GIT_WORK_TREE` set inline or exported earlier in the same call, `-C`, else the
cwd): the history commands (STATE_GIT, a forced branch delete, a worktree add, remove or move), the whole-tree
discards (`_discard`; a path-scoped revert passes), and the engine commands `_state_command` names. Anywhere, it
denies the pull-request writes (GH_PR_WRITES) and a push to a remote that is not a temp path. Fixture work in a temp
folder outside the session's directory passes (a folder held in a variable set from `mktemp` or a literal in the same
call counts), as do the reads, `git stash list|show`, a `-h`/`--help` call and a heredoc body fed to anything but a
shell. The blind readers (BLIND) never reach `.sikstack/`: not by Read or Glob (path or pattern), Grep (path or glob;
its pattern is a content regex), a Bash read (READERS) or a git call there. No `agent_type` (the main session, the
operator's own commands): none of this applies.

The pass-record hold (P125), for every session, the main one included: a recorded PR branch of an active phase that
`phase new` stamped `pass_record` and whose review has not passed is not pushed (`git push` in any form
`_git_push_args` reads, `-C`, `cd`, a bare push of the current branch, `--all`, `--mirror` and a glob refspec that
matches it included) nor opened (`gh pr create`, by `-H`/`--head` or the current branch) until `scripts/wf_record.py`
finds R0 (a read or a review of that tip) and R1 clean for it. While such a phase has a recorded PR branch, every `gh
pr ready` and `gh pr merge` in its workspace is denied, whatever it selects (a smaller promise than naming the PR: no
selector or `-R` is read); only `--undo` / `--disable-auto` given as a flag, bare or `=true`, pass, and so does a
Bash command that is, whole, exactly a line `close` prints (_close_line: `gh pr ready <url>`, or `gh pr merge <url>`
with boolean flags only) whose one URL equals, but for one trailing slash, the recorded PR URL of another active phase
that has passed or is not stamped and of no held one (an exact-match allow-list, not a parser: a number, a quoted
value, a redirect, a pipe, a list, `cd`, `-R`, `--` or any other word waits). The workspace is the
nearest `.sikstack/` above the folder the command runs in (`-C`, `cd`), else the session's
(`works/phases/active/*/phase.json`). A `-h`/`--help` counts only where the tool reads it as one (not as the value of
the option before it). It fails open: an unreadable workspace, a parse error, a missing module, a legacy phase (no
stamp), a branch no phase recorded and, for a push or a create, a phase with no product file pass.

Out of scope, by decision (a backstop against honest mistakes, not a sandbox; the contract subagent_start.py injects covers these deliberate workarounds): `bash -c`/`sh -c` bodies, `eval`, a variable exported in one call and used in a later one, `env -u`, `python3 -I` on workflow.py; and, for the hold, `git push origin :` and `+:` (matching branches), a bare push under `push.default=matching`, and `gh pr new` (gh's alias of create).

Everything else passes through untouched (no output, exit 0). Reads the hook's JSON on stdin; prints at most one JSON
object. Never fails: a bad input passes through."""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

PLAYWRIGHT_INSTALLS = ("npm install -g @playwright/cli@0.1.25", "npm i -g @playwright/cli@0.1.25")
FORCE_FLAGS = ("--force", "--force-with-lease", "--force-if-includes")
SEPARATORS = re.compile(r"\|\||&&|[;|&\n()`]|\$\(")
WRAPPERS = ("sudo", "command", "exec", "nohup", "time", "xargs")
# The agents that never change workflow state or history (their cards say so; this holds it): the slice executor, the
# blind code reader and the design pair. Explore has no Bash; the main session has no agent_type.
EXECUTOR_CLASS = ("slice-executor", "code-reader", "design-drafter", "design-critic")
BLIND = ("code-reader",)  # reads one change cold: never the workspace's records
STATE_GIT = ("commit", "push", "stash", "merge", "rebase", "cherry-pick", "revert", "am", "pull")
STASH_READS = ("list", "show")
WORKTREE_WRITES = ("add", "remove", "move")
GH_PR_WRITES = ("create", "merge", "ready", "edit", "comment", "close", "reopen", "review")
WHOLE_TREE = (".", "./", ":/", ":/*", "*", ":(top)", ":(top).")
SHELLS = ("bash", "sh", "zsh", "dash", "ksh")
READERS = ("cat", "sed", "head", "tail", "less", "more", "grep", "egrep", "fgrep", "rg", "awk", "nl", "bat", "ls",
           "find", "tree", "wc", "xxd", "od", "strings")
PATTERN_FIRST = ("grep", "egrep", "fgrep", "rg", "sed", "awk")  # their first operand is a pattern or script
HEREDOC = re.compile(r"(?<!<)<<(-?)\s*(['\"]?)([A-Za-z_][\w.-]*)\2")
GIT_VALUE_OPTS = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env")
# Engine commands that record or move state, denied whole; the rest are named per verb in _state_command.
STATE_COMMANDS = ("review", "gate", "close", "mark-committed", "task", "design-sign", "design-publish", "design-feedback",
                  "design-delete", "link", "sign-in", "unlink", "sync")
STATE_VERBS = {"slice": ("start", "finish", "status"), "phase": ("new", "status", "reopen", "archive", "rotate"),
               "pr": ("branch", "base-in", "record", "sync"), "worktree": ("start", "add-repo", "merge-finish", "teardown"),
               "repo": ("add", "remove")}
READ_AGENDA = ("agenda-show",)
# The temp folders, and their macOS real paths written out: a path the session gives on a Mac (/private/tmp/...) is
# judged the same on a host where /tmp is not a symlink.
TEMP_ROOTS = ("/tmp", "/var/tmp", "/var/folders", "/private/tmp", "/private/var/tmp", "/private/var/folders")
TRANSCRIPT_PREFIXES = ("-private-tmp-", "-tmp-", "-private-var-folders-", "-var-folders-")
UNREADABLE = object()


def _base(word: str) -> str:
    return word.rsplit("/", 1)[-1]


def _split(part: str) -> list:
    try:
        return shlex.split(part, comments=True)
    except ValueError:
        return part.split()


def _segments(command: str, env: bool = False) -> list:
    """Each simple command of a shell line, as tokens (quotes respected where shlex can read them); with `env`, as
    (assignments, tokens), the leading NAME=value words kept apart."""
    out = []
    for part in SEPARATORS.split(command):
        part = part.strip()
        if not part:
            continue
        tokens, assigned = _split(part), {}
        while tokens and (tokens[0] in WRAPPERS or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]) or tokens[0] == "env"):
            if "=" in tokens[0] and tokens[0] not in WRAPPERS:
                name, _, value = tokens[0].partition("=")
                assigned[name] = value
            tokens = tokens[1:]
        if tokens:
            out.append((assigned, tokens) if env else tokens)
    return out


def _shell_parts(command: str):
    """(segments, substitutions): the simple commands of a shell line, split on ; & | newline ( ) outside quotes, and
    the text of every $(...) and backtick substitution, which runs even inside double quotes."""
    segs, subs, cur, q, i, n = [], [], [], None, 0, len(command)
    while i < n:
        c = command[i]
        if q == "'":
            cur.append(c)
            q = None if c == "'" else q
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            cur.append(command[i:i + 2])
            i += 2
            continue
        if c == "$" and command[i + 1:i + 2] == "(":
            depth, j = 1, i + 2
            while j < n and depth:
                depth += {"(": 1, ")": -1}.get(command[j], 0)
                j += 1
            subs.append(command[i + 2:j - 1])
            cur.append("$(SUB)")
            i = j
            continue
        if c == "`":
            j = command.find("`", i + 1)
            j = n if j < 0 else j
            subs.append(command[i + 1:j])
            cur.append("$(SUB)")
            i = j + 1
            continue
        if q == '"':
            cur.append(c)
            q = None if c == '"' else q
            i += 1
            continue
        if c == "#" and (not cur or cur[-1][-1:].isspace()):  # a comment, to the end of its line
            j = command.find("\n", i)
            i = n if j < 0 else j
            continue
        if c in "'\"":
            q = c
        elif c in ";&|\n()":
            segs.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(c)
        i += 1
    segs.append("".join(cur))
    return [s for s in segs if s.strip()], subs


def _tokens(segment: str):
    """(tokens, fed_by_xargs): the words of one simple command, its leading wrappers and assignments dropped."""
    tokens, xargs = _split(segment), False
    while tokens and (tokens[0] in WRAPPERS or tokens[0] == "env" or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0])):
        xargs = xargs or tokens[0] == "xargs"
        tokens = tokens[1:]
    return tokens, xargs


def _git_push_args(tokens: list):
    """The arguments after `push` when the tokens are a `git ... push` call, else None."""
    if not tokens or tokens[0].rsplit("/", 1)[-1] != "git":
        return None
    i = 1
    while i < len(tokens) and tokens[i].startswith("-"):
        i += 2 if tokens[i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
    if i < len(tokens) and tokens[i] == "push":
        return tokens[i + 1:]
    return None


def _force_push(args: list) -> bool:
    for a in args:
        if a == "--":
            continue
        if a in FORCE_FLAGS or any(a.startswith(f + "=") for f in FORCE_FLAGS):
            return True
        if re.fullmatch(r"-[A-Za-z]+", a) and "f" in a[1:]:
            return True
        if a.startswith("+") and len(a) > 1:
            return True
    return False


def _rm_rf_targets(tokens: list):
    """The paths of an `rm` with both a recursive and a force flag, else None."""
    if not tokens or _base(tokens[0]) != "rm":
        return None
    recursive = force = False
    targets, ended = [], False
    for a in tokens[1:]:
        if ended or not a.startswith("-") or a == "-":
            targets.append(a)
        elif a == "--":
            ended = True
        elif a == "--recursive":
            recursive = True
        elif a == "--force":
            force = True
        elif re.fullmatch(r"-[A-Za-z]+", a):
            recursive = recursive or "r" in a or "R" in a
            force = force or "f" in a
    return targets if recursive and force else None


def _known(word: str, env: dict):
    """The word with ~ and the variables the guard can know replaced, or UNREADABLE."""
    if "$(SUB)" in word:
        return UNREADABLE
    if word == "~" or word.startswith("~/"):
        word = env["HOME"] + word[1:]
    elif word.startswith("~"):
        return UNREADABLE

    def sub(m):
        name = m.group(1) or m.group(2)
        if name not in env:
            raise KeyError(name)
        return env[name]
    try:
        return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)", sub, word)
    except KeyError:
        return UNREADABLE


def _temp_roots(env: dict) -> list:
    """The temp folders, as written and resolved; a $TMPDIR that is / or holds the home folder is not one."""
    home = os.path.realpath(env["HOME"])
    roots = set()
    for r in list(TEMP_ROOTS) + ([env["TMPDIR"]] if env.get("TMPDIR") else []):
        for form in (os.path.normpath(r), os.path.realpath(r)):
            if form != "/" and not (home == form or home.startswith(form.rstrip("/") + "/")):
                roots.add(form)
    return sorted(roots)


def _strictly_inside(path: str, root: str) -> bool:
    return path != root and path.startswith(root.rstrip("/") + "/")


def _deletable(target: str, cwd, env: dict) -> bool:
    """True when the recursive delete of this target stays inside a temp folder or a temp session's transcripts."""
    word = _known(target, env)
    if word is UNREADABLE or word == "":
        return False
    if any(ch in word for ch in "*?["):  # a glob: its fixed directory must already be inside a temp folder
        prefix = re.split(r"[*?\[]", word, maxsplit=1)[0]
        word = prefix if prefix.endswith("/") else os.path.dirname(prefix)
        if not word:
            return False
    if not os.path.isabs(word):
        if cwd is None:
            return False
        word = os.path.join(cwd, word)
    path = os.path.realpath(word)
    if any(_strictly_inside(path, root) for root in _temp_roots(env)):
        return True
    config = os.path.realpath(env.get("CLAUDE_CONFIG_DIR") or os.path.join(env["HOME"], ".claude"))
    projects = os.path.join(config, "projects")
    if _strictly_inside(path, projects):
        first = path[len(projects) + 1:].split("/", 1)[0]
        return first.startswith(TRANSCRIPT_PREFIXES)
    return False


def _agent(hook: dict):
    """The executor-class name of the hook's subagent (the `sikstack:` prefix dropped), or None."""
    agent = hook.get("agent_type")
    if not isinstance(agent, str):
        return None
    name = agent.split(":", 1)[1] if agent.startswith("sikstack:") else agent
    return name if name in EXECUTOR_CLASS else None


def _expand(raw: str, names: dict):
    """`raw` with the call's own variables (`names`: $NAME, ${NAME}) put in, then the environment's; None when one
    stays unknown."""
    unknown = []

    def put(m):
        name = m.group(1) or m.group(2)
        if name not in names:
            return m.group(0)
        if names[name] is None:
            unknown.append(name)
            return ""
        return names[name]
    raw = re.sub(r"\$\{([A-Za-z_]\w*)\}|\$([A-Za-z_]\w*)", put, raw)
    if unknown:
        return None
    raw = os.path.expanduser(os.path.expandvars(raw))
    return None if "$" in raw else raw


def _path(raw, cwd, names=None):
    """`raw` as an absolute, resolved path from `cwd`, or None when it holds a variable that cannot be expanded (or is
    relative to an unknown cwd)."""
    raw = _expand(raw, names or {}) if isinstance(raw, str) else None
    if raw is None or (cwd is None and not raw.startswith("/")):
        return None
    return os.path.realpath(os.path.join(cwd or "/", raw))


MKTEMP_SET = re.compile(r"(?:^|(?<=[\s;&|(]))(?:export\s+|local\s+|readonly\s+)?([A-Za-z_]\w*)=([\"']?)\$\(\s*mktemp\b([^)]*)\)\2")
LITERAL_SET = re.compile(r"(?:^|(?<=[\s;&|(]))(?:export\s+)?([A-Za-z_]\w*)=(\"[^\"$`]*\"|'[^']*'|[^\s;&|$`'\"()<>]+)(?=[\s;&|)]|$)")


def _mktemp(args: str):
    """Where `mktemp <args>` makes its file or folder: under `-p`/`--tmpdir`, at a template holding a `/`, else under
    the temp root (a stand-in name: only the parent matters to _scratch). None when that is unknown."""
    try:
        tokens = shlex.split(args)
    except ValueError:
        return None
    base, template, i = None, None, 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("-p", "--tmpdir") and i + 1 < len(tokens):
            base, i = tokens[i + 1], i + 2
            continue
        if t.startswith("--tmpdir="):
            base = t.split("=", 1)[1]
        elif not t.startswith("-"):
            template = t
        i += 1
    if base is None and template and "/" in template:
        return _expand(template, {})
    base = _expand(base, {}) if base is not None else tempfile.gettempdir()
    return None if base is None else os.path.join(base, template or "tmp.mktemp")


def _assignments(command: str) -> dict:
    """The variables a call sets for itself: NAME=$(mktemp ...) as where mktemp puts it, NAME=<literal> as the literal
    (a later assignment wins)."""
    names = {}
    found = [(m.start(), m.group(1), _mktemp(m.group(3))) for m in MKTEMP_SET.finditer(command)]
    found += [(m.start(), m.group(1), m.group(2).strip("\"'")) for m in LITERAL_SET.finditer(command)]
    for _, name, value in sorted(found, key=lambda f: f[0]):
        names[name] = value
    return names


def _bodies_out(command: str) -> str:
    """`command` without the bodies of its heredocs (data, not commands), except one fed to a shell, which runs it."""
    lines, out, i = command.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for m in HEREDOC.finditer(line):
            words = _split(SEPARATORS.split(line[:m.start()])[-1].strip())
            while words and (words[0] in WRAPPERS or words[0] == "env" or re.match(r"^[A-Za-z_]\w*=", words[0])):
                words = words[1:]
            keep = bool(words) and words[0].rsplit("/", 1)[-1] in SHELLS
            tabs, end = m.group(1) == "-", m.group(3)
            while i < len(lines):
                body = lines[i]
                i += 1
                if keep:
                    out.append(body)
                if (body.lstrip("\t") if tabs else body) == end:
                    break
    return "\n".join(out)


def _inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def _scratch(path, session: str) -> bool:
    """True for fixture work: a folder under a temp root and outside the session's own directory."""
    if path is None or _inside(path, session):
        return False
    roots = {os.path.realpath(r) for r in (tempfile.gettempdir(),) + TEMP_ROOTS}
    return any(_inside(path, r) for r in roots)


def _git_call(tokens: list, cwd, env: dict, names: dict):
    """(subcommand, its arguments, the repository's locations) when the tokens are a `git ...` call, else None. The
    locations are the work tree and git dir it names (`--work-tree`, `--git-dir`, GIT_WORK_TREE, GIT_DIR), else the
    directory it runs in (`-C`, else the cwd); None for one that cannot be known."""
    if not tokens or tokens[0].rsplit("/", 1)[-1] != "git":
        return None
    i, where = 1, cwd
    named = {"--git-dir": env.get("GIT_DIR"), "--work-tree": env.get("GIT_WORK_TREE")}
    while i < len(tokens) and tokens[i].startswith("-"):
        t = tokens[i]
        key, eq, value = t.partition("=")
        if t == "-C" and i + 1 < len(tokens):
            where = _path(tokens[i + 1], where, names)
        elif key in named:
            named[key] = value if eq else (tokens[i + 1] if i + 1 < len(tokens) else None)
        i += 2 if t in GIT_VALUE_OPTS else 1
    given = [v for v in named.values() if v is not None]
    locations = [_path(v, where, names) for v in given] if given else [where]
    return (tokens[i] if i < len(tokens) else None), tokens[i + 1:], locations


def _force_delete(args: list) -> bool:
    """A `git branch` that deletes a branch unmerged (`-D`, or `-d`/`--delete` with `-f`/`--force`)."""
    if any(re.fullmatch(r"-[A-Za-z]*D[A-Za-z]*", a) for a in args):
        return True
    delete = "--delete" in args or any(re.fullmatch(r"-[a-z]*d[a-z]*", a) for a in args)
    return delete and ("--force" in args or any(re.fullmatch(r"-[A-Za-z]*f[A-Za-z]*", a) for a in args))


def _discard(sub, args: list) -> bool:
    """A git call that discards the whole tree's uncommitted work (a path-scoped revert is not one)."""
    operands = [a for a in args if not a.startswith("-")]
    if sub == "reset":
        return "--hard" in args
    if sub == "checkout":
        return any(a in WHOLE_TREE for a in operands) or bool({"-f", "--force"} & set(args))
    if sub == "switch":
        return bool({"-f", "--force", "--discard-changes"} & set(args))
    if sub == "clean":
        force = "--force" in args or any(re.fullmatch(r"-[A-Za-z]*f[A-Za-z]*", a) for a in args)
        dry = "--dry-run" in args or any(re.fullmatch(r"-[A-Za-z]*n[A-Za-z]*", a) for a in args)
        return force and not dry
    if sub == "restore":
        paths, skip = [], False
        for a in args:
            if skip:
                skip = False
            elif a in ("-s", "--source"):
                skip = True
            elif not a.startswith("-"):
                paths.append(a)
        from_file = any(a.startswith("--pathspec-from-file") for a in args)
        return (not paths and not from_file) or any(p in WHOLE_TREE for p in paths)
    return False


def _remote_url(location, name: str):
    """The push URL of remote `name` in the repo at `location` (read-only `git config`), or None."""
    if location is None or not os.path.isdir(location):
        return None
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    for key in (f"remote.{name}.pushurl", f"remote.{name}.url"):
        try:
            p = subprocess.run(["git", "-C", location, "config", "--get", key], capture_output=True, text=True,
                               timeout=3, env=env)
        except Exception:  # noqa: BLE001
            return None
        if p.returncode == 0 and p.stdout.strip():
            return p.stdout.strip()
    return None


def _temp_remote(args: list, location, names: dict, session: str) -> bool:
    """True when a push from fixture work goes to a temp path: the repository it names, or its remote's URL (a remote
    that cannot be read yet, in a fixture not made yet, counts as the fixture's own)."""
    target, skip = None, False
    for a in args:
        if skip:
            skip = False
        elif a.startswith("--repo="):
            target = a.split("=", 1)[1]
            break
        elif a in ("-o", "--push-option", "--receive-pack", "--exec", "--repo"):
            skip = True
        elif not a.startswith("-"):
            target = a
            break
    if target is None or not re.search(r"[/:~$.]", target):
        target = _remote_url(location, target or "origin")
        if target is None:
            return True
    if re.match(r"^[A-Za-z][\w+.-]*://", target):
        if not target.startswith("file://"):
            return False
        target = target[len("file://"):]
    elif re.match(r"^[^/\s:]+:", target):  # scp form: host:path
        return False
    return _scratch(_path(target, location, names), session)


def _in_state(path) -> bool:
    return path is not None and ".sikstack" in path.split("/")


def _blind_read(tokens: list, where, names: dict) -> bool:
    """A Bash read (READERS) of a path under `.sikstack/` (a grep's or sed's pattern is not a path)."""
    if tokens[0].rsplit("/", 1)[-1] not in READERS:
        return False
    operands = [a.lstrip("<") for a in tokens[1:] if not a.startswith("-")]
    by_option = any(a in ("-e", "-f", "--regexp", "--expression", "--file") or a.startswith(("--regexp=", "--expression="))
                    for a in tokens[1:])
    if tokens[0].rsplit("/", 1)[-1] in PATTERN_FIRST and not by_option:
        operands = operands[1:]
    for raw in operands or ["."]:
        if re.search(r"(?:^|/)\.sikstack(?:/|$)", raw) or _in_state(_path(raw, where, names)):
            return True
    return False


def _engine_args(tokens: list):
    """The arguments after the engine's name when the tokens run it (`sikstack ...`, or python on workflow.py)."""
    if tokens and tokens[0].rsplit("/", 1)[-1] == "sikstack":
        return tokens[1:]
    if len(tokens) > 1 and re.fullmatch(r"python[0-9.]*", tokens[0].rsplit("/", 1)[-1]) and tokens[1].endswith("workflow.py"):
        return tokens[2:]
    return None


def _state_command(args: list):
    """The engine command `args` runs (`slice finish`, ...) when it records or moves state, else None."""
    if not args or "-h" in args or "--help" in args:
        return None
    cmd, rest = args[0], args[1:]
    verb = next((a for a in rest if not a.startswith("-")), None)
    flags = {a.split("=", 1)[0] for a in rest if a.startswith("--")}
    if cmd in STATE_COMMANDS:
        return cmd
    if verb in STATE_VERBS.get(cmd, ()):
        return f"{cmd} {verb}"
    if cmd == "pr" and verb == "team" and "--record" in flags:
        return "pr team --record"
    if cmd == "pr" and verb == "rules" and flags & {"--rule", "--choice"}:
        return "pr rules --rule"
    if cmd == "repo" and verb == "convention" and flags & {"--confirm", "--inherit"}:
        return "repo convention --confirm"
    if cmd.startswith("agenda-") and cmd not in READ_AGENDA and not (cmd == "agenda-feedback" and verb == "list"):
        return cmd
    return None


def _blind_reason(agent: str):
    return "deny", (f"sikstack guard: {agent} is blind by design and never reads the workspace's records "
                    "(.sikstack/): read the diff and the repo's files at head")


def _git_verdict(agent: str, sub, args: list, locations: list, names: dict, session: str):
    """("deny", reason) when a git call changes history or discards work in the session's repos, or pushes from
    fixture work to a remote that is not a temp path; else None."""
    if all(_scratch(at, session) for at in locations):
        if sub == "push" and not _temp_remote(args, locations[0], names, session):
            return "deny", (f"sikstack guard: {agent} pushes only to a remote in a temp folder (fixture work): any other "
                            "push is the operator's word -- say what is ready in your verdict")
        return None
    if sub in STATE_GIT and not (sub == "stash" and args[:1] and args[0] in STASH_READS) \
            or sub == "worktree" and args[:1] and args[0] in WORKTREE_WRITES \
            or sub == "branch" and _force_delete(args):
        return "deny", (f"sikstack guard: {agent} never runs git {sub}: commits, pushes, merges, branches, worktrees "
                        "and stashes are the orchestrator's -- leave the tree as it is and say what is ready in your "
                        "verdict")
    if _discard(sub, args):
        return "deny", (f"sikstack guard: {agent} never runs a whole-tree git {sub}: it discards work that may not be "
                        "yours -- revert only the files you changed, by name (git checkout -- <file>)")
    return None


def decide_agent(agent: str, command: str, cwd: str, session: str):
    """("deny", reason) when an executor-class agent's command changes state in the session's repos (or, for a blind
    reader, reads the workspace's records), else None."""
    command = _bodies_out(command)
    names, where, exported = _assignments(command), cwd, {}
    for assigned, tokens in _segments(command, env=True):
        if tokens[0] in ("cd", "pushd"):
            where = _path(tokens[1] if len(tokens) > 1 else "~", where, names)
            continue
        if tokens[0] == "export":
            exported.update(t.split("=", 1) for t in tokens[1:] if "=" in t)
            continue
        env = {**exported, **assigned}
        if agent in BLIND and _blind_read(tokens, where, names):
            return _blind_reason(agent)
        if "-h" in tokens[1:] or "--help" in tokens[1:]:
            continue
        if tokens[0].rsplit("/", 1)[-1] == "gh" and "pr" in tokens[1:3]:
            verb = next((t for t in tokens[tokens.index("pr") + 1:] if not t.startswith("-")), None)
            if verb in GH_PR_WRITES:
                return "deny", (f"sikstack guard: {agent} never runs gh pr {verb}: pull requests are the "
                                "orchestrator's, on the operator's word -- say what is ready in your verdict")
        git = _git_call(tokens, where, env, names)
        if git is not None:
            sub, args, locations = git
            if agent in BLIND and any(_in_state(at) for at in locations):
                return _blind_reason(agent)
            verdict = _git_verdict(agent, sub, args, locations, names, session)
            if verdict is not None:
                return verdict
        engine = _engine_args(tokens)
        state = _state_command(engine) if engine is not None else None
        if state is not None:
            root = env.get("SIKSTACK_ROOT")
            at = _path(root, where, names) if root else where
            if not _scratch(at, session):
                return "deny", (f"sikstack guard: {agent} never runs sikstack {state}: recording and moving state are "
                                "the orchestrator's -- return it in your verdict (fixture work runs in a scratch "
                                "workspace under a temp folder)")
    return None


def decide_blind(agent: str, tool_input: dict, tool: str = "Read"):
    """("deny", reason) when a blind reader's Read, Grep or Glob reaches into `.sikstack/`, else None. Grep's
    `pattern` is a content regex, not a path, so it is not checked."""
    for key in ("file_path", "path", "glob") + (() if tool == "Grep" else ("pattern",)):
        value = tool_input.get(key)
        if isinstance(value, str) and re.search(r"(?:^|/)\.sikstack(?:/|$)", value):
            return _blind_reason(agent)
    return None


def _decide(command: str, cwd, env: dict, depth: int = 0):
    """("deny", reason) for a force push or an rm -rf outside a temp folder anywhere in the command, else None."""
    if depth > 4:
        return None
    segments, subs = _shell_parts(_bodies_out(command))
    for inner in subs:
        verdict = _decide(inner, cwd, env, depth + 1)
        if verdict:
            return verdict
    for segment in segments:
        tokens, xargs = _tokens(segment)
        if not tokens or tokens[0] == "export":  # NAME=value: known to the later commands of the same line
            for w in _split(segment):
                m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", w, re.S)
                if m:
                    value = _known(m.group(2), env)
                    env.pop(m.group(1), None)
                    if value is not UNREADABLE:
                        env[m.group(1)] = value
            continue
        if tokens[0] == "cd":
            dest = _known(tokens[1], env) if len(tokens) > 1 else env["HOME"]
            if dest is UNREADABLE or dest == "-":
                cwd = None
            elif cwd is not None or os.path.isabs(dest):
                cwd = os.path.normpath(os.path.join(cwd or "/", dest))
            continue
        flag = next((k for k, a in enumerate(tokens[1:-1], 1) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a)), None)
        if _base(tokens[0]) in SHELLS and flag is not None:
            verdict = _decide(tokens[flag + 1], cwd, dict(env), depth + 1)
            if verdict:
                return verdict
        if tokens[0] == "eval" and len(tokens) > 1:
            verdict = _decide(" ".join(tokens[1:]), cwd, dict(env), depth + 1)
            if verdict:
                return verdict
        push = _git_push_args(tokens)
        if push is not None and _force_push(push):
            return "deny", ("sikstack guard: a force push rewrites shared history and is never run by an agent; "
                            "push normally, or ask the operator to run it themselves")
        targets = _rm_rf_targets(tokens)
        if targets is not None:
            bad = "the paths xargs feeds it" if xargs else next(
                (t for t in targets if not _deletable(t, cwd, env)), None)
            if bad is not None:
                return "deny", ("sikstack guard: rm -rf runs only on paths inside a temp folder (/tmp, $TMPDIR, the "
                                f"session scratchpad); {bad!r} is outside one or unreadable here: write the path out, "
                                "remove the named files one by one, or ask the operator")
    return None


# ------------------------------------------------------------------------------------- the pass-record hold (P125)

RECORD_REL = "topics/review-record.json"  # scripts/wf_record.py's RECORD_REL, named before the import
# git push's options that take their value as the next token (`git push -h`); of its short options only -o takes one
PUSH_VALUE_OPTS = ("--push-option", "--receive-pack", "--exec", "--repo", "--recurse-submodules")
ALL_BRANCHES = object()
OUTSIDE = "The operator's own `!` command is outside this hook."


def _git_out(args: list, cwd):
    """A read-only git call's stripped stdout in `cwd`, or None (a failure, a timeout, no git)."""
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")}
    try:
        p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=5, env=env)
    except Exception:  # noqa: BLE001
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def _toplevel(location):
    top = _git_out(["rev-parse", "--show-toplevel"], location)
    return os.path.realpath(top) if top else None


def _branch_at(location):
    return _git_out(["symbolic-ref", "-q", "--short", "HEAD"], location) or None


def _workspace(start):
    """The nearest `.sikstack/` (with works/phases/active/) at or above `start`, or None."""
    p = os.path.realpath(start)
    while True:
        cand = os.path.join(p, ".sikstack")
        if os.path.isdir(os.path.join(cand, "works", "phases", "active")):
            return cand
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _host_and_repos(ws: str):
    """(host root, {repo name: (host-relative path, real path)}): the marker's host_root and its registry (or the
    linked checkout's works/project.json)."""
    marker = _read_json(os.path.join(ws, ".agentic-nested.json")) or {}
    root = marker.get("host_root")
    host = os.path.realpath(os.path.join(ws, root)) if isinstance(root, str) and root.strip() and not os.path.isabs(root) \
        else os.path.dirname(ws)
    repos = {}
    for r in _registry(ws):
        if isinstance(r.get("name"), str) and isinstance(r.get("path"), str) and r["path"].strip():
            repos[r["name"]] = (r["path"].strip("/"), os.path.realpath(os.path.join(host, r["path"])))
    return host, repos


def _registry(ws: str) -> list:
    """The registered repos (objects): the marker's, or the linked checkout's works/project.json."""
    regs = (_read_json(os.path.join(ws, ".agentic-nested.json")) or {}).get("repos")
    if not isinstance(regs, list) or not regs:
        regs = (_read_json(os.path.join(ws, "works", "project.json")) or {}).get("repos")
    return [r for r in regs if isinstance(r, dict)] if isinstance(regs, list) else []


def _held_phases(ws: str) -> list:
    """[(id, folder, phase.json, recorded PR branches)] of every active phase `phase new` stamped pass_record whose review
    has not passed; a phase.json that cannot be read is skipped (fail open)."""
    active = os.path.join(ws, "works", "phases", "active")
    out = []
    for name in sorted(os.listdir(active)):
        data = _read_json(os.path.join(active, name, "phase.json"))
        if data is None or not data.get("pass_record"):
            continue
        review = data.get("review")
        if isinstance(review, dict) and review.get("status") == "pass":
            continue
        pr = data.get("pr")
        entries = [e for e in (pr.get("branches") or []) if isinstance(e, dict) and isinstance(e.get("branch"), str)] \
            if isinstance(pr, dict) and isinstance(pr.get("branches"), list) else []
        if entries:
            out.append((data.get("id") if isinstance(data.get("id"), str) else name, os.path.join(active, name), data, entries))
    return out


def _entry_path(entry: dict, host: str, repos: dict):
    """Where a recorded branch's repo lives (the host on a single-repo install), or None when the registry names none."""
    repo = entry.get("repo")
    if repo is None:
        return host
    return repos[repo][1] if repo in repos else None


def _same(path, top) -> bool:
    return path is None or top is None or os.path.realpath(path) == top


def _read_refusals(ws: str, pid: str, pdir: str, data: dict, top, tip: str):
    """wf_record's R0 (any kind) and R1 for the phase with the pushed repo (`top`) at `tip`, the others at their HEAD:
    the ranges `phase scope` reads (base = the engine's base rule, wf_record.resolve_base, from the phase's anchor;
    files = the product files base..head). None when the record does not apply (no product file)."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    import wf_record  # noqa: E402 - the S1 validator; a missing module fails open (the caller's except)
    from pathlib import Path
    host, repos = _host_and_repos(ws)
    ws_rel = os.path.relpath(os.path.realpath(ws), host)
    spaces = [("host", host, data.get("host_anchors"), "",
               [".", f":(exclude){ws_rel}"] + [f":(exclude){rel}" for rel, _ in repos.values()])]
    anchors = data.get("repo_anchors") if isinstance(data.get("repo_anchors"), dict) else {}
    spaces += [(name, path, anchors.get(name), rel + "/", ["."]) for name, (rel, path) in repos.items()]
    defaults = {r.get("name"): r.get("default_branch") for r in _registry(ws)}
    entries = []
    for name, cwd, anchor, prefix, spec in spaces:
        if not isinstance(anchor, dict) or "created" not in anchor or not os.path.isdir(cwd) or _toplevel(cwd) != os.path.realpath(cwd):
            continue
        head = tip if os.path.realpath(cwd) == top else _git_out(["rev-parse", "--verify", "-q", "HEAD^{commit}"], cwd)
        base = wf_record.resolve_base(cwd, anchor.get("created"), defaults.get(name) if name != "host" else None, head=head)["base"] \
            if head else None
        listed = _git_out(["diff", "--name-only", "--relative", "--no-color", base, head, "--", *spec], cwd) if base else None
        files = [f for f in (listed or "").splitlines() if f.strip()]
        if files:
            entries.append({"name": name, "cwd": cwd, "base": base, "head": head, "files": files, "prefix": prefix})
    if not entries:
        return None
    rec, bad = wf_record.load(Path(pdir) / wf_record.RECORD_REL)
    if bad:
        return [f"R0: {wf_record.RECORD_REL} {bad}"]
    acceptance = data.get("acceptance")
    return wf_record.check(rec, phase=pid, pdir=Path(pdir), ranges=wf_record.scope_ranges(entries),
                           slices=wf_record.phase_slices(Path(pdir)), config={}, rules=("R0", "R1"), any_kind=True,
                           required_gate=isinstance(acceptance, dict) and acceptance.get("required") is True)


def _push_targets(args: list, location):
    """[(branch, source)] a `git push` with these arguments updates (ALL_BRANCHES for --all/--branches/--mirror; [] for a
    delete, a dry run or tags alone). No refspec: the current branch. `@` is HEAD; a glob refspec (`*`) onto branches
    stays a (pattern, pattern) pair for _hold_push to match; a short cluster's -o takes the rest of it, or the next
    token, as its value."""
    positional, longs, shorts, skip, ended = [], set(), "", False, False
    for a in args:
        if skip:
            skip = False
        elif ended or a == "-" or not a.startswith("-"):
            positional.append(a)
        elif a == "--":
            ended = True
        elif a in PUSH_VALUE_OPTS:
            skip = True
        elif a.startswith("--"):
            longs.add(a.split("=", 1)[0])
        else:
            flags, _, value = a[1:].partition("o")
            shorts += flags
            skip = "o" in a[1:] and not value
    if longs & {"--delete", "--dry-run"} or "d" in shorts or "n" in shorts:
        return []
    if longs & {"--all", "--branches", "--mirror"}:
        return ALL_BRANCHES
    refspecs = positional[1:]
    if not refspecs:
        if "--tags" in longs:
            return []
        current = _branch_at(location)
        return [(current, "HEAD")] if current else []
    out = []
    for spec in refspecs:
        src, _, dst = spec.lstrip("+").partition(":")
        dst = dst or src
        if not src:  # `:<branch>` deletes it
            continue
        if "*" in spec:  # a pattern onto branches (tags and other refs are not branches)
            if not (dst.startswith("refs/") and not dst.startswith("refs/heads/")):
                out.append((dst, src))
            continue
        src = "HEAD" if src == "@" else src
        if dst in ("HEAD", "@"):
            dst = _branch_at(location) or ""
        if dst.startswith("refs/heads/"):
            dst = dst[len("refs/heads/"):]
        elif dst.startswith("refs/"):
            continue
        if dst:
            out.append((dst, src))
    return out


def _hold_reason(pid: str, label: str, tip: str, refusals: list, verb: str) -> tuple:
    more = f" (+{len(refusals) - 1} more)" if len(refusals) > 1 else ""
    first = " ".join(str(refusals[0]).split())
    return "deny", (f"sikstack guard: {label} is {pid}'s recorded PR branch and {pid}'s review has not passed: no "
                    f"fresh-eyes read covers its tip {tip[:7]} ({RECORD_REL}: {first}{more}). Run read-code on the "
                    f"branch, fix what it upholds and rule every finding (kind: read, heads at the tip), or let the "
                    f"review write its record (kind: review), then {verb}. {OUTSIDE}")


def _hold_push(args: list, location):
    if location is None or not os.path.isdir(location):
        return None
    ws = _workspace(location)
    held = _held_phases(ws) if ws else []
    if not held:
        return None
    host, repos = _host_and_repos(ws)
    top = _toplevel(location)
    targets = _push_targets(args, location)
    for pid, pdir, data, entries in held:
        for e in entries:
            if not _same(_entry_path(e, host, repos), top):
                continue
            pairs = [(e["branch"], f"refs/heads/{e['branch']}")] if targets is ALL_BRANCHES else targets
            for branch, src in pairs:
                if "*" in branch or "*" in src:  # a glob holds when either side matches the phase branch
                    names = (e["branch"], f"refs/heads/{e['branch']}")
                    if not any(fnmatch.fnmatchcase(n, p) for p in (branch, src) if "*" in p for n in names):
                        continue
                    branch, src = e["branch"], f"refs/heads/{e['branch']}"
                if branch != e["branch"]:
                    continue
                tip = _git_out(["rev-parse", "--verify", "-q", f"{src}^{{commit}}"], location)
                refusals = _read_refusals(ws, pid, pdir, data, top, tip) if tip else None
                if refusals:
                    return _hold_reason(pid, f"git push of {branch}", tip, refusals, "push it")
    return None


def _flag_at(tokens: list, i: int) -> bool:
    """True when tokens[i] is read as an option of its own, without a table of which options take a value: it comes
    before any `--` and not right after an option token with no `=` (that option may take it as its value: git's
    `-o -h`, gh's `--subject --disable-auto`)."""
    if "--" in tokens[1:i]:
        return False
    prev = tokens[i - 1] if i > 0 else ""
    return not (prev.startswith("-") and prev != "-" and "=" not in prev)


def _asks_help(tokens: list) -> bool:
    """A `-h`/`--help` that the command reads as its help flag (see _flag_at), so it runs nothing."""
    return any(a in ("-h", "--help") and _flag_at(tokens, i) for i, a in enumerate(tokens) if i > 0)


def _gh_verb(tokens: list):
    """(verb, its index) of a `gh pr <verb>` call: the first non-option after `pr`, past -R/--repo's value."""
    i = tokens.index("pr") + 1
    while i < len(tokens):
        a = tokens[i]
        if a in ("-R", "--repo"):
            i += 2
        elif a.startswith("-") and a != "-":
            i += 1
        else:
            return a, i
    return None, None


def _gh_undoes(tokens: list, verb_at: int, flag: str) -> bool:
    """True when the call gives `flag` (`--undo`, `--disable-auto`) as a flag (_flag_at), bare or `=true`, and nowhere
    with another value (pflag reads `--undo=false` as not undo; the last one wins)."""
    seen = False
    for i in range(verb_at + 1, len(tokens)):
        name, eq, value = tokens[i].partition("=")
        if name != flag:
            continue
        if eq and value != "true":
            return False
        seen = seen or _flag_at(tokens, i)
    return seen


def _gh_heads(tokens: list, verb_at: int):
    """Every reading of `gh pr create`'s head (-H/--head as the next token, `--head=`, attached, or inside a short
    cluster), and whether one of them is certain (`-H <b>`, `--head <b>`, `--head=<b>`, `-H<b>`)."""
    rest, heads, certain = tokens[verb_at + 1:], [], False
    for j, a in enumerate(rest):
        nxt = rest[j + 1] if j + 1 < len(rest) else None
        if a == "--":
            break
        if a in ("-H", "--head") and nxt is not None:
            heads.append(nxt)
            certain = True
        elif a.startswith("--head="):
            heads.append(a[len("--head="):])
            certain = True
        elif a.startswith("-H") and len(a) > 2:
            heads.append(a[2:])
            certain = True
        elif not a.startswith("--") and a.startswith("-") and "H" in a:
            value = a.split("H", 1)[1]
            if value or nxt is not None:
                heads.append(value or nxt)
    return heads, certain


# gh pr merge's flags that take no value (`gh pr merge -h`): the only words besides the URL a close line may carry
GH_BOOL = ("--admin", "--auto", "--delete-branch", "-d", "--disable-auto", "--merge", "-m", "--rebase", "-r", "--squash",
           "-s")


def _url(u: str) -> str:
    return u[:-1] if u.endswith("/") else u


def _close_line(command: str):
    """(verb, url) when the whole Bash command is exactly a line `close` prints: `gh pr ready <url>`, or `gh pr merge
    <url>` with boolean flags only (GH_BOOL, bare or `=true`); else None. shlex reads it with the shell's operators split
    out (`;`, `|`, `&`, `(`, `)`, `<`, `>`), so an operator, a newline, a quote error or any other word (a value, `-R`,
    `--`, `cd`, an assignment, a `$(...)`) makes it no close line, and the hold judges it as any other call."""
    if "\n" in command.strip() or "\r" in command:
        return None
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split, lex.commenters = True, ""
        tokens = list(lex)
    except ValueError:
        return None
    if len(tokens) < 4 or tokens[:2] != ["gh", "pr"] or tokens[2] not in ("ready", "merge"):
        return None
    urls = [t for t in tokens[3:] if not t.startswith("-")]
    flags = [t.partition("=") for t in tokens[3:] if t.startswith("-")]
    if len(urls) != 1 or (tokens[2] == "ready" and flags):
        return None
    if any(name not in GH_BOOL or (eq and value != "true") for name, eq, value in flags):
        return None
    return tokens[2], urls[0]


def _closable(ws: str, held: list) -> set:
    """The recorded PR URLs (trailing slash dropped) of the workspace's active phases that passed or are not stamped,
    minus every held phase's: what `close` names in its ready and land steps."""
    active = os.path.join(ws, "works", "phases", "active")
    out = set()
    for name in os.listdir(active):
        data = _read_json(os.path.join(active, name, "phase.json"))
        if data is None:
            continue
        review = data.get("review")
        if data.get("pass_record") and not (isinstance(review, dict) and review.get("status") == "pass"):
            continue
        pr = data.get("pr")
        branches = pr.get("branches") if isinstance(pr, dict) else None
        out |= {_url(e["url"]) for e in (branches if isinstance(branches, list) else [])
                if isinstance(e, dict) and isinstance(e.get("url"), str) and e["url"]}
    return out - {_url(e["url"]) for *_, entries in held for e in entries if isinstance(e.get("url"), str)}


def _ready_reason(verb: str, held: list) -> tuple:
    prs = "; ".join(f"{pid}'s {e['url'] if isinstance(e.get('url'), str) and e['url'] else 'branch'} ({e['branch']})"
                    for pid, _pdir, _data, entries in held for e in entries)
    closes = ", ".join(f"close {pid}" for pid, *_ in held)
    return "deny", (f"sikstack guard: gh pr {verb} waits while a phase's review has not passed: {prs} stays a draft "
                    f"until the pass, and every gh pr ready and merge in this workspace waits with it, whatever PR it "
                    f"names -- run the review, then {closes} flips it Ready and lands it. A passed phase's own close "
                    f"line still passes: exactly `gh pr ready <url>` or `gh pr merge <url>` with its method flag, as the "
                    f"whole command (no redirect, pipe, cd, -R or other option). For an unrelated PR: {OUTSIDE}")


def _hold_gh(tokens: list, location, session=None, close_line=None):
    """`gh pr ready` / `gh pr merge`: any call while the workspace holds a phase, whatever it selects (only `--undo` /
    `--disable-auto` given as flags, bare or `=true`, pass, and a whole command that is a close line, _close_line, of a
    passed or unstamped phase's recorded PR URL, _closable). `gh pr create` of a held branch (its -H/--head, else the
    current branch) with no read of its tip. The workspace is the nearest above the command's folder, else the
    session's (`cd /tmp && ...`)."""
    verb, verb_at = _gh_verb(tokens)
    if verb not in ("create", "ready", "merge"):
        return None
    if verb != "create" and _gh_undoes(tokens, verb_at, "--undo" if verb == "ready" else "--disable-auto"):
        return None
    inside = location is not None and os.path.isdir(location)
    ws = _workspace(location) if inside else None
    if ws is None and session is not None and os.path.isdir(session):
        ws = _workspace(session)
    held = _held_phases(ws) if ws else []
    if not held:
        return None
    if verb != "create":
        if close_line is not None and close_line[0] == verb and _url(close_line[1]) in _closable(ws, held):
            return None
        return _ready_reason(verb, held)
    host, repos = _host_and_repos(ws)
    top = _toplevel(location) if inside else None
    heads, certain = _gh_heads(tokens, verb_at)
    current = None if certain or not inside else _branch_at(location)
    named = [h.split(":", 1)[-1] for h in heads]
    for pid, pdir, data, entries in held:
        for e in entries:
            branch, at = e["branch"], _entry_path(e, host, repos)
            if not (branch in named or (branch == current and _same(at, top))):
                continue
            repo_at = at if at is not None and os.path.isdir(at) else (location if inside else None)
            if repo_at is None:
                continue
            tip = (_git_out(["rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}"], repo_at)
                   or _git_out(["rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}^{{commit}}"], repo_at))
            refusals = _read_refusals(ws, pid, pdir, data, _toplevel(repo_at), tip) if tip else None
            if refusals:
                return _hold_reason(pid, f"gh pr create of {branch}", tip, refusals, "open its draft")
    return None


def decide_hold(command: str, cwd):
    """("deny", reason) when the command pushes or opens a held phase's PR branch with no read of its tip, or makes its
    PR Ready or merges it before the pass (every session); else None. Never raises: any failure passes."""
    try:
        if not re.search(r"\b(push|gh)\b", command):
            return None
        close_line = _close_line(command)  # the whole command as given, before any part of it is cut out
        command = _bodies_out(command)
        names, where, exported = _assignments(command), cwd, {}
        for assigned, tokens in _segments(command, env=True):
            if tokens[0] in ("cd", "pushd"):
                where = _path(tokens[1] if len(tokens) > 1 else "~", where, names)
                continue
            if tokens[0] == "export":
                exported.update(t.split("=", 1) for t in tokens[1:] if "=" in t)
                continue
            if _asks_help(tokens):
                continue
            verdict = None
            push = _git_push_args(tokens)
            if push is not None:
                git = _git_call(tokens, where, {**exported, **assigned}, names)
                verdict = _hold_push(push, git[2][0] if git and git[2] else where)
            elif _base(tokens[0]) == "gh" and "pr" in tokens[1:4]:  # `gh pr ...`, `gh -R <repo> pr ...`
                verdict = _hold_gh(tokens, where, cwd, close_line)
            if verdict is not None:
                return verdict
    except Exception:  # noqa: BLE001 - the hold fails open
        return None
    return None


def decide(command: str, cwd=None, env=None):
    """("deny" | "allow", reason) or None to pass through. `cwd` is the session's working folder (None: unknown, so a
    relative rm -rf path is denied); `env` gives HOME, TMPDIR and CLAUDE_CONFIG_DIR (default: this process's)."""
    source = os.environ if env is None else env
    known = {name: source[name] for name in ("TMPDIR", "CLAUDE_CONFIG_DIR") if source.get(name)}
    known["HOME"] = source.get("HOME") or os.path.expanduser("~")
    verdict = _decide(command, cwd, known)
    if verdict:
        return verdict
    stripped = command.strip()
    if stripped in PLAYWRIGHT_INSTALLS:
        return "allow", "sikstack guard: the pinned playwright-cli install"
    if not SEPARATORS.search(stripped) and not re.search(r"[<>]", stripped):
        try:
            first = shlex.split(stripped)[:1]
        except ValueError:
            first = []
        if first == ["playwright-cli"]:
            return "allow", "sikstack guard: playwright-cli, the agent's own headless browser"
    return None


def main() -> int:
    try:
        hook = json.loads(sys.stdin.read() or "null")
        if not isinstance(hook, dict):
            return 0
        tool, tool_input, agent = hook.get("tool_name"), hook.get("tool_input") or {}, _agent(hook)
        if not isinstance(tool_input, dict):
            return 0
        if tool in ("Read", "Grep", "Glob"):
            verdict = decide_blind(agent, tool_input, tool) if agent in BLIND else None
        elif tool != "Bash" or not isinstance(tool_input.get("command"), str):
            return 0
        else:
            command = tool_input["command"]
            given = hook.get("cwd") if isinstance(hook.get("cwd"), str) and os.path.isabs(hook.get("cwd")) else None
            verdict = decide(command, given)
            if verdict is None or verdict[0] != "deny":
                verdict = decide_hold(command, given or os.getcwd()) or verdict  # P125: every session
            if (verdict is None or verdict[0] != "deny") and agent is not None:
                cwd = hook.get("cwd") if isinstance(hook.get("cwd"), str) else os.getcwd()
                session = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
                verdict = decide_agent(agent, command, os.path.realpath(cwd), os.path.realpath(session)) or verdict
    except Exception:  # noqa: BLE001 - the guard never breaks a session; a bad input passes through
        return 0
    if verdict is None:
        return 0
    decision, reason = verdict
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                             "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
