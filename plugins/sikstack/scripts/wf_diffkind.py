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
  comment after code on its line or led by a directive (`word:` or `word key=`), and a shebang or coding line;
- a shell file (`.sh`, `.bash`) is words when only its comment lines (not a directive's) and blank lines differ, read
  outside quotes (`$'...'` with its escapes) and here-documents (a line continued by `\\` is kept);
- anything else is code: another file kind, an added or deleted file, a mode or type change (a symlink, a submodule),
  a file that is not UTF-8 or does not parse, and any range holding a merge commit.

Fail closed: whatever cannot be read is code. Pure: it runs read-only `git` only.
"""
from __future__ import annotations

import ast
import io
import re
import subprocess
import tokenize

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
                and not (t.start[0] <= 2 and (t.string.startswith("#!") or CODING_RE.match(t.string))):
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


def _in_code_dir(path):
    return any(part in CODE_DIRS for part in path.split("/")[:-1])


def classify_file(cwd, path, old_mode, new_mode, old_sha, new_sha):
    """(`words` | `code`, why) for one changed file of a raw diff."""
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
        parts = raw.split("\0")
        for meta, path in zip(parts[0::2], parts[1::2]):
            fields = meta.lstrip(":").split()
            if len(fields) < 5:
                continue
            kind, why = classify_file(cwd, path, *fields[:4])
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
        return f"{indent}diff=words (prose, comments, docstrings and blank lines only: the light check)"
    named = [f"{prefix}{c['path']}" for c in result["code"]]
    merges = [f"merge {m[:8]}" for m in result["merges"]]
    return f"{indent}diff=code (the full check): {', '.join(named + merges)}"
