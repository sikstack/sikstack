#!/usr/bin/env python3
"""Size advice (P153): the read cap (scripts/wf_caps.py READ) reaches past the plugin as advice, never a failure.
Scratch repos made with `sikstack init`; nothing leaves this machine.

- `check`: a durable doc (`docs/current/qa.md`) over the near line prints one warning naming the file, its size, the
  soft cap and the split layout, exit 0; split per the layout (the doc plus `docs/current/qa/01.md`, each at most the
  soft cap) the warning is gone; a part file over near is warned the same way.
- `phase scope <P>`: a changed 50,000 B `src/big.py` (near) and 70,000 B `src/huge.py` (over hard) get one `note: size:`
  line each; a file cut from 52,000 B at the base to 48,000 B at the head is named as trimmed under the near line; a
  300 KB `package-lock.json`, a `linguist-generated` and a `linguist-vendored` file, a `*.min.js`, a `*.map`, a binary
  and a deleted file get none; exit 0; `--json` carries the lines in `notes` and `files` is git's own name-status list;
  on a multi-repo host the line names the repo's path.
- A name git C-quotes (a Korean name, a quote, a backslash, a tab, a newline) gets its line like any other, printed as
  itself when printable, else as git quotes it, a quoted rename read from its base, in a single repo, a multi-repo
  host's repo block and its host block.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 62b, or alone:

    python3 plugins/sikstack/tests/size_advice_test.py [<plugin folder>]
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
from wf_caps import READ  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="sizeadvice-"))
HOME = TMP / "home"
HOME.mkdir()
(HOME / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
ENV = {k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")}
ENV.update(GIT_CONFIG_GLOBAL=str(HOME / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
           CLAUDE_CONFIG_DIR=str(HOME / "claude"), PYTHONDONTWRITEBYTECODE="1")
FAILED = []
# Names git C-quotes without -z, each with the path its size line prints: the name itself when printable, else git's
# quoting of it.
QUOTED = {"한글.py": "src/한글.py", 'q"uote.py': 'src/q"uote.py', "back\\slash.py": "src/back\\slash.py",
          "tab\there.py": '"src/tab\\there.py"', "new\nline.py": '"src/new\\nline.py"'}
OTHER = b"# the rename case's own line, so git pairs the rename with nothing else\n"


def run(cwd, *cmd):
    p = subprocess.run([str(c) for c in cmd], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    return p.returncode, p.stdout + p.stderr


def git(cwd, *args):
    rc, out = run(cwd, "git", *args)
    assert rc == 0, (args, out)
    return out.strip()


def eng(cwd, *args):
    return run(cwd, sys.executable, ENG, *args)


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + ("" if ok else f" -- {detail}"))
    if not ok:
        FAILED.append(name)


def text(n: int, line: bytes = b"# a line of padding for the size advice test\n") -> bytes:
    """Exactly `n` bytes of plain text lines."""
    return (line * (n // len(line) + 1))[: n - 1] + b"\n"


def write(repo, rel, data: bytes):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def commit(repo, msg):
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", msg)
    return git(repo, "rev-parse", "HEAD")


def lines_with(out, start, name):
    return [ln for ln in out.splitlines() if ln.startswith(start) and name in ln]


try:
    # -- check: the durable docs --------------------------------------------------------------------------------------
    ws = TMP / "ws"
    ws.mkdir()
    git(ws, "init", "-q", "-b", "main")
    rc, out = eng(ws, "init")
    assert rc == 0, out
    qa = ws / ".sikstack" / "docs" / "current" / "qa.md"
    head = qa.read_bytes()
    rc, out = eng(ws, "check")
    check("check: a fresh workspace prints no docs warning", rc == 0 and not lines_with(out, "warning:", "docs/current/"), out)
    qa.write_bytes(head + text(50_000))
    size = qa.stat().st_size
    rc, out = eng(ws, "check")
    warned = lines_with(out, "warning:", "docs/current/")
    want = [f"docs/current/qa.md is {size:,} B", f"soft cap {READ.soft:,} B", "docs/current/qa/NN.md", "named in one line at the doc's head"]
    check("check: qa.md over the near line prints exactly one warning naming the file, its size, the soft cap and the layout, exit 0",
          rc == 0 and len(warned) == 1 and all(w in warned[0] for w in want), f"rc={rc} {warned}")
    qa.write_bytes(head + text(READ.soft - len(head)))
    write(ws, ".sikstack/docs/current/qa/01.md", text(READ.soft))
    rc, out = eng(ws, "check")
    check("check: split per the layout (qa.md and qa/01.md, each at most the soft cap), the warning is gone",
          rc == 0 and not lines_with(out, "warning:", "docs/current/") and qa.stat().st_size <= READ.soft, out)
    write(ws, ".sikstack/docs/current/qa/02.md", text(READ.near + 1))
    rc, out = eng(ws, "check")
    warned = lines_with(out, "warning:", "docs/current/")
    check("check: a part file over the near line gets one warning naming it, exit 0",
          rc == 0 and len(warned) == 1 and f"docs/current/qa/02.md is {READ.near + 1:,} B" in warned[0], f"rc={rc} {warned}")
    write(ws, ".sikstack/docs/current/qa/02.md", text(READ.hard + 1))
    rc, out = eng(ws, "check")
    warned = lines_with(out, "warning:", "docs/current/")
    check("check: a doc past the hard cap is still advice: one warning, exit 0",
          rc == 0 and len(warned) == 1 and "over the hard cap" in warned[0], f"rc={rc} {warned}")

    # -- phase scope: a product repo's changed files ------------------------------------------------------------------
    repo = TMP / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write(repo, "README.md", b"# toy\n")
    write(repo, "src/trim.py", text(52_000))
    write(repo, "src/gone.py", text(50_000))
    write(repo, "src/옛.py", text(52_000, OTHER))
    write(repo, ".gitattributes", b"gen/schema.py linguist-generated\nvendor/lib.py linguist-vendored=true\n")
    commit(repo, "chore: base")
    for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy")):
        rc, out = eng(repo, *args)
        assert rc == 0, (args, out)
    write(repo, "src/big.py", text(50_000))
    write(repo, "src/huge.py", text(70_000))
    write(repo, "src/trim.py", text(48_000))
    write(repo, "src/small.py", text(40_000))
    write(repo, "package-lock.json", text(300_000))
    write(repo, "gen/schema.py", text(50_000))
    write(repo, "vendor/lib.py", text(50_000))
    write(repo, "web/app.min.js", text(50_000))
    write(repo, "web/app.js.map", text(50_000))
    write(repo, "assets/blob.bin", b"\0" + text(49_999))
    (repo / "src/gone.py").unlink()
    # Names git C-quotes in its list (a byte above 0x7f, a quote, a backslash, a control character): each still gets
    # its line, printed as the name itself when printable, else as git quotes it; a quoted rename is read from its base.
    for name in QUOTED:
        write(repo, f"src/{name}", text(50_000))
    git(repo, "mv", "src/옛.py", "src/새.py")
    write(repo, "src/새.py", text(48_000, OTHER))
    commit(repo, "feat: the changes")
    rc, out = eng(repo, "phase", "scope", "P1")
    notes = [ln for ln in out.splitlines() if ln.startswith("note: size: ")]
    big, huge, trim = (lines_with(out, "note: size: ", f"src/{n}.py ") for n in ("big", "huge", "trim"))
    for name, shown in QUOTED.items():
        got = lines_with(out, "note: size: ", f"note: size: {shown} is 50,000 B at the head, over the near line")
        check(f"scope: a name git quotes ({shown}) gets its one near line", len(got) == 1, got or out)
    renamed = lines_with(out, "note: size: ", "note: size: src/새.py is 48,000 B at the head, 52,000 B at the base: trimmed")
    check("scope: a quoted rename (src/옛.py, 52,000 B, to src/새.py, 48,000 B) is read from its base: trimmed", len(renamed) == 1, renamed or out)
    check("scope: exit 0 with size notes (advice, never a failure)", rc == 0, out)
    check("scope: src/big.py (50,000 B) gets one near line: split or cut to the soft cap",
          len(big) == 1 and "is 50,000 B at the head, over the near line" in big[0] and f"cut it to the soft cap {READ.soft:,} B" in big[0], big)
    check("scope: src/huge.py (70,000 B) gets one line: over the hard cap",
          len(huge) == 1 and "is 70,000 B at the head, over the hard cap" in huge[0], huge)
    check("scope: src/trim.py cut from 52,000 B to 48,000 B is named as trimmed under the near line, not cut to the soft cap",
          len(trim) == 1 and "52,000 B at the base: trimmed under the near line" in trim[0] and "not cut to the soft cap" in trim[0], trim)
    want_notes = 3 + len(QUOTED) + 1
    check(f"scope: exactly those {want_notes} lines (no lock, generated, vendored, minified, map, binary, deleted or under-near file)",
          len(notes) == want_notes, notes)
    rc, out = eng(repo, "phase", "scope", "P1", "--json")
    data = json.loads(out) if rc == 0 else {}
    jnotes = [n for n in data.get("notes", []) if n.startswith("size: ")]
    check("scope --json: the same lines in notes", rc == 0 and len(jnotes) == want_notes and [f"note: {n}" for n in jnotes] == notes, jnotes)
    raw = git(repo, "diff", "--name-status", "--relative", "-M", data.get("base", "HEAD"), data.get("head", "HEAD"), "--", ".", ":(exclude).sikstack")
    want = []
    for ln in raw.splitlines():
        parts = ln.split("\t")
        want.append({"status": parts[0][:1], "path": parts[2], "from": parts[1]} if parts[0][:1] in "RC" and len(parts) > 2
                    else {"status": parts[0][:1], "path": parts[-1]})
    check("scope --json: files is git's own name-status list, unchanged by the advice", data.get("files") == want,
          f"{data.get('files')} != {want}")

    # a multi-repo host: the line names the repo's path
    host = TMP / "host"
    alpha = host / "alpha"
    alpha.mkdir(parents=True)
    git(alpha, "init", "-q", "-b", "main")
    write(alpha, "a.py", b"x = 1\n")
    commit(alpha, "chore: alpha")
    git(host, "init", "-q", "-b", "main")
    git(host, "commit", "-q", "--allow-empty", "-m", "chore: start the host history")
    for args in (("init",), ("repo", "add", "alpha"), ("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy")):
        rc, out = eng(host, *args)
        assert rc == 0, (args, out)
    write(alpha, "big.py", text(50_000))
    write(alpha, "한글.py", text(50_000))
    commit(alpha, "feat: big")
    write(host, '호스트 "q".py', text(50_000))
    git(host, "add", '호스트 "q".py')
    git(host, "commit", "-qm", "feat: a host file")
    rc, out = eng(host, "phase", "scope", "P1")
    line = lines_with(out, "note: size: ", "big.py")
    check("multi-repo: one line naming alpha/big.py, exit 0", rc == 0 and len(line) == 1 and "note: size: alpha/big.py is 50,000 B" in line[0], out)
    line = lines_with(out, "note: size: ", "note: size: alpha/한글.py is 50,000 B")
    check("multi-repo: a quoted name in a repo's block gets its line (alpha/한글.py)", len(line) == 1, out)
    line = lines_with(out, "note: size: ", 'note: size: 호스트 "q".py is 50,000 B')
    check("multi-repo: a quoted name in the host's block gets its line (호스트 \"q\".py)", len(line) == 1, out)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print(f"size_advice_test: {'FAIL' if FAILED else 'PASS'} ({len(FAILED)} failed)")
sys.exit(1 if FAILED else 0)
