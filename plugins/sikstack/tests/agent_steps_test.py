#!/usr/bin/env python3
"""The steps that dispatch the reader, the critic, the drafter and the cross-reviewer, run as the skills write them:
each command is read from its page (do-whole-phase's `reference/dispatch.md` step 6, `review-phase`, `read-code`,
`design-cowork`, `create-phase`, `reference/decomposition.md`) and run through `sh` in a scratch workspace whose path
holds a space, from both adapters, against the fake `agy` and `claude` of tests/run_agent_test.py, a second run
included. Then what the pages say of when the cross-review runs, and that none offers a model that runs only when it
is named. Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 115, or alone:

    python3 plugins/sikstack/tests/agent_steps_test.py [<plugin folder>]"""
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
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_agent_test import AG, CC, Desk, FAILS, NOBC, PLUGIN, check, put, sh  # noqa: E402

SKILLS = PLUGIN / "skills"
PAGES = {"dispatch": "do-whole-phase/reference/dispatch.md", "decomposition": "do-whole-phase/reference/decomposition.md",
         "scratch": "do-whole-phase/reference/scratch.md", "review-side": "do-whole-phase/reference/review.md", "phase": "do-whole-phase/SKILL.md",
         "review": "review-phase/SKILL.md", "rounds": "review-phase/reference/rounds.md", "read-code": "read-code/SKILL.md",
         "design": "design-cowork/SKILL.md", "create": "create-phase/SKILL.md"}
TEXT = {k: " ".join((SKILLS / rel).read_text(encoding="utf-8").split()) for k, rel in PAGES.items()}
RUN = "sikstack-adapter run-agent <agent> --model <model> --effort <effort> --brief <brief> --out <output file>"
FILE = "--file <path>"
AT = {"head": "--repo <repo> --head <sha>", "tree": "--repo <repo> --working-tree", "design": "--cwd <repo>"}
KEEP = "sikstack-adapter keep-read <file> <phase folder>"
CHECK = "sikstack-adapter run-agent cross-reviewer --check"
ROUTES = {"code-reader": ("review", "sikstack-adapter route --code --phase <P>"),
          "cross-reviewer": ("review", "sikstack-adapter route --cross --phase <P>"),
          "design-drafter": ("design", "sikstack-adapter route --drafter --phase <P>"),
          "design-critic": ("design", "sikstack-adapter route --critic --phase <P>")}
NAMED = [("dispatch", RUN), ("dispatch", FILE), *(("dispatch", at) for at in AT.values()), *ROUTES.values(), ("read-code", "sikstack-adapter route --code"),
         ("review", KEEP), ("decomposition", KEEP), ("create", CHECK)]


def step(page: str, start: str) -> str:
    """The line of a page that starts with `start`, whole."""
    return next((ln for ln in (SKILLS / PAGES[page]).read_text(encoding="utf-8").splitlines() if ln.startswith(start)), "")


class Work(Desk):
    """A desk whose repo is a sikstack workspace with a phase P1, `sikstack-adapter` on its PATH."""

    def __init__(self, base: Path, name: str, adapter: Path, **conf):
        super().__init__(base, name, **conf)
        put(self.bin, {"sikstack-adapter": f'#!/bin/sh\nexec python3 "{adapter}" "$@"\n'})
        (self.bin / "sikstack-adapter").chmod(0o755)
        self.at = self.repo()
        self.env = {"HOME": str(self.home), "PATH": f"{self.bin}{os.pathsep}/usr/bin{os.pathsep}/bin", "TMPDIR": str(self.tmp),
                    "SIKSTACK_LOCAL": str(self.home / "local"), "GIT_CONFIG_GLOBAL": os.devnull, "SIKSTACK_NO_OFFER": "1", **NOBC}
        self.ws = self.root / "work"  # beside the toy repo, whose own .sikstack/ is a file it tracks
        self.ws.mkdir()
        sh("git", "init", "-q", cwd=self.ws)
        for k, v in (("user.name", "t"), ("user.email", "t@example.invalid")):
            sh("git", "config", k, v, cwd=self.ws)
        for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy")):
            p = subprocess.run([sys.executable, str(PLUGIN / "scripts/workflow.py"), *args], cwd=str(self.ws), env=self.env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            assert p.returncode == 0, (args, p.stdout)
        self.phase = self.ws / ".sikstack/works/phases/active/P1"

    def models(self, line: str):
        (self.phase / "intent.md").write_text(f"# Intent\n\n{line}\n", encoding="utf-8")

    def do(self, cmd: str, subs: dict):
        """One command as its page writes it, each <placeholder> filled; (exit code, output)."""
        for ph in sorted(subs, key=len, reverse=True):
            cmd = cmd.replace(ph, shlex.quote(str(subs[ph])))
        assert "<" not in cmd, cmd
        p = subprocess.run(["sh", "-c", cmd], cwd=str(self.ws), env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True)
        return p.returncode, p.stdout.strip()

    def dispatch(self, agent: str, out: Path, at: str, brief: Path, files=(), route=None):
        """dispatch.md step 6 for one agent: (its route's lines, exit code, output) of the run, or None where the
        lines name no run."""
        rc, said = self.do(route or ROUTES[agent][1], {"<P>": "P1"})
        assert rc == 0, said
        lines = dict(ln.split("=", 1) for ln in said.splitlines())
        if "off" in lines or lines["run_with"] != "run-agent":
            return lines, None, ""
        cmd = f"{RUN} {AT[at]}" + "".join(" " + FILE.replace("<path>", shlex.quote(str(f))) for f in files)
        cmd = cmd.replace(" --model <model>", "") if agent == "cross-reviewer" else cmd
        rc, said = self.do(cmd, {"<agent>": agent, "<model>": lines["model"], "<effort>": lines["effort"], "<brief>": brief,
                                 "<output file>": out, "<repo>": self.at, "<sha>": self.head})
        return lines, rc, said

    def keep(self, out: Path):
        return self.do(KEEP, {"<file>": out, "<phase folder>": self.phase})


def reviews(base):
    """The two readers and the plan's cross-review, each twice, from both adapters."""
    for name, adapter, line, reader, cross in (("cc", CC, "Models: reader helium", "gemini-helium-high", "gemini-4-neon-high"),
                                               ("ag", AG, "", "gemini-helium-high", "claude-opus-5-10-high")):
        d = Work(base, f"{name} desk", adapter)
        d.models(line)
        slice_ = d.phase / "slices" / "P1.REVIEW"
        for agent, tag, model in (("code-reader", "", reader), ("cross-reviewer", "-cross", cross)):
            brief = slice_ / f"brief-{agent}.md"
            for nth in ("first", "second"):
                out = d.out(f"code-read-{d.head[:7]}{tag}.md")
                brief.write_text(f"repo {d.at}, base {d.first}, head {d.head}, {nth}. Write {out}.", encoding="utf-8")
                _, rc, said = d.dispatch(agent, out, "head", brief)
                rc2, kept = d.keep(out)
                check(f"{name}: the {agent}'s {nth} run at one head is kept with its probe", rc == rc2 == 0 and f"model={model}" in said
                      and f"kept=topics/{out.name} probes=1" in kept and ("replaced=yes" in kept) == (nth == "second")
                      and nth in d.seen()["text"], (said, kept))
        files = [d.phase / f for f in ("intent.md", "topics/grounding.md", "topics/walkthrough.md", "topics/breakdown.md")]
        put(d.phase, {f"topics/{f}.md": f"# {f}\n" for f in ("grounding", "walkthrough", "breakdown")})
        named = step("decomposition", "**The plan's cross-review**")
        check(f"{name}: the plan's step names each file it gives", all(f"`{f.relative_to(d.phase)}`" in named for f in files), named)
        for nth in ("first", "second"):
            out = d.out(f"plan-read-{d.head[:7]}.md")
            _, rc, said = d.dispatch("cross-reviewer", out, "head", slice_ / "brief-cross-reviewer.md", files)
            rc2, kept = d.keep(out)
            check(f"{name}: the plan's cross-review, {nth} run: all four files beside its brief, its file and probe kept", rc == rc2 == 0
                  and f"probes=1 at topics/repro/plan-read-{d.head[:7]}/" in kept
                  and all(f"/in/{f.name}`" in d.seen()["text"] for f in files), (said, kept))
        told = {line: d.models(line) or d.do(ROUTES["cross-reviewer"][1], {"<P>": "P1"})[1] for line in ("Models: cross off", "")}
        check(f"{name}: a phase with no word on the cross-review: its route has the operator told, and how to turn it off; off says nothing",
              re.search(r"^advice=.*tells the operator.*no stop.*the other provider.*`Models: cross off`", told[""], re.M)
              and "advice=" not in told["Models: cross off"], told)
        d.conf(quota={"gemini": 0, "3p": 0}, claude=False)
        out = d.out(f"code-read-{d.head[:7]}-cross.md")
        _, rc, said = d.dispatch("cross-reviewer", out, "head", slice_ / "brief-cross-reviewer.md")
        rc2, kept = d.keep(out)
        check(f"{name}: a cross-review no tool can run skips in one line, and that file is kept", rc == rc2 == 0
              and said.startswith("cross=skipped reason=") and len(said.splitlines()) == 1 and "probes=0" in kept
              and (d.phase / "topics" / out.name).read_text(encoding="utf-8") == said + "\n", (said, kept))
        rc, said = d.do(CHECK, {})
        check(f"{name}: create-phase's check then names no cross-review", rc == 0 and said.startswith("cross=skipped"), said)
        d.conf(quota={"gemini": 1, "3p": 1})
        rc, said = d.do(CHECK, {})
        check(f"{name}: ... and does when a tool is there", rc == 0 and said.startswith("cross=ready"), said)


def outside(base):
    """read-code's dispatch, no phase: the working tree, the brief beside the output file."""
    d = Work(base, "read code", AG)
    put(d.at, {"a.py": "three\n"})
    for nth in ("first", "second"):
        out = d.out("code-read-main-abc1234.md")
        brief = out.parent / "brief-code-reader.md"
        brief.write_text(f"read-code: {d.at}", encoding="utf-8")
        _, rc, said = d.dispatch("code-reader", out, "tree", brief, route="sikstack-adapter route --code")
        check(f"read-code: the working tree, {nth} run", rc == 0 and out.is_file() and d.seen()["tree"]["a.py"] == "three\n", said)


def designs(base):
    """A co-work slice: the draft, one critique, the answer pass; then each off or failing."""
    d = Work(base, "design desk", CC)
    d.models("Models: critic helium; drafter neon")
    slice_ = d.phase / "slices" / "P1.S1"
    put(slice_, {"brief.md": "the operator's words", "brief-design-drafter.md": "pass: draft", "brief-design-critic.md": "judge it"})
    for agent, name, nth in (("design-drafter", "draft.md", "the draft"), ("design-critic", "critique.md", "the critique"),
                             ("design-drafter", "draft.md", "the answer pass")):
        lines, rc, said = d.dispatch(agent, slice_ / name, "design", slice_ / f"brief-{agent}.md")
        check(f"{nth}: run in the real checkout, its file in the slice folder", rc == 0 and d.seen()["cwd"] == str(d.at)
              and (slice_ / name).is_file() and (slice_ / "brief.md").read_text() == "the operator's words", said)
    was = (slice_ / "critique.md").read_text()
    d.conf(mode="no-file")
    _, rc, said = d.dispatch("design-critic", slice_ / "critique.md", "design", slice_ / "brief-design-critic.md")
    check("a critic that fails: exit 1, one reason= line, no new critique", rc == 1 and said.startswith("reason=")
          and len(said.splitlines()) == 1 and (slice_ / "critique.md").read_text() == was, said)
    d.models("Models: critic off; cross off")
    runs = len(d.runs())
    for agent in ("design-critic", "cross-reviewer"):
        lines, rc, _ = d.dispatch(agent, slice_ / "x.md", "design", slice_ / "brief.md")
        check(f"{agent} off: its route says where, and nothing runs", rc is None and "Models:" in lines.get("off", "") and len(d.runs()) == runs, lines)
    for agent, model in (("code-reader", "sonnet"), ("design-drafter", "opus")):
        lines, rc, _ = d.dispatch(agent, slice_ / "x.md", "design", slice_ / "brief.md")
        check(f"{agent} at Claude Code's default: its own subagent on {model}", rc is None and lines["run_with"] == "agent"
              and lines["model"] == model, lines)


def texts():
    """What no run can show: where the pages place the steps."""
    for page, cmd in NAMED:
        check(f"{PAGES[page]} names `{cmd}`", f"`{cmd}`" in TEXT[page])
    others = [PAGES[k] for k in TEXT if k not in ("dispatch", "create") and "sikstack-adapter run-agent <" in TEXT[k]]
    check("the run's command stands in one page", not others, others)
    for page, start in (("review", "1. "), ("review", "3. "), ("read-code", "4. "), ("decomposition", "**The plan's cross-review**")):
        check(f"{PAGES[page]}, {start.strip()} points to it", "dispatch.md" in step(page, start) or "same step 6" in step(page, start), step(page, start))
    third = step("review", "3. ")
    check("the review's cross-review: beside the read and the audit, one per changed repo, none before an early PR",
          "beside steps 1 and 2" in third and "one per changed repo" in third and "None in a review slice before an early PR" in third, third)
    plan = step("review-side", "**Plan it**")
    check("the operator is told before the code leaves: the review's planner acts on the route's advice= before the dispatch, "
          "and create-phase asks outside the sandbox", "before you dispatch it, run `sikstack-adapter route --cross --phase <P>`" in plan
          and "`advice=`" in plan and "- `advice=`: the orchestrator's to do before the run" in TEXT["dispatch"]
          and f"`{CHECK}`, run outside any sandbox (`reason=sandboxed` is no answer" in TEXT["create"], plan)
    audit = step("review", "2. ")
    check("the audit runs on the review's own model", "model and effort by your plan's `## Dispatch`" in audit, audit)
    plan = step("decomposition", "**The plan's cross-review**")
    check("the plan's: once, when a grounding was written, before the first build slice",
          "once a phase" in plan and "`topics/grounding.md`" in plan and "before the first of them" in plan, plan)
    check("the second one: live money or production data alone, and the last", "**A second cross-review**, the last, only for a phase whose "
          "review plan says it touches live money or production data" in TEXT["rounds"])
    for name in ("create-phase", "read-code"):
        head = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8").split("\n---\n")[0]
        check(f"{name}: run-agent asks no permission", "Bash(sikstack-adapter run-agent:*)" in head)
    shipped = [p for folder in ("skills", "agents", "templates") for p in sorted((PLUGIN / folder).rglob("*")) if p.is_file()]
    offers = [p.relative_to(PLUGIN).as_posix() for p in [*shipped, PLUGIN / "contract.md"]
              if re.search(rb"fable|carbon", p.read_bytes(), re.I)]
    check("no skill, agent, template or the contract names fable or carbon", len(shipped) > 20 and not offers, offers)


def main() -> int:
    base = Path(os.path.realpath(tempfile.mkdtemp(prefix="agent-steps-test-")))
    try:
        texts()
        for part in (reviews, outside, designs):
            part(base)
    finally:
        shutil.rmtree(str(base), ignore_errors=True)
    print(f"agent_steps_test: {len(FAILS)} failed" if FAILS else "agent_steps_test: all passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
