#!/usr/bin/env python3
"""The keep of a code reader's output in a phase: the `sikstack-adapter keep-read <file> <phase folder>` command that
`read-code/SKILL.md` and `review-phase/SKILL.md` name, read from each skill and run as written (`<file>` the reader's
findings file in its own output folder, `<phase folder>` a scratch phase folder), through the plugin's bin/:

- fresh: the file lands at `topics/<name>.md` and the probe at `topics/repro/<stem>/C01.py`, no nested `repro/`, and
  the kept `run` (`python3 topics/repro/<stem>/C01.py {host}`, wf_record's docstring) exits the probe's 1, not 2;
- a second read at one head (read-code then the review at one tip; one with fewer probes; one with the same ids): the
  read replaces the earlier one whole. Its stem's folder holds exactly the new read's probes, the record keeps only
  the new read's rulings for that file, and every `run` the record keeps runs the probe of the finding it was
  written for;
- a failed read (no or an empty findings file, a partial `repro/`): exit 1, nothing kept; its retry keeps its own;
- the same output folder twice, and one already holding a folder named like the stem (the nesting and the collision
  of feedback 7b27ad15): still unnested, exactly the new read's probes;
- another stem: its folder and its carried `run` are untouched, and the run still exits its probe's code;
- none: a reader that left no `repro/` (no findings) fails nothing, and keeps no probe even where an earlier read
  at that head had some;
- two readers: on a multi-repo phase each reader's own folder keeps its own probes, so each stem's run is its own.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 56, or alone:

    python3 plugins/sikstack/tests/repro_copy_test.py [<plugin folder>]"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()
SKILLS = ("skills/read-code/SKILL.md", "skills/review-phase/SKILL.md")
ENV = {**os.environ, "PATH": f"{PLUGIN / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}"}  # the plugin's bin/ first
FAILED = []


def check(name: str, ok: bool, detail="") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + ("" if ok else f"\n  {detail}"))
    if not ok:
        FAILED.append(name)


def named_command(rel: str) -> str:
    """The backticked `sikstack-adapter keep-read ...` command the skill's body names (whitespace flattened)."""
    flat = " ".join((PLUGIN / rel).read_text(encoding="utf-8").split("\n---\n", 1)[-1].split())
    return next((c for c in re.findall(r"`([^`]+)`", flat) if c.startswith("sikstack-adapter keep-read ")), "")


def probe(ident: str, code: int) -> str:
    """A probe that names the finding it was written for, then exits its code."""
    return f"import sys\nprint({ident!r})\nsys.exit({code})\n"


class Phase:
    """A scratch phase folder, the readers' output folders beside it, and the record's rulings as wf_record's
    docstring has a review write them: a read replaces the rulings of its own findings file and carries every other."""

    def __init__(self, root: Path, cmd: str):
        self.root, self.cmd, self.n = root, cmd, 0
        self.dir = root / "phase"
        (self.dir / "topics").mkdir(parents=True)
        self.host = root / "host"
        self.host.mkdir()
        self.rulings = []  # (stem, id, ident, expected exit)

    def read(self, stem: str, probes: dict, rule: bool = True, out: Path = None, findings: str = None) -> int:
        """One reader's return, kept by the skill's command as written; its exit code. `probes`: {id: (ident, code)}.
        `rule`: the read is ruled (a failed one is not). `out`: the reader's output folder (default: a new one).
        `findings`: the findings file's text (None: a normal one; "": an empty file; "-": none written)."""
        if out is None:
            self.n += 1
            out = self.root / f"r{self.n}"
        out.mkdir(exist_ok=True)
        f = out / f"{stem}.md"
        if findings != "-":
            f.write_text("### C01 · failure path · major · confirmed\n\n**Reproduction.** repro/C01.py\n"
                         if findings is None else findings, encoding="utf-8")
        if (out / "repro").exists():
            shutil.rmtree(out / "repro")  # the reader's own output folder: its probes are this read's alone
        if probes:
            (out / "repro").mkdir()
            for cid, (ident, code) in probes.items():
                (out / "repro" / f"{cid}.py").write_text(probe(ident, code), encoding="utf-8")
        cmd = self.cmd.replace("<file>", shlex.quote(str(f))).replace("<phase folder>", shlex.quote(str(self.dir)))
        rc = subprocess.run(["bash", "-c", cmd], cwd=self.root, capture_output=True, env=ENV).returncode
        if rule and rc == 0:
            self.rulings = [r for r in self.rulings if r[0] != stem]
            self.rulings += [(stem, cid, ident, code) for cid, (ident, code) in probes.items()]
        return rc

    def run(self, stem: str, cid: str):
        """The kept `run`, as wf_record's docstring writes it, from the phase folder with `{host}` filled."""
        cmd = f"python3 topics/repro/{stem}/{cid}.py {{host}}".replace("{host}", str(self.host))
        p = subprocess.run(["bash", "-c", cmd], cwd=self.dir, capture_output=True, text=True)
        return p.stdout.strip(), p.returncode

    def kept(self, stem: str) -> dict:
        d = self.dir / "topics/repro" / stem
        return {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()} if d.is_dir() else {}

    def wrong_runs(self) -> list:
        """Every kept ruling whose `run` does not run the probe of its own finding."""
        return [(s, c, i, e, self.run(s, c)) for s, c, i, e in self.rulings if self.run(s, c) != (i, e)]


def main() -> int:
    for rel in SKILLS:
        cmd = named_command(rel)
        check(f"{rel}: names `sikstack-adapter keep-read <file> <phase folder>`", "<file>" in cmd and "<phase folder>" in cmd, cmd)
        leftover = re.findall(r"<(?!file>|phase folder>)[^>]*>", cmd)
        check(f"{rel}: the command names only <file> and <phase folder>", not leftover, leftover)
        if not cmd or leftover:
            continue
        S, T = "code-read-abc1234", "code-read-0f0f0f0"
        tmp = Path(tempfile.mkdtemp())
        try:
            # fresh
            ph = Phase(tmp / "fresh", cmd)
            rc = ph.read(S, {"C01": ("S read 1 C01", 1)})
            check(f"{rel}: fresh: exits 0", rc == 0, rc)
            check(f"{rel}: fresh: the findings file lands at topics/<name>.md", (ph.dir / "topics" / f"{S}.md").is_file())
            check(f"{rel}: fresh: lands at topics/repro/<stem>/C01.py, not nested", list(ph.kept(S)) == ["C01.py"], list(ph.kept(S)))
            check(f"{rel}: fresh: the kept run exits the probe's 1", ph.run(S, "C01") == ("S read 1 C01", 1), ph.run(S, "C01"))

            # an earlier round's stem T is kept; read-code reads the tip (stem S), then the review reads it again,
            # with fewer probes and an id the first read used for another finding
            ph = Phase(tmp / "second", cmd)
            ph.read(T, {"C01": ("T C01", 1), "C02": ("T C02", 0)})
            t_before = ph.kept(T)
            ph.read(S, {"C01": ("S read 1 C01", 1), "C02": ("S read 1 C02", 1)})
            rc = ph.read(S, {"C01": ("S read 2 C01", 0)})
            check(f"{rel}: second read: exits 0", rc == 0, rc)
            check(f"{rel}: second read: the stem's folder holds exactly the new read's probes, nothing left over",
                  ph.kept(S) == {"C01.py": probe("S read 2 C01", 0).encode()}, list(ph.kept(S)))
            check(f"{rel}: second read: every kept run runs its own finding's probe", not ph.wrong_runs(), ph.wrong_runs())
            check(f"{rel}: another stem: its folder is untouched", ph.kept(T) == t_before, list(ph.kept(T)))
            check(f"{rel}: another stem: its carried runs still exit their probes' codes",
                  [ph.run(T, c) for c in ("C01", "C02")] == [("T C01", 1), ("T C02", 0)], [ph.run(T, c) for c in ("C01", "C02")])

            # a failed read (an empty findings file, then none, each with a partial repro/), then its retry
            ph = Phase(tmp / "retry", cmd)
            rcs = [ph.read(S, {"C01": ("failed C01", 1), "C03": ("failed C03", 1)}, rule=False, findings=x) for x in ("", "-")]
            check(f"{rel}: a failed read (empty, missing): exit 1, nothing kept",
                  rcs == [1, 1] and not ph.kept(S) and not (ph.dir / "topics" / f"{S}.md").exists(), (rcs, list(ph.kept(S))))
            rc = ph.read(S, {"C01": ("retry C01", 1), "C02": ("retry C02", 0)})
            check(f"{rel}: retry: exits 0", rc == 0, rc)
            check(f"{rel}: retry: the stem's folder holds exactly the retry's probes", sorted(ph.kept(S)) == ["C01.py", "C02.py"], list(ph.kept(S)))
            check(f"{rel}: retry: every kept run runs its own finding's probe", not ph.wrong_runs(), ph.wrong_runs())

            # the same output folder twice, and one already holding a folder named like the stem (7b27ad15)
            ph = Phase(tmp / "same", cmd)
            same = tmp / "same" / "out"
            ph.read(S, {"C01": ("same 1 C01", 1), "C02": ("same 1 C02", 1)}, out=same)
            rc = ph.read(S, {"C01": ("same 2 C01", 0)}, out=same)
            check(f"{rel}: the same output folder twice: exactly the second read's probes, unnested",
                  rc == 0 and ph.kept(S) == {"C01.py": probe("same 2 C01", 0).encode()} and not ph.wrong_runs(), (rc, list(ph.kept(S))))
            (same / S).mkdir(exist_ok=True)
            (same / S / "C09.py").write_text(probe("stray", 1), encoding="utf-8")
            rc = ph.read(S, {"C01": ("same 3 C01", 1)}, out=same)
            check(f"{rel}: an output folder already holding <stem>/: exactly the new read's probes, unnested",
                  rc == 0 and ph.kept(S) == {"C01.py": probe("same 3 C01", 1).encode()} and not ph.wrong_runs(), (rc, list(ph.kept(S))))

            # none: no repro/ at a fresh stem, then at a stem an earlier read kept probes in
            ph = Phase(tmp / "none", cmd)
            rc = ph.read("code-read-def5678", {})
            check(f"{rel}: none: no repro/ fails nothing", rc == 0, rc)
            check(f"{rel}: none: keeps no probe", not ph.kept("code-read-def5678"))
            ph.read(S, {"C01": ("S read 1 C01", 1)})
            rc = ph.read(S, {})
            check(f"{rel}: none after a read: fails nothing and keeps none of the earlier probes",
                  rc == 0 and not ph.kept(S) and not ph.wrong_runs(), (rc, list(ph.kept(S))))

            # two readers on a multi-repo phase
            ph = Phase(tmp / "two", cmd)
            pairs = (("code-read-alpha-aaaaaaa", 1), ("code-read-beta-bbbbbbb", 0))
            for stem, code in pairs:
                ph.read(stem, {"C01": (stem, code)})
            check(f"{rel}: two readers: each stem's run is its own reader's probe", not ph.wrong_runs(), ph.wrong_runs())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"repro copy: {len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
