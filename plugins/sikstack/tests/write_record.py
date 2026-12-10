#!/usr/bin/env python3
"""The smoke suite's pass-record fixture: write a valid `topics/review-record.json` for a phase, at its tip.

    python3 tests/write_record.py <P> [--kind review|read] [--merge '<json object>']   (run inside the workspace)

`heads` is `phase scope <P> --json`'s tip in every repo it read (`host` for a single-repo install); the code read is
skipped with the operator's words; every done implementation or fix slice gets an equal unchanged entry. `--merge`
replaces top-level keys (a test's own rulings, surfaces, claims...). Prints the record's path. Python 3.9 stdlib.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ENG = Path(__file__).resolve().parents[1] / "scripts" / "workflow.py"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("phase")
    ap.add_argument("--kind", default="review")
    ap.add_argument("--merge", default="{}")
    a = ap.parse_args()
    here = Path.cwd().resolve()
    ws = next((d / ".sikstack" for d in (here, *here.parents) if (d / ".sikstack").is_dir()), None)
    if here.name == ".sikstack":
        ws = here
    if ws is None:
        print("write_record: no .sikstack/ here or above")
        return 2
    proc = subprocess.run([sys.executable, str(ENG), "phase", "scope", a.phase, "--json"], capture_output=True, text=True)
    if proc.returncode != 0:
        print(f"write_record: phase scope failed: {proc.stdout}{proc.stderr}")
        return 2
    out = json.loads(proc.stdout)
    heads = {}
    for block in out.get("repos") or []:
        if block.get("head"):
            heads[block["name"]] = block["head"]
    if out.get("head"):
        heads["host"] = out["head"]
    pdir = ws / "works" / "phases" / "active" / a.phase
    unchanged = []
    for sdir in sorted((pdir / "slices").iterdir()) if (pdir / "slices").is_dir() else []:
        try:
            s = json.loads((sdir / "slice.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if s.get("kind") in ("implementation", "fix") and s.get("status") == "done":
            unchanged.append({"slice": s["id"], "case": "fixture", "run": "true", "base": "same", "head": "same"})
    rec = {"kind": a.kind, "heads": heads or {"host": "0000000"}, "code_reader": {"skipped": 'operator: "fixture"'},
           "rulings": [], "surfaces": [], "unchanged": unchanged, "claims": []}
    rec.update(json.loads(a.merge))
    (pdir / "topics").mkdir(parents=True, exist_ok=True)
    path = pdir / "topics" / "review-record.json"
    path.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    print(os.path.relpath(path, here))
    return 0


if __name__ == "__main__":
    sys.exit(main())
