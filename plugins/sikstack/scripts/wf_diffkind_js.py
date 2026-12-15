"""The JS/TS reader behind `wf_diffkind` (words or code): one pass over a file that follows strings, template
literals, regexes and JSX, and gives the file's code view (its lines but whole-line comments and blank lines, a test
file's plain-string titles replaced) with the titles' text, or None when it cannot follow the file (then it is code).

A `/` after `)`, `}`, `of`, `yield`, `await`, a TS `x!`, in TS an operand across a line break (a type may end there),
or after a `.`, `?.` or `#` (a member's dot or a number's: the pass makes no claim which), right after it or after a
word there whose readings as a name and as a keyword lead apart (`o.new`, `1. in`), may start a regex or divide. When
a regex could close on its line, the pass reads the line both ways to its end; the line is code either way, and the
pass goes on only when both readings end the line in the same state (the same open template, JSX and brace depth).
Otherwise, when either reading cannot finish the line, or when a reading meets a second such `/`, the file is
unreadable, as it is on a `<` in such a place (JSX or a compare). Elsewhere the token before decides by exact
grammar: a `/` after a reserved word that leads an expression starts a regex. Pure: no git, no files.
"""
from __future__ import annotations

import bisect
import copy
import re

JS_EXTS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
JS_SPACE = " \t\n\r\v\f ﻿"
JS_WORD_RE = re.compile(r"[\w$\u0080-￿]")
JS_EXPR_WORDS = {"return", "typeof", "instanceof", "in", "new", "delete", "void", "throw", "case", "do", "else", "extends",
                 "default", "break", "continue", "debugger"}  # reserved: a `/` after one starts a regex (by ASI for the last three)
TEST_CALLS = {"describe", "it", "test", "suite"}
TEST_MODIFIERS = {"only", "skip", "todo", "concurrent", "sequential", "fails"}
RUNNER_KEYS = (r"(^|[^A-Za-z0-9_$])(to|match)[A-Za-z]*(Snapshot|Screenshot)|snapshotPathTemplate|customSnapshot|currentTestName|testInfo"
               r"|\.info\(\)|task\.name|this\.(test|currentTest)([^A-Za-z0-9_]|$)")  # a call that keys or reads a title (ERE)
KEYED_RE = re.compile(r"(?i:snapshot)|" + RUNNER_KEYS)  # in the test file itself, any `snapshot` too
JS_DIRECTIVE_RE = re.compile(r"(?:@[A-Za-z]|eslint|globals?\s|exported\s|jshint|jslint|istanbul\s|[cv]8\s|<reference|<amd-"
                             r"|(?:prettier|biome|deno-lint|deno-fmt|tslint|stylelint|cspell|jscpd)\b|[#@]\s*source(?:Mapping)?URL"
                             r"|\$Flow|flow-|NOSONAR|nosemgrep|renovate:|pragma:|[A-Za-z][\w-]*:[^\s/]"
                             r"|[A-Za-z][\w-]*-(?:disable|enable|ignore)\b)")
JS_ANY_DIRECTIVE_RE = re.compile(r"[#@]__[A-Z]|(?:webpack|turbopack)[A-Za-z]*\s*:|@vite-ignore|\b(?:[cv]8|istanbul) ignore"
                                 r"|eslint-|@ts-|prettier-ignore|biome-ignore")
JSDOC_TAG_RE = re.compile(r"(?:^|[\s*{(/])@[A-Za-z]")
JS_WORDS_RE = re.compile(r"[\w$\u0080-￿]+")
JSX_NAME_RE = re.compile(r"[\w$.:\-\u0080-￿]+")


class _Unreadable(Exception):
    pass


def _js_slash(prev):
    """After token `prev`, does a `/` start a regex (`re`), divide (`div`), or could it be either (`amb`)? A number
    is `e`, an operand; `?` is a token two readings left apart."""
    if prev is None:
        return "re"
    if prev[0] == "?":  # two readings left different tokens (a line above, or a word after a dot)
        return "amb"
    if prev[0] == "e":
        return "div"
    if prev[0] == "w":
        return "re" if prev[1] in JS_EXPR_WORDS else "amb" if prev[1] in ("of", "yield", "await") else "div"
    if prev[1] in ("]", "++", "--"):
        return "div"
    return "amb" if prev[1] in (")", "}", "!?", ".", "#") else "re"


def _js_regex_end(text, i):
    """(close, end) of the regex literal opening at `i` on its line, or None when the line ends first."""
    j, cls, n = i + 1, False, len(text)
    while j < n and text[j] != "\n":
        d = text[j]
        if d == "\\":
            j += 2
            continue
        if d == "[":
            cls = True
        elif d == "]":
            cls = False
        elif d == "/" and not cls:
            end = j + 1
            while end < n and JS_WORD_RE.match(text[end]):
                end += 1
            return j, end
        j += 1
    return None


def _js_title_call(hist):
    """True when the code tokens end `describe(`, `it.only(`, ... (a test function, not a method), the title's place."""
    if len(hist) < 2 or hist[-1] != ("p", "("):
        return False
    k = len(hist) - 2
    while k >= 2 and hist[k][0] == "w" and hist[k][1] in TEST_MODIFIERS and hist[k - 1] == ("p", "."):
        k -= 2
    return hist[k][0] == "w" and hist[k][1] in TEST_CALLS and (k == 0 or hist[k - 1] not in (("p", "."), ("p", "#")))


class _Scan:
    """One pass over a JS/TS file. `free` marks each character inside a comment or a space between code tokens;
    `comments` holds the comment spans (start, end), `titles` the spans of plain-string test titles. Raises
    _Unreadable on anything the pass cannot follow."""

    def __init__(self, text, jsx, ts, titles_on):
        self.text, self.n, self.jsx, self.ts, self.titles_on = text, len(text), jsx, ts, titles_on
        self.free, self.comments, self.titles = bytearray(len(text)), [], []
        self.stack, self.prev, self.hist = [["code", 0]], None, []  # code [depth], tmpl [start, title?, ${?], tag [closing], kids
        self.depth = 0
        i = text.find("\n") if text.startswith("#!") else 0  # a shebang line is code
        self.i = self.n if i < 0 else i

    def title_at(self, start, end):
        text = self.text
        if not re.search("[\n@]", text[start:end]) and re.match(r"\s*[,)]", text[end:end + 200]):  # `@tag`: a --grep's
            self.titles.append((start, end))

    def line_break(self, i):
        """True when a line break sits between the code token before `i` and `i`."""
        j = i - 1
        while j >= 0 and self.free[j]:
            if self.text[j] == "\n":
                return True
            j -= 1
        return False

    def lead(self, i, prev):
        """_js_slash's answer for the `/` or `<` at `i`; in TS, a `div` across a line break is `amb` (a type may end
        there, and the next line start a statement)."""
        kind = _js_slash(prev)
        return "amb" if kind == "div" and self.ts and self.line_break(i) else kind

    def fork(self, i, span):
        """Read the ambiguous `/` at `i` as a regex ending at `span`, then as division, each to its line's end."""
        nl = self.text.find("\n", i)
        nl = self.n if nl < 0 else nl
        if self.depth:
            raise _Unreadable("a second / on one line that may start a regex or divide")
        stack, hist, ncom, ntit = copy.deepcopy(self.stack), list(self.hist), len(self.comments), len(self.titles)
        ends = []
        for start, prev in ((span[1], ("e",)), (i + 1, ("p", "/"))):
            self.stack, self.hist, self.prev, self.i = copy.deepcopy(stack), hist + [("e" if prev[0] == "e" else "p", "/")], prev, start
            del self.comments[ncom:]  # the line holds this `/`, so no comment found on it decides a dropped line
            self.depth += 1
            try:
                self.run(nl)
            finally:
                self.depth -= 1
            if self.i != nl:
                raise _Unreadable("a reading of a / that runs past its line")
            ends.append((self.stack, self.prev, self.hist))
        (sa, pa, ha), (sb, pb, hb) = ends
        if sa != sb:
            raise _Unreadable("a / that may start a regex or divide, its two readings apart at the line's end")
        k = 0
        while k < min(len(ha), len(hb)) and ha[-1 - k] == hb[-1 - k]:
            k += 1
        self.hist = ([("p", ".")] if k < max(len(ha), len(hb)) else []) + hb[len(hb) - k:]  # `.`: no title call reaches past
        self.prev = pb if pa == pb else ("?",)
        del self.titles[ntit:]  # a title read in one reading only stays code

    def run(self, stop):
        text, n, ts = self.text, self.n, self.ts
        while self.i < stop:
            i, stack, prev, hist, free = self.i, self.stack, self.prev, self.hist, self.free
            top, c = stack[-1], text[i]
            if top[0] == "tmpl":
                if c == "\\":
                    i += 2
                elif c == "`":
                    stack.pop()
                    if top[2] and not top[3]:
                        self.title_at(top[1], i + 1)
                    prev, i = ("e",), i + 1
                    hist.append(("e", "`"))
                elif text.startswith("${", i):
                    top[3] = True
                    stack.append(["code", 0])
                    prev, i = None, i + 2
                else:
                    i += 1
                self.i, self.prev = i, prev
                continue
            if top[0] == "kids":  # JSX children: text, `{...}` and elements
                if c == "{":
                    stack.append(["code", 0])
                    prev = None
                elif c == "<":
                    stack.append(["tag", text.startswith("</", i)])
                    i += text.startswith("</", i)
                elif c in "}>":
                    raise _Unreadable("a } or > in JSX text")
                self.i, self.prev = i + 1, prev
                continue
            if top[0] == "tag":
                if c in " \t\r\n":
                    i += 1
                elif c == "{":
                    stack.append(["code", 0])
                    prev, i = None, i + 1
                elif c in "\"'":
                    j = text.find(c, i + 1)
                    if j < 0:
                        raise _Unreadable("an open attribute string")
                    i = j + 1
                elif text.startswith("/>", i):
                    stack.pop()
                    prev, i = ("e",), i + 2
                elif c == ">":
                    stack.pop()
                    if top[1]:
                        if stack[-1][0] != "kids":
                            raise _Unreadable("a closing tag outside children")
                        stack.pop()
                        prev = ("e",)
                    else:
                        stack.append(["kids"])
                    i += 1
                elif c == "=":
                    i += 1
                    while i < n and text[i] in " \t\r\n":
                        i += 1
                    if i >= n or text[i] not in "\"'{":
                        raise _Unreadable("an attribute value that is not a string or {...}")
                elif JS_WORD_RE.match(c) or c in ".:-":
                    m = JSX_NAME_RE.match(text, i)
                    if m.group() == "extends":
                        raise _Unreadable("a type parameter list read as a JSX tag")
                    i = m.end()
                elif text.startswith(("//", "/*"), i):
                    j = text.find("\n", i) if text[i + 1] == "/" else text.find("*/", i)
                    if j < 0:
                        raise _Unreadable("an open comment in a tag")
                    j = j if text[i + 1] == "/" else j + 2
                    self.comments.append((i, j))
                    free[i:j] = b"\x01" * (j - i)
                    i = j
                else:
                    raise _Unreadable(f"{c!r} in a JSX tag")
                self.i, self.prev = i, prev
                continue
            # code
            if c in JS_SPACE:
                free[i] = 1
                self.i = i + 1
                continue
            if text.startswith(("//", "/*"), i):
                j = text.find("\n", i) if text[i + 1] == "/" else text.find("*/", i + 2)
                if j < 0 and text[i + 1] == "*":
                    raise _Unreadable("an open block comment")
                j = n if j < 0 else j if text[i + 1] == "/" else j + 2
                self.comments.append((i, j))
                free[i:j] = b"\x01" * (j - i)
                self.i = j
                continue
            if text.startswith(("<!--", "-->", "#!"), i):
                raise _Unreadable("an HTML-like comment, or a shebang off the first line")
            if c in "\"'":
                title = self.titles_on and _js_title_call(hist)
                j = i + 1
                while j < n and text[j] != c:
                    if text[j] == "\n":
                        raise _Unreadable("a newline in a string")
                    j += 2 if text[j] == "\\" else 1
                if j >= n:
                    raise _Unreadable("an open string")
                if title:
                    self.title_at(i, j + 1)
                self.prev, self.i = ("e",), j + 1
                hist.append(("e", c))
                continue
            if c == "`":
                stack.append(["tmpl", i, self.titles_on and _js_title_call(hist), False])
                self.i = i + 1
                continue
            if c == "/":
                kind = self.lead(i, prev)
                span = _js_regex_end(text, i) if kind != "div" else None
                if kind == "re":
                    if span is None:
                        raise _Unreadable("an open regex")
                    self.prev, self.i = ("e",), span[1]
                    hist.append(("e", "/"))
                    continue
                if span:  # `amb`, and a regex could close on this line
                    self.fork(i, span)
                    continue
                self.prev, self.i = ("p", "/"), i + 1
                hist.append(self.prev)
                continue
            if c == "<" and self.jsx and i + 1 < n and (JS_WORD_RE.match(text[i + 1]) or text[i + 1] == ">"):
                kind = self.lead(i, prev)
                if kind == "amb":
                    raise _Unreadable("a < that may open JSX or compare")
                if kind == "re":
                    stack.append(["tag", False])
                    self.i = i + 1
                    continue
            if c == "{":
                top[1] += 1
            elif c == "}":
                if top[1] == 0:
                    stack.pop()
                    if not stack:
                        raise _Unreadable("an unbalanced }")
                    self.prev, self.i = ("e",), i + 1
                    continue
                top[1] -= 1
            if JS_WORD_RE.match(c):
                m = JS_WORDS_RE.match(text, i)
                w = m.group()
                if w[0].isdigit():
                    prev = ("e",)
                elif prev in (("p", "."), ("p", "#")):  # a name, or after a number's `.` a keyword: both readings
                    prev = ("e",) if _js_slash(("w", w)) == "div" else ("?",)
                elif prev in (("w", "break"), ("w", "continue")) and w not in JS_EXPR_WORDS:
                    prev = ("?",)  # a label (then a `/` on the next line starts a regex), or the next line's operand
                else:
                    prev = ("w", w)
                hist.append(("w", w))
                i = m.end()
            else:
                p = next((p for p in ("...", "=>", "&&", "||", "??", "++", "--") if text.startswith(p, i)), c)
                hist.append(("p", p))
                if ts and p == "!" and _js_slash(prev) != "re" and not self.line_break(i):  # TS's postfix `x!`
                    p = "!?" if _js_slash(prev) == "amb" else "e"
                prev = ("e",) if p == "e" else ("p", p)
                i += 1 if p in ("!?", "e") else len(p)
            del hist[:-16]
            self.i, self.prev = i, prev


def _js_scan(text, jsx, ts, titles_on):
    """(free, comments, titles) of one pass over the whole file; raises _Unreadable."""
    scan = _Scan(text, jsx, ts, titles_on)
    scan.run(scan.n)
    if scan.stack != [["code", 0]]:
        raise _Unreadable("a context left open at the end")
    return scan.free, scan.comments, scan.titles


def _js_kept_comment_lines(text, comments, starts):
    """The lines holding a directive comment: one of JS_DIRECTIVE_RE's, a `/*!` comment, and from a block comment's
    first JSDoc `@tag` line to its end."""
    kept = set()
    for s, e in comments:
        first = bisect.bisect_right(starts, s) - 1
        body = text[s:e]
        lead = re.sub(r"^[/*\s]+", "", body)
        if body.startswith("/*!") or JS_DIRECTIVE_RE.match(lead) or JS_ANY_DIRECTIVE_RE.search(body):
            kept.update(range(first, first + body.count("\n") + 1))
            continue
        for k, ln in enumerate(body.split("\n")):
            if JSDOC_TAG_RE.search(ln):
                kept.update(range(first + k, first + body.count("\n") + 1))
                break
    return kept


def _js_dropped(text, path):
    """(the indices of the lines left out, the title spans), or None when the reader cannot follow the file."""
    low = path.lower()
    if re.search("\r(?!\n)|[  ]", text) or re.search(r"\b[cv]8 ignore next \d", text):
        return None  # another line ending; a comment counting the lines below it
    titles_on = bool(re.search(r"(?:^|/)__tests__/|\.(?:test|spec)\.[^/]*$", low)) and not KEYED_RE.search(text)
    try:
        free, comments, titles = _js_scan(text, not low.endswith((".ts", ".mts", ".cts")),
                                          low.endswith((".ts", ".tsx", ".mts", ".cts")), titles_on)
    except _Unreadable:
        return None
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    kept = _js_kept_comment_lines(text, comments, starts)
    dropped, after_directive = set(), False
    for k, start in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(text)
        if all(free[start:end]) and k not in kept and not after_directive:
            dropped.add(k)
            continue
        after_directive = all(free[start:end]) and (k in kept or after_directive)
    return dropped, sorted(titles)


def js_view(text, path):
    """(code view, titles): the file's lines but whole-line comments (not a directive's) and blank lines between code
    tokens, each plain-string test title replaced; and the titles' literals in order. None when unreadable."""
    found = _js_dropped(text, path)
    if found is None:
        return None
    literals = [text[s:e] for s, e in found[1]]
    for s, e in reversed(found[1]):
        text = text[:s] + '"\0"' + text[e:]
    return [ln for k, ln in enumerate(text.split("\n")) if k not in found[0]], literals
