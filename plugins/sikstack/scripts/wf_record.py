"""The pass record: `topics/review-record.json`, the one file a phase's review writes and the engine reads.

Pure: nothing here writes anything. It reads the record, a phase's findings files and slice files, and runs read-only
`git` (the diff's added hunks, a path at a commit, the base rule, a diff's patch-id). The engine (`review --verdict
pass`, `gate open`, the close's pass step, `pr record`, `check`) and the guard hook import it; each caller
builds the scope (`ranges`) itself, both from the one base rule (`wf_record_git.resolve_base`), and prints the
refusals this returns.

The record (each review dispatch, or an in-phase read-code, overwrites it whole); `heads` and `rulings` are all it needs:

    heads        {repo: sha}: the product tip the review covered (`host` for a single-repo install)
    rulings      [{file, id, ruling: upheld|rejected, why, lines: changed|pre-existing,
                   outcome: fix|agenda|drop|decision|out-of-model, by: <fix slice id>, words, change, run, class, model}];
                 an upheld finding in lines the phase changed takes only fix (by a done fix slice), on a waived gate
                 agenda with `words` (`operator: "<their literal words>"`, the operator filing it), or on a required
                 gate decision (the operator's call; their words live on the gate, `gate clear --words`, and a
                 ruling's words settle nothing there); agenda without words, drop and out-of-model are for pre-existing lines.
                 An upheld ruling's `run` is its kept reproduction: a command run from the phase folder, naming the
                 reader's probe file the review copied to `topics/repro/<findings-file stem>/` (the findings file's
                 `repro/C01.py` is `topics/repro/<its stem>/C01.py`), with `{<repo>}` (a `heads` key, `{host}` on a
                 single-repo install) where that repo's checkout path goes, so it holds no machine path:
                 `python3 topics/repro/code-read-1a2b3c4/C01.py {host}`. Whoever reruns it puts each checkout's path
                 in its `{<repo>}` (and, where it cannot `cd`, the phase folder's path before `topics/`; the probe
                 reads no working folder). It exits 0 when the problem is gone, 1 while it shows, 2 when it cannot
                 run, its own failure (a crash, a missing tool or file) included; any other exit reads as 2. A read
                 at a head where a findings file of that name is already kept replaces that read whole: its
                 findings file, its `topics/repro/<stem>/` folder and its rulings. Every rewrite of the record
                 carries each other earlier ruling, its `run` verbatim. The rerun runs each `run` naming
                 `topics/repro/` (an older one names a scratch path: skipped); a ruling `fix` expects 0 once its fix
                 slice has made the fix (that slice's own rerun included) and 1 before, any other upheld one 1 (its
                 problem stays by design); 2 is reported, never a failure. An upheld finding no probe can show (an
                 instruction gap with no code path) has no `run`; its `why` says so. Nothing here reads `run` beyond
                 its type: a missing or failing one is advice, not a refusal.
    kind         review (the default) | read (read-code's)
    code_reader  optional: {"files": [<file>, ...]} or {"skipped": "operator: "<words>""}; a <file> is its path
                 ("topics/code-read-<sha7>.md") or {path, repo, head, full}. With none, the findings files are every
                 `topics/code-read*.md` of the phase and each ruling's `file`.

Keys of older records (`surfaces`, `unchanged`, `claims`) are tolerated and unread.

A findings file is classified against its own repo and the head it was read at: its `repo`, else the name in
`code-read-<repo>.md`, else the one repo the phase changed; its `head`, else the sha in its file name
(`code-read-<sha7>.md`, held exactly as a `head`), else the record's head for that repo. At an older head the diff runs
from the base rule's base at that head (merge-base of the tip's base and that head), so a read taken before a rebase
or a merge of main sees only the phase's own lines. A file R1 cannot place (a repo with no range here, a head that is
no commit there, or one outside the phase's range) is refused; so is an upheld finding whose path is a file of more
than one repo when its file names no repo.

The rules (each refusal is one line naming its rule and the offending item):

    R0  the record exists, is kind review (any kind for `pr record` and the guard), and in every repo the phase
        changed its head is the tip, or an ancestor of the tip where the phase's own diff is the tip's (`git diff
        <base> <head> | git patch-id --verbatim`, default context: a clean merge of main keeps it; a phase commit, a
        merge commit's own edit or a main change inside the phase hunk's context lines does not)
    R1  every findings file is placed and every finding of it ruled; an upheld finding in lines the phase changed (the
        diff decides; the ruling's `lines` only when no evidence path parses or names a file a repo holds) is `fix` by a
        done fix slice of this phase, on a waived gate `agenda` with the operator's `words`, or on a required gate a
        `decision`; never `agenda` without words (or with them on a required gate), `drop` or `out-of-model`, words or not
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from wf_record_git import classify, file_scope, findings_files, _head_matches, own_diff_at, range_at


RECORD_REL = "topics/review-record.json"
FINDINGS_GLOB = "code-read*.md"  # a phase's findings files when the record names no code_reader
KINDS = ("review", "read")
RULINGS = ("upheld", "rejected")
LINES = ("changed", "pre-existing")
OUTCOMES = ("fix", "agenda", "drop", "decision", "out-of-model")
CHANGES = ("shrink", "add")
TOP_KEYS = ("kind", "heads", "code_reader", "rulings", "surfaces", "unchanged", "claims")  # the last three: unread
RULING_KEYS = ("file", "id", "ruling", "why", "lines", "outcome", "by", "words", "change", "run", "class", "model")
FILE_KEYS = ("path", "repo", "head", "full")
OPERATOR_WORDS_RE = re.compile(r'operator:\s*".*\S.*"', re.S)
SHA_RE = re.compile(r"[0-9a-f]{7,64}")

FINDING_HEAD_RE = re.compile(r"^###[ \t]+(C\d+)[ \t]+·[ \t]+(.+)$", re.M)
EVIDENCE_RE = re.compile(r"\*{0,2}Evidence[:.]\*{0,2}")
PATH_LINE_RE = re.compile(r"(?<![\w./-])`?((?:[\w.-]+/)*[\w.-]+\.\w+):(\d+)(?:-(\d+))?")


# ---------------------------------------------------------------------------------------------------- the record


def load(path: Path):
    """(record, None), (None, None) when the file is absent, or (None, why) when it cannot be read as a JSON object."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, None
    except OSError as exc:
        return None, f"cannot be read ({exc})"
    try:
        rec = json.loads(text)
    except ValueError as exc:
        return None, f"is not JSON ({exc})"
    if not isinstance(rec, dict):
        return None, "is not a JSON object"
    return rec, None


def _str(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def operator_words(v) -> bool:
    return isinstance(v, str) and bool(OPERATOR_WORDS_RE.fullmatch(v.strip()))


def shape_problems(rec) -> list:
    """Every way the record's shape is wrong, one line each (empty: the shape holds). `check` prints these."""
    if not isinstance(rec, dict):
        return ["is not a JSON object"]
    out = [f"unknown key {k!r} (expected {', '.join(TOP_KEYS)})" for k in rec if k not in TOP_KEYS]
    if "kind" in rec and rec["kind"] not in KINDS:
        out.append(f"kind {rec['kind']!r}: expected review or read")
    heads = rec.get("heads")
    if not isinstance(heads, dict) or not heads:
        out.append("heads: expected {repo: sha}, at least one (host for a single-repo install)")
    else:
        out += [f"heads.{k}: {v!r} is not a commit sha" for k, v in heads.items() if not (isinstance(v, str) and SHA_RE.fullmatch(v))]
    if "code_reader" in rec:
        out += _code_reader_problems(rec["code_reader"])
    items = rec.get("rulings", [])
    if not isinstance(items, list):
        out.append("rulings: expected a list")
        items = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            out.append(f"rulings[{i}]: expected an object")
            continue
        out += [f"rulings[{i}]: unknown key {k!r}" for k in item if k not in RULING_KEYS]
        out += [f"rulings[{i}]: {p}" for p in _ruling_problems(item)]
    return out


def _code_reader_problems(cr) -> list:
    if not isinstance(cr, dict) or len(cr) != 1 or not ({"files", "skipped"} & set(cr)):
        return ['code_reader: expected {"files": [...]} or {"skipped": "operator: \\"<words>\\""}']
    if "skipped" in cr:
        return [] if operator_words(cr["skipped"]) else [f'code_reader.skipped {cr["skipped"]!r}: expected operator: "<their words>"']
    if not isinstance(cr["files"], list):
        return ["code_reader.files: expected a list of findings files (a path, or {path, repo, head})"]
    out = []
    for i, f in enumerate(cr["files"]):
        if not isinstance(f, dict):
            if not _str(f):
                out.append(f"code_reader.files[{i}]: expected a findings file path, or {{path, repo, head}}")
            continue
        out += [f"code_reader.files[{i}]: unknown key {k!r} (expected {', '.join(FILE_KEYS)})" for k in f if k not in FILE_KEYS]
        if not _str(f.get("path")):
            out.append(f"code_reader.files[{i}]: needs path (the findings file)")
        if "repo" in f and not _str(f["repo"]):
            out.append(f"code_reader.files[{i}]: repo: expected the name of the repo it read")
        if "head" in f and not (isinstance(f["head"], str) and SHA_RE.fullmatch(f["head"])):
            out.append(f"code_reader.files[{i}]: head {f['head']!r} is not a commit sha")
        if "full" in f and not _str(f["full"]):
            out.append(f"code_reader.files[{i}]: full: expected the id of the slice whose whole diff it read")
    return out


def _ruling_problems(r: dict) -> list:
    out = []
    if not _str(r.get("file")) or not _str(r.get("id")):
        out.append("needs file and id (the findings file and the finding's Cnn)")
    if r.get("ruling") not in RULINGS:
        out.append(f"ruling {r.get('ruling')!r}: expected upheld or rejected")
    if r.get("ruling") == "rejected" and not _str(r.get("why")):
        out.append("a rejected finding needs why")
    for key, allowed in (("lines", LINES), ("outcome", OUTCOMES), ("change", CHANGES)):
        if key in r and r[key] not in allowed:
            out.append(f"{key} {r[key]!r}: expected one of {', '.join(allowed)}")
    for key in ("by", "run", "why", "class", "model"):
        if key in r and r[key] is not None and not isinstance(r[key], str):
            out.append(f"{key}: expected a string")
    if "words" in r and not operator_words(r["words"]):
        out.append(f'words {r["words"]!r}: expected operator: "<their literal words>"')
    return out


# ------------------------------------------------------------------------------------- findings and changed lines


def parse_findings(text: str) -> list:
    """The findings of a code reader's file: `### Cnn · lens · severity · status` headings, each with the first
    `path:line[-line]` after its `Evidence:` / `Evidence.` marker (path, start, end; None when none parses)."""
    heads = [m for m in FINDING_HEAD_RE.finditer(text) if len(m.group(2).split(" · ")) >= 3]
    out = []
    for i, m in enumerate(heads):
        lens, severity, status = (p.strip() for p in m.group(2).split(" · ", 2))
        body = text[m.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        nxt = re.search(r"^#{1,3}[ \t]", body, re.M)  # a section heading ends the finding
        if nxt:
            body = body[:nxt.start()]
        ev = EVIDENCE_RE.search(body)
        pm = PATH_LINE_RE.search(body, ev.end()) if ev else None
        path = start = end = None
        if pm:
            path, start = pm.group(1), int(pm.group(2))
            end = int(pm.group(3) or pm.group(2))
            if end < start:
                start, end = end, start
        out.append({"id": m.group(1), "lens": lens, "severity": severity.split()[0] if severity else "", "status": status,
                    "path": path, "start": start, "end": end})
    return out


def findings_entries(rec, pdir) -> list:
    """The findings files R1 reads, as [{path, repo, head}]: code_reader's list when the record has one (none when
    skipped); else every `topics/code-read*.md` of the phase, then each ruling's `file` not among them."""
    if "code_reader" in rec:
        return findings_files(rec["code_reader"])
    topics = Path(pdir) / "topics"
    paths = [f"topics/{p.name}" for p in sorted(topics.glob(FINDINGS_GLOB)) if p.is_file()] if topics.is_dir() else []
    for r in rec.get("rulings") or []:
        if r["file"] not in paths:
            paths.append(r["file"])
    return [{"path": p, "repo": None, "head": None} for p in paths]


# ------------------------------------------------------------------------------------------------- slice files


def phase_slices(pdir: Path) -> list:
    """[{id, kind, status}] for the phase's slices (R1's fix slices)."""
    out = []
    sroot = Path(pdir) / "slices"
    for sdir in sorted(sroot.iterdir()) if sroot.is_dir() else []:
        try:
            data = json.loads((sdir / "slice.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({k: data.get(k) for k in ("id", "kind", "status")})
    return out


# ------------------------------------------------------------------------------------------------------ the rules


def check(rec, *, phase: str, pdir: Path, ranges: list, slices: list, required_gate: bool, any_kind: bool = False) -> list:
    """R0's and R1's refusals for `rec` (None: no record) on this phase, one line each; empty: the record holds.

    `ranges`: scope_ranges() of the repos the phase changed. `slices`: phase_slices(). `any_kind`: R0 takes a read's
    record (`pr record` and the guard); the pass takes only the review's."""
    if rec is None:
        return [f"R0: no {RECORD_REL}: the review writes it (kind: review, heads at the tip, every finding ruled)"]
    problems = shape_problems(rec)
    if problems:
        return [f"R0: {RECORD_REL} is malformed: {p}" for p in problems]
    out, moved = _r0(rec, ranges, any_kind)
    return out + _r1(rec, phase=phase, pdir=pdir, ranges=ranges, slices=slices, required_gate=required_gate, moved=moved)


def _r0(rec, ranges, any_kind) -> tuple:
    """(R0's refusals, {repo: the recorded head}) -- the second for each repo whose head is not the tip but holds the
    same own diff (R1 places a findings file naming no head there, never at the tip)."""
    out, moved = [], {}
    if not any_kind and rec.get("kind", "review") != "review":
        out.append(f"R0: {RECORD_REL} is kind {rec.get('kind')}: the pass needs the review's record (kind: review)")
    heads = rec.get("heads") or {}
    for r in ranges:
        got = heads.get(r["name"])
        if got is None:
            out.append(f"R0: heads names no {r['name']}: the record covers {', '.join(sorted(heads)) or 'no repo'}, the phase changed {r['name']} at {r['head'][:12]}")
        elif not _head_matches(got, r["head"]):
            at = own_diff_at(r, got)  # only here: a head that differs pays for the merge-base, two diffs and a patch-id
            if at:
                moved[r["name"]] = at
            else:
                out.append(f"R0: heads.{r['name']} is {got[:12]}, the phase's tip is {r['head'][:12]}: the record is for an older commit "
                           f"and the phase's own diff changed since; re-read the tip and rewrite it")
    return out, moved


def _r1(rec, *, phase, pdir, ranges, slices, required_gate, moved) -> list:
    out = []
    cr = rec.get("code_reader") or {}
    rulings = rec.get("rulings") or []
    by_key = {}
    for r in rulings:
        by_key.setdefault((r["file"], r["id"]), r)
    known, files = set(), findings_entries(rec, pdir)
    headless = {}
    if cr.get("files") == []:
        out.append('R1: code_reader lists no findings file: the blind read writes one, or code_reader is {"skipped": "operator: \\"<words>\\""}')
    for entry in files:
        rel = entry["path"]
        fpath = Path(rel) if os.path.isabs(rel) else Path(pdir) / rel
        try:
            text = fpath.read_text(encoding="utf-8")
        except OSError:
            out.append(f'R1: findings file {rel} is missing: the code reader writes it, or code_reader is {{"skipped": "operator: \\"<words>\\""}}')
            continue
        scope, named, why = file_scope(entry, ranges)
        if not named and len(scope) == 1:
            headless.setdefault(scope[0]["name"], []).append(rel)
            if scope[0]["name"] in moved:  # R0 held by the own diff: the read saw the recorded head's lines
                at, why = range_at(scope[0], moved[scope[0]["name"]])
                scope = [at] if at else []
        if why:
            out.append(f"R1: findings file {rel} cannot be placed: {why}: name the repo it read (repo) and the commit "
                       f"it read (head), a commit of the phase's range, so the diff decides its lines")
        findings = parse_findings(text)
        unruled = [f["id"] for f in findings if (rel, f["id"]) not in by_key]
        if unruled:
            out.append(f"R1: {rel}: {', '.join(unruled)} unruled: rule every finding (upheld or rejected with why)")
        for f in findings:
            known.add((rel, f["id"]))
            r = by_key.get((rel, f["id"]))
            if r is not None:
                out += _r1_finding(f, r, rel, phase=phase, ranges=scope, placed=not why, slices=slices,
                                   required_gate=required_gate)
    for repo, rels in headless.items():
        if len(rels) > 1:
            out.append(f"R1: {', '.join(rels)} are findings files of {repo} that name no head: write each as "
                       f'{{"path": ..., "repo": "{repo}", "head": "<the commit it read>"}}, so each finding is classified '
                       f"against the lines that read saw")
    paths = [e["path"] for e in files]
    for r in rulings:
        if (r["file"], r["id"]) not in known and r["file"] in paths and Path(pdir, r["file"]).is_file():
            out.append(f"R1: the ruling for {r['id']} names no finding in {r['file']}")
    return out


def _r1_finding(f, r, rel, *, phase, ranges, placed, slices, required_gate) -> list:
    """R1 for one ruled finding. A finding of a file that is not `placed` (refused once, by _r1) gets only its outcome
    and fix-slice checks: no line rule runs on a file the diff cannot place."""
    if r["ruling"] == "rejected":
        return []
    name = f"{f['id']} ({rel})"
    outcome = r.get("outcome")
    if outcome is None:
        return [f"R1: {name} is upheld with no outcome: fix, agenda, drop or decision"]
    out = _fix_slice(f, r, name, phase, slices) if outcome == "fix" else []
    # The operator filed it (shape_problems held the words' form), on a waived gate only: a required gate keeps its one
    # store of the operator's word, the gate's acceptance.words, so a ruling's words never stand in for them there.
    filed = outcome == "agenda" and "words" in r and not required_gate
    if not placed or outcome == "fix" or filed or (outcome == "decision" and required_gate):
        return out  # the lines decide nothing here
    lines, where = classify(f, ranges)
    said = r.get("lines")
    if lines == "ambiguous":
        return out + [f"R1: {name} is upheld and ruled {outcome}, but {where} and {rel} names no repo: write it as "
                      f'{{"path": "{rel}", "repo": "<the repo it read>", "head": "<the commit it read>"}}, so the diff decides its lines']
    if lines is None:
        lines = said or "changed"
        where = f"{where}; the ruling's lines: {said or 'none, so changed'}"
    filing = ', or file it on the agenda with the operator\'s words (outcome agenda, words: operator: "<their literal words>")'
    if lines == "changed" and outcome in ("agenda", "drop", "out-of-model"):
        note = " (the ruling says pre-existing; the diff decides)" if said == "pre-existing" and "added hunk" in where else ""
        alt = ", or, on this required gate, a decision for the walkthrough (the operator's call)" if required_gate else filing
        words = ("" if "words" not in r else " with words, which file a finding only on a waived gate (a required gate "
                 "keeps the operator's words on the gate)" if required_gate else " with words, which file only an agenda outcome")
        out.append(f"R1: {name} is upheld in lines the phase changed, {where}{note}, and ruled {outcome}{words}: "
                   f"fix it in this round (outcome fix, by a done fix slice){alt}")
    elif lines == "changed" and outcome == "decision" and not required_gate:
        out.append(f"R1: {name} is upheld in lines the phase changed, {where}, and ruled decision, but the gate is not required: "
                   f"fix it in this round (outcome fix, by a done fix slice){filing}")
    return out


def _fix_slice(f, r, name, phase, slices) -> list:
    by = r.get("by")
    if not _str(by):
        return [f"R1: {name} is ruled fix with no by: name the fix slice of this phase that fixed it"]
    s = next((s for s in slices if s.get("id") == by), None)
    if s is None:
        return [f"R1: {name} is ruled fix by {by}, which is no slice of {phase}"]
    if s.get("kind") != "fix":
        return [f"R1: {name} is ruled fix by {by}, a {s.get('kind')} slice: a fix slice fixes it"]
    if s.get("status") != "done":
        return [f"R1: {name} is ruled fix by {by}, which is {s.get('status')}, not done"]
    return []

