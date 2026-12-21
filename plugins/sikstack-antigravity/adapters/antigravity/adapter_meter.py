"""Antigravity adapter `meter`: token and request counts from Antigravity's transcript logs.

Reads `<appDataDir>/brain/<conversation-id>/.system_generated/logs/transcript_full.jsonl`
(falling back to `transcript.jsonl`), sums `PLANNER_RESPONSE` entries (`model`, `input_tokens`,
`cache_read_tokens`, `output_tokens`), attributes subagent conversations to slices via their first
prompt (`slice: <id>` or slice id), and prints slice verdicts from `result.md` / `slice.json`."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from wf_store import HOST_ROOT, ROOT
from wf_model import ACTIVE, ARCHIVED, PHASE_ID_PATTERN, SLICE_SUFFIX_PATTERN, read_json
import wf_cold

METER_SLICE_LINE_RE = re.compile(rf"(?im)^[\s>*`-]*slice[`*]*\s*:\s*[`*]*({PHASE_ID_PATTERN}\.{SLICE_SUFFIX_PATTERN})")
METER_SLICE_ID_RE = re.compile(rf"\b{PHASE_ID_PATTERN}\.{SLICE_SUFFIX_PATTERN}\b")
METER_VERDICT_RE = re.compile(r"(?im)^[\s>*-]*[`*_]*(status|verdict)[`*_]*\s*:\s*[`*_]*([a-z][a-z_]*)")


def _discover_transcript_files(explicit_dirs=None) -> list[Path]:
    roots = []
    if explicit_dirs:
        roots = [Path(d).expanduser() for d in explicit_dirs]
    else:
        gemini = Path(os.environ.get("ANTIGRAVITY_GEMINI_DIR") or Path.home() / ".gemini")
        if gemini.is_dir():
            for child in sorted(gemini.iterdir()):
                brain = child / "brain"
                if child.name.startswith("antigravity") and brain.is_dir():
                    roots.append(brain)
    files: list[Path] = []
    for base in roots:
        if base.is_file() and base.suffix == ".jsonl":
            files.append(base)
            continue
        if not base.is_dir():
            continue
        # Direct *.jsonl inside --transcripts dir, or <brain>/<conv>/.system_generated/logs/transcript*.jsonl
        direct = sorted(base.glob("*.jsonl"))
        if direct:
            files.extend(direct)
            continue
        for conv in sorted(base.iterdir()):
            logs = conv / ".system_generated" / "logs"
            full = logs / "transcript_full.jsonl"
            compact = logs / "transcript.jsonl"
            if full.is_file():
                files.append(full)
            elif compact.is_file():
                files.append(compact)
    return files


def _slice_verdicts(phase=None, slice_id=None) -> dict:
    out = {}
    archived = sorted(wf_cold.archived_glob("*/slices/*/slice.json", siblings=("result.md",)), key=wf_cold.truth_rel)
    for root in (ACTIVE, ARCHIVED):
        items = sorted(root.glob("*/slices/*/slice.json")) if root is ACTIVE and root.is_dir() else ([] if root is ACTIVE else archived)
        for sj in items:
            try:
                data = read_json(sj)
            except (OSError, ValueError):
                continue
            sid = data.get("id") if isinstance(data, dict) else None
            if not isinstance(sid, str):
                continue
            if slice_id and sid != slice_id:
                continue
            if phase and sid.split(".", 1)[0] != phase:
                continue
            verdict, source = None, "slice.json"
            result = sj.parent / "result.md"
            if result.is_file():
                found = [v.lower() for k, v in METER_VERDICT_RE.findall(result.read_text(encoding="utf-8", errors="replace"))
                         if k.lower() == "status"]
                if found:
                    verdict, source = found[0], "result.md"
            out[sid] = (data.get("kind") or "unset", verdict or str(data.get("status") or "?"), source)
    return out


def _new_bucket() -> dict:
    return {"requests": 0, "input_tokens": 0, "cache_read_tokens": 0, "output_tokens": 0, "models": {}}


def _add_entry(bucket: dict, model: str, inp: int, cache: int, out: int) -> None:
    bucket["requests"] += 1
    bucket["input_tokens"] += inp
    bucket["cache_read_tokens"] += cache
    bucket["output_tokens"] += out
    bucket["models"][model] = bucket["models"].get(model, 0) + 1


def _scan_transcript(path: Path, repo_marker: str | None) -> tuple[bool, str | None, dict]:
    """Return (matches_repo, attributed_slice_id, bucket) for one transcript file."""
    bucket = _new_bucket()
    matched = repo_marker is None
    slice_id = None
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False, None, bucket
    for raw in lines:
        if not raw.strip():
            continue
        if not matched and repo_marker and repo_marker in raw:
            matched = True
        try:
            step = json.loads(raw)
        except ValueError:
            continue
        stype = step.get("type")
        if slice_id is None and stype in ("USER_INPUT", "SYSTEM_MESSAGE"):
            content = step.get("content") or ""
            m = METER_SLICE_LINE_RE.search(content) or METER_SLICE_ID_RE.search(content)
            if m:
                slice_id = m.group(1) if m.lastindex else m.group(0)
        if stype == "PLANNER_RESPONSE":
            inp = int(step.get("input_tokens") or 0)
            cache = int(step.get("cache_read_tokens") or 0)
            out = int(step.get("output_tokens") or 0)
            if inp or cache or out or step.get("model"):
                _add_entry(bucket, str(step.get("model") or "unknown"), inp, cache, out)
    return matched, slice_id, bucket


def cmd_meter(args) -> None:
    phase = args.phase
    slice_id = args.slice
    verdicts = _slice_verdicts(phase=phase, slice_id=slice_id)
    explicit = args.transcripts or None
    repo_root = str((HOST_ROOT if HOST_ROOT is not None else ROOT.parent).resolve())
    marker = None if explicit else repo_root

    by_slice: dict[str, dict] = {}
    unattributed = _new_bucket()
    scanned = 0

    for tf in _discover_transcript_files(explicit):
        matched, sid, b = _scan_transcript(tf, marker)
        if not matched or b["requests"] == 0:
            continue
        scanned += 1
        if sid and (not slice_id or sid == slice_id) and (not phase or sid.split(".", 1)[0] == phase):
            dst = by_slice.setdefault(sid, _new_bucket())
        elif not slice_id and not phase:
            dst = unattributed
        else:
            continue
        dst["requests"] += b["requests"]
        dst["input_tokens"] += b["input_tokens"]
        dst["cache_read_tokens"] += b["cache_read_tokens"]
        dst["output_tokens"] += b["output_tokens"]
        for m, cnt in b["models"].items():
            dst["models"][m] = dst["models"].get(m, 0) + cnt

    if args.json:
        print(json.dumps({
            "harness": "antigravity",
            "transcripts_matched": scanned,
            "slices": by_slice,
            "unattributed": unattributed,
            "verdicts": {k: {"kind": v[0], "verdict": v[1], "source": v[2]} for k, v in verdicts.items()},
        }, indent=2))
        return

    print(f"meter (antigravity): {scanned} transcript(s) matched")
    if by_slice:
        print("slice  requests  input_tokens  cache_read  output_tokens  models")
        for sid, b in sorted(by_slice.items()):
            models = ",".join(f"{k}x{v}" for k, v in sorted(b["models"].items()))
            print(f"{sid}  {b['requests']}  {b['input_tokens']}  {b['cache_read_tokens']}  {b['output_tokens']}  {models}")
    if unattributed["requests"]:
        models = ",".join(f"{k}x{v}" for k, v in sorted(unattributed["models"].items()))
        print(f"unattributed  {unattributed['requests']}  {unattributed['input_tokens']}  "
              f"{unattributed['cache_read_tokens']}  {unattributed['output_tokens']}  {models}")
    if verdicts:
        print("verdicts:")
        for sid, (kind, verdict, src) in sorted(verdicts.items()):
            print(f"  {sid}  kind={kind}  verdict={verdict}  source={src}")
