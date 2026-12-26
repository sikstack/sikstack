"""The guard's one reading of a command, below guard.py and guard_hold.py: `_calls` gives each simple command a Bash call
runs, as the shell reads it; then the paths a force delete names, the temp folders, the repository a git call names, and
the executor rules' verdicts. Stdlib only."""
from __future__ import annotations

import collections
import os
import re
import shlex
import subprocess
import tempfile


PLAYWRIGHT_INSTALLS = ("npm install -g @playwright/cli@0.1.25", "npm i -g @playwright/cli@0.1.25")
FORCE_FLAGS = ("--force", "--force-with-lease", "--force-if-includes")
OPERATOR = re.compile(r"\|\||&&|\|&|;;&?|;&|[;|&\n()]")
SEPARATORS = re.compile(r"\|\||&&|[;|&\n()`]|\$\(")
# The commands that run the command after them, and the names the rules judge, with the two that only print: after a
# wrapper, what stands between is its options and their values (_unwrapped), so no option of any wrapper is listed.
WRAPPERS = ("sudo", "command", "exec", "nohup", "time", "xargs", "env", "nice", "timeout", "stdbuf", "caffeinate")
JUDGED = re.compile(r"(?:.*/)?(?:git|gh|rm|sikstack|eval|echo|printf|python[0-9.]*|(?:ba|z|da|k)?sh)", re.S)
# The shell's groups, each with the word that closes it, and the words a command may follow.
GROUPS = {"{": "}", "function": "}", "if": "fi", "while": "done", "until": "done", "for": "done", "select": "done", "case": "esac"}
KEYWORDS = (*GROUPS, *GROUPS.values(), "!", "then", "do", "else", "elif")
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.S)
# The agents the executor rules hold: the slice executor, the blind code reader and the design pair; the main session has
# no agent_type.
EXECUTOR_CLASS = ("slice-executor", "code-reader", "design-drafter", "design-critic")
GH_PR_WRITES = ("create", "new", "merge", "ready", "edit", "comment", "close", "reopen", "review")
WHOLE_TREE = (".", "./", ":/", ":/*", "*", ":(top)", ":(top).")
SHELLS = ("bash", "sh", "zsh", "dash", "ksh")
HEREDOC = re.compile(r"(?<!<)<<(-?)\s*(['\"]?)([A-Za-z_][\w.-]*)\2")
REDIRECT = re.compile(r"&>>?|<<<|<<-?|<>|>>|>\||[<>]&?")
ANSI_QUOTED = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.S)
CUT = "\0"  # stands for a redirect's operator: the word after it is its target, no argument
SUB = "$(SUB)"  # stands for a substitution's output, which the guard does not know, and any other value it cannot read
TURN = "$(TURN)"  # stands for the value a `for` loop's name has in this turn (_turns)
GIT_VALUE_OPTS = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env")
# What a refusal protects: the contract's invariants, and valid workflow state.
WORD = "invariant 1: nothing is pushed, published or merged without the operator's word"
SIGN_OFF = "invariant 2: a sign-off is the operator's literal words"
OWN_WORK = "invariant 3: work you did not make is never discarded or overwritten"
STATE = "valid workflow state: what is running, done and passed is the orchestrator's record"
# The engine commands no executor runs, each with what its refusal protects (_engine_command names them).
ENGINE_COMMANDS = {
    "review": SIGN_OFF, "gate open": SIGN_OFF, "gate clear": SIGN_OFF, "gate waive": SIGN_OFF, "design-sign": SIGN_OFF,
    "agenda-accept": SIGN_OFF, "agenda-feedback file": SIGN_OFF, "agenda-feedback dismiss": SIGN_OFF,
    "pr team --record": SIGN_OFF, "repo convention --confirm": SIGN_OFF, "repo check --fast": SIGN_OFF,
    "close": WORD, "pr land": WORD, "design-publish": WORD, "design-delete": WORD, "link": WORD, "unlink": WORD, "sign-in": WORD,
    **{name: STATE for name in (
        "mark-committed", "task", "design-feedback", "slice start", "slice finish", "slice status", "phase new", "phase status",
        "phase reopen", "phase archive", "phase rotate", "worktree start", "worktree add-repo", "worktree merge-finish",
        "worktree teardown", "repo add", "repo remove")}}
# The temp folders, and their macOS real paths written out: a path the session gives on a Mac (/private/tmp/...) is
# judged the same on a host where /tmp is not a symlink.
TEMP_ROOTS = ("/tmp", "/var/tmp", "/var/folders", "/private/tmp", "/private/var/tmp", "/private/var/folders")
TRANSCRIPT_PREFIXES = ("-private-tmp-", "-tmp-", "-private-var-folders-", "-var-folders-")
# One simple command: its words, the folder it runs in (None: unknown), the variables known by then, those git and the
# engine see in its environment (set inline or exported), and whether xargs feeds it more words.
Call = collections.namedtuple("Call", "tokens cwd env given xargs")
# What a command may change for the ones after it: the folder, pushd's stack, and the names a Call carries.
State = collections.namedtuple("State", "cwd dirs env given")
# A group still open: its kind, a `for`'s name and words, the State it began with, those its finished ways through left,
# and the list it stands in.
Group = collections.namedtuple("Group", "kind turns start ends line pipe piped")


def _base(word: str) -> str:
    return word.rsplit("/", 1)[-1]


def _split(part: str) -> list:
    try:
        return shlex.split(part)
    except ValueError:
        return part.split()


def _shell_parts(command: str) -> list:
    """[(segment, its substitutions, the operator after it)]: the simple commands of a shell line, split on ; & | newline
    ( ) outside quotes (a segment may be blank), each with the text of its $(...) and backticks, which run even inside
    double quotes. A redirect's operator becomes the word CUT, a substitution SUB (or, for a `mktemp`, the path it makes)."""
    parts, subs, cur, q, i, n = [], [], [], None, 0, len(command)
    while i < n:
        c = command[i]
        if q == "'":
            cur.append(c)
            q = None if c == "'" else q
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            if command[i + 1] != "\n":  # a continued line is one line
                cur.append(command[i:i + 2])
            i += 2
            continue
        if c == "`" or c == "$" and command[i + 1:i + 2] == "(":
            j = i + 1
            if c == "`":
                j = command.find("`", j)
                j = n if j < 0 else j
                subs.append(command[i + 1:j])
            else:
                depth, j = 1, j + 1
                while j < n and depth:
                    depth += {"(": 1, ")": -1}.get(command[j], 0)
                    j += 1
                j -= 1
                subs.append(command[i + 2:j])
            cur.append(_mktemp(subs[-1]) or SUB)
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
        quoted = ANSI_QUOTED.match(command, i)
        if quoted:
            cur.append(shlex.quote(quoted.group(1)))
            i = quoted.end()
            continue
        redirect = REDIRECT.match(command, i)
        if redirect:
            k = len(cur)
            while k and cur[k - 1].isdigit():
                k -= 1
            if k == 0 or cur[k - 1][-1:].isspace():  # the file descriptor before it
                del cur[k:]
            cur.append(f" {CUT} ")
            i = redirect.end()
            continue
        if c in "'\"":
            q = c
        elif c in ";&|\n()":
            parts.append(("".join(cur), subs, OPERATOR.match(command, i).group()))
            cur, subs = [], []
            i += len(parts[-1][2])
            continue
        cur.append(c)
        i += 1
    return parts + [("".join(cur), subs, "")]


def _words(segment: str) -> list:
    """A segment's words, without its redirects."""
    out, words = [], iter(_split(segment))
    for word in words:
        if word == CUT:
            next(words, None)
        else:
            out.append(word)
    return out


def _mktemp(command: str):
    """The word that stands for what a `mktemp ...` substitution makes: under `-p`/`--tmpdir=`, at its template, else in the
    temp folder. None for any other command, or a form not read here."""
    if not command.lstrip().startswith("mktemp"):
        return None
    parts = [p for p in _shell_parts(command) if p[0].strip()]
    words = _words(parts[0][0]) if len(parts) == 1 else []
    folder, template, rest = None, None, iter(words[1:])
    for w in rest:
        if w == "-p":
            folder = next(rest, None)
        elif w.startswith("--tmpdir="):
            folder = w[len("--tmpdir="):]
        elif w == "--tmpdir" or re.fullmatch(r"-[dqu]*t[dqu]*", w):
            folder = folder or "/tmp"
        elif not w.startswith("-"):
            template = w
        elif w != "--directory" and not re.fullmatch(r"-[dqu]+", w):
            return None
    made = (f"{folder}/{template or 'tmp.mktemp'}" if folder else template) or "/tmp/tmp.mktemp"
    return made if words[:1] == ["mktemp"] and re.fullmatch(r"[\w./:${}~+@%,-]+", made) else None


def _unwrapped(words: list) -> tuple:
    """(the command, the wrappers before it, its inline NAME=value words). Behind a wrapper, an option, a word that starts
    with a digit or a `$` and the word after an option (unless it is one of JUDGED) are the wrapper's."""
    wrappers, inline, value = [], [], False
    for i, word in enumerate(words):
        if ASSIGNMENT.fullmatch(word):
            inline.append(word)
        elif word in WRAPPERS:
            wrappers.append(word)
            value = False
        elif not wrappers or not (word[:1] in "-$" or word[:1].isdigit() or value and not JUDGED.fullmatch(word)):
            return words[i:], wrappers, inline
        else:
            value = word.startswith("-")
    return [], wrappers, inline


def _either(states: list) -> State:
    """What is known after a group with these ways through it: only what they agree on."""
    first = states[0]
    env, given = ({k: v if all(getattr(s, part).get(k) == v for s in states) else SUB for s in states
                   for k, v in getattr(s, part).items()} for part in ("env", "given"))
    return State(first.cwd if all(s.cwd == first.cwd for s in states) else None,
                 first.dirs if all(s.dirs == first.dirs for s in states) else (), env, given)


def _turns(env: dict, groups: list) -> list:
    """The names a command inside these groups sees, once for each turn of the `for` loops around it."""
    envs = [env]
    for name, words in (g.turns for g in groups if g.turns and env.get(g.turns[0]) == TURN):
        if len(envs) * len(words) <= 64:  # past that, the name stays unknown
            envs = [{**e, name: SUB if w is None else w} for e in envs for w in words] or envs
    return envs


def _moved(tokens: list, now: State) -> State:
    """The State after a `cd`, `pushd` or `popd`; a folder that cannot be read is None."""
    to = next((t for t in tokens[1:] if t == "-" or not t.startswith("-")), None)
    if tokens[0] == "popd" or tokens[0] == "pushd" and (to is None or to.startswith("+")):
        last = now.dirs[-1] if tokens == ["popd"] and now.dirs else None
        return now._replace(cwd=last, dirs=now.dirs[:-1] if last else ())
    to = _known("~" if to is None else to, now.env)
    known = to is not None and to != "-" and (now.cwd is not None or os.path.isabs(to))
    return now._replace(cwd=os.path.normpath(os.path.join(now.cwd or "/", to)) if known else None,
                        dirs=(*now.dirs, now.cwd) if tokens[0] == "pushd" else now.dirs)


def _calls(command: str, cwd, env: dict, given=None, depth: int = 0, whole: bool = True):
    """Each Call that `command` runs, in order: the parts of a chain or a pipe, a substitution before the command it sits
    in, and the text a shell's `-c` or `eval` runs. Quoted text is one word and a heredoc body is data unless a shell
    reads it. `whole`: the bodies are still in `command`.

    `cd`, `pushd`, `popd` and NAME=value count for what comes after them, as far as the shell keeps them: not past the
    `( ... )`, the side of a pipe or the `&` list they ran in, nor out of a function's body; past an `if`, a loop or a
    `case`, only where every way through it agrees."""
    if depth > 4:
        return
    now = State(cwd, (), dict(env), dict(given or {}))
    groups, line, pipe, piped, before = [], now, now, False, ""  # line, pipe: the State its `&` list, its pipe began with
    for segment, subs, end in _shell_parts(_bodies_out(command) if whole else command):
        words, header = _words(segment), False
        if not words and end == "\n" and before in ("|", "|&", "&&", "||"):  # the list goes on in the next line
            continue
        while words and words[0] in KEYWORDS and not header:
            word, top = words.pop(0), groups[-1] if groups else None
            if word in GROUPS:
                header = word in ("for", "select", "case")
                turns = (words[0], [_known(w, now.env) for w in words[2:]]) if word in ("for", "select") and words else None
                groups.append(Group("function" if word == "{" and before == ")" else word, turns, now, [now], line, pipe, piped))
                if turns:
                    now = now._replace(env={**now.env, words[0]: TURN})
                line, pipe, piped = now, now, False
            elif top and word == GROUPS.get(top.kind):
                if top.kind != "{":
                    now = top.start if top.kind == "function" else _either([*top.ends, now])
                line, pipe, piped = groups.pop()[4:]
            elif top and top.kind == "if" and word in ("elif", "else"):
                top.ends[:] = top.ends[word == "else":] + [now]  # with an else, no way through skips every branch
                now = line = pipe = top.start
        for inner in subs:
            yield from _calls(inner, now.cwd, now.env, now.given, depth + 1, whole=False)
        tokens, wrappers, inline = _unwrapped([] if header else words)
        exports = bool(tokens) and tokens[0] in ("export", "local", "readonly")
        if exports:
            inline, tokens = inline + tokens[1:], []
        known, seen = dict(now.env), dict(now.given)
        for name, value in (m.groups() for m in map(ASSIGNMENT.fullmatch, inline) if m):
            value = _known(value, known)
            known[name] = SUB if value is None else value
            if tokens or exports:
                seen[name] = known[name]
        if not tokens:
            now = now._replace(env=known, given=seen)
        elif tokens[0] in ("cd", "pushd", "popd"):
            now = _moved(tokens, now) if set(wrappers) <= {"command", "time"} else now
        else:
            shell = next((k for k, t in enumerate(tokens) if _base(t) in SHELLS), len(tokens))
            text = next((tokens[k + 1] for k in range(shell + 1, len(tokens) - 1) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", tokens[k])),
                        " ".join(tokens[1:]) if tokens[0] == "eval" else None)
            if text is not None:
                yield from _calls(text, now.cwd, known, seen, depth + 1)
            for each in _turns(now.env, groups):
                yield Call(tokens, now.cwd, each, seen, "xargs" in wrappers)
        before = end
        if end in ("|", "|&"):  # each side of a pipe is a shell of its own, but for the last one in zsh
            now, piped = pipe, True
            continue
        if end == "(":
            groups.append(Group("(", None, now, [], line, pipe, piped))
            line, pipe, piped = now, now, False
            continue
        inside = [g.kind for g in groups]
        if end == ")" and "(" in inside and inside[-1] != "case":  # in a case, it ends a pattern
            while groups[-1].kind != "(":
                groups.pop()
            now, _, line, pipe, piped = groups.pop()[2:]
            continue
        if end == "&":  # bash puts the whole list in the background, zsh its last pipe
            now = _either([line, pipe])
        elif piped:
            now = _either([pipe, now])
        before = ";" if end == ")" else end
        if end.startswith(";") and end != ";" and inside[-1:] == ["case"]:
            groups[-1].ends.append(now)
            now = groups[-1].start
        pipe, piped, line = now, False, line if end in ("&&", "||") else now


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
    """The word with ~ and the variables in `env` replaced, or None when one stays unknown. A default, `${NAME:-word}`
    (`${NAME-word}`), is NAME's known value, or the word when that value is empty (with the colon); a NAME the guard does
    not know is unknown, never the word (the shell may hold it), and so is one whose value holds whitespace (bash
    splits it into several words, zsh does not) or a backslash (`$'a\\nb'` is kept as typed). Any `$` left over
    (`${#NAME}`, `$1`, a substitution) is unknown too, never a relative path."""
    if word == "~" or word.startswith("~/"):
        word = env["HOME"] + word[1:]
    elif word.startswith("~"):
        return None

    def value(m):
        name, colon, default = m.group(1) or m.group(4) or m.group(5), m.group(2), m.group(3)
        if re.search(r"[\s\\]", env[name]):
            raise KeyError(name)
        return default if default is not None and colon and env[name] == "" else env[name]
    try:
        word = re.sub(r"\$\{([A-Za-z_]\w*)(:?)-([^}$`'\"]*)\}|\$\{([A-Za-z_]\w*)\}|\$([A-Za-z_]\w*)", value, word)
    except KeyError:
        return None
    return None if "$" in word else word


def _path(word, cwd, env: dict):
    """`word` as an absolute, resolved path from `cwd`, or None when either is unknown."""
    word = _known(word, env) if isinstance(word, str) else None
    if word is None or (cwd is None and not os.path.isabs(word)):
        return None
    return os.path.realpath(os.path.join(cwd or "/", word))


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
    if not word:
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


def _bodies_out(command: str) -> str:
    """`command` without the bodies of its heredocs (data, not commands), except one fed to a shell, which runs it."""
    lines, out, i = command.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for m in HEREDOC.finditer(line):
            words = _split(SEPARATORS.split(line[:m.start()])[-1].strip())
            while words and words[0] in KEYWORDS:
                words = words[1:]
            words = _unwrapped(words)[0]
            keep = bool(words) and _base(words[0]) in SHELLS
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
    return path is not None and not _inside(path, session) and any(
        _inside(path, os.path.realpath(r)) for r in (tempfile.gettempdir(),) + TEMP_ROOTS)


def _git_parts(call):
    """(subcommand, its arguments, the folder it runs in, where it is judged) of a `git ...` call, else None. It runs in its
    `-C` or the cwd; it is judged at the git dir and work tree it names (--git-dir, --work-tree, GIT_DIR,
    GIT_WORK_TREE), at the folder it runs in when it names no git dir, and at GIT_COMMON_DIR. None: a folder unknown."""
    tokens, where, i = call.tokens, call.cwd, 1
    if _base(tokens[0]) != "git":
        return None
    named = {"--git-dir": call.given.get("GIT_DIR"), "--work-tree": call.given.get("GIT_WORK_TREE")}
    while i < len(tokens) and tokens[i].startswith("-"):
        key, eq, value = tokens[i].partition("=")
        value = value if eq else (tokens[i + 1] if i + 1 < len(tokens) else None)
        if tokens[i] == "-C":
            where = _path(value, where, call.env)
        elif key in named:
            named[key] = value
        i += 2 if tokens[i] in GIT_VALUE_OPTS else 1
    judged = [_path(v, where, call.env) for v in (*named.values(), call.given.get("GIT_COMMON_DIR")) if v is not None]
    if named["--git-dir"] is None:
        judged.insert(1 if named["--work-tree"] is not None else 0, where and os.path.realpath(where))
    return (tokens[i] if i < len(tokens) else None), tokens[i + 1:], where, judged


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


def _added_worktree(sub, args: list, base, env: dict):
    """The folder a `git worktree add` makes (read from `base`), or None."""
    if sub != "worktree" or args[:1] != ["add"]:
        return None
    skip = False
    for a in args[1:]:
        if skip or a in ("-b", "-B", "--reason"):
            skip = not skip
        elif not a.startswith("-"):
            return _path(a, base, env)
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


def _temp_remote(args: list, at, call, session: str, scratch: bool) -> bool:
    """True when a push from the repository at `at` goes to a temp path: the repository it names, or its remote's URL. A
    remote that cannot be read counts as a temp one only for fixture work (`scratch`: a fixture not made yet)."""
    target, words = None, iter(args)
    for a in words:
        if a.startswith("--repo="):
            target = a[len("--repo="):]
        elif a == "--repo":
            target = next(words, None)
        elif a in ("-o", "--push-option", "--receive-pack", "--exec"):
            next(words, None)
        elif not a.startswith("-"):
            target = a
            break
    target = _known(target or "origin", call.env)
    if target is not None and not re.search(r"[/:.]", target):
        target = _remote_url(at, target)
        if target is None:
            return scratch
    if target is None or re.match(r"^(?!file://)[A-Za-z][\w+.-]*://|^[^/\s:]+:(?!//)", target):  # a URL, or host:path
        return False
    return _scratch(_path(target[len("file://"):] if target.startswith("file://") else target, at, call.env), session)


def _engine_args(tokens: list):
    """The arguments after the engine's name when the tokens run it (`sikstack ...`, or python on workflow.py)."""
    if tokens and _base(tokens[0]) == "sikstack":
        return tokens[1:]
    if len(tokens) > 1 and re.fullmatch(r"python[0-9.]*", _base(tokens[0])) and tokens[1].endswith("workflow.py"):
        return tokens[2:]
    return None


def _engine_command(args: list):
    """The name in ENGINE_COMMANDS of the engine command `args` runs, else None."""
    words = [a for a in args if not a.startswith("-")]
    flags = {a.split("=", 1)[0] for a in args if a.startswith("--")}
    names = words[:1] + [" ".join(words[:2])] + [f"gate {w}" for w in words[1:] if words[0] == "gate"]
    names += [f"{' '.join(words[:2])} {flag}" for flag in sorted(flags)]
    return next((name for name in names if name in ENGINE_COMMANDS), None)


def _refuse(text: str, protects: str) -> tuple:
    return "deny", f"sikstack guard: {text} ({protects})"


def _git_verdict(agent: str, call, session: str, added: dict):
    """The refusal of an executor's git call, or None. A push goes only to a remote in a temp folder. In a repository that is
    not fixture work (_judged_at: a linked worktree in a temp folder counts as its repository, as does one an earlier
    call of the same command adds, kept in `added`), the shared stash, a forced branch delete, a forced worktree remove
    outside a temp folder and a whole-tree discard are refused; everything else passes."""
    git = _git_parts(call)
    if git is None:
        return None
    sub, args, where, judged = git
    judged = [next((repo for folder, repo in added.items() if at is not None and _inside(at, folder)), at) for at in judged]
    real = [at for at in judged if not _scratch(_judged_at(at, session), session)]
    folder = _added_worktree(sub, args, where, call.env)
    if folder is not None:  # not on disk yet when the guard reads this command: judged as the repository it joins
        added[folder] = (real or judged)[0]
    if sub == "push" and not all(_temp_remote(args, at, call, session, not real) for at in judged):
        return _refuse(f"{agent} pushes only to a remote in a temp folder: any other push is the orchestrator's, on the "
                       "operator's word -- say what is ready in your verdict", WORD)
    if not real:
        return None
    if sub == "stash" and args[:1] not in (["list"], ["show"], ["create"]):
        return _refuse(f"{agent} never runs git stash here: the stash is one stack, shared with the operator and every worktree "
                       "-- leave the tree as it is and say what is ready in your verdict", OWN_WORK)
    if sub == "branch" and _force_delete(args):
        return _refuse(f"{agent} never force-deletes a branch: it drops commits no other branch holds -- git branch -d deletes "
                       "a merged one; name any other for the orchestrator in your verdict", OWN_WORK)
    if sub == "worktree" and args[:1] == ["remove"] and {"-f", "--force"} & set(args) and not all(
            _scratch(_path(a, where, call.env), session) for a in args[1:] if not a.startswith("-")):
        return _refuse(f"{agent} force-removes only a worktree in a temp folder, its path readable here: --force deletes "
                       "uncommitted work -- run it without --force, or name it for the orchestrator", OWN_WORK)
    if _discard(sub, args):
        return _refuse(f"{agent} never runs a whole-tree git {sub}: it discards work that may not be yours -- revert only the "
                       "files you changed, by name (git checkout -- <file>)", OWN_WORK)
    return None
