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

Out of scope, by decision (a backstop against honest mistakes, not a sandbox; the contract subagent_start.py injects covers these deliberate workarounds): `bash -c`/`sh -c` bodies, `eval`, a variable exported in one call and used in a later one, `env -u`, `python3 -I` on workflow.py.

Everything else passes through untouched (no output, exit 0). Reads the hook's JSON on stdin; prints at most one JSON
object. Never fails: a bad input passes through."""
from __future__ import annotations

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
STATE_COMMANDS = ("review", "gate", "close", "mark-committed", "task", "design-sign", "design-publish", "design-delete",
                  "link", "sign-in", "unlink", "sync")
STATE_VERBS = {"slice": ("start", "finish", "status"), "phase": ("new", "status", "reopen", "archive", "rotate"),
               "pr": ("branch", "record", "sync"), "worktree": ("start", "add-repo", "merge-finish", "teardown"),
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
