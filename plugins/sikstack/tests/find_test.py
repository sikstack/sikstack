#!/usr/bin/env python3
"""`sikstack find` (0.40.0): record cards over synthetic records in a scratch repo made with `sikstack init`, then the
same workspace linked to the local fake sikstack (tests/fake_sikstack.py; nothing leaves this machine).

- matching: every word must hold (a record with one of two words is absent), each at a word's start (a prefix
  counts, `voice` finds "voices", `libra` finds "Library", `_` separates; "revoices" is no hit);
- ranking: the words adjacent as typed first, then more of them in the title, then newest first by the card's date;
- the cards: a phase card prints its agenda, its PR as repo#N with `merged <sha7>` (or `head <sha7>`) and
  `sikstack cold fetch <P>`; an agenda card prints its phases and its path; a task card its PRs and its path;
  a record without a readable close stamp prints and sorts by `opened <created date>`, a reopened phase by the
  completion stamp it kept; a phase is found by its repo#N and by a word of 7+ hex characters beginning its sha
  (`add` is no hit), never by `#N`;
  --limit cuts with a closing line; no hit is one line saying what was searched;
- --versions: off, no doc version card; on, the version holding every word, as doc@version;
- linked: with every archived phase evicted and the cache emptied, every query prints byte for byte what local mode
  printed; without --versions no docs/versions/ path is fetched or cached; find sends no commit op.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 57, or alone:

    python3 plugins/sikstack/tests/find_test.py [<plugin folder>]
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
FAILS = []
ENV = {}
SHA = "89abcdef0123456789abcdef0123456789abcdef"


def check(name, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def sik(cwd, *args, stdin=None):
    proc = subprocess.run([sys.executable, str(ENG), *args], cwd=str(cwd), capture_output=True, text=True, env=ENV,
                          input=stdin)
    return proc.returncode, proc.stdout, proc.stderr


def must(cwd, *args):
    rc, out, err = sik(cwd, *args)
    if rc != 0:
        raise RuntimeError(f"sikstack {' '.join(args)}: rc={rc} {out}{err}")
    return out


def task(ws: Path, tid: str, title: str, closed: str, note=None, words="the ask", prs=()):
    record = {"id": tid, "title": title, "words": words, "status": "done", "created_at": "2019-01-01T00:00:00+00:00",
              "closed_at": closed, "prs": [{"repo": r, "number": n, "url": None} for r, n in prs],
              "note": note or "done", "phase": None}
    (ws / "works" / "tasks").mkdir(parents=True, exist_ok=True)
    (ws / "works" / "tasks" / f"{tid}.json").write_text(json.dumps(record, indent=2) + "\n")


def edit_json(path: Path, change):
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data, indent=2) + "\n")


def ids(out: str) -> list:
    return [line.split("  ", 1)[0] for line in out.splitlines() if line and not line.startswith((" ", "find:", "rc="))]


QUERIES = [["kilo", "lima"], ["voice", "mike"], ["libra", "novem"], ["oscar"], ["charlie", "delta"], ["echo", "foxtrot"],
           ["golf", "hotel"], ["golf", "hotel", "--versions"], ["charlie", "--limit", "1"], ["zulu"],
           ["toy#7"], ["89abcde"], [SHA], ["fedcba9"], ["toy#5"], ["#7"], ["romeo"], ["quebec"], ["add"], ["added"],
           ["addeddd"], ["89abcd"]]


def run_queries(repo: Path) -> list:
    outs = []
    for q in QUERIES:
        rc, out, err = sik(repo, "find", *q)
        outs.append(f"rc={rc}\n{out}{err}")
    return outs


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="find_test_")).resolve()
    fake = None
    try:
        home = tmp / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("CLAUDE_PLUGIN_DATA", "SIKSTACK_ROOT", "WORKFLOW_CMD")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", CLAUDE_CONFIG_DIR=str(home / "claude"),
                   XDG_CONFIG_HOME=str(home / "xdg"), SIKSTACK_NO_OFFER="1")
        repo = tmp / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=ENV)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "chore: start"], cwd=repo, check=True, env=ENV)
        must(repo, "init")
        ws = repo / ".sikstack"
        # matching
        task(ws, "T1-aa", "kilo lima together", "2024-01-01T00:00:00+00:00")
        task(ws, "T2-aa", "kilo alone", "2024-01-02T00:00:00+00:00", note="no second word here")
        task(ws, "T3-aa", "voices of mike", "2024-01-03T00:00:00+00:00")
        task(ws, "T4-aa", "revoices mike", "2024-01-04T00:00:00+00:00")
        task(ws, "T5-aa", "the Library novem", "2024-01-05T00:00:00+00:00")
        task(ws, "T6-aa", "underscored", "2024-01-06T00:00:00+00:00", note="branch feat/find_oscar_papa")
        # ranking on "charlie delta"
        task(ws, "T7-aa", "unrelated title", "2020-01-01T00:00:00+00:00", note="the charlies delta story")
        task(ws, "T8-aa", "delta and charlie", "2021-01-01T00:00:00+00:00")
        task(ws, "T9-aa", "charlie new", "2025-01-01T00:00:00+09:00", note="delta")
        task(ws, "T10-aa", "charlie old", "2022-01-01T00:00:00+00:00", note="delta", prs=[("toy", 5)])
        # cards: an agenda item linked by an archived phase (its PR merged) and an active phase (a head only)
        must(repo, "agenda-add", "--id", "A1-aa", "--title", "echo item", "--author", "person:smoke")
        must(repo, "agenda-item", "add", "A1-aa", "--kind", "note", "--author", "person:smoke", "--source", "phase:P1",
             "--body", "a foxtrot entry")
        must(repo, "phase", "new", "--phase", "P1-aa", "--name", "Echo foxtrot", "--objective", "the old echo foxtrot work",
             "--agenda", "A1-aa")
        p1 = ws / "works" / "phases" / "active" / "P1-aa" / "phase.json"
        branch = {"repo": None, "branch": "feat/echo", "base": "main", "url": "https://github.com/acme/toy/pull/7",
                  "recorded_at": "2024-02-01T00:00:00+00:00", "opened_at": "2024-02-01T00:00:00+00:00",
                  "state": "merged", "head": "0123456789abcdef0123456789abcdef01234567", "merge_sha": SHA}
        edit_json(p1, lambda d: d.update(pr={"branches": [branch], "waived": None}, completed_at="2024-03-01T00:00:00+00:00"))
        must(repo, "phase", "archive", "P1-aa", "--force")
        must(repo, "phase", "new", "--phase", "P2-aa", "--name", "Echo foxtrot again", "--objective", "newer echo foxtrot",
             "--agenda", "A1-aa")
        p2 = ws / "works" / "phases" / "active" / "P2-aa" / "phase.json"
        open_branch = dict(branch, url="https://github.com/acme/toy/pull/8", state="draft", head="fedcba9876543210fedcba9876543210fedcba98")
        open_branch.pop("merge_sha")
        edit_json(p2, lambda d: d.update(pr={"branches": [open_branch], "waived": None}))
        # a doc version holding "golf hotel"
        (ws / "docs" / "versions" / "guide").mkdir(parents=True)
        (ws / "docs" / "versions" / "guide" / "v0001_first.md").write_text("# The guide\n\ngolf and hotel live here\n")
        (ws / "docs" / "index.json").write_text(json.dumps({"docs": {"guide": {"latest": "v0001_first", "versions": [
            {"id": "v0001_first", "path": "docs/versions/guide/v0001_first.md"}]}}}) + "\n")
        task(ws, "T11-aa", "golf hotel task", "2024-01-11T00:00:00+00:00")
        # a reopened phase (in_progress, its completed_at kept) whose head sha begins with the hex word "added"
        must(repo, "phase", "new", "--phase", "P3-aa", "--name", "Romeo reopened work", "--objective", "romeo")
        reopened = dict(branch, branch="feat/romeo", url="https://github.com/acme/toy/pull/9", state="draft", head="addeddd" + "0" * 33)
        reopened.pop("merge_sha")
        edit_json(ws / "works" / "phases" / "active" / "P3-aa" / "phase.json", lambda d: d.update(
            status="in_progress", completed_at="2024-03-01T00:00:00+00:00", pr={"branches": [reopened], "waived": None}))
        # a close stamp find cannot read (no offset): the phase sorts and prints by its created date (this run's)
        must(repo, "phase", "new", "--phase", "P4-aa", "--name", "Quebec new", "--objective", "quebec")
        edit_json(ws / "works" / "phases" / "active" / "P4-aa" / "phase.json",
                  lambda d: d.update(completed_at="2026-02-01T00:00:00"))
        task(ws, "T12-aa", "quebec old", "2020-01-02T00:00:00+00:00")
        rc, out, err = sik(repo, "check", "--no-rebuild")
        check("the synthetic records validate (check --no-rebuild exit 0, the merge_sha key included)", rc == 0, out + err)
        local = run_queries(repo)
        q = dict(zip((" ".join(x) for x in QUERIES), local))
        check("AND: `find kilo lima` prints the record holding both words and not the one holding only kilo",
              ids(q["kilo lima"]) == ["T1-aa"], q["kilo lima"])
        check("word starts: `voice` finds \"voices\" and not \"revoices\"; `libra` finds \"Library\"; `_` separates (`oscar` in find_oscar_papa)",
              ids(q["voice mike"]) == ["T3-aa"] and ids(q["libra novem"]) == ["T5-aa"] and ids(q["oscar"]) == ["T6-aa"],
              q["voice mike"] + q["libra novem"] + q["oscar"])
        check("ranking: adjacent as typed first (the oldest), then both words in the title, then newest first by the closed date",
              ids(q["charlie delta"]) == ["T7-aa", "T8-aa", "T9-aa", "T10-aa"], q["charlie delta"])
        ef = q["echo foxtrot"]
        check("cards: the agenda card prints its phases and path, the archived phase card its agenda, toy#7 merged <sha7> and "
              "cold fetch, the active one toy#8 head <sha7>; a task card prints its PRs",
              ids(ef) == ["P2-aa", "P1-aa", "A1-aa"] and "  phases: P2-aa, P1-aa\n" in ef
              and "  open: .sikstack/works/agenda/A1-aa/agenda.json\n" in ef and "  pr: toy#7 merged 89abcde\n" in ef
              and "  agenda: A1-aa\n" in ef and "  open: sikstack cold fetch P1-aa\n" in ef and "  pr: toy#8 head fedcba9\n" in ef
              and "P1-aa  phase  planned, archived  2024-03-01  Echo foxtrot\n" in ef and "  pr: toy#5\n" in q["charlie delta"],
              ef)
        check("what a card prints finds it: a phase by its repo#N label (toy#7), its merge sha's 7-hex prefix and the "
              "full sha, an open phase by its head sha (fedcba9); a task by its repo#N (toy#5)",
              ids(q["toy#7"]) == ["P1-aa"] and ids(q["89abcde"]) == ["P1-aa"] and ids(q[SHA]) == ["P1-aa"]
              and ids(q["fedcba9"]) == ["P2-aa"] and ids(q["toy#5"]) == ["T10-aa"],
              q["toy#7"] + q["89abcde"] + q[SHA] + q["fedcba9"] + q["toy#5"])
        dated = re.compile(r"^(P2-aa  phase  planned  opened \d{4}-\d{2}-\d{2}  Echo foxtrot again"
                           r"|A1-aa  agenda  Open  opened \d{4}-\d{2}-\d{2}  echo item)$", re.M)
        check("dates: a record with no close stamp prints `opened <created date>` (the open phase, the open agenda "
              "item); a closed one prints its close date bare (the archived phase, a task)",
              len(dated.findall(ef)) == 2 and "P1-aa  phase  planned, archived  2024-03-01  Echo foxtrot\n" in ef
              and "T11-aa  task  done  2024-01-11  golf hotel task\n" in q["golf hotel"], ef + q["golf hotel"])
        gh, ghv = q["golf hotel"], q["golf hotel --versions"]
        check("--versions: without it no doc version card; with it guide@v0001_first (its heading, cold fetch) beside the task",
              ids(gh) == ["T11-aa"] and ids(ghv) == ["T11-aa", "guide@v0001_first"]
              and "  open: sikstack cold fetch guide@v0001_first\n" in ghv and "doc-version  version  -  The guide" in ghv, gh + ghv)
        lim, none = q["charlie --limit 1"], q["zulu"]
        check("--limit 1 prints one card and a closing line; no hit prints one line naming what was searched, exit 0",
              len(ids(lim)) == 1 and "find: 3 more record(s) hold every word" in lim and none.startswith("rc=0\nfind: no record holds")
              and "4 phase(s), 12 task(s), 1 agenda item(s)" in none, lim + none)
        check("a reopened phase prints the close stamp it kept, bare, beside its status",
              "P3-aa  phase  in_progress  2024-03-01  Romeo reopened work\n" in q["romeo"], q["romeo"])
        check("an unreadable close stamp sorts and prints by the created date: `find quebec` lists the phase created "
              "this run (offset-less completed_at) before the 2020 task", ids(q["quebec"]) == ["P4-aa", "T12-aa"]
              and re.search(r"^P4-aa  phase  planned  opened \d{4}-\d{2}-\d{2}  Quebec new$", q["quebec"], re.M),
              q["quebec"])
        nohit = "rc=0\nfind: no record holds"
        check("a sha matches only a word of 7+ hex characters: `add`, `added` and `89abcd` (6) miss; `addeddd` finds "
              "the phase whose head begins with it", all(q[w].startswith(nohit) for w in ("add", "added", "89abcd"))
              and ids(q["addeddd"]) == ["P3-aa"], q["add"] + q["added"] + q["89abcd"] + q["addeddd"])
        check("`#7` (the short form, no repo) finds nothing; `toy#7` does", q["#7"].startswith(nohit) and ids(q["toy#7"]) == ["P1-aa"],
              q["#7"])
        rc, out, err = sik(repo, "find", "--limit", "0", "x")
        check("--limit 0 is refused in one line", rc != 0 and "--limit must be 1 or more" in err, out + err)
        # linked: the archived phase and the doc version leave the disk; the cache is emptied first
        subprocess.run(["git", "-C", str(ws), "add", "-A"], check=True, env=ENV, capture_output=True)
        subprocess.run(["git", "-C", str(ws), "commit", "-qm", "fixture"], check=True, env=ENV, capture_output=True)
        key = "find-test-" + os.urandom(8).hex()
        (tmp / "key").write_text(key + "\n")
        os.chmod(tmp / "key", 0o600)
        fake = subprocess.Popen([sys.executable, str(PLUGIN / "tests" / "fake_sikstack.py"), "--dir", str(tmp / "fake"),
                                 "--port-file", str(tmp / "port"), "--key-file", str(tmp / "key"), "--project", "proj-1",
                                 "--org", "org-1", "--lifetime", "900"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
        for _ in range(100):
            if (tmp / "port").is_file() and (tmp / "port").read_text().strip():
                break
            time.sleep(0.1)
        server = f"http://127.0.0.1:{(tmp / 'port').read_text().strip()}"
        rc, out, err = sik(repo, "link", f"{server}/projects/proj-1", "--paste-key", stdin=key + "\n")
        archived = list((ws / "works" / "phases" / "archived").glob("*_P1-aa_*/phase.json"))
        version = ws / "docs" / "versions" / "guide" / "v0001_first.md"
        check("the link evicts the archived phase and the doc version", rc == 0 and not archived and not version.exists(),
              f"rc={rc} {out[-300:]}{err[-300:]} archived={archived} version={version.exists()}")
        must(repo, "cold", "clear")
        log = tmp / "fake" / "requests.jsonl"
        mark = len(log.read_text().splitlines()) if log.is_file() else 0
        linked = run_queries(repo)
        same = [f"{' '.join(qq)}: {a!r} != {b!r}" for qq, a, b in zip(QUERIES, local, linked) if a != b]
        check("linked, archived phase evicted and the cache emptied: every query prints byte for byte what local mode printed",
              not same, "; ".join(same)[:1500])
        rows = [json.loads(line) for line in log.read_text().splitlines()[mark:]]
        ops = [op for r in rows if r["path"].endswith("/commit") for op in (r.get("batch") or {}).get("ops") or []]
        check("linked, a clean tree: find sends no commit op (it adds no record of its own)", not ops, json.dumps(ops)[:400])
        must(repo, "cold", "clear")
        mark = len(log.read_text().splitlines())
        sik(repo, "find", "golf", "hotel")
        rows = [json.loads(line) for line in log.read_text().splitlines()[mark:]]
        asked = [p for r in rows if r["path"].endswith("/fetch") for p in r.get("paths") or []]
        cached = list((ws / "cache" / "docs").rglob("*")) if (ws / "cache" / "docs").is_dir() else []
        check("linked, without --versions no docs/versions/ path is fetched or cached (the archived phase.json is)",
              not [p for p in asked if p.startswith("docs/versions/")] and not [p for p in cached if "versions" in str(p)]
              and any(p.endswith("/phase.json") for p in asked), f"asked={asked} cached={cached}")
    finally:
        if fake is not None:
            fake.terminate()
            fake.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
