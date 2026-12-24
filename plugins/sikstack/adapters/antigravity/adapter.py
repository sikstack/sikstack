#!/usr/bin/env python3
"""Antigravity adapter for sikstack: `sikstack-adapter <route|meter|usage|write|a recipe> ...`, the recipes being
`adapter_recipes.RECIPES`.

Shares the harness-neutral engine (`../../scripts/`) and the recipe/writer helpers (`../claude_code/`).
The slice routes default to `inherit` so orchestrator and subagents follow the model configured in Antigravity, and the
code reader, the critic and the drafter to a named one (adapter_route.py); optional per-row overrides live under
`[antigravity.<row>]` in `.sikstack/config.toml`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = sys.dont_write_bytecode or getattr(sys, "pycache_prefix", None) is None
ADAPTER_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = ADAPTER_DIR.parents[1]
CLAUDE_ADAPTER_DIR = PLUGIN_ROOT / "adapters" / "claude_code"
SCRIPTS_DIR = PLUGIN_ROOT / "scripts"

for p in (str(SCRIPTS_DIR), str(ADAPTER_DIR)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)
if str(CLAUDE_ADAPTER_DIR) not in sys.path:
    sys.path.append(str(CLAUDE_ADAPTER_DIR))
if __name__ == "__main__":  # a harness's bundle runs the machine's shared engine when that one is later (wf_shared.py)
    import wf_shared  # noqa: E402 -- stdlib only, never the finder
    wf_shared.follow_shared(__file__)


def _recipes():
    """The recipes module, told which harness calls it: a recipe that acts for its harness reads CALLER."""
    import adapter_recipes
    adapter_recipes.CALLER = "antigravity"
    return adapter_recipes


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sikstack-adapter",
        description="The Antigravity adapter of the sikstack workflow engine.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("route", help="Print executor routing: run_with=agent, an Antigravity invoke_subagent (the slice rows; default: inherit), or run_with=run-agent, `sikstack-adapter run-agent`; an off= line says a role is off.")
    p.add_argument("slice", nargs="?", default=None, help="slice id to route; omit for the route table")
    p.add_argument("--retry", action="store_true", help="second attempt (escalates to high row)")
    p.add_argument("--drafter", action="store_true", help="design-drafter dispatch (default: neon)")
    p.add_argument("--critic", action="store_true", help="design-critic dispatch (default: helium; model = \"off\" for none)")
    p.add_argument("--code", action="store_true", help="code-reader dispatch (default: helium)")
    p.add_argument("--cross", action="store_true", help="the cross-reviewer, on the other provider's strong model; off by config.toml's [cross] table (model = \"off\") or the phase's line")
    p.add_argument("--explore", action="store_true", help="research lookup dispatch")
    p.add_argument("--phase", default=None, help="with --code, --critic, --drafter or --cross: the phase whose intent.md may set it in one line, `Models: reader neon; critic off; drafter sonnet; cross off` (helium, neon, sonnet or opus; off for the critic and the cross-reviewer)")

    p = sub.add_parser("meter", help="Meter requests and tokens from Antigravity transcript logs.")
    p.add_argument("--phase", default=None, help="filter to one phase id")
    p.add_argument("--slice", default=None, help="filter to one slice id")
    p.add_argument("--json", action="store_true", help="print JSON output")
    p.add_argument("--transcripts", action="append", metavar="DIR", help="scan transcript dir instead of default brain/")

    sub.add_parser("usage", help="Summarize plugin usage from Antigravity transcripts.")
    sub.add_parser("write", help="Run the configured [writer] tool (delegated to shared adapter_writer).")
    for name, (help_, add, _cmd) in _recipes().RECIPES.items():  # run by main() before the engine; listed for --help
        add(sub.add_parser(name, help=help_))
    return parser


def main(argv=None) -> int:
    tokens = list(sys.argv[1:] if argv is None else argv)
    if not tokens or tokens[0] in ("-h", "--help"):
        _build_parser().print_help()
        return 0

    cmd = tokens[0]
    recipes = _recipes()
    if cmd in recipes.RECIPES:
        return recipes.run_recipe(cmd, tokens[1:])
    if cmd == "write":
        import adapter_writer
        wp = argparse.ArgumentParser(prog="sikstack-adapter write", description=adapter_writer.WRITE_HELP)
        adapter_writer._writer_add_args(wp)
        return adapter_writer.cmd_write(wp.parse_args(tokens[1:]))
    if cmd == "usage":
        print("sikstack-adapter usage: use `sikstack-adapter meter` for Antigravity transcript token and slice stats.")
        return 0

    import workflow
    import adapter_route
    import adapter_meter

    parser = _build_parser()
    args = parser.parse_args(tokens)
    if args.cmd == "route":
        args.func = adapter_route.cmd_route
    elif args.cmd == "meter":
        args.func = adapter_meter.cmd_meter
    else:
        raise SystemExit(f"sikstack-adapter: unknown subcommand {args.cmd!r}")
    return workflow.run(args, tokens)


if __name__ == "__main__":
    raise SystemExit(main())
