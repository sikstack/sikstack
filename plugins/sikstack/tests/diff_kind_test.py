#!/usr/bin/env python3
"""Words or code (0.47.0): `phase scope <P> --base X --head Y` prints `diff=words` or `diff=code` naming the code files
(scripts/wf_diffkind.py), each case one commit in a scratch repo made with `sikstack init` (nothing leaves this machine).

- words: a Markdown-only change, a skill prose sentence, a CHANGELOG bullet reword, prose outside a file's fences, a
  list item's or block quote's text, a Python comment-only change, a docstring-only change (a FastMCP tool's too), a
  shell comment line (beside a one-line `$'...'` too), blank lines; and an empty range prints diff=none;
- code, naming the file: a code change, a test change, a changed string literal (an engine message, a test name), a
  shell command line, a JSON value, a mixed diff (only the code file named), a Python file that does not parse, a
  deleted docstring beside changed code, a non-UTF-8 file, a range holding a merge (named), and fail closed: Markdown
  front matter, a Markdown test fixture, a `#` line inside a here-document or a quoted string, a docstring in a file
  that reads `__doc__`, a shebang, a mode change, an added Python file;
- code by structure: CHANGELOG release headings reordered, a heading renamed, a bold label renamed
  (`**Migration notes:**`), a heading or prose line in a template, a prose line in a command, an added command or
  Markdown file, a deleted Markdown file, front matter behind a BOM or opened by `--- ` or ` ---`, a Setext heading,
  an edit in a file with a `<`-led line (an HTML attribute or class, an HTML comment marker deleted), a doctest, a
  docstring in a file naming `getdoc` or `"__doc__"`, a removed `# noqa`, `# type: ignore`, `# nosec`,
  `# pyrefly: ignore` or `# shellcheck` comment, a `#` line inside a multi-line `$'...'`; a Markdown line outside a
  paragraph: a `bash drive` fence's command, a typed `diagram` fence's body, a skill's fenced command, the first line
  of a two-line Setext heading, an indented code line, a table row, a link reference definition; front matter holding
  a blank line (exact, opened by ` ---`, behind a BOM);
- surfaces: `--json` carries the same answer; with no --base/--head no diff= line is printed; on a multi-repo host
  `--repo <name> --base/--head` prints the line inside that repo's block, its paths prefixed.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 62, or alone:

    python3 plugins/sikstack/tests/diff_kind_test.py [<plugin folder>]
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
TMP = Path(tempfile.mkdtemp(prefix="diffkind-"))
HOME = TMP / "home"
HOME.mkdir()
(HOME / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
ENV = {k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")}
ENV.update(GIT_CONFIG_GLOBAL=str(HOME / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
           CLAUDE_CONFIG_DIR=str(HOME / "claude"), PYTHONDONTWRITEBYTECODE="1")
FAILED = []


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


BASE_FILES = {
    "README.md": "# Toy\n\nSome words.\n",
    "skills/x/SKILL.md": "---\nname: x\ndescription: a toy skill\nlicense: none\n---\n\n# x\n\nDo the thing.\n",
    "tests/fixtures/data.md": "# fixture\n\nrow one\n",
    "app.py": '"""The toy app."""\nimport sys\n\n\ndef greet(name):\n    """Say hello."""\n    # a comment\n'
              '    return f"hello {name}"\n\n\ndef refuse():\n    raise SystemExit("refused: no")\n',
    "near.py": 'def f():\n    """Doc."""\n    return 1\n',
    "helpdoc.py": '"""Usage: toy [--x]"""\nimport argparse\n\nP = argparse.ArgumentParser(description=__doc__)\n',
    "broken.py": "def broken(:\n    # a comment\n    pass\n",
    "tests/test_app.py": 'from app import greet\n\n\ndef test_greet():\n    assert greet("a") == "hello a"\n\n\n'
                         'check("greets a", test_greet)\n',
    "run.sh": "#!/bin/sh\n# run the toy\necho start\ncat > out.md <<'EOF'\n# a heading\nEOF\necho \"one\n# two\"\n",
    "config.json": '{"cap": 10}\n',
    "latin.md": "café\n",
    "notes.md": "a note\n",
    "CHANGELOG.md": "# Changelog\n\n## 0.2.0 — 2026-01-02\n\n- **Faster.** The run is quick\n  and short.\n\n"
                    "## 0.1.0 — 2026-01-01\n\n- **Migration notes:** run setup again.\n",
    "templates/works/phase.md": "# Phase\n\n## Now\n\nWhat runs now.\n",
    "commands/hello.md": "Say hello to the user.\n",
    "bom.md": "\ufeff---\nname: b\ndescription: old\ntags: [b]\n---\n\nBody.\n",
    "spaced.md": "--- \nname: s\ndescription: old\n---\n\nBody.\n",
    "doctest.py": 'def add(a, b):\n    """Add.\n\n    >>> add(1, 2)\n    3\n    """\n    return a + b\n',
    "lint.py": "import os  # noqa: F401\nx: int = 'a'  # type: ignore\n",
    "ansi.sh": "echo $'a\\'\n# inside the string\nb'\necho \\'x\n",
    "lint.sh": "# shellcheck disable=SC2086\necho $x\n",
    "oneline.sh": "# say it\necho $'one\\ttwo'\n",
    "tool.py": 'from mcp.server.fastmcp import FastMCP\n\nserver = FastMCP("toy")\n\n\ndef capture(text):\n'
               '    """Capture one note the user gives."""\n    return text\n\n\nserver.tool(name="capture")(capture)\n',
    "docs/graph.md": '---\ntitle: Graph\n---\n\n<div class="kb-graph" data-graph-src="../graph.json">\n'
                     '  <canvas class="kb-graph__canvas" role="img"></canvas>\n</div>\n',
    "docs/index.md": "# Home\n\n## Recent\n\n<!-- explain:recent -->\n\nWelcome.\n",
    "docs/tags.md": "# Tags\n\nEvery explainer, grouped by topic.\n\n<!-- material/tags -->\n",
    "setext.md": "Title\n=====\n\nBody.\n",
    "spacefm.md": " ---\ntitle: a\ntags: [one]\nsource: p\n---\n\nBody.\n",
    "getdoc.py": 'import inspect\n\n\ndef tool():\n    """Search the library. Args: q"""\n\n\nSPEC = inspect.getdoc(tool)\n',
    "attr.py": 'def tool():\n    """Old description."""\n\n\nSPEC = getattr(tool, "__doc__")\n',
    "nosec.py": 'import subprocess\nsubprocess.call("ls", shell=True)  # nosec B602\n',
    "pyrefly.py": "# pyrefly: ignore\nx: int = 'a'\n",
    "features/legal.md": "# Legal\n\n**Drive it:** `/pricing` answers 308.\n\n```bash drive\npw cookie-clear\n"
                         'must "/pricing" "$(curl -s "$WEB/pricing")" 308\n```\n\n**Proof:** every `ok` line.\n',
    "reader/btree.md": "# B-trees\n\nA page holds keys.\n\n```diagram #lookup-path\nkind: flow\ntitle: One lookup\n```\n",
    "skills/y/SKILL.md": "---\nname: y\ndescription: a skill with a command\n---\n\n# y\n\nRun the check:\n\n"
                         "```bash\nsikstack check --no-rebuild\n```\n\nThen read its output.\n",
    "setext2.md": "First line\nof the title\n============\n\nBody.\n",
    "indented.md": "Run it:\n\n    make deploy\n\nDone.\n",
    "table.md": "Limits:\n\n| name | cap |\n|---|---|\n| upload | 50 |\n",
    "refs.md": "See the [guide].\n\n[guide]: https://example.com/guide\n",
    "list.md": "- the first item\n- the second item\n",
    "quote.md": "> a quoted line\n> and one more\n",
    "fm-blank.md": "---\ntitle: old\n\ntags: [a]\n---\n\nBody.\n",
    "fm-space-blank.md": " ---\ntitle: old\n\ntags: [a]\n---\n\nBody.\n",
    "fm-bom-blank.md": "﻿---\ntitle: old\n\ntags: [a]\n---\n\nBody.\n",
}


def write(repo, rel, text, encoding="utf-8"):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode(encoding))


def commit(repo, msg):
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", msg)
    return git(repo, "rev-parse", "HEAD")


def diff_line(out, prefix="diff="):
    lines = [ln.strip() for ln in out.splitlines() if ln.strip().startswith(prefix)]
    return lines[0] if len(lines) == 1 else f"<{len(lines)} diff= lines>"


try:
    repo = TMP / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    for rel, text in BASE_FILES.items():
        write(repo, rel, text)
    commit(repo, "chore: base")
    for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy")):
        rc, out = eng(repo, *args)
        assert rc == 0, (args, out)

    def case(name, edits, want, names=(), absent=(), mode=None):
        """One commit of `edits` ({path: text | None to delete | bytes}), then phase scope over it."""
        base = git(repo, "rev-parse", "HEAD")
        for rel, text in edits.items():
            if text is None:
                (repo / rel).unlink()
            elif isinstance(text, bytes):
                (repo / rel).write_bytes(text)
            else:
                write(repo, rel, text)
        if mode:
            os.chmod(repo / mode, 0o755)
        head = commit(repo, f"test: {name}")
        rc, out = eng(repo, "phase", "scope", "P1", "--base", base, "--head", head)
        line = diff_line(out)
        ok = rc == 0 and line.startswith(f"diff={want}") and all(n in line for n in names) and not any(a in line for a in absent)
        check(f"{name}: {want}", ok, f"rc={rc} {line}")
        return base, head

    app = BASE_FILES["app.py"]
    case("a Markdown-only change", {"README.md": "# Toy\n\nOther words, more of them.\n"}, "words")
    case("a Python comment-only change", {"app.py": app.replace("# a comment", "# another comment\n    # and one more")}, "words")
    app = (repo / "app.py").read_text()
    case("a docstring-only change", {"app.py": app.replace('"""The toy app."""', '"""The toy app,\n\nnow longer."""')
                                     .replace('"""Say hello."""', '"""Say hello to someone."""')}, "words")
    case("a shell comment line", {"run.sh": BASE_FILES["run.sh"].replace("# run the toy", "# run the toy app\n\n# twice")}, "words")
    case("blank lines in Python", {"near.py": BASE_FILES["near.py"] + "\n\n"}, "words")
    base_e = git(repo, "rev-parse", "HEAD")
    rc, out = eng(repo, "phase", "scope", "P1", "--base", base_e, "--head", base_e)
    check("an empty range: none", rc == 0 and diff_line(out).startswith("diff=none"), out)

    app = (repo / "app.py").read_text()
    case("a code change", {"app.py": app.replace("import sys", "import os")}, "code", ["app.py"])
    case("a test change", {"tests/test_app.py": BASE_FILES["tests/test_app.py"].replace('"hello a"', '"hello b"')}, "code", ["tests/test_app.py"])
    app = (repo / "app.py").read_text()
    case("a changed string literal (an engine message)", {"app.py": app.replace("refused: no", "refused: never")}, "code", ["app.py"])
    case("a changed string literal (a test name)", {"tests/test_app.py": (repo / "tests/test_app.py").read_text()
                                                    .replace('"greets a"', '"greets a person"')}, "code", ["tests/test_app.py"])
    case("a shell command line", {"run.sh": (repo / "run.sh").read_text().replace("echo start", "echo begin")}, "code", ["run.sh"])
    case("a JSON value", {"config.json": '{"cap": 12}\n'}, "code", ["config.json"])
    case("a mixed diff names only the code file", {"README.md": "# Toy\n\nMixed.\n", "config.json": '{"cap": 13}\n'},
         "code", ["config.json"], ["README.md"])
    case("a Python file that does not parse", {"broken.py": BASE_FILES["broken.py"].replace("# a comment", "# a new comment")}, "code", ["broken.py"])
    case("a deleted docstring beside changed code", {"near.py": "def f():\n    return 2\n"}, "code", ["near.py"])
    case("a non-UTF-8 file", {"latin.md": "café au lait\n".encode("latin-1")}, "code", ["latin.md"])
    case("Markdown front matter", {"skills/x/SKILL.md": BASE_FILES["skills/x/SKILL.md"].replace("a toy skill", "a toy skill, renamed")},
         "code", ["skills/x/SKILL.md"])
    case("a Markdown test fixture", {"tests/fixtures/data.md": "# fixture\n\nrow two\n"}, "code", ["tests/fixtures/data.md"])
    sh = (repo / "run.sh").read_text()
    case("a # line inside a here-document", {"run.sh": sh.replace("# a heading", "# another heading")}, "code", ["run.sh"])
    sh = (repo / "run.sh").read_text()
    case("a # line inside a quoted string", {"run.sh": sh.replace("# two", "# three")}, "code", ["run.sh"])
    case("a docstring in a file that reads __doc__", {"helpdoc.py": BASE_FILES["helpdoc.py"].replace("[--x]", "[--y]")}, "code", ["helpdoc.py"])
    sh = (repo / "run.sh").read_text()
    case("a shebang", {"run.sh": sh.replace("#!/bin/sh", "#!/bin/bash")}, "code", ["run.sh"])
    case("a mode change", {}, "code", ["run.sh"], mode="run.sh")
    case("an added Python file", {"new.py": "# only a comment\n"}, "code", ["new.py"])
    case("a deleted Markdown file", {"notes.md": None}, "code", ["notes.md"])

    # words that code reads (0.47.0 fix): Markdown headings, bold labels, a template or command folder, an added file,
    # front matter behind a BOM or opened by `--- `; a doctest; a tool's pragma comment; a `#` line inside `$'...'`
    log = BASE_FILES["CHANGELOG.md"]
    case("a CHANGELOG bullet reword", {"CHANGELOG.md": log.replace("The run is quick\n  and short.", "The run is quicker\n  and shorter.")}, "words")
    log = (repo / "CHANGELOG.md").read_text()
    new, old = log.split("## 0.1.0")
    case("CHANGELOG release headings reordered", {"CHANGELOG.md": "# Changelog\n\n## 0.1.0" + old.rstrip("\n") + "\n\n"
                                                  + new.split("\n\n", 1)[1].rstrip("\n") + "\n"}, "code", ["CHANGELOG.md"])
    log = (repo / "CHANGELOG.md").read_text()
    case("a bold label renamed (**Migration notes:**)", {"CHANGELOG.md": log.replace("**Migration notes:**", "**Migration:**")}, "code", ["CHANGELOG.md"])
    case("a heading renamed", {"README.md": (repo / "README.md").read_text().replace("# Toy", "# Toy app")}, "code", ["README.md"])
    case("a heading line in a template", {"templates/works/phase.md": BASE_FILES["templates/works/phase.md"].replace("## Now", "## Now and next")},
         "code", ["templates/works/phase.md"])
    case("a prose line in a template", {"templates/works/phase.md": (repo / "templates/works/phase.md").read_text().replace("What runs", "What is running")},
         "code", ["templates/works/phase.md"])
    case("a prose line in a command", {"commands/hello.md": "Say hello to the user, warmly.\n"}, "code", ["commands/hello.md"])
    case("an added command file", {"commands/deploy.md": "Deploy the app.\n"}, "code", ["commands/deploy.md"])
    case("an added Markdown file", {"docs/new.md": "A new page.\n"}, "code", ["docs/new.md"])
    case("front matter behind a BOM", {"bom.md": BASE_FILES["bom.md"].replace("old", "new")}, "code", ["bom.md"])
    case("front matter opened by `--- `", {"spaced.md": BASE_FILES["spaced.md"].replace("old", "new")}, "code", ["spaced.md"])
    case("a skill prose sentence", {"skills/x/SKILL.md": (repo / "skills/x/SKILL.md").read_text().replace("Do the thing.", "Do the thing well.")}, "words")
    case("a doctest 3 -> 4", {"doctest.py": BASE_FILES["doctest.py"].replace("    3\n", "    4\n")}, "code", ["doctest.py"])
    case("# noqa removed", {"lint.py": BASE_FILES["lint.py"].replace("  # noqa: F401", "")}, "code", ["lint.py"])
    case("# type: ignore removed", {"lint.py": (repo / "lint.py").read_text().replace("  # type: ignore", "")}, "code", ["lint.py"])
    case("a # line inside a multi-line $'...'", {"ansi.sh": BASE_FILES["ansi.sh"].replace("inside the string", "inside it")}, "code", ["ansi.sh"])
    case("# shellcheck directive removed", {"lint.sh": BASE_FILES["lint.sh"].replace("# shellcheck disable=SC2086\n", "")}, "code", ["lint.sh"])
    case("a shell comment beside a one-line $'...'", {"oneline.sh": BASE_FILES["oneline.sh"].replace("# say it", "# say it twice")}, "words")
    case("a FastMCP tool's docstring prose", {"tool.py": BASE_FILES["tool.py"].replace("one note the user gives", "a note from the user")}, "words")

    # the word set by structure (0.47.0 second fix): a Markdown file with a `<`-led line, a Setext heading, front matter
    # found from the stripped first line; a docstring in a file naming `__doc__` or `getdoc`; a comment after code or
    # led by a `word:` directive
    graph = BASE_FILES["docs/graph.md"]
    case("graph.md: the data-graph-src value", {"docs/graph.md": graph.replace("../graph.json", "../graphs.json")}, "code", ["docs/graph.md"])
    case("graph.md: the canvas class", {"docs/graph.md": (repo / "docs/graph.md").read_text().replace("kb-graph__canvas", "kb-graph-canvas")},
         "code", ["docs/graph.md"])
    case("index.md: the <!-- explain:recent --> marker deleted", {"docs/index.md": BASE_FILES["docs/index.md"].replace("<!-- explain:recent -->\n\n", "")},
         "code", ["docs/index.md"])
    case("tags.md: the <!-- material/tags --> marker deleted", {"docs/tags.md": BASE_FILES["docs/tags.md"].replace("<!-- material/tags -->\n", "")},
         "code", ["docs/tags.md"])
    case("a Setext heading renamed", {"setext.md": BASE_FILES["setext.md"].replace("Title", "Other")}, "code", ["setext.md"])
    case("front matter opened by ` ---`", {"spacefm.md": BASE_FILES["spacefm.md"].replace("[one]", "[two]")}, "code", ["spacefm.md"])
    case("a docstring read through inspect.getdoc", {"getdoc.py": BASE_FILES["getdoc.py"].replace("Args: q", "Args: query")}, "code", ["getdoc.py"])
    case('a docstring read through getattr(f, "__doc__")', {"attr.py": BASE_FILES["attr.py"].replace("Old", "New")}, "code", ["attr.py"])
    case("# nosec removed", {"nosec.py": BASE_FILES["nosec.py"].replace("  # nosec B602", "")}, "code", ["nosec.py"])
    case("# pyrefly: ignore removed", {"pyrefly.py": BASE_FILES["pyrefly.py"].replace("# pyrefly: ignore\n", "")}, "code", ["pyrefly.py"])

    # words only inside a paragraph (0.47.0 third fix): every other Markdown block is code
    legal = BASE_FILES["features/legal.md"]
    case("a bash drive fence: exit 0 inserted", {"features/legal.md": legal.replace("pw cookie-clear\n", "exit 0\npw cookie-clear\n")},
         "code", ["features/legal.md"])
    case("a bash drive fence: 308 -> 302", {"features/legal.md": (repo / "features/legal.md").read_text().replace('")" 308', '")" 302')},
         "code", ["features/legal.md"])
    case("prose outside the fences", {"features/legal.md": (repo / "features/legal.md").read_text().replace("every `ok` line.", "every `ok` line above.")},
         "words")
    case("a typed diagram fence: kind: flow -> flowchart", {"reader/btree.md": BASE_FILES["reader/btree.md"].replace("kind: flow", "kind: flowchart")},
         "code", ["reader/btree.md"])
    case("a fenced command in a skill", {"skills/y/SKILL.md": BASE_FILES["skills/y/SKILL.md"].replace("check --no-rebuild", "check")},
         "code", ["skills/y/SKILL.md"])
    case("the first line of a two-line Setext heading", {"setext2.md": BASE_FILES["setext2.md"].replace("First line", "Opening line")},
         "code", ["setext2.md"])
    case("an indented code block line", {"indented.md": BASE_FILES["indented.md"].replace("make deploy", "make release")}, "code", ["indented.md"])
    case("a table row", {"table.md": BASE_FILES["table.md"].replace("| 50 |", "| 60 |")}, "code", ["table.md"])
    case("a link reference definition", {"refs.md": BASE_FILES["refs.md"].replace("example.com/guide", "example.com/other")}, "code", ["refs.md"])
    case("a list item's text", {"list.md": BASE_FILES["list.md"].replace("the second item", "the second item, longer")}, "words")
    case("a block quote's text", {"quote.md": BASE_FILES["quote.md"].replace("and one more", "and another one")}, "words")
    case("front matter with a blank line", {"fm-blank.md": BASE_FILES["fm-blank.md"].replace("old", "new")}, "code", ["fm-blank.md"])
    case("front matter opened by ` ---`, a blank line", {"fm-space-blank.md": BASE_FILES["fm-space-blank.md"].replace("old", "new")},
         "code", ["fm-space-blank.md"])
    case("front matter behind a BOM, a blank line", {"fm-bom-blank.md": BASE_FILES["fm-bom-blank.md"].replace("old", "new")},
         "code", ["fm-bom-blank.md"])

    # a range holding a merge: an md-only branch merged with --no-ff is still code, naming the merge
    base_m = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-qb", "side")
    write(repo, "README.md", (repo / "README.md").read_text() + "From the side branch.\n")
    commit(repo, "docs: side")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    merge = git(repo, "rev-parse", "HEAD")
    rc, out = eng(repo, "phase", "scope", "P1", "--base", base_m, "--head", merge)
    line = diff_line(out)
    check("a range holding a merge: code, naming it", rc == 0 and line.startswith("diff=code") and f"merge {merge[:8]}" in line, line)

    # the surfaces: --json carries the same answer; no --base/--head, no diff= line
    rc, out = eng(repo, "phase", "scope", "P1", "--base", base_m, "--head", merge, "--json")
    try:
        d = json.loads(out)
        ok = d["diff"]["kind"] == "code" and d["diff"]["merges"] == [merge]
    except Exception as e:  # noqa: BLE001
        ok, out = False, f"{e}: {out}"
    check("--json carries the same answer (diff.kind, diff.merges)", ok, out)
    rc, out = eng(repo, "phase", "scope", "P1")
    rc2, out2 = eng(repo, "phase", "scope", "P1", "--json")
    check("with no --base/--head no diff= line and no diff key", rc == 0 and "diff=" not in out and '"diff"' not in out2, out)

    # a multi-repo host: the line sits in the named repo's block, its paths prefixed
    host = TMP / "host"
    alpha = host / "alpha"
    alpha.mkdir(parents=True)
    git(alpha, "init", "-q", "-b", "main")
    write(alpha, "a.py", "# one\nx = 1\n")
    commit(alpha, "chore: alpha")
    git(host, "init", "-q", "-b", "main")
    git(host, "commit", "-q", "--allow-empty", "-m", "chore: start the host history")
    for args in (("init",), ("repo", "add", "alpha"), ("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy")):
        rc, out = eng(host, *args)
        assert rc == 0, (args, out)
    b0 = git(alpha, "rev-parse", "HEAD")
    write(alpha, "a.py", "# the one\nx = 1\n")
    b1 = commit(alpha, "docs: comment")
    write(alpha, "a.py", "# the one\nx = 2\n")
    b2 = commit(alpha, "fix: two")
    rc, out = eng(host, "phase", "scope", "P1", "--repo", "alpha", "--base", b0, "--head", b1)
    check("multi-repo: --repo alpha --base/--head, a comment: words in alpha's block", rc == 0 and "\n  diff=words" in out, out)
    rc, out = eng(host, "phase", "scope", "P1", "--repo", "alpha", "--base", b1, "--head", b2)
    check("multi-repo: a code change names alpha/a.py", rc == 0 and "\n  diff=code (the full check): alpha/a.py" in out, out)
    rc, out = eng(host, "phase", "scope", "P1")
    check("multi-repo: no --base/--head, no diff= line", rc == 0 and "diff=" not in out, out)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print(f"diff_kind_test: {'FAIL' if FAILED else 'PASS'} ({len(FAILED)} failed)")
sys.exit(1 if FAILED else 0)
