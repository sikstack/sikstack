#!/usr/bin/env python3
"""The Claude Code adapter: `sikstack-adapter <route|meter|usage|write|compact-resume|a recipe> ...` (the plugin's bin/).

- route: the executor route table (the adapter's defaults overlaid by the workspace's `.sikstack/config.toml`) and
  one dispatch's row, model, effort, plugin agent (`sikstack:<agent>`) and who runs it (`run_with=`);
- meter: what a phase cost, metered from Claude Code's transcripts, and each slice's verdict read from its
  result.md (its `status:` line) or slice.json;
- usage: which shipped skills, agents and text files this install's sessions really open, from every project's
  transcripts; it needs no workspace, so it runs before the engine import;
- a recipe a skill names (adapter_recipes.RECIPES: keep-read, contract-patch and the rest), no workspace needed, run
  before the engine import;
- compact-resume: run by the SessionStart hook after a compaction (hooks/session_start.py prints the rules card
  first), it prints the engine's resume card with the session's running spans.

This file is the entry, usage and compact-resume; route is adapter_route.py, the meter adapter_meter.py and
adapter_meter_report.py, write adapter_writer.py (stdlib only, imported before the engine), all beside it.
It reads the workspace through the plugin's engine (../../scripts/: workflow.py and its modules), imported
in-process, and runs every command through workflow.run (the id normalising and, in a linked checkout, the
cloud boundary). The engine never imports this folder."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

# Never a __pycache__/ beside the engine or here: bytecode only under a pycache prefix, as workflow.py sets it.
sys.dont_write_bytecode = sys.dont_write_bytecode or getattr(sys, "pycache_prefix", None) is None
ADAPTER = Path(__file__).resolve()
if sys.path[:1] != [str(ADAPTER.parent)]:
    sys.path.insert(0, str(ADAPTER.parent))  # its siblings (adapter_*.py), however it was started, as workflow.py does
if __name__ == "__main__":  # a harness's bundle runs the machine's shared engine when that one is later (wf_shared.py)
    sys.path.insert(1, str(ADAPTER.parents[2] / "scripts"))
    import wf_shared  # noqa: E402 -- stdlib only, never the finder
    wf_shared.follow_shared(ADAPTER)


# --- usage: which shipped text this install's agents really open. Needs no workspace, so it is defined and run
# before the engine import below (the engine's finder exits 2 outside a `.sikstack/` repo). Stdlib only.
USAGE_DAYS = 14
USAGE_HELP = ("Read-only, zero spend, no workspace needed: how this install's Claude Code sessions used the plugin's "
              "shipped text, from the transcripts under ${CLAUDE_CONFIG_DIR:-~/.claude}/projects/ (every project; "
              "subagent transcripts included; each tool_use counted once by its id): opens per shipped text file "
              "(Read, and cat/sed/head/tail/awk in Bash) of an installed copy, reads of a plugin source checkout "
              "counted apart as dev, skill invocations (Skill calls and slash commands), agent dispatches "
              "(Agent/Task with a <plugin>: subagent_type) and the shipped files never used (no installed open, and for a SKILL.md "
              "or an agent file no invocation or dispatch either; contract.md, which the hooks load, only when the "
              "plugin saw no use at all), with their bytes")
_USAGE_READ_RE = re.compile(r"\b(cat|sed|head|tail|awk)\b")
_USAGE_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def _usage_add_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--since", metavar="YYYY-MM-DD", help=f"only transcript lines from this day on (default: {USAGE_DAYS} days back)")
    p.add_argument("--transcripts", action="append", metavar="DIR", help="scan this folder (recursively, every *.jsonl) instead of every project (repeatable)")
    p.add_argument("--plugin", metavar="DIR", help="the plugin root whose shipped text and name (plugin.json or .claude-plugin/plugin.json) are counted; default: the calling harness's plugin")
    p.add_argument("--json", action="store_true", help="print everything as one JSON object")


def usage_shipped(root: Path) -> dict:
    """{relative path: bytes} of the shipped text: every UTF-8 file under skills/, agents/*.md, contract.md."""
    out = {}
    cands = [p for p in sorted((root / "skills").rglob("*")) if p.is_file()] if (root / "skills").is_dir() else []
    cands += sorted((root / "agents").glob("*.md")) if (root / "agents").is_dir() else []
    cands += [root / "contract.md"] if (root / "contract.md").is_file() else []
    for p in cands:
        rel = p.relative_to(root).as_posix()
        if any(part.startswith(".") or part == "__pycache__" for part in rel.split("/")):
            continue
        try:
            data = p.read_bytes()
            data.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if b"\0" not in data:
            out[rel] = len(data)
    return out


def _usage_path_re(plugin: str):
    """One regex over a path or a command: an installed copy (cache/<marketplace>/<plugin>/<version>/ or
    marketplaces/<marketplace>/plugins/<plugin>/) as `use`, any other .../plugins/<plugin>/ as `dev`."""
    name = re.escape(plugin)
    return re.compile(rf"(plugins/cache/[^/\s'\"]+/{name}/[^/\s'\"]+/|plugins/marketplaces/[^/\s'\"]+/plugins/{name}/)"
                      rf"|(plugins/{name}/)")


def _usage_rels(text: str, pat) -> list:
    """[(kind, relative path)] of each file (a name with an extension; a bare folder is no open) named in `text`,
    each once per call."""
    seen, out = set(), []
    for m in pat.finditer(text):
        tail = re.match(r"((?:skills|agents)/(?:[\w.@+-]+/)*[\w@+-][\w.@+-]*\.[A-Za-z0-9]+|contract\.md)\b", text[m.end():])
        if not tail:
            continue
        hit = ("use" if m.group(1) else "dev", tail.group(1))
        if hit not in seen:
            seen.add(hit)
            out.append(hit)
    return out


def usage_scan(files: list, plugin: str, since: str) -> dict:
    """Counts over the transcript files: opens {rel: {use, dev}}, skills {name: {skill, slash}}, agents {name: n}.
    Every tool_use counted once by its id (a subagent transcript repeats blocks); a slash command once by its message
    uuid; a line dated before `since` skipped; a file that vanishes mid-scan skipped."""
    pat = _usage_path_re(plugin)
    prefix = plugin + ":"
    slash_re = re.compile(r"<command-name>/?(" + re.escape(prefix) + r"[\w.-]+)</command-name>")
    opens: dict = {}
    skills: dict = {}
    agents: dict = {}
    seen_ids, seen_uuids = set(), set()
    scanned = 0
    for f in files:
        try:
            fh = open(f, encoding="utf-8", errors="replace")
        except OSError:
            continue
        scanned += 1
        with fh:
            try:
                lines = list(fh)
            except OSError:
                continue
        for line in lines:
            has_tool, has_cmd = '"tool_use"' in line, "<command-name>" in line
            if not (has_tool or has_cmd):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict) or not isinstance(d.get("message"), dict):
                continue
            ts = _USAGE_TS_RE.match(str(d.get("timestamp") or ""))
            if ts and ts.group(1) < since:
                continue
            content = d["message"].get("content")
            if d.get("type") == "user" and has_cmd:
                if isinstance(content, list):
                    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                        continue
                    content = "\n".join(b.get("text", "") for b in content if isinstance(b, dict))
                uid = d.get("uuid")
                if not isinstance(content, str) or uid in seen_uuids:
                    continue
                seen_uuids.add(uid)
                for m in slash_re.finditer(content):
                    skills.setdefault(m.group(1), {"skill": 0, "slash": 0})["slash"] += 1
                continue
            if d.get("type") != "assistant" or not isinstance(content, list):
                continue
            for b in content:
                if not isinstance(b, dict) or b.get("type") != "tool_use" or not b.get("id") or b["id"] in seen_ids:
                    continue
                seen_ids.add(b["id"])
                name, inp = b.get("name"), b.get("input") if isinstance(b.get("input"), dict) else {}
                if name == "Skill":
                    s = str(inp.get("skill") or "")
                    if s.startswith(prefix):
                        skills.setdefault(s, {"skill": 0, "slash": 0})["skill"] += 1
                elif name in ("Agent", "Task"):
                    s = str(inp.get("subagent_type") or "")
                    if s.startswith(prefix):
                        agents[s] = agents.get(s, 0) + 1
                elif name in ("Read", "Bash"):
                    text = str(inp.get("file_path") or "") if name == "Read" else str(inp.get("command") or "")
                    if name == "Bash" and not _USAGE_READ_RE.search(text):
                        continue
                    for kind, rel in _usage_rels(text, pat):
                        opens.setdefault(rel, {"use": 0, "dev": 0})[kind] += 1
    return {"opens": opens, "skills": skills, "agents": agents, "files_scanned": scanned, "tool_uses": len(seen_ids)}


def cmd_usage(args: argparse.Namespace) -> int:
    """`sikstack-adapter usage`: the report USAGE_HELP describes. Writes nothing, calls nothing."""
    from datetime import date, timedelta
    if str(ADAPTER.parents[2] / "scripts") not in sys.path:
        sys.path.insert(1, str(ADAPTER.parents[2] / "scripts"))
    import wf_shared  # noqa: PLC0415 -- stdlib only
    # the calling harness's own plugin (where its shipped text is), not the shared engine folder this may run from
    root = Path(args.plugin).expanduser().resolve() if args.plugin else wf_shared.harness_plugin_root("claude_code")
    plugin = wf_shared.manifest(root).get("name")
    if not isinstance(plugin, str) or not plugin.strip():
        raise SystemExit(f"usage: no plugin name in {root}'s plugin.json or .claude-plugin/plugin.json")
    if args.since:
        try:
            since = datetime.strptime(args.since, "%Y-%m-%d").date().isoformat()
        except ValueError:
            raise SystemExit(f"usage: --since takes YYYY-MM-DD, not {args.since}")
    else:
        since = (date.today() - timedelta(days=USAGE_DAYS)).isoformat()
    dirs = [Path(d).expanduser() for d in args.transcripts] if args.transcripts else \
        [Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser() / "projects"]
    floor = datetime.strptime(since, "%Y-%m-%d").timestamp()
    files = []
    for d in dirs:
        for f in sorted(d.rglob("*.jsonl")) if d.is_dir() else []:
            try:
                if f.stat().st_mtime >= floor:
                    files.append(f)
            except OSError:
                continue  # gone since the listing
    res = usage_scan(files, plugin, since)
    shipped = usage_shipped(root)
    # The harness loads a skill's SKILL.md on its invocation and an agent's file on its dispatch: both are use.
    loaded = {f"skills/{k.split(':', 1)[1]}/SKILL.md" for k in res["skills"]} | \
             {f"agents/{k.split(':', 1)[1]}.md" for k in res["agents"]}
    # contract.md is in every session the plugin ran in: the SessionStart hook prints it to the main session and the
    # SubagentStart hook gives it to the executor-class agents, so a session with any use of the plugin loaded it.
    if res["skills"] or res["agents"] or any(c.get("use") for c in res["opens"].values()):
        loaded.add("contract.md")
    never = [(rel, n) for rel, n in sorted(shipped.items())
             if not res["opens"].get(rel, {}).get("use") and rel not in loaded]
    if args.json:
        print(json.dumps({
            "plugin": plugin, "plugin_root": str(root), "since": since, "transcripts": [str(d) for d in dirs],
            "files_scanned": res["files_scanned"], "tool_uses": res["tool_uses"],
            "opens": {rel: {**c, "bytes": shipped.get(rel), "shipped": rel in shipped} for rel, c in sorted(res["opens"].items())},
            "skills": {k: {**v, "total": v["skill"] + v["slash"]} for k, v in sorted(res["skills"].items())},
            "agents": dict(sorted(res["agents"].items())),
            "never_opened": [{"file": rel, "bytes": n} for rel, n in never],
        }, ensure_ascii=False, indent=2))
        return 0
    print(f"plugin={plugin} root={root} since={since} transcripts={','.join(str(d) for d in dirs)} "
          f"files={res['files_scanned']} tool_uses={res['tool_uses']}")
    print("\n[opens] use = an installed copy, dev = a plugin source checkout (apart); * = no longer shipped")
    rows = sorted(res["opens"].items(), key=lambda kv: (-kv[1]["use"], -kv[1]["dev"], kv[0]))
    print(f"{'use':>6} {'dev':>6} {'bytes':>7}  file")
    for rel, c in rows:
        b = shipped.get(rel)
        print(f"{c['use']:>6} {c['dev']:>6} {('-' if b is None else b):>7}  {rel}{'' if rel in shipped else ' *'}")
    print("\n[skills] Skill calls + slash commands")
    print(f"{'total':>6} {'skill':>6} {'slash':>6}  name")
    for k, v in sorted(res["skills"].items(), key=lambda kv: (-(kv[1]["skill"] + kv[1]["slash"]), kv[0])):
        print(f"{v['skill'] + v['slash']:>6} {v['skill']:>6} {v['slash']:>6}  {k}")
    print("\n[agents] Agent/Task dispatches")
    for k, n in sorted(res["agents"].items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"{n:>6}  {k}")
    print(f"\n[never opened] files={len(never)} bytes={sum(n for _, n in never)} (no installed open, invocation or dispatch)")
    for rel, n in never:
        print(f"{n:>7}  {rel}")
    return 0


from adapter_writer import _writer_add_args, cmd_write, WRITE_HELP  # noqa: E402 -- stdlib only: before the engine

if __name__ == "__main__" and sys.argv[1:2] == ["write"]:  # before the engine's finder: no engine, no cloud sync
    _wp = argparse.ArgumentParser(prog="sikstack-adapter write", description=WRITE_HELP)
    _writer_add_args(_wp)
    raise SystemExit(cmd_write(_wp.parse_args(sys.argv[2:])))


if __name__ == "__main__" and sys.argv[1:2] == ["usage"]:  # before the engine's finder: no workspace needed
    _up = argparse.ArgumentParser(prog="sikstack-adapter usage", description=USAGE_HELP)
    _usage_add_args(_up)
    raise SystemExit(cmd_usage(_up.parse_args(sys.argv[2:])))


import adapter_recipes  # noqa: E402 -- stdlib only: before the engine
from adapter_recipes import RECIPES, run_recipe  # noqa: E402
adapter_recipes.CALLER = "claude_code"  # a recipe that acts for its harness reads which one called it

if __name__ == "__main__" and sys.argv[1:2] and sys.argv[1] in RECIPES:  # before the engine's finder: no workspace needed
    raise SystemExit(run_recipe(sys.argv[1], sys.argv[2:]))


sys.path.insert(0, str(ADAPTER.parents[2] / "scripts"))
import workflow  # noqa: E402 -- the engine: it finds the workspace (or exits 2 with one line) and binds its seams
from wf_model import (  # noqa: E402
    _one_line,
)
from wf_card import (  # noqa: E402
    resume_card,
)
from wf_next import (  # noqa: E402
    cmd_next,
)
from adapter_route import cmd_executor_route  # noqa: E402
from adapter_meter import _meter_project_dirs  # noqa: E402
from adapter_meter_report import cmd_meter  # noqa: E402


def _hook_stdin() -> str:
    """The hook's stdin, read once; never raises. The plugin's hook script (hooks/session_start.py, on a compaction) has already
    rooted this run in the `.sikstack/` that owns the session's `cwd` (it follows the session into a worktree), and
    stays silent outside any workspace."""
    try:
        return sys.stdin.read()
    except Exception:  # noqa: BLE001 - the hook never fails
        return ""


def _card_session_dir(transcript_path=None):
    """The session folder whose `subagents/` the card reads: the hook's `transcript_path` minus `.jsonl`,
    or, on demand, the newest session under this checkout's own slug (the meter's discovery with own=True: this
    checkout's folder and its `<slug>--claude-worktrees-*` ones, the scope before the meter's main-checkout root).
    None when there is none."""
    if isinstance(transcript_path, str) and transcript_path.strip():
        path = Path(transcript_path).expanduser()
        return path.with_suffix("") if path.suffix == ".jsonl" else None
    dirs, _where = _meter_project_dirs(None, own=True)
    newest, newest_t = None, None
    for d in dirs:
        for f in d.glob("*.jsonl"):
            try:
                t = f.stat().st_mtime
            except OSError:
                continue
            if newest_t is None or t > newest_t:
                newest, newest_t = f, t
    return newest.with_suffix("") if newest is not None else None


def _card_running_spans(session_dir):
    """['agentType: description', ...] for the session's spans whose `.meta.json` lacks `finished: true`,
    oldest first -- from those small files only, never a transcript read (that is `meter`'s).
    None when no session folder was found."""
    if session_dir is None:
        return None
    metas = []
    for meta in (Path(session_dir) / "subagents").glob("*.meta.json"):
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
            t = meta.stat().st_mtime
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("finished") is not True:
            metas.append((t, f"{data.get('agentType') or '?'}: {data.get('description') or '-'}"))
    return [name for _t, name in sorted(metas)]


def cmd_compact_resume(args: argparse.Namespace) -> None:
    """SessionStart hook (source `compact`): print the engine's resume card with the session's running spans; on
    any error, the plain pointer. Exit 0."""
    raw = _hook_stdin()
    print("compaction=done source=compact")
    try:
        try:
            hook = json.loads(raw or "null")
        except ValueError:
            hook = None
        transcript = hook.get("transcript_path") if isinstance(hook, dict) else None
        try:
            spans = _card_running_spans(_card_session_dir(transcript if isinstance(transcript, str) and transcript.strip() else None))
        except Exception:  # noqa: BLE001 - spans are best-effort; the rest of the card still prints
            spans = None
        print(resume_card(spans, read_spans=True))
        return
    except BaseException:  # noqa: BLE001 - SystemExit included: fall back to the plain pointer
        pass
    try:
        cmd_next(argparse.Namespace(card=False))
    except BaseException as exc:  # noqa: BLE001 - the hook must never fail
        print(f"pointer unavailable: {_one_line(str(exc)) or type(exc).__name__}")


def build_parser() -> argparse.ArgumentParser:
    """The adapter's commands."""
    parser = argparse.ArgumentParser(prog="sikstack-adapter", description="The Claude Code adapter of the sikstack engine.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("route", help="Print the executor routing decision, one key=value per line, writing nothing: bare, the resolved route table (high, research, design, critic, code, mid, explore, then the cross-reviewer) and an override= line per row .sikstack/config.toml sets (its value against the default); with a slice id, the route, subagent_type (sikstack:slice-executor for every slice row), model, effort and attribution its dispatch uses (kind first, then risk, then attempt); --drafter / --critic / --code / --explore / --cross, a non-slice agent's dispatch; run_with= says who runs it (agent: Claude Code's own subagent; run-agent: `sikstack-adapter run-agent`), an off= line that the role is off; plus fallback= and warning= lines for the environment. The critic may share the design row's model")
    p.add_argument("slice", nargs="?", help="the slice to route; omit for the table")
    p.add_argument("--retry", action="store_true", help="the slice's second attempt (an escalation, a failed or empty return, a fix of mid-row work): always the high row")
    p.add_argument("--drafter", action="store_true", help="the design-drafter's dispatch (its own design row, [claude.design]: opus by default; not a slice route)")
    p.add_argument("--phase", help="with --code, --critic, --drafter or --cross: the phase whose intent.md may set it, in one line naming only what departs from the defaults (`Models: reader neon; critic off; drafter sonnet; cross off`; helium, neon, sonnet or opus, and off for the critic and the cross-reviewer); the effort stays the row's, and a role the line leaves out is its row")
    p.add_argument("--critic", action="store_true", help="the design-critic's dispatch (the critic row, [claude.critic]: sonnet by default, model = \"off\" for no critic); it may share the drafter's model")
    p.add_argument("--code", action="store_true", help="the code-reader's dispatch (the code row, [claude.code]: sonnet by default): the blind code reader, which reads one code change cold (the diff over the product pathspec and the files at head, never the workspace's records), reproduces each suspicion and writes the findings file its caller names (the review names it by head)")
    p.add_argument("--cross", action="store_true", help="the cross-reviewer: the other provider's strong model, a second check of a phase's plan and change, run by `run-agent cross-reviewer`; off by config.toml's [cross] table (model = \"off\") or the phase's line")
    p.add_argument("--explore", action="store_true", help="the read-only lookup's dispatch (the explore row, Claude Code's built-in Explore)")
    p.set_defaults(func=cmd_executor_route)

    p = sub.add_parser("meter", help="Read-only: what a phase really cost -- the main thread beside its subagent spans per slice and per phase (requests, context, output, list-price $, minutes, limit hits, verdicts) metered from Claude Code's transcripts, the [means] block a DECOMP estimates time from (means=none, with why, when no span was metered), then each slice's verdict from its result.md (status:) or slice.json. It reads ${CLAUDE_CONFIG_DIR:-~/.claude}/projects/<the main checkout's slug> and every <slug>--claude-worktrees-* beside it, so a worktree's checkout reads the main host's and every worktree's sessions; no transcripts found prints one line and the verdicts")
    p.add_argument("--phase", help="one phase (a brief id: 46, P46 or 46-k2; P12; 7kq2 or P-7kq2): its slices, read from the sessions overlapping its slice windows")
    p.add_argument("--slice", help="one slice: its metered rows and its verdict")
    p.add_argument("--json", action="store_true", help="print everything as one JSON object")
    p.add_argument("--transcripts", action="append", metavar="DIR", help="read this projects/<slug> directory instead of discovering the main checkout's and its worktrees' (repeatable)")
    p.set_defaults(func=cmd_meter)

    p = sub.add_parser("usage", help=USAGE_HELP)  # run before the engine import (see the usage section); listed here for --help
    _usage_add_args(p)
    p.set_defaults(func=cmd_usage)

    p = sub.add_parser("write", help=WRITE_HELP)  # run before the engine import (see the write section); listed here for --help
    _writer_add_args(p)
    p.set_defaults(func=cmd_write)

    for name, (help_, add, cmd) in RECIPES.items():  # run before the engine import (see the recipes); listed for --help
        p = sub.add_parser(name, help=help_)
        add(p)
        p.set_defaults(func=cmd)

    p = sub.add_parser("compact-resume", help="Run by the SessionStart hook after a compaction, below the rules card: print compaction=done source=compact and the engine's resume card with the running spans of the hook's transcript_path session, falling back to the plain pointer on any error; never fails, always exits 0")
    p.set_defaults(func=cmd_compact_resume)
    return parser


def main(argv=None) -> int:
    tokens = sys.argv[1:] if argv is None else list(argv)
    return workflow.run(build_parser().parse_args(tokens), tokens)


if __name__ == "__main__":
    raise SystemExit(workflow.with_offer(main, sys.argv[1:]))  # compact-resume never fails, so never offers
