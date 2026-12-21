"""Words or code: does a commit range change only words, or code? `phase scope --base/--head` prints the answer.

A range is `words` when every product file it changes differs only in words, else `code`, naming the code files.
Each file is judged by its structure alone, so text a program reads that these rules do not reach (a docstring read
from another module, say) can still count as words:

- a Markdown file (`.md`) is words when every changed line sits in a paragraph (CommonMark's block structure, in a
  list item or block quote too) and its front matter and line-leading bold `**...**` labels are equal: any other
  block is code (a code block, a heading with all of a Setext heading's text, a thematic break, a table, a link
  definition), and so is the whole file in a test, template or command folder (`tests/`, `fixtures/`, `templates/`,
  `commands/`, ...), or with a line's text led by `<` outside a code block (after any list or quote marker), a BOM, a
  form feed or vertical tab, a first line that starts `---` once stripped but is not exactly a `---` that closes, or
  a line whose block hangs on a link definition's extent or on GFM against plain CommonMark under a table.
  Markup inside a paragraph line (inline HTML, an attribute list, a renderer's metadata line) stays words though a
  program may read it;
- a Python file is words when its token stream is equal with comments, blank lines and docstrings left out; kept as
  code: a string literal, a docstring holding `>>>` or in a file naming `__doc__`, `getdoc` or `get_docstring`, a
  comment after code on its line or led by a directive (`word:` or `word key=`), a first-line shebang and a coding
  line (a comment line put above a shebang is code);
- a shell file (`.sh`, `.bash`) is words when only its comment lines (not a directive's) and blank lines differ, read
  outside quotes (`$'...'` with its escapes) and here-documents (a line continued by `\\` is kept);
- a JS/TS file (`.ts`, `.tsx`, `.mts`, `.cts`, `.js`, `.jsx`, `.mjs`, `.cjs`) is words when only its whole-line
  comments (a `//` line, a block comment's lines with nothing else on them) and blank lines between code tokens differ,
  read by one pass that follows strings, template literals, regexes and JSX (a `//` line in a template or in JSX text
  is code; `wf_diffkind_js`), and, in a test file by name (`*.test.*`, `*.spec.*`, under `__tests__/`), a plain-string
  title: the first argument of `describe`, `it`, `test` or `suite` (`.only`, `.skip`, `.todo`, `.concurrent`,
  `.sequential`, `.fails`), a quoted string or a template with no `${`, that nothing else names. A changed title is
  code when, at the base for its old text or the head for its new, any tracked JS/TS file calls a runner key
  (a call whose name starts `to` or `match` and ends `Snapshot` or `Screenshot`, `snapshotPathTemplate`,
  `customSnapshot...`, `currentTestName`, `testInfo`, `.info()`, `task.name`, `this.test`, `this.currentTest`: one
  `git grep` per commit), another tracked
  file holds its text (`git grep -F -i`, as a whole word where it starts and ends with one: a stored snapshot, a
  `grep:` config, a `-t` script), or the title is twice among its file's titles or holds a `\\`; a pattern that names
  only part of a title, one outside the repo, and a path holding a title in a repo calling no runner key are not
  seen. Kept as code: a `${...}` or `.each` title, one holding `@` (a `--grep` tag), every title in a file naming
  `snapshot` (any case) or a runner key, a comment after code on its line, a directive (`@ts-...`, a JSDoc `@tag` line
  to its comment's end, `eslint-...`, `prettier-ignore`, `biome-ignore`, `istanbul` or `c8 ignore`, `/// <reference`,
  `//# sourceMappingURL`, `/* webpack...: */`, `#__PURE__`, `/*!`, `renovate:`, `pragma:`, a `tool:word`) and the
  comment and blank lines right after one, a shebang, and the whole file on a `<` the pass cannot place, a `/` after
  `)`, `}`, `of`, `yield`, `await`, a TS `x!`, in TS an operand across a line break, or a `.`, `?.` or `#` (right
  after it, or after a word there that leads apart as a name and as a keyword: a member's dot or a number's, `1. in`),
  whose regex and division readings end its line in different states (or either cannot finish it, or meets a second
  such `/`), an HTML-like comment, a `c8 ignore next N` or a line ending other than `\\n`;
- a YAML file (`.yml`, `.yaml`) is words when only its whole-line `#` comments (not a directive's: `yamllint`,
  `# yaml-language-server:`, `word:` or `word key=`, a first-line `#cloud-config`) and blank lines differ outside a
  block, quoted or plain scalar's lines and a flow collection (a `#` line in a `run: |` block is code); a node on a
  `---` line (`--- |`), a complex key, a tab in an indent, a scalar it cannot place or a Go or Jinja template (`{{`
  not after `$`, `{%`) makes the file code;
- anything else is code: another file kind, an added or deleted file, a mode or type change (a symlink, a submodule),
  a file that is not UTF-8 or does not parse, and any range holding a merge commit.

Fail closed: a file a reader cannot follow is code, and so is a title whose checks `git` cannot run. Pure: it runs
read-only `git` only.
"""
from __future__ import annotations

import ast
import io
import re
import subprocess
import tokenize

from wf_diffkind_js import JS_EXTS, RUNNER_KEYS, js_view

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
CODE_DIRS = {"test", "tests", "fixtures", "__tests__", "spec", "specs", "e2e", "testdata", "templates", "commands"}
SHELL_EXTS = (".sh", ".bash")
CODING_RE = re.compile(r"^[ \t\f]*#.*?coding[:=]")
DIRECTIVE_RE = re.compile(r"#\s*[A-Za-z][\w-]*(?::|\s+[\w-]+=)")
DOC_READ_RE = re.compile(r"__doc__|getdoc|get_docstring")
SETEXT_RE = re.compile(r"(?:=+|-+)[ \t]*$")
ATX_RE = re.compile(r"#{1,6}(?:[ \t]|$)")
FENCE_OPEN_RE = re.compile(r"(`{3,}|~{3,})(.*)")
FENCE_CLOSE_RE = re.compile(r"(`{3,}|~{3,})[ \t]*$")
HR_RE = re.compile(r"(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
ITEM_RE = re.compile(r"(?:[-+*]|([0-9]{1,9})[.)])(?=[ \t]|$)")
REF_RE = re.compile(r"\[(?:[^\]\\]|\\.)*(?:\]:|\\?$)")  # a link definition, or a label the next line may close
TABLE_DELIM_RE = re.compile(r"\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
LABEL_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?\*\*(.*?(?:\*\*|$))")
HEREDOC_RE = re.compile(r"<<(-?)[ \t]*(?:'([^']*)'|\"([^\"]*)\"|\\?([^\s;&|<>()]+))")
YAML_EXTS = (".yml", ".yaml")
YAML_DIRECTIVE_RE = re.compile(r"#\s*(?:yamllint|yaml-language-server|prettier-ignore|nosemgrep|noqa|nosec|kics|trunk-|c?spell|@|\$)")


def _git_read(cwd, *args, binary=False):
    p = subprocess.run(["git", *args], cwd=str(cwd) if cwd else None, capture_output=True, text=not binary)
    return p.returncode, p.stdout


def _blob(cwd, sha):
    """The blob's text, or None when it is not UTF-8 (or unreadable)."""
    rc, out = _git_read(cwd, "cat-file", "blob", sha, binary=True)
    if rc != 0:
        return None
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _spaces(s, pos):
    n = pos
    while n < len(s) and s[n] == " ":
        n += 1
    return n - pos


def _markdown_blocks(lines):
    """CommonMark's block structure (with GFM tables), as far as it decides prose: each leaf block in order as
    {kind, lines, code}; only a paragraph is prose (a table's or one opened by a `[` label is code). None (all code)
    when a line outside a code block starts `<` (an HTML block, or HTML a paragraph holds), a line holds a form feed
    or vertical tab, or where a block ends hangs on a link definition's extent or on GFM against plain CommonMark
    under a table; elsewhere, where unsure, a line counts as code."""
    if any("\f" in ln or "\v" in ln for ln in lines):  # parsers differ on whether these make a line blank
        return None
    blocks, stack, leaf = [], [], None  # stack: open containers, {"t": ">"} or {"t": "-", "w": content indent}
    for raw in lines:
        s, pos, matched = raw.expandtabs(4), 0, 0
        for c in stack:
            n = _spaces(s, pos)
            if c["t"] == ">":
                if n > 3 or s[pos + n:pos + n + 1] != ">":
                    break
                pos += n + 1 + (s[pos + n + 1:pos + n + 2] == " ")
            elif not s[pos:].strip(" "):
                if c["empty"]:  # an item holding no block (link definitions do not count) ends at a blank line
                    break
            elif n < c["w"]:
                break
            else:
                pos += c["w"]
            matched += 1
        whole = matched == len(stack)
        if whole and leaf and leaf["kind"] == "fence":
            leaf["lines"].append(raw)
            n = _spaces(s, pos)
            m = FENCE_CLOSE_RE.match(s, pos + n)
            if n < 4 and m and m.group(1)[0] == leaf["ch"] and len(m.group(1)) >= leaf["len"]:
                leaf = None
            continue
        para, opened = leaf is not None and leaf["kind"] == "para", []
        table = para and leaf["table"]  # past here, a line GFM and plain CommonMark read apart makes the file code
        while True:  # new containers, then the leaf's kind
            n = _spaces(s, pos)
            t = s[pos + n:]
            here = para and whole and not opened
            if not t.strip(" "):
                kind = "blank"
            elif n >= 4:
                if table and not opened:
                    return None
                kind = "text" if para and not opened else "icode"
            elif t[0] == ">":
                pos += n + 1 + (t[1:2] == " ")
                opened.append({"t": ">"})
                continue
            elif ATX_RE.match(t):
                kind = "atx"
            elif FENCE_OPEN_RE.match(t) and not (t[0] == "`" and "`" in FENCE_OPEN_RE.match(t).group(2)):
                kind = "fence"
            elif here and SETEXT_RE.match(t):
                if (leaf["ref"] or table) and not HR_RE.match(t):
                    return None  # a heading only if text follows the link definitions; a row under a table in GFM
                kind = "setext"
            elif HR_RE.match(t):
                kind = "hr"
            else:
                m = ITEM_RE.match(t)
                after = t[m.end():] if m else ""
                barred = here and (not after.strip(" ") or (m and m.group(1) and int(m.group(1)) != 1))
                if m and barred and table:
                    return None  # an item a paragraph bars, a table does not
                if m and not barred:
                    k = _spaces(after, 0)
                    w = n + m.end() + (1 if not after.strip(" ") or k > 4 else k)
                    pos += w
                    opened.append({"t": "-", "w": w, "empty": True})
                    continue
                kind = "table" if here and "|" in t and TABLE_DELIM_RE.match(t) else "text"  # a table's delimiter row
            break
        if kind == "text" and t.lstrip().startswith("<"):
            return None
        if kind == "text" and table and not opened and not whole:
            return None  # a lazy line: a paragraph's in CommonMark, never a table's in GFM
        if kind == "table" or (kind == "text" and para and not opened):  # a paragraph's next line, lazy or not
            leaf["lines"].append(raw)
            leaf["table"] = leaf["table"] or kind == "table"
            leaf["code"] = leaf["code"] or leaf["table"]
            continue
        if opened or not whole:
            del stack[matched:]
            leaf = None
        stack += opened
        ref = kind == "text" and bool(REF_RE.match(t))
        if ref and any(c.get("empty") for c in stack):
            return None  # an item whose first block is a link definition: where it ends needs the definition parsed
        for c in (stack if kind not in ("blank", "setext") else stack[:-1] if opened else []):
            c["empty"] = False
        if kind == "setext":
            leaf["lines"].append(raw)
            leaf["kind"], leaf["code"], leaf = "setext", True, None
        elif kind == "blank":
            leaf = leaf if leaf and leaf["kind"] == "icode" else None
        elif kind == "icode" and leaf and leaf["kind"] == "icode":
            leaf["lines"].append(raw)
        else:
            leaf = {"kind": "para" if kind == "text" else kind, "lines": [raw], "code": kind != "text" or ref, "ref": ref,
                    "table": False}
            if kind == "fence":
                fence = FENCE_OPEN_RE.match(t).group(1)
                leaf.update(ch=fence[0], len=len(fence))
            blocks.append(leaf)
            leaf = leaf if kind in ("text", "fence", "icode") else None
    return blocks


def markdown_code(text):
    """A Markdown file's code view: its leading `---` block, each block but a paragraph with its lines, and the bold
    label leading a line or list item; None (all code) when the text starts with a BOM, the stripped first line starts
    `---` but is not exactly `---` or never closes, or `_markdown_blocks` gives None."""
    lines = re.split(r"\r\n|\r|\n", text)  # CommonMark's line endings only (not str.splitlines's)
    front = []
    if text.startswith("\ufeff"):
        return None
    if lines and lines[0].strip().startswith("---"):
        if lines[0] != "---" or "---" not in lines[1:]:
            return None
        front = lines[:lines.index("---", 1) + 1]
        lines = lines[len(front):]
    blocks = _markdown_blocks(lines)
    if blocks is None:
        return None
    code = [(b["kind"], tuple(b["lines"])) for b in blocks if b["code"]]
    labels = [m.group(1) for m in map(LABEL_RE.match, lines) if m]
    return front, code, labels


def _docstrings(tree):
    """The docstrings' positions, but a doctest's (one holding `>>>`)."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str) \
                    and ">>>" not in first.value.value:
                out.add((first.value.lineno, first.value.col_offset))
    return out


def python_code(text):
    """The token stream with comments, blank lines and docstrings left out; None when it does not parse."""
    try:
        tree = ast.parse(text)
        toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except Exception:  # noqa: BLE001 - any parse failure is code (fail closed)
        return None
    docs = set() if DOC_READ_RE.search(text) else _docstrings(tree)
    out, skip_newline = [], False
    for t in toks:
        if t.type == tokenize.COMMENT and not t.line[:t.start[1]].strip() and not DIRECTIVE_RE.match(t.string) \
                and not (t.start[0] == 1 and t.string.startswith("#!")) and not (t.start[0] <= 2 and CODING_RE.match(t.string)):
            continue
        if t.type == tokenize.NL:
            continue
        if t.type == tokenize.STRING and t.start in docs:
            skip_newline = True
            continue
        if skip_newline and t.type == tokenize.NEWLINE:
            skip_newline = False
            continue
        skip_newline = False
        out.append((t.type, t.string))
    return out


def _scan_shell(line, quote):
    """Scan one shell line from quote state `quote` (None, "'", "$'" or '"'): the quote state at its end and the
    here-document delimiters it opens, each (strip_tabs, word)."""
    heredocs, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if quote == "'":
            if c == "'":
                quote = None
        elif quote in ('"', "$'"):
            if c == "\\":
                i += 1
            elif c == quote[-1]:
                quote = None
        elif c == "\\":
            i += 1
        elif line.startswith("$'", i):
            quote = "$'"
            i += 1
        elif c in "'\"":
            quote = c
        elif c == "#" and (i == 0 or line[i - 1] in " \t;&|()"):
            break
        elif line.startswith("<<", i) and not line.startswith("<<<", i):
            m = HEREDOC_RE.match(line, i)
            if m:
                word = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))
                heredocs.append((m.group(1) == "-", word))
                i = m.end()
                continue
        i += 1
    return quote, heredocs


def shell_code(text):
    """The lines that are not comment or blank lines (a shebang, here-document bodies, lines inside an open quote and
    lines continued by `\\` kept whole); None when a quote or a here-document never closes."""
    out, quote, pending, body, continued = [], None, [], None, False
    for no, line in enumerate(text.splitlines(), 1):
        if body is not None:
            out.append(line)
            strip_tabs, word = body
            if (line.lstrip("\t") if strip_tabs else line) == word:
                body = pending.pop(0) if pending else None
            continue
        if quote is None and not continued:
            bare = line.strip()
            if not bare or (bare.startswith("#") and not DIRECTIVE_RE.match(bare) and not (no == 1 and line.startswith("#!"))):
                continue
        out.append(line)
        quote, opened = _scan_shell(line, quote)
        continued = quote is None and line.endswith("\\")
        pending += opened
        if pending and quote is None:
            body = pending.pop(0)
    if quote is not None or body is not None or pending:
        return None
    return out


def _yaml_quote_end(s, i, q):
    """Index past the quote closing a `q` scalar scanned from `i` (inside it), or None when the line ends first."""
    while i < len(s):
        if q == '"' and s[i] == "\\":
            i += 2
            continue
        if s[i] == q:
            if q == "'" and s[i + 1:i + 2] == "'":
                i += 2
                continue
            return i + 1
        i += 1
    return None


def _yaml_flow(s, i, depth, quote):
    """Scan a flow collection's text from `i` (`depth` brackets open, inside quote `quote` or None): (depth, quote,
    end) where `end` is the index past the bracket closing it, or None when the line ends first."""
    while i < len(s):
        if quote:
            j = _yaml_quote_end(s, i, quote)
            if j is None:
                return depth, quote, None
            quote, i = None, j
            continue
        c = s[i]
        if c in "\"'":
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
            if depth == 0:
                return 0, None, i + 1
        elif c == "#" and (i == 0 or s[i - 1] in " \t"):
            break
        i += 1
    return depth, quote, None


def _yaml_rest_clear(s):
    return not s.strip() or s.strip().startswith("#")


def yaml_code(text):
    """A YAML file's code view: its lines but whole-line `#` comments (not a directive's) and blank lines outside a
    scalar or flow collection (and between the lines of no plain scalar); None when the reader cannot follow it."""
    keep = _yaml_kept(text)
    return None if keep is None else [ln for k, ln in enumerate(text.split("\n")) if k in keep]


def _yaml_kept(text):
    """The indices of the lines `yaml_code` keeps, or None."""
    if text.startswith("﻿") or re.search("\r(?!\n)|[\x85  ]|(?<!\\$)\\{\\{|\\{%", text):
        return None  # another line ending; a Go or Jinja template (a GitHub `${{ }}` is YAML text)
    lines = text.split("\n")
    keep, pend = set(), []  # pend: the comment and blank lines since the last content line
    mode = None  # ("block", parent indent) | ("quote", q) | ("flow", depth, quote): lines inside a scalar or flow
    plain = opener = None  # the indent a plain scalar's next line passes to continue it; an empty value's indent
    after_directive = False
    for k, line in enumerate(lines):
        line = line[:-1] if line.endswith("\r") else line
        ind = len(line) - len(line.lstrip(" "))
        bare = line.strip()
        if "\t" in line[:len(line) - len(line.lstrip(" \t"))]:
            return None
        if mode and mode[0] == "block":
            if not bare or ind > mode[1]:
                keep.add(k)
                continue
            mode = None
        elif mode:
            keep.add(k)
            if mode[0] == "quote":
                j = _yaml_quote_end(line, 0, mode[1])
                if j is not None and not _yaml_rest_clear(line[j:]):
                    return None
                mode = None if j is not None else mode
            else:
                depth, quote, j = _yaml_flow(line, 0, mode[1], mode[2])
                if j is not None and not _yaml_rest_clear(line[j:]):
                    return None
                mode = None if j is not None else ("flow", depth, quote)
            continue
        if not bare or bare.startswith("#"):
            if bare and (DIRECTIVE_RE.match(bare) or YAML_DIRECTIVE_RE.match(bare) or (k == 0 and bare[1:2] not in ("", " "))):
                after_directive = True
            if after_directive:
                keep.add(k)
            else:
                pend.append(k)
            continue
        after_directive = False
        keep.add(k)
        if plain is not None and ind > plain:  # a plain scalar's next line: the lines between are inside it
            keep.update(pend)
            pend = []
            continue
        pend, plain, was_opener, opener = [], None, opener, None
        if line.startswith(("---", "...")) and line[3:4] in ("", " ", "\t"):
            if not _yaml_rest_clear(line[3:]):
                return None  # a document's own node on its marker line (`--- |`)
            continue
        if line.startswith("%"):
            continue
        pos, dash, key = ind, None, None
        while line.startswith("-", pos) and line[pos + 1:pos + 2] in ("", " "):
            dash, pos = pos, pos + 1
            pos += len(line) - pos - len(line[pos:].lstrip(" "))
        m = re.compile(r"(?:[&!]\S*[ \t]*)*").match(line, pos)
        pos = m.end()
        rest = line[pos:]
        if rest[:1] in ("?", ":") and rest[1:2] in ("", " "):
            return None  # a complex key or an explicit value
        if rest[:1] in "\"'" and rest:
            j = _yaml_quote_end(line, pos + 1, rest[0])
            if j is None:
                mode = ("quote", rest[0])
                continue
            km = re.compile(r"[ \t]*:(?=[ \t]|$)").match(line, j)
            if not km:
                if not _yaml_rest_clear(line[j:]):
                    return None
                continue
            key, pos = pos, km.end()
        elif rest[:1] not in ("[", "{", "") and not _yaml_rest_clear(rest):
            km = re.compile(r":(?=[ \t]|$)|[ \t]#").search(line, pos)
            if km and km.group() == ":":
                key, pos = pos, km.end()
        if key is not None:
            pos = re.compile(r"[ \t]*(?:[&!]\S*[ \t]*)*").match(line, pos).end()
            rest = line[pos:]
        if _yaml_rest_clear(rest):
            if key is None and dash is None:
                return None  # an anchor or tag alone
            opener = key if key is not None else dash
            continue
        parent = key if key is not None else dash if dash is not None else was_opener
        if parent is None or (key is None and dash is None and ind <= parent):
            return None  # a scalar we cannot place
        if rest[0] in "|>":
            if not re.match(r"[|>][-+0-9]*[ \t]*(?:#.*)?$", rest):
                return None
            mode = ("block", min(ind, parent))
        elif rest[0] in "\"'":
            j = _yaml_quote_end(line, pos + 1, rest[0])
            if j is None:
                mode = ("quote", rest[0])
            elif not _yaml_rest_clear(line[j:]):
                return None
        elif rest[0] in "[{":
            depth, quote, j = _yaml_flow(line, pos, 0, None)
            if j is None:
                mode = ("flow", depth, quote)
            elif not _yaml_rest_clear(line[j:]):
                return None
        else:
            plain = parent
    return None if mode and mode[0] != "block" else keep


def _in_code_dir(path):
    return any(part in CODE_DIRS for part in path.split("/")[:-1])


def _runner_keyed(cwd, commit):
    """True unless no tracked JS/TS file at `commit` calls a runner key (RUNNER_KEYS: a call that stores or reads a
    test's title): one `git grep`. True as well when the grep cannot run."""
    rc, _ = _git_read(cwd, "grep", "-q", "-E", "-e", RUNNER_KEYS, commit, "--", *(f":(top,icase)*{x}" for x in JS_EXTS))
    return rc != 1


def _title_named(cwd, commit, literal, full):
    """True unless the title `literal` (quotes included) is named nowhere else at `commit`: its text is in no other
    tracked file (`git grep`, case folded, as a whole word where it starts and ends with one). True as well when the
    grep cannot run."""
    inner = literal[1:-1]
    if not inner.strip() or "\\" in inner:
        return True  # an escape: the text a runner stores is not the literal's
    whole = ["-w"] if re.match(r"\w", inner) and re.search(r"\w$", inner) else []
    rc, out = _git_read(cwd, "grep", "-l", "-z", "--full-name", "-F", "-i", *whole, "-e", inner, commit, "--", ":/")
    if rc not in (0, 1):
        return True
    return any(hit[len(commit) + 1:] != full for hit in out.split("\0") if hit)


def _titles_free(cwd, path, old, new, base, head, keyed):
    """True when each changed title of a test file is free text: no tracked JS/TS file calls a runner key, and
    neither the old nor the new title is named twice in its file or by another tracked file (at the base for the old,
    the head for the new). `keyed` holds each commit's `_runner_keyed`, one grep per commit."""
    rc, prefix = _git_read(cwd, "rev-parse", "--show-prefix")
    if rc != 0 or not base or not head:
        return False
    full, old_text, new_text = prefix.strip() + path, [t[1:-1] for t in old], [t[1:-1] for t in new]
    changed = [(x, y) for x, y in zip(old, new) if x != y]
    if any(old_text.count(x[1:-1]) > 1 or new_text.count(y[1:-1]) > 1 for x, y in changed):
        return False
    for commit, side in ((base, 0), (head, 1)):
        if commit not in keyed:
            keyed[commit] = _runner_keyed(cwd, commit)
        if keyed[commit] or any(_title_named(cwd, commit, pair[side], full) for pair in changed):
            return False
    return True


def classify_file(cwd, path, old_mode, new_mode, old_sha, new_sha, base=None, head=None, keyed=None):
    """(`words` | `code`, why) for one changed file of a raw diff in base..head; `keyed` caches each commit's runner
    key grep across the range's files."""
    if set(old_mode) == {"0"} or set(new_mode) == {"0"}:
        return "code", "added" if set(old_mode) == {"0"} else "deleted"
    if old_mode != new_mode:
        return "code", f"mode {old_mode} -> {new_mode}"
    if any(m.startswith(("120", "160")) for m in (old_mode, new_mode)):
        return "code", "a symlink or submodule"
    a, b = _blob(cwd, old_sha), _blob(cwd, new_sha)
    if a is None or b is None:
        return "code", "not UTF-8"
    low = path.lower()
    if low.endswith(".md"):
        if _in_code_dir(path):
            return "code", "a Markdown file in a test, template or command folder"
        ca, cb = markdown_code(a), markdown_code(b)
        if ca is None or cb is None or ca != cb:
            return "code", "a line outside a paragraph, front matter, a label or a `<` block"
        return "words", "prose"
    if low.endswith(".py"):
        ca, cb = python_code(a), python_code(b)
        if ca is None or cb is None:
            return "code", "does not parse"
        return ("words", "comments, docstrings or blank lines") if ca == cb else ("code", "tokens changed")
    if low.endswith(SHELL_EXTS):
        ca, cb = shell_code(a), shell_code(b)
        if ca is None or cb is None:
            return "code", "an open quote or here-document"
        return ("words", "comment or blank lines") if ca == cb else ("code", "command lines changed")
    if low.endswith(JS_EXTS):
        ca, cb = js_view(a, path), js_view(b, path)
        if ca is None or cb is None:
            return "code", "a template, JSX, / or line the reader cannot follow"
        if ca[0] != cb[0]:
            return "code", "code lines changed"
        if ca[1] != cb[1] and not _titles_free(cwd, path, ca[1], cb[1], base, head, {} if keyed is None else keyed):
            return "code", "a test title named twice or by another file, or a repo whose JS/TS calls a runner key"
        return "words", "comments, test titles or blank lines"
    if low.endswith(YAML_EXTS):
        ca, cb = yaml_code(a), yaml_code(b)
        if ca is None or cb is None:
            return "code", "a scalar or node the reader cannot place"
        return ("words", "comment or blank lines") if ca == cb else ("code", "content lines changed")
    return "code", "no words rule for this file kind"


def diff_kind(base, head, *, cwd=None, pathspec=(".",)):
    """`{kind, code, merges, files}` for base..head under `pathspec`, read from `cwd`: `kind` is `words`, `code` or
    `none` (no file changed and no merge); `code` the code files with why, `merges` the merge commits in the range."""
    rng = head if base == EMPTY_TREE else f"{base}..{head}"
    files, code = [], []
    rc, out = _git_read(cwd, "rev-list", "--merges", rng)
    merges = out.split() if rc == 0 else []
    if rc != 0:
        code.append({"path": "(the range)", "why": "git rev-list failed"})
    rc, raw = _git_read(cwd, "diff", "--raw", "-z", "--no-renames", "--no-abbrev", "--relative", base, head, "--", *pathspec)
    if rc != 0:
        code.append({"path": "(the range)", "why": "git diff failed"})
    else:
        parts, keyed = raw.split("\0"), {}
        for meta, path in zip(parts[0::2], parts[1::2]):
            fields = meta.lstrip(":").split()
            if len(fields) < 5:
                continue
            kind, why = classify_file(cwd, path, *fields[:4], base=base, head=head, keyed=keyed)
            files.append({"path": path, "kind": kind, "why": why})
            if kind == "code":
                code.append({"path": path, "why": why})
    kind = "code" if code or merges else ("words" if files else "none")
    return {"kind": kind, "code": code, "merges": merges, "files": files}


def diff_line(result, prefix="", indent=""):
    """The one `diff=` line `phase scope` prints for a range."""
    if result["kind"] == "none":
        return f"{indent}diff=none (no product file changed)"
    if result["kind"] == "words":
        return f"{indent}diff=words (prose, comments, docstrings, JS/TS test titles and blank lines only: the light check)"
    named = [f"{prefix}{c['path']}" for c in result["code"]]
    merges = [f"merge {m[:8]}" for m in result["merges"]]
    return f"{indent}diff=code (the full check): {', '.join(named + merges)}"
