#!/usr/bin/env python3
"""The copy of the code reader's probes into a phase: the `mkdir`, `mv` and `cp` commands that `read-code/SKILL.md`
and `review-phase/SKILL.md` name, in the sentence naming `topics/repro/`, read from each skill and run as written
(`<tmp>` the reader's own output folder, `<stem>` its findings file's name less `.md`) in a scratch phase folder:

- fresh: the probe lands at `topics/repro/<stem>/C01.py`, no nested `repro/`, and the kept `run`
  (`python3 topics/repro/<stem>/C01.py {host}`, wf_record's docstring) exits the probe's 1, not 2;
- a second read at one head (read-code then the review at one tip; a failed read, then its retry; one with fewer
  probes; one with the same ids): the read replaces the earlier one whole, as wf_record's docstring says. Its stem's
  folder holds exactly the new read's probes, the record keeps only the new read's rulings for that file, and every
  `run` the record keeps runs the probe of the finding it was written for;
- another stem: its folder and its carried `run` are untouched, and the run still exits its probe's code;
- none: a reader that left no `repro/` (no findings) fails no command, and keeps no file even where an earlier read
  at that head had some;
- two readers: on a multi-repo phase each reader's own folder keeps its own probes, so each stem's run is its own;
- pointer: the findings file's `repro/C01.py`, read by wf_record's docstring rule, is the kept file.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 56, or alone:

    python3 plugins/sikstack/tests/repro_copy_test.py [<plugin folder>]"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()
SKILLS = ("skills/read-code/SKILL.md", "skills/review-phase/SKILL.md")
REPLACES = ("A read at a head where a findings file of that name is already kept replaces that read whole: its "
            "findings file, its `topics/repro/<stem>/` folder and its rulings.")
CARRIES = "Every rewrite of the record carries each other earlier ruling, its `run` verbatim."
FAILED = []


def check(name: str, ok: bool, detail="") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + ("" if ok else f"\n  {detail}"))
    if not ok:
        FAILED.append(name)


def named_commands(rel: str) -> list:
    """The backticked `mkdir`/`mv`/`cp` commands of the body's first sentence naming `topics/repro/`."""
    flat = " ".join((PLUGIN / rel).read_text(encoding="utf-8").split("\n---\n", 1)[-1].split())
    sentence = next((s for s in re.split(r"(?<=[.;])\s+(?=[A-Z*\d])", flat) if "topics/repro/" in s), "")
    return [c for c in re.findall(r"`([^`]+)`", sentence) if c.split(" ", 1)[0] in ("mkdir", "mv", "cp")]


def probe(ident: str, code: int) -> str:
    """A probe that names the finding it was written for, then exits its code."""
    return f"import sys\nprint({ident!r})\nsys.exit({code})\n"


class Phase:
    """A scratch phase folder, the readers' output folders beside it, and the record's rulings as wf_record's
    docstring has a review write them: with its replace sentence a read replaces the rulings of its own findings
    file and carries every other; without it (the rule before) every earlier ruling is carried."""

    def __init__(self, root: Path, cmds: list, replaces: bool):
        self.root, self.cmds, self.n, self.replaces = root, cmds, 0, replaces
        self.dir = root / "phase"
        (self.dir / "topics").mkdir(parents=True)
        self.host = root / "host"
        self.host.mkdir()
        self.rulings = []  # (stem, id, ident, expected exit)

    def read(self, stem: str, probes: dict, rule: bool = True) -> list:
        """One reader's return, copied by the skill's commands from the phase folder; the commands' exit codes.
        `probes`: {id: (ident, code)}. `rule`: the read is ruled (a failed read is not)."""
        self.n += 1
        out = self.root / f"r{self.n}"
        out.mkdir()
        (out / f"{stem}.md").write_text("### C01 · failure path · major · confirmed\n\n**Reproduction.** repro/C01.py\n",
                                        encoding="utf-8")
        if probes:
            (out / "repro").mkdir()
            for cid, (ident, code) in probes.items():
                (out / "repro" / f"{cid}.py").write_text(probe(ident, code), encoding="utf-8")
        codes = []
        for c in self.cmds:
            c = c.replace("<tmp>", str(out)).replace("<stem>", stem)
            codes.append(subprocess.run(["bash", "-c", c], cwd=self.dir, capture_output=True).returncode)
        if rule:
            self.rulings = [r for r in self.rulings if r[0] != stem or not self.replaces]
            self.rulings += [(stem, cid, ident, code) for cid, (ident, code) in probes.items()]
        return codes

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
    doc = " ".join(re.search(r'^"""(.*?)"""', (PLUGIN / "scripts/wf_record.py").read_text(encoding="utf-8"), re.S)
                   .group(1).split())
    replaces = REPLACES in doc
    check("wf_record's docstring: a read at a kept head replaces that read whole", replaces)
    check("wf_record's docstring: a rewrite carries every other earlier ruling's run verbatim", CARRIES in doc)
    for rel in SKILLS:
        cmds = named_commands(rel)
        check(f"{rel}: names its copy commands", any(c.startswith("mkdir") for c in cmds) and any(c.startswith("cp") for c in cmds), cmds)
        leftover = [c for c in cmds if re.search(r"<(?!tmp>|stem>)[^>]*>", c)]
        check(f"{rel}: the commands name only <tmp> and <stem>", not leftover, leftover)
        if not cmds or leftover:
            continue
        S, T = "code-read-abc1234", "code-read-0f0f0f0"
        tmp = Path(tempfile.mkdtemp())
        try:
            # fresh
            ph = Phase(tmp / "fresh", cmds, replaces)
            codes = ph.read(S, {"C01": ("S read 1 C01", 1)})
            check(f"{rel}: fresh: every command exits 0", codes and not any(codes), codes)
            check(f"{rel}: fresh: lands at topics/repro/<stem>/C01.py, not nested", list(ph.kept(S)) == ["C01.py"], list(ph.kept(S)))
            check(f"{rel}: fresh: the kept run exits the probe's 1", ph.run(S, "C01") == ("S read 1 C01", 1), ph.run(S, "C01"))

            # cases 1, 3, 4 and 5: an earlier round's stem T is kept; read-code reads the tip (stem S), then the
            # review reads it again, with fewer probes and an id the first read used for another finding
            ph = Phase(tmp / "second", cmds, replaces)
            ph.read(T, {"C01": ("T C01", 1), "C02": ("T C02", 0)})
            t_before = ph.kept(T)
            ph.read(S, {"C01": ("S read 1 C01", 1), "C02": ("S read 1 C02", 1)})
            codes = ph.read(S, {"C01": ("S read 2 C01", 0)})
            check(f"{rel}: second read: every command exits 0", codes and not any(codes), codes)
            check(f"{rel}: second read: the stem's folder holds exactly the new read's probes, nothing left over",
                  ph.kept(S) == {"C01.py": probe("S read 2 C01", 0).encode()}, list(ph.kept(S)))
            check(f"{rel}: second read: every kept run runs its own finding's probe", not ph.wrong_runs(), ph.wrong_runs())
            check(f"{rel}: another stem: its folder is untouched", ph.kept(T) == t_before, list(ph.kept(T)))
            check(f"{rel}: another stem: its carried runs still exit their probes' codes",
                  [ph.run(T, c) for c in ("C01", "C02")] == [("T C01", 1), ("T C02", 0)], [ph.run(T, c) for c in ("C01", "C02")])

            # case 2: a failed read (its partial repro/ copied, never ruled), then its retry
            ph = Phase(tmp / "retry", cmds, replaces)
            ph.read(S, {"C01": ("failed C01", 1), "C03": ("failed C03", 1)}, rule=False)
            codes = ph.read(S, {"C01": ("retry C01", 1), "C02": ("retry C02", 0)})
            check(f"{rel}: retry: every command exits 0", codes and not any(codes), codes)
            check(f"{rel}: retry: the stem's folder holds exactly the retry's probes", sorted(ph.kept(S)) == ["C01.py", "C02.py"], list(ph.kept(S)))
            check(f"{rel}: retry: every kept run runs its own finding's probe", not ph.wrong_runs(), ph.wrong_runs())

            # none: no repro/ at a fresh stem, then at a stem an earlier read kept probes in
            ph = Phase(tmp / "none", cmds, replaces)
            codes = ph.read("code-read-def5678", {})
            check(f"{rel}: none: no repro/ fails no command", codes and not any(codes), codes)
            check(f"{rel}: none: keeps no file", not ph.kept("code-read-def5678"))
            ph.read(S, {"C01": ("S read 1 C01", 1)})
            codes = ph.read(S, {})
            check(f"{rel}: none after a read: fails no command and keeps none of the earlier probes",
                  codes and not any(codes) and not ph.kept(S) and not ph.wrong_runs(), (codes, list(ph.kept(S))))

            # two readers on a multi-repo phase
            ph = Phase(tmp / "two", cmds, replaces)
            pairs = (("code-read-alpha-aaaaaaa", 1), ("code-read-beta-bbbbbbb", 0))
            for stem, code in pairs:
                ph.read(stem, {"C01": (stem, code)})
            check(f"{rel}: two readers: each stem's run is its own reader's probe", not ph.wrong_runs(), ph.wrong_runs())

            ptr = re.search(r"the findings file's `repro/C01\.py` is `topics/repro/<its stem>/C01\.py`", doc)
            check(f"{rel}: pointer: the findings file's repro/C01.py reads as the kept file (wf_record's docstring)",
                  bool(ptr) and "repro/C01.py" in (tmp / "two/r1" / f"{pairs[0][0]}.md").read_text(encoding="utf-8")
                  and (ph.dir / "topics/repro" / pairs[0][0] / "C01.py").is_file())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"repro copy: {len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
