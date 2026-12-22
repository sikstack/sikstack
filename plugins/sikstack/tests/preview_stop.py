#!/usr/bin/env python3
"""The smoke suite's stopped-preview fixture: run `pr preview` in-process with one write point stopped, and read what
a branch's `previews` entry names. Run inside the workspace's host; Python 3.9 stdlib.

    python3 tests/preview_stop.py run <stop> <pr preview args...>
    python3 tests/preview_stop.py snap|same|clean <P> <snapshot json>

    python3 tests/preview_stop.py pinned <P> <fake server>

`run` stops: lib_ok (a Library save that succeeds: a fake answer, nothing stopped), save_int (Ctrl-C during the save),
save_kill (SIGKILL during the save), lib_entry (the save succeeds, then phase.json's write fails), local
(no Library: the local file, nothing stopped), local_md (no Library: the local file's write fails), local_entry (no
Library: phase.json's write fails after it), local_kill (no Library: SIGKILL at phase.json's write). The landed_* stops
save for real (the workspace's link and key, the fake sikstack keeping each version) and stop once the save has landed:
landed_int (Ctrl-C), landed_kill (SIGKILL), landed_entry (phase.json's write fails), landed_rel (the answer's path is
no Library path: a failed save, nothing stopped). It prints `rc=<n>` (130 Ctrl-C, 74 OSError, 1 a refusal).
`snap` writes the entries and the sha256 of every file each names; `same` prints SAME when they and those bytes are
unchanged (else MIXED and what moved), then each branch's `preview_match`; `clean` prints CLEAN when topics holds no
file (the body files aside) that no entry names, else ORPHANS. `pinned` prints, per entry, `PINNED v<n>/<newest>` when
the fake's version <n> of the entry's document holds the entry's title and the bytes of its screenshots' copies (by
name), `LOCAL` for a local entry, else `UNPINNED` and what differs.
"""
import errno
import hashlib
import json
import os
import signal
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import workflow  # noqa: E402
import wf_pr_preview  # noqa: E402


def _fail(*_a, **_k):
    raise OSError(errno.ENOSPC, "No space left on device (a stopped-preview fixture)")


def _kill(*_a, **_k):
    os.kill(os.getpid(), signal.SIGKILL)


def _ok_save(server, org, project, doc, slug, rel_path, shots, source_repo, cred=None):
    rel = rel_path or f"{project}/2026-12-15-{slug}.md"
    return {"rel_path": rel, "url": f"{server}/r/{rel}", "version": 2, "share": "members"}


def _interrupt(*_a, **_k):
    raise KeyboardInterrupt("Ctrl-C during the Library save")


def _landed(stop: str):
    """The real save, then the stop once it has landed (module docstring: the landed_* stops)."""
    real = wf_pr_preview._save

    def save(*a, **k):
        payload = real(*a, **k)
        if stop == "landed_int":
            raise KeyboardInterrupt("Ctrl-C after the Library save landed")
        if stop == "landed_kill":
            _kill()
        return {**payload, "rel_path": "no library path"} if stop == "landed_rel" else payload
    return save


def run(stop: str, argv: list) -> int:
    lib = stop in ("lib_ok", "save_int", "save_kill", "lib_entry")
    if not stop.startswith("landed_"):
        wf_pr_preview._library_target = ((lambda: ("http://127.0.0.1:9", "org-1", "toy-project", None, None)) if lib
                                         else (lambda: (None, None, None, "a stopped-preview fixture: no Library", None)))
    saves = {"lib_ok": _ok_save, "save_int": _interrupt, "save_kill": _kill, "lib_entry": _ok_save}
    saves.update({s: _landed(s) for s in ("landed_int", "landed_kill", "landed_entry", "landed_rel")})
    if stop in saves:
        wf_pr_preview._save = saves[stop]
    if stop in ("lib_entry", "local_entry", "landed_entry"):
        wf_pr_preview.write_json = _fail
    elif stop == "local_kill":
        wf_pr_preview.write_json = _kill
    elif stop == "local_md":
        add = wf_pr_preview._add
        wf_pr_preview._add = lambda dest, blob: _fail() if dest.suffix == ".md" else add(dest, blob)
    elif stop not in saves and stop != "local":
        raise SystemExit(f"preview_stop.py: unknown stop {stop}")
    try:
        rc = workflow.main(["pr", "preview", *argv])
    except KeyboardInterrupt:
        rc = 130
    except OSError:
        rc = 74
    except SystemExit as exc:
        print(exc.code)
        rc = 1
    print(f"rc={rc}")
    return 0


def read(mode: str, phase: str, snap_path: str) -> int:
    from wf_model import read_json
    from wf_phases import require_phase
    from wf_pr import phase_pr
    pdir = require_phase(phase)
    data = read_json(pdir / "phase.json")
    previews = data.get("previews") or []

    def named(e):
        return [s["path"] for s in e.get("shots") or []] + ([e["path"]] if e.get("path") else [])

    def sha(rel):
        try:
            return hashlib.sha256((pdir / rel).read_bytes()).hexdigest()
        except OSError:
            return None
    if mode == "pinned":
        import urllib.request
        docs = json.load(urllib.request.urlopen(snap_path + "/_fake/documents"))["documents"]
        for e in previews:
            if not e.get("rel_path"):
                print("LOCAL")
                continue
            versions = next((d["versions"] for d in docs if d["rel_path"] == e["rel_path"]), [])
            v = e.get("version")
            held = versions[v - 1] if isinstance(v, int) and 1 <= v <= len(versions) else {}
            want = {"title": "PR preview: " + e["title"], "shots": {s["name"]: sha(s["path"]) for s in e["shots"]}}
            got = {"title": held.get("title"), "shots": held.get("asset_sha256") or {}}
            print(f"PINNED v{v}/{len(versions)}" if got == want else f"UNPINNED v{v}/{len(versions)} {got} != {want}")
    elif mode == "snap":
        json.dump([{"entry": e, "files": {r: sha(r) for r in named(e)}} for e in previews], open(snap_path, "w"))
    elif mode == "same":
        snap = json.load(open(snap_path))
        moved = [] if [s["entry"] for s in snap] == previews else ["the entries"]
        moved += [r for s in snap for r, h in s["files"].items() if sha(r) != h]
        print("SAME" if not moved else f"MIXED {moved}")
        for e in phase_pr(data)["branches"]:
            state, changed, _latest = wf_pr_preview.preview_match(pdir, data, e)
            print(f"preview_match {e['branch']}: {state} {changed}")
    else:
        keep = {r for e in previews for r in named(e)}
        orphans = sorted(f"topics/{p.name}" for p in (pdir / "topics").iterdir()
                         if not p.name.startswith("pr-body") and f"topics/{p.name}" not in keep)
        print("CLEAN" if not orphans else f"ORPHANS {orphans}")
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    sys.exit(run(a[1], a[2:]) if a and a[0] == "run" else read(a[0], a[1], a[2]))
