"""The pass record's [review] table, below wf_record: config.toml's surfaces (the paths whose change needs a
review) read with a small TOML reader. Stdlib only: no engine module."""
from __future__ import annotations

import fnmatch
import re


# The default user-surface globs (P125 breakdown (a): every engine-only PR of the last 12 scored 0, every web PR > 0).
# `[review] surfaces` in config.toml replaces SURFACES (`surfaces = []`: the product has no browser surface);
# `[review] not_surfaces` adds to NOT_SURFACES. A pattern matches the repo-relative path or the host-relative one.
SURFACES = ("*.tsx", "*.jsx", "*.vue", "*.svelte", "*.astro", "*.html", "*.htm", "*.css", "*.scss", "*.sass", "*.less",
            "*.erb", "*.hbs", "*.html.j2", "*.html.jinja*", "*.ejs", "*.twig", "*.liquid", "*.mdx")
NOT_SURFACES = ("*.test.*", "*.spec.*", "*/__tests__/*", "tests/*", "*/tests/*", "test/*", "*/test/*", "e2e/*", "*/e2e/*",
                "*.stories.*", "*/fixtures/*", "fixtures/*", "*/design/*", "design/*")
TOML_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}


# ---------------------------------------------------------------------------------------------------- the config


REVIEW_HEADER_RE = re.compile(r"[ \t]*\[[ \t]*review[ \t]*\][ \t]*(#.*)?")
TABLE_HEADER_RE = re.compile(r"[ \t]*\[\[?[ \t]*[A-Za-z0-9_.\"' -]+\]\]?[ \t]*(#.*)?")


def read_review_config(text: str, use_tomllib: bool = True) -> dict:
    """config.toml's [review] table: {surfaces: list | None, not_surfaces: list}, each key a TOML array of strings
    (basic or literal, on one line or several, comments and a trailing comma allowed). Read by `tomllib` (Python 3.11+),
    else by `_toml_review` (the same subset). Raises ValueError on a value it cannot read. Lines split on TOML's
    newlines only (LF or CRLF): in `text`, a lone CR stays for both readers to refuse, and U+2028 or U+0085 stays in its
    string. The caller (`wf_pr_record._pass_record_config`) reads config.toml with universal newlines, which turn a
    lone CR into LF first, so the engine never refuses one; only a caller passing raw text does."""
    out = {"surfaces": None, "not_surfaces": []}
    lines = re.split(r"\r?\n", text or "")
    start = next((i for i, ln in enumerate(lines) if REVIEW_HEADER_RE.fullmatch(ln)), None)
    if start is None:
        return out
    end = next((j for j in range(start + 1, len(lines)) if TABLE_HEADER_RE.fullmatch(lines[j])), len(lines))
    body = "\n".join(lines[start + 1:end]) + "\n"
    try:
        import tomllib  # noqa: PLC0415 - Python 3.11+
    except ImportError:
        tomllib = None
    if tomllib is not None and use_tomllib:
        try:
            table = tomllib.loads(body)
        except tomllib.TOMLDecodeError as exc:
            raise ValueError(f"[review]: not valid TOML ({exc})") from None
    else:
        table = _toml_review(body)
    for key, value in table.items():
        if key not in ("surfaces", "not_surfaces"):
            raise ValueError(f"[review]: unknown key {key!r} (surfaces, not_surfaces)")
        if not (isinstance(value, list) and all(isinstance(g, str) for g in value)):
            raise ValueError(f"[review] {key}: expected a list of globs (TOML strings), got {value!r}")
        out[key] = value
    return out


def _toml_review(body: str) -> dict:
    """The [review] table's body (read_review_config's lines, joined by LF) read as TOML `key = [strings]` lines without
    tomllib, as TOML 1.0 reads them: bare or quoted keys; arrays over several lines; basic strings ("...", TOML
    escapes), literal strings ('...') and their multi-line forms (\"\"\"...\"\"\", '''...'''); `#` comments anywhere
    outside a string; a trailing comma. Anything else (a control character, CR included, or an unknown escape) raises
    ValueError. Test 53 runs it with no tomllib."""
    out, i, n = {}, 0, len(body)

    def bad_char(c) -> bool:  # TOML: no control character but tab in a string or a comment
        return (c < " " and c != "\t") or c == "\x7f"

    def skip(ws_only=False):
        nonlocal i
        while i < n:
            if body[i] in " \t":
                i += 1
            elif not ws_only and body[i] == "\n":
                i += 1
            elif body[i] == "#":
                while i < n and body[i] != "\n":
                    if bad_char(body[i]):
                        raise ValueError(f"[review]: a control character {body[i]!r} in a comment")
                    i += 1
            else:
                return

    def string(key=False):
        nonlocal i
        q, start = body[i], i
        multi = body.startswith(q * 3, i)
        if multi and key:
            raise ValueError("[review]: a multi-line string is not a key")
        j = i + (3 if multi else 1)
        if multi:  # a newline right after the opening delimiter is trimmed
            j += 1 if body.startswith("\n", j) else 0
        chars = []
        while True:
            if j >= n:
                raise ValueError(f"[review]: an unterminated string at {body[start:j][:40]!r}")
            c = body[j]
            if multi and body.startswith(q * 3, j):
                k = j + 3
                while k < n and k < j + 5 and body[k] == q:  # up to two more quotes end the string's own text
                    k += 1
                chars.append(q * (k - j - 3))
                i = k
                return "".join(chars)
            if not multi and c == q:
                i = j + 1
                return "".join(chars)
            if c == "\n":
                if not multi:
                    raise ValueError(f"[review]: an unterminated string at {body[start:j][:40]!r}")
                chars.append(c)
                j += 1
            elif c == "\\" and q == '"':
                esc = body[j + 1:j + 2]
                k = j + 1
                while multi and k < n and body[k] in " \t":
                    k += 1
                if multi and body.startswith("\n", k):  # a line-ending backslash
                    while k < n and body[k] in " \t\n":
                        k += 1
                    j = k
                elif esc in TOML_ESCAPES:
                    chars.append(TOML_ESCAPES[esc])
                    j += 2
                elif esc in ("u", "U"):
                    width = 4 if esc == "u" else 8
                    digits = body[j + 2:j + 2 + width]
                    cp = int(digits, 16) if re.fullmatch(r"[0-9A-Fa-f]{%d}" % width, digits) else -1
                    if cp < 0 or 0xD800 <= cp <= 0xDFFF or cp > 0x10FFFF:
                        raise ValueError(f"[review]: cannot read the escape \\{esc}{digits!s} in {body[start:j + 2 + width][:40]!r}")
                    chars.append(chr(cp))
                    j += 2 + width
                else:
                    raise ValueError(f"[review]: cannot read the escape \\{esc} in {body[start:j + 2][:40]!r}")
            elif bad_char(c):
                raise ValueError(f"[review]: a control character {c!r} in the string {body[start:j][:40]!r}")
            else:
                chars.append(c)
                j += 1

    while True:
        skip()
        if i >= n:
            return out
        if body[i] in "\"'":
            key = string(key=True)
        else:
            m = re.compile(r"[A-Za-z0-9_-]+").match(body, i)
            if not m:
                raise ValueError(f"[review]: cannot read {body[i:].split(chr(10))[0]!r}")
            key, i = m.group(0), m.end()
        skip(ws_only=True)
        if i >= n or body[i] != "=":
            raise ValueError(f"[review] {key}: expected `{key} = [...]`")
        i += 1
        skip(ws_only=True)
        if i >= n or body[i] != "[":
            rest = body[i:].split("\n")[0]
            raise ValueError(f"[review] {key}: expected a list of globs (TOML strings), got {rest!r}")
        i += 1
        items = []
        while True:
            skip()
            if i >= n:
                raise ValueError(f"[review] {key}: the list has no closing ]")
            if body[i] == "]":
                i += 1
                break
            if body[i] not in "\"'":
                raise ValueError(f"[review] {key}: expected a list of globs (TOML strings), got {body[i:].split(chr(10))[0]!r}")
            items.append(string())
            skip()
            if i < n and body[i] == ",":
                i += 1
            elif i < n and body[i] != "]":
                raise ValueError(f"[review] {key}: expected , or ] after {items[-1]!r}")
        if key in out:
            raise ValueError(f"[review]: {key} is set twice")
        out[key] = items
        skip(ws_only=True)
        if i < n and body[i] != "\n":
            raise ValueError(f"[review] {key}: unexpected text after the list: {body[i:].split(chr(10))[0]!r}")


def is_surface(paths, config: dict) -> bool:
    """True when any of `paths` (one file's repo-relative and host-relative forms) is a user surface."""
    globs = SURFACES if config.get("surfaces") is None else tuple(config["surfaces"])
    nots = NOT_SURFACES + tuple(config.get("not_surfaces") or ())
    return (any(fnmatch.fnmatch(p, g) for p in paths for g in globs)
            and not any(fnmatch.fnmatch(p, g) for p in paths for g in nots))
