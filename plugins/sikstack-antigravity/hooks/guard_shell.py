"""The guard's reading of a command, below guard.py: the shell's words, segments and bodies, the paths a force
delete names and the temp folders, the repository a git call names, and the verdict helpers the rules
(guard.py's decide_agent and decide_blind) apply. Stdlib only."""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import tempfile


PLAYWRIGHT_INSTALLS = ("npm install -g @playwright/cli@0.1.25", "npm i -g @playwright/cli@0.1.25")
FORCE_FLAGS = ("--force", "--force-with-lease", "--force-if-includes")
SEPARATORS = re.compile(r"\|\||&&|[;|&\n()`]|\$\(")
WRAPPERS = ("sudo", "command", "exec", "nohup", "time", "xargs")
# The agents that never change workflow state or history (their cards say so; this holds it): the slice executor, the
# blind code reader and the design pair; the main session has no agent_type.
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
               "pr": ("branch", "base-in", "record", "sync", "land", "carve", "preview"),
               "worktree": ("start", "add-repo", "merge-finish", "teardown"), "repo": ("add", "remove")}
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
    """The word with ~ and the variables the guard can know replaced, or UNREADABLE. A default, `${NAME:-word}`
    (`${NAME-word}`), reads as _expand reads it: NAME's known value, or the word when that value is empty (with the
    colon); a NAME the guard does not know is UNREADABLE, never the word (the shell may hold it). Any `$` left over
    (`${#NAME}`, `${NAME/a/b}`, `$1`) is UNREADABLE too, never a relative path."""
    if "$(SUB)" in word:
        return UNREADABLE
    if word == "~" or word.startswith("~/"):
        word = env["HOME"] + word[1:]
    elif word.startswith("~"):
        return UNREADABLE

    def default(m):
        if m.group(1) not in env:
            raise KeyError(m.group(1))
        return m.group(3) if m.group(2) and env[m.group(1)] == "" else env[m.group(1)]

    def sub(m):
        name = m.group(1) or m.group(2)
        if name not in env:
            raise KeyError(name)
        return env[name]
    try:
        word = re.sub(r"\$\{([A-Za-z_]\w*)(:?)-([^}$`'\"]*)\}", default, word)
        word = re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)", sub, word)
    except KeyError:
        return UNREADABLE
    return UNREADABLE if "$" in word else word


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
    # Antigravity's session scratchpads: what is inside `<artifactDirectoryPath>/scratch/` (an absolute path the
    # harness gives its hook) and `~/.gemini/antigravity*/brain/<conversation>/scratch/`, never those folders themselves
    artifact_dir = env.get("ANTIGRAVITY_ARTIFACT_DIR")
    if isinstance(artifact_dir, str) and os.path.isabs(artifact_dir):
        scratch = os.path.realpath(os.path.join(artifact_dir, "scratch"))
        if _strictly_inside(path, scratch):
            return True
    gemini_dir = os.path.realpath(env.get("ANTIGRAVITY_GEMINI_DIR") or os.path.join(env["HOME"], ".gemini"))
    if _strictly_inside(path, gemini_dir):
        rel_parts = path[len(gemini_dir) + 1:].split("/")
        if len(rel_parts) >= 5 and rel_parts[0].startswith("antigravity") and rel_parts[1] == "brain" and rel_parts[3] == "scratch":
            return True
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
    stays unknown. A default, `${NAME:-word}` (`${NAME-word}`), reads as _known reads it: NAME's value (the call's own,
    else the hook's environment), or the word when that value is empty (with the colon); a NAME neither holds is
    unknown, never the word, since the shell may hold it (CLAUDE_ENV_FILE reaches the shell, not the hook)."""
    unknown = []

    def default(m):
        name, colon, word = m.group(1), m.group(2), m.group(3)
        value = names[name] if name in names else os.environ.get(name)
        if value is None:
            unknown.append(name)
            return ""
        return word if colon and value == "" else value
    raw = re.sub(r"\$\{([A-Za-z_]\w*)(:?)-([^}$`'\"]*)\}", default, raw)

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


def _git_parts(tokens: list, cwd, env: dict, names: dict):
    """_git_call's reading plus the folder a relative path operand is read from: the directory the call runs in
    (`-C`, else the cwd), None when it names a work tree or git dir (where git reads such a path from is not judged);
    and the locations it is judged at: those, the directory it runs in when it names a work tree but no git dir (git
    finds the repository from there), and GIT_COMMON_DIR."""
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
    judged = locations + ([where] if given and named["--git-dir"] is None else [])
    judged += [_path(env["GIT_COMMON_DIR"], where, names)] if env.get("GIT_COMMON_DIR") is not None else []
    return (tokens[i] if i < len(tokens) else None), tokens[i + 1:], locations, (None if given else where), judged


def _git_call(tokens: list, cwd, env: dict, names: dict):
    """(subcommand, its arguments, the repository's locations) when the tokens are a `git ...` call, else None. The
    locations are the work tree and git dir it names (`--work-tree`, `--git-dir`, GIT_WORK_TREE, GIT_DIR), else the
    directory it runs in (`-C`, else the cwd); None for one that cannot be known."""
    parts = _git_parts(tokens, cwd, env, names)
    return None if parts is None else parts[:3]


def _gitfile(path: str):
    """The git dir a `gitdir:` file names (read from the file's folder); "" when the file is not one; None when it
    cannot be read or names nothing."""
    try:
        with open(path, "rb") as f:
            text = f.read(65536).decode("utf-8", "surrogateescape")
    except OSError:
        return None
    if not text.startswith("gitdir:"):
        return ""
    target = text[len("gitdir:"):].strip()
    return os.path.realpath(os.path.join(os.path.dirname(path), target)) if target else None


def _common_dir(git_dir):
    """The common git dir of a git dir, as git reads it: the folder its `commondir` file names (read from the git
    dir), else the git dir itself; None when either cannot be read."""
    if git_dir is None or not os.path.isdir(git_dir):
        return None
    file = os.path.join(git_dir, "commondir")
    if not os.path.lexists(file):
        return git_dir
    try:
        with open(file, "rb") as f:
            target = f.read(65536).decode("utf-8", "surrogateescape").strip()
    except OSError:
        return None
    return os.path.realpath(os.path.join(git_dir, target)) if target else None


def _judged_at(at, session: str):
    """Where a git call located at `at` is judged. For fixture work (_scratch) its repository is looked up: a `gitdir:`
    file named itself (`--git-dir`, GIT_DIR), else up from `at` the first `.git` file or folder or a folder that is a
    git dir; the call is then judged at the common git dir that `gitdir:` file and a `commondir` file lead to, so a
    linked worktree in a temp folder of a repository outside one (or in the session's directory) is judged as that
    repository (stash, branches and worktree list are shared). Those two files are the only links followed; on the
    walk up from `at` a symlink is not resolved, so a `.git` symlink met there to a repository's git dir, or a git dir
    whose entries are symlinks, is judged at its path in the temp folder (fixture work), though git itself follows it. A `gitdir:` file or `commondir` that
    cannot be read gives None (judged as a repository: fail closed); no repository found, or a file that is not a
    `gitdir:` file, leaves `at`."""
    if not _scratch(at, session):
        return at
    if os.path.isfile(at):
        found = _gitfile(at)
        return at if found == "" else _common_dir(found)
    here = at
    while _scratch(here, session):
        dot = os.path.join(here, ".git")
        if os.path.isfile(dot):
            found = _gitfile(dot)
            return at if found == "" else _common_dir(found)
        if os.path.isdir(dot):
            return _common_dir(dot)
        if os.path.isfile(os.path.join(here, "HEAD")) and (os.path.isdir(os.path.join(here, "objects"))
                                                          or os.path.lexists(os.path.join(here, "commondir"))):
            return _common_dir(here)
        up = os.path.dirname(here)
        if up == here:
            break
        here = up
    return at


WORKTREE_SCRATCH_FLAGS = {"add": ("--detach", "-q", "--quiet", "--checkout", "--no-checkout"), "remove": ("--force", "-f")}


def _scratch_worktree(args: list, base, names: dict, session: str) -> bool:
    """True for a throwaway checkout in a temp folder: `worktree add --detach <path> [<commit-ish>]` (besides --detach,
    only -q/--quiet/--checkout/--no-checkout) or `worktree remove [--force|-f] <path>`, its path a _scratch folder
    (read from `base`, a variable from the call's own `names`; one that cannot be read is not)."""
    verb, rest = (args[0], args[1:]) if args else (None, [])
    allowed = WORKTREE_SCRATCH_FLAGS.get(verb)
    if allowed is None or any(a.startswith("-") and a not in allowed for a in rest):
        return False
    operands = [a for a in rest if not a.startswith("-")]
    if verb == "add" and ("--detach" not in rest or len(operands) not in (1, 2)) or verb == "remove" and len(operands) != 1:
        return False
    return _scratch(_path(operands[0], base, names), session)


def _added_worktree(sub, args: list, base, names: dict):
    """The folder a `git worktree add` makes (read from `base`), or None."""
    if sub != "worktree" or args[:1] != ["add"]:
        return None
    skip = False
    for a in args[1:]:
        if skip or a in ("-b", "-B", "--reason"):
            skip = not skip
        elif not a.startswith("-"):
            return _path(a, base, names)
    return None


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
    if cmd == "pr" and verb in ("team", "components") and "--record" in flags:
        return f"pr {verb} --record"
    if cmd == "pr" and verb == "rules" and flags & {"--rule", "--choice"}:
        return "pr rules --rule"
    if cmd == "repo" and verb == "convention" and flags & {"--confirm", "--inherit"}:
        return "repo convention --confirm"
    if cmd == "repo" and verb == "check" and "--fast" in flags:
        return "repo check --fast"  # records the operator's fast command in the marker, like its siblings
    if cmd.startswith("agenda-") and cmd not in READ_AGENDA and not (cmd == "agenda-feedback" and verb == "list"):
        return cmd
    return None


def _blind_reason(agent: str):
    return "deny", (f"sikstack guard: {agent} is blind by design and never reads the workspace's records "
                    "(.sikstack/): read the diff and the repo's files at head")


def _git_verdict(agent: str, sub, args: list, locations: list, names: dict, session: str, base=None):
    """("deny", reason) when a git call changes history or discards work in the session's repos (`locations` read by
    _judged_at: a linked worktree in a temp folder counts as its repository), or pushes from fixture work to a remote
    that is not a temp path; else None. A throwaway checkout in a temp folder (_scratch_worktree; `base`: where its
    relative path is read from) passes."""
    if all(_scratch(_judged_at(at, session), session) for at in locations):
        if sub == "push" and not _temp_remote(args, locations[0], names, session):
            return "deny", (f"sikstack guard: {agent} pushes only to a remote in a temp folder (fixture work): any other "
                            "push is the operator's word -- say what is ready in your verdict")
        return None
    if sub == "worktree" and _scratch_worktree(args, base, names, session):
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
