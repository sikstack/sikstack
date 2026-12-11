"""The pass record: `topics/review-record.json`, the one file a phase's review writes and the engine reads.

Pure: nothing here writes anything. It reads the record, a phase's findings files and slice files, and runs read-only
`git` (the diff's added hunks, a commit's time, a path at a commit, the base rule). The engine (`review --verdict pass`,
`gate open`, the close's pass step, `pr record`, `pr check`, `check`) and the guard hook import it; each caller builds
the scope (`ranges`) itself, both from the one base rule here (`resolve_base`), and prints the refusals this returns.

The record (each review dispatch, or an in-phase read-code, overwrites it whole):

    kind         review | read
    heads        {repo: sha}: the product tip each read covered (`host` for a single-repo install)
    code_reader  {"files": [<file>, ...]} or {"skipped": "operator: "<words>""}; a <file> is its path
                 ("topics/code-read.md") or {path, repo, head}: the repo it read and the commit it read (its `head`)
    rulings      [{file, id, ruling: upheld|rejected, why, lines: changed|pre-existing, outcome: fix|agenda|drop|decision,
                   by: <fix slice id>, change: shrink|add, run: <the acceptance command that exercised it>}]
    surfaces     [{name, files: [...], evidence: [paths]} | {name, files: [...], not_walked: "operator: "<words>""}]
    unchanged    [{slice, case, run, base, head}]
    claims       [{body, text, proof} | {body, none: "<why the body makes no behaviour claim>"}]

A findings file is classified against its own repo and the head it was read at: its `repo`, else the name in
`code-read-<repo>.md`, else the one repo the phase changed; its `head`, else the sha in its file name
(`code-read-<sha7>.md`, held exactly as a `head`), else the record's tip. Two files of one repo each name their head. At
an older head the diff runs from the base rule's base at that head (merge-base of the tip's base and that head), so a
read taken before a rebase sees only the phase's own lines. A file R1 cannot place (a repo with no range here, a head
that is no commit there, or one outside the phase's range: the base, a commit before it, or one not on the phase's
history) is refused; so is an upheld finding whose path is a file of more than one repo when its file names no repo.

The rules (each refusal is one line naming its rule and the offending item):

    R0  the record exists, is kind review (any kind for `pr record` and the guard), and heads equals the scope's tip
        in every repo the phase changed
    R1  every findings file is placed and every finding of it ruled; an upheld finding in lines the phase changed (the
        diff decides; the ruling's `lines` only when no evidence path parses or names a file a repo holds) is `fix` by a
        done fix slice of this phase, or on a required gate a `decision`, never `agenda` or `drop`
    L2  a ruling `fix` with `change: add` carries `run`
    R2  every user-surface file the phase changed is covered by a surface with playwright-cli evidence newer than the
        head commit, or with the operator's words
    R3  every done implementation or fix slice whose plan's `## Claims and contracts` does not hold the item
        `Unchanged: none -- <why>` has an unchanged entry, its base and head results non-empty and equal
    R4  every done implementation or fix slice's result.md has a `claims` field
    L1  ... and no `External contract` item in those claims is marked `unread` with no run and no vendor URL
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from wf_record_git import classify, file_scope, findings_files, _head_matches
from wf_record_config import is_surface


RECORD_REL = "topics/review-record.json"
KINDS = ("review", "read")
RULINGS = ("upheld", "rejected")
LINES = ("changed", "pre-existing")
OUTCOMES = ("fix", "agenda", "drop", "decision")
CHANGES = ("shrink", "add")
TOP_KEYS = ("kind", "heads", "code_reader", "rulings", "surfaces", "unchanged", "claims")
RULING_KEYS = ("file", "id", "ruling", "why", "lines", "outcome", "by", "change", "run")
SURFACE_KEYS = ("name", "files", "evidence", "not_walked")
UNCHANGED_KEYS = ("slice", "case", "run", "base", "head")
CLAIM_KEYS = ("body", "text", "proof", "none")
FILE_KEYS = ("path", "repo", "head")
EVIDENCE_EXTS = (".png", ".jpg", ".jpeg", ".yml", ".yaml")
CLAIMS_KINDS = ("implementation", "fix")
OPERATOR_WORDS_RE = re.compile(r'operator:\s*".*\S.*"', re.S)
SHA_RE = re.compile(r"[0-9a-f]{7,64}")

FINDING_HEAD_RE = re.compile(r"^###[ \t]+(C\d+)[ \t]+·[ \t]+(.+)$", re.M)
EVIDENCE_RE = re.compile(r"\*{0,2}Evidence[:.]\*{0,2}")
PATH_LINE_RE = re.compile(r"(?<![\w./-])`?((?:[\w.-]+/)*[\w.-]+\.\w+):(\d+)(?:-(\d+))?")
CLAIMS_SECTION_RE = re.compile(r"^##[ \t]+Claims and contracts[ \t]*$", re.M | re.I)  # the adapter's CLAIMS_RE
UNCHANGED_NONE_RE = re.compile(r"^[ \t]*(?:[-*+][ \t]+|\d+[.)][ \t]+)?\**Unchanged\**[ \t]*:?\**[ \t]*none\s*(?:—|–|--|-)\s*\S",
                               re.I | re.M)
CLAIMS_FIELD_RE = re.compile(r"^([ \t]*)(?:[-*][ \t]+)?\**claims\**[ \t]*:", re.I | re.M)
CONTRACT_ITEM_RE = re.compile(r"^([ \t]*)(?:[-*+][ \t]+|\d+[.)][ \t]+)?\**External contracts?\b\**[ \t]*:?\**[ \t]*(.*)$", re.I)
CONTRACT_READ_RE = re.compile(r"\brun:|https?://", re.I)  # the adapter's CONTRACT_RUN_RE
LIST_ITEM_RE = re.compile(r"^([ \t]*)(?:[-*+]|\d+[.)])[ \t]+")
UNREAD_RE = re.compile(r"\bunread\b", re.I)
TEST_PATH_RE = re.compile(r"(^|/)(tests?|specs?|__tests__|e2e)/|(^|/)test_[^/]*$|_test\.[^/]+$|\.(test|spec)\.[^/]+$")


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
    if rec.get("kind") not in KINDS:
        out.append(f"kind {rec.get('kind')!r}: expected review or read")
    heads = rec.get("heads")
    if not isinstance(heads, dict) or not heads:
        out.append("heads: expected {repo: sha}, at least one (host for a single-repo install)")
    else:
        out += [f"heads.{k}: {v!r} is not a commit sha" for k, v in heads.items() if not (isinstance(v, str) and SHA_RE.fullmatch(v))]
    cr = rec.get("code_reader")
    if not isinstance(cr, dict) or len(cr) != 1 or not ({"files", "skipped"} & set(cr)):
        out.append('code_reader: expected {"files": [...]} or {"skipped": "operator: \\"<words>\\""}')
    elif "files" in cr and not isinstance(cr["files"], list):
        out.append("code_reader.files: expected a list of findings files (a path, or {path, repo, head})")
    elif "files" in cr:
        for i, f in enumerate(cr["files"]):
            if isinstance(f, dict):
                out += [f"code_reader.files[{i}]: unknown key {k!r} (expected {', '.join(FILE_KEYS)})" for k in f if k not in FILE_KEYS]
                if not _str(f.get("path")):
                    out.append(f"code_reader.files[{i}]: needs path (the findings file)")
                if "repo" in f and not _str(f["repo"]):
                    out.append(f"code_reader.files[{i}]: repo: expected the name of the repo it read")
                if "head" in f and not (isinstance(f["head"], str) and SHA_RE.fullmatch(f["head"])):
                    out.append(f"code_reader.files[{i}]: head {f['head']!r} is not a commit sha")
            elif not _str(f):
                out.append(f"code_reader.files[{i}]: expected a findings file path, or {{path, repo, head}}")
    elif "skipped" in cr and not operator_words(cr["skipped"]):
        out.append(f'code_reader.skipped {cr["skipped"]!r}: expected operator: "<their words>"')
    for key, keys, check in (("rulings", RULING_KEYS, _ruling_problems), ("surfaces", SURFACE_KEYS, _surface_problems),
                             ("unchanged", UNCHANGED_KEYS, _unchanged_problems), ("claims", CLAIM_KEYS, _claim_problems)):
        items = rec.get(key, [])
        if not isinstance(items, list):
            out.append(f"{key}: expected a list")
            continue
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                out.append(f"{key}[{i}]: expected an object")
                continue
            out += [f"{key}[{i}]: unknown key {k!r}" for k in item if k not in keys]
            out += [f"{key}[{i}]: {p}" for p in check(item)]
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
    for key in ("by", "run", "why"):
        if key in r and r[key] is not None and not isinstance(r[key], str):
            out.append(f"{key}: expected a string")
    return out


def _surface_problems(s: dict) -> list:
    out = []
    if not _str(s.get("name")):
        out.append("needs a name")
    if not (isinstance(s.get("files"), list) and all(_str(f) for f in s["files"])):
        out.append("files: expected a list of paths")
    has_ev, has_nw = "evidence" in s, "not_walked" in s
    if has_ev == has_nw:
        out.append('needs evidence: [paths] or not_walked: "operator: \\"<words>\\"", one of them')
    elif has_ev and not (isinstance(s["evidence"], list) and s["evidence"] and all(_str(e) for e in s["evidence"])):
        out.append("evidence: expected a non-empty list of paths")
    elif has_nw and not operator_words(s["not_walked"]):
        out.append(f'not_walked {s["not_walked"]!r}: expected operator: "<their words>"')
    return out


def _unchanged_problems(u: dict) -> list:
    return [f"{k}: expected a string" for k in UNCHANGED_KEYS if not isinstance(u.get(k), str)]


def _claim_problems(c: dict) -> list:
    if "none" in c:  # {body, none: "<why>"}: the body truthfully makes no behaviour claim
        out = [] if _str(c["none"]) else ["none: expected why the body makes no behaviour claim"]
        out += [f"{k}: a none entry has no {k}" for k in ("text", "proof") if k in c]
    else:
        out = [f"{k}: expected a non-empty string" for k in ("text", "proof") if not _str(c.get(k))]
    if "body" in c and c["body"] is not None and not isinstance(c["body"], str):
        out.append("body: expected a string")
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


# ------------------------------------------------------------------------------------------------- slice files


def phase_slices(pdir: Path) -> list:
    """[{id, kind, status, plan, result}] for the phase's slices (plan/result text, '' when absent)."""
    out = []
    sroot = Path(pdir) / "slices"
    for sdir in sorted(sroot.iterdir()) if sroot.is_dir() else []:
        try:
            data = json.loads((sdir / "slice.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        texts = {}
        for name in ("plan", "result"):
            try:
                texts[name] = (sdir / f"{name}.md").read_text(encoding="utf-8")
            except OSError:
                texts[name] = ""
        out.append({"id": data.get("id"), "kind": data.get("kind"), "status": data.get("status"), **texts})
    return out


def claims_block(result_text: str):
    """The `claims` field of a result.md (its line and the lines under it), or None when it has none."""
    m = CLAIMS_FIELD_RE.search(result_text or "")
    if not m:
        return None
    indent = len(m.group(1).expandtabs())
    rest = result_text[m.start():].splitlines()
    block = [rest[0]]
    for line in rest[1:]:
        if line.strip() and len(line) - len(line.lstrip(" \t")) <= indent:
            break
        block.append(line)
    return "\n".join(block)


# ------------------------------------------------------------------------------------------------------ the rules


def _short(text, n=120) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def check(rec, *, phase: str, pdir: Path, ranges: list, slices: list, required_gate: bool, config: dict,
          rules=("R0", "R1", "R2", "R3", "R4"), any_kind: bool = False) -> list:
    """The refusals for `rec` (None: no record) on this phase, one line each; empty: the record holds.

    `ranges`: scope_ranges() of the repos the phase changed. `slices`: phase_slices(). `config`: read_review_config().
    `rules` picks the rules (`pr record` and the guard: R0 with any_kind, and R1, which carries L2)."""
    if rec is None:
        return [f"R0: no {RECORD_REL}: the review writes it (kind: review, heads at the tip, every finding ruled)"]
    problems = shape_problems(rec)
    if problems:
        return [f"R0: {RECORD_REL} is malformed: {p}" for p in problems]
    out = []
    if "R0" in rules:
        if not any_kind and rec.get("kind") != "review":
            out.append(f"R0: {RECORD_REL} is kind {rec.get('kind')}: the pass needs the review's record (kind: review)")
        heads = rec.get("heads") or {}
        for r in ranges:
            got = heads.get(r["name"])
            if got is None:
                out.append(f"R0: heads names no {r['name']}: the record covers {', '.join(sorted(heads)) or 'no repo'}, the phase changed {r['name']} at {r['head'][:12]}")
            elif not _head_matches(got, r["head"]):
                out.append(f"R0: heads.{r['name']} is {got[:12]}, the phase's tip is {r['head'][:12]}: the record is for an older commit; re-read the tip and rewrite it")
    if "R1" in rules:
        out += _r1(rec, phase=phase, pdir=pdir, ranges=ranges, slices=slices, required_gate=required_gate)
    if "R2" in rules:
        out += _r2(rec, pdir=pdir, ranges=ranges, config=config)
    if "R3" in rules or "R4" in rules:
        done = [s for s in slices if s.get("kind") in CLAIMS_KINDS and s.get("status") == "done"]
        if "R3" in rules:
            out += _r3(rec, done)
        if "R4" in rules:
            out += _r4(done)
    return out


def _r1(rec, *, phase, pdir, ranges, slices, required_gate) -> list:
    out = []
    cr = rec["code_reader"]
    rulings = rec.get("rulings") or []
    by_key = {}
    for r in rulings:
        by_key.setdefault((r["file"], r["id"]), r)
    known, files = set(), findings_files(cr)
    headless = {}
    if "files" in cr:
        if not cr["files"]:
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
            if why:
                out.append(f"R1: findings file {rel} cannot be placed: {why}: name the repo it read (repo) and the commit "
                           f"it read (head), a commit of the phase's range, so the diff decides its lines")
            if not named and len(scope) == 1:
                headless.setdefault(scope[0]["name"], []).append(rel)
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
        if r.get("outcome") == "fix" and r.get("change") == "add" and not _str(r.get("run")):
            out.append(f"L2: {r['id']} ({r['file']}) is a suggestion ruled fix with change: add and no run: an adding suggestion is "
                       f"taken only with the acceptance command that exercised the real behaviour (run)")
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
    if not placed or outcome == "fix" or (outcome == "decision" and required_gate):
        return out  # the lines decide nothing here
    lines, where = classify(f, ranges)
    said = r.get("lines")
    if lines == "ambiguous":
        return out + [f"R1: {name} is upheld and ruled {outcome}, but {where} and {rel} names no repo: write it as "
                      f'{{"path": "{rel}", "repo": "<the repo it read>", "head": "<the commit it read>"}}, so the diff decides its lines']
    if lines is None:
        lines = said or "changed"
        where = f"{where}; the ruling's lines: {said or 'none, so changed'}"
    if lines == "changed" and outcome in ("agenda", "drop"):
        note = " (the ruling says pre-existing; the diff decides)" if said == "pre-existing" and "added hunk" in where else ""
        alt = " or, on this required gate, a decision for the walkthrough" if required_gate else ""
        out.append(f"R1: {name} is upheld in lines the phase changed, {where}{note}, and ruled {outcome}: "
                   f"fix it in this round (outcome fix, by a done fix slice){alt}")
    elif lines == "changed" and outcome == "decision" and not required_gate:
        out.append(f"R1: {name} is upheld in lines the phase changed, {where}, and ruled decision, but the gate is not required: "
                   f"fix it in this round (outcome fix, by a done fix slice)")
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


def _r2(rec, *, pdir, ranges, config) -> list:
    out = []
    surfaces = rec.get("surfaces") or []
    covered = {}
    for s in surfaces:
        for f in s["files"]:
            covered.setdefault(f, []).append(s)
    for r in ranges:
        for f in r["files"]:
            if f in r.get("deleted", ()) or not is_surface((f, r["prefix"] + f), config):
                continue  # a deleted file has no page to walk; its surface shows in the files that changed with it
            if f not in covered and (r["prefix"] + f) not in covered:
                out.append(f"R2: {r['prefix']}{f} is a user surface the phase changed and no surface covers it: walk it with "
                           f'playwright-cli and list the evidence, or not_walked: "operator: \\"<words>\\""')
    newest = max((r["head_time"] for r in ranges if r.get("head_time")), default=None)
    # a relative evidence path is read from the phase folder, then the workspace (.sikstack/), then the folder holding it
    roots = [Path(pdir)] + [Path(pdir).parents[k] for k in (3, 4) if len(Path(pdir).parents) > k]
    for s in surfaces:
        for ev in s.get("evidence") or []:
            p = Path(ev) if os.path.isabs(ev) else next((root / ev for root in roots if (root / ev).is_file()), Path(pdir) / ev)
            if Path(ev).suffix.lower() not in EVIDENCE_EXTS:
                out.append(f"R2: surface {s['name']!r} evidence {ev} is not a playwright-cli screenshot or snapshot ({' '.join(EVIDENCE_EXTS)})")
            elif not p.is_file():
                out.append(f"R2: surface {s['name']!r} evidence {ev} does not exist")
            elif newest is not None and p.stat().st_mtime <= newest:
                out.append(f"R2: surface {s['name']!r} evidence {ev} is stale: written before the head commit; walk the tip again")
    return out


def _r3(rec, done: list) -> list:
    out = []
    entries = rec.get("unchanged") or []
    for s in done:
        if unchanged_none(s.get("plan") or ""):
            continue
        mine = [u for u in entries if u["slice"] == s["id"]]
        if not mine:
            out.append(f"R3: {s['id']} has no unchanged entry: run its plan's unchanged case on the base and the head and record "
                       f"{{slice, case, run, base, head}} (or its plan's ## Claims and contracts says Unchanged: none -- <why>)")
        for u in mine:
            base, head = u["base"].strip(), u["head"].strip()
            if not base or not head:
                out.append(f"R3: {s['id']}'s unchanged case {_short(u['case'], 60)!r} has an empty {'base' if not base else 'head'} result")
            elif base != head:
                out.append(f"R3: {s['id']}'s unchanged case {_short(u['case'], 60)!r} differs: base={_short(base)!r} head={_short(head)!r}")
    return out


def _r4(done: list) -> list:
    out = []
    for s in done:
        block = claims_block(s.get("result") or "")
        if block is None:
            out.append(f"R4: {s['id']}'s result.md has no claims field: list each claim with the run behind it")
            continue
        for item in unread_contracts(block):
            out.append(f"L1: {s['id']}'s claims list an external contract still unread: {_short(item)!r}: "
                       f"name its run (run: <command> -> <what it printed>) or the vendor's page")
    return out


def unchanged_none(plan: str) -> bool:
    """True when the plan's own `## Claims and contracts` holds the item `Unchanged: none -- <why>` (a quotation of
    it elsewhere, or mid-line, does not count)."""
    m = CLAIMS_SECTION_RE.search(plan or "")
    if not m:
        return False
    section = plan[m.end():]
    nxt = re.search(r"^##[ \t]", section, re.M)
    return bool(UNCHANGED_NONE_RE.search(section[:nxt.start()] if nxt else section))


def _item(lines: list, i: int, indent: int) -> list:
    """Line i and its continuation: the lines after it indented deeper than `indent` (blank lines kept)."""
    out = [lines[i]]
    for line in lines[i + 1:]:
        if line.strip() and len(line) - len(line.lstrip(" \t")) <= indent:
            break
        out.append(line)
    return out


def unread_contracts(block: str) -> list:
    """The `External contract` items of a claims block still unread: marked `unread`, naming no run (`run:`) and no
    vendor URL, and not `none`. A bare `External contracts:` heading's nested items are each one contract."""
    lines = (block or "").splitlines()
    out = []
    for i, line in enumerate(lines):
        m = CONTRACT_ITEM_RE.match(line)
        if not m:
            continue
        indent = len(m.group(1).expandtabs())
        item = _item(lines, i, indent)
        what = m.group(2).replace("**", "").strip()
        parts = [item]
        if not what and len(item) > 1:
            subs = [j for j in range(1, len(item)) if LIST_ITEM_RE.match(item[j])]
            if subs:
                sub_indent = min(len(LIST_ITEM_RE.match(item[j]).group(1).expandtabs()) for j in subs)
                parts = [_item(item, j, sub_indent) for j in subs
                         if len(LIST_ITEM_RE.match(item[j]).group(1).expandtabs()) == sub_indent]
        for part in parts:
            text = " ".join(" ".join(part).split())
            head = CONTRACT_ITEM_RE.match(part[0])
            own = (head.group(2) if head else LIST_ITEM_RE.sub("", part[0])).replace("**", "").strip()
            if re.match(r"none\b", own, re.I) or CONTRACT_READ_RE.search(text) or not UNREAD_RE.search(text):
                continue
            out.append(text.replace("**", "").lstrip("-*+ "))
    return out


# ------------------------------------------------------------------------------------------------ pr check claims


def _norm(text: str) -> str:
    return " ".join(str(text).replace("`", "").replace("*", "").split()).lower()


def proof_path(proof: str) -> str:
    """The file a proof names: `path`, `path:12`, `path:12-20` or `path::test_name` all name `path`."""
    p = proof.strip().strip("`")
    p = p.split("::", 1)[0]
    return re.sub(r":\d+(?:-\d+)?$", "", p).strip()


def check_claims(rec, *, body_names: tuple, body_text: str, changed: set, at_head, other_bodies: tuple = ()) -> tuple:
    """(lines, ok) for `pr check`'s claims= on a phase's body: each R.claims entry for this body quotes the body and
    names a proof that is a changed file or a test at head (`at_head(path)` -> bool); `{body, none: "<why>"}` says the
    body makes no behaviour claim; a body with no entry fails. An entry naming no body is this body's on a one-body
    phase; with `other_bodies` (the phase's other bodies' texts) it is the entry of each body that quotes it, and of
    this one when none does."""
    if rec is None:
        return [f"claims=fail (no {RECORD_REL}: each behaviour claim the body makes goes in R.claims with its proof)"], False
    body = _norm(body_text)
    others = [_norm(t) for t in other_bodies]

    def mine(c) -> bool:
        if _str(c.get("body")):
            return c["body"].strip() in body_names
        if not others or "none" in c:
            return True
        quote = _norm(c.get("text") or "")
        return quote in body or not any(quote in o for o in others)

    entries = [c for c in (rec.get("claims") or []) if isinstance(c, dict) and mine(c)]
    nones = [c for c in entries if "none" in c]
    claims = [c for c in entries if "none" not in c]
    if not entries:
        return [f"claims=fail (R.claims has no entry for {body_names[0]}: quote each behaviour claim the body makes, with its proof; "
                f'or {{"body": "{body_names[0]}", "none": "<why>"}} when it makes none)'], False
    if nones and claims:
        return [f"claims=fail (R.claims says {body_names[0]} makes no behaviour claim (none) and lists {len(claims)} for it: keep one)"], False
    if nones:
        return [f"claims=pass none ({_short(nones[0].get('none') or '', 80)})"], True
    bad = []
    for c in claims:
        text, proof = c.get("text") or "", c.get("proof") or ""
        if not _str(text) or _norm(text) not in body:
            bad.append(f"claim_fail=quote not in the body: {_short(text, 80)!r}")
            continue
        path = proof_path(proof)
        if not path or not at_head(path):
            bad.append(f"claim_fail=proof {proof!r} does not exist at head (claim {_short(text, 60)!r})")
        elif path not in changed and not TEST_PATH_RE.search(path):
            bad.append(f"claim_fail=proof {path} is neither a file the branch changed nor a test (claim {_short(text, 60)!r})")
    if bad:
        return [f"claims=fail {len(claims) - len(bad)}/{len(claims)} backed"] + bad, False
    return [f"claims=pass {len(claims)}/{len(claims)} backed"], True
