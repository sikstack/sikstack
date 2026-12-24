"""Antigravity adapter `route`: executor route table for `invoke_subagent`.

The slice and lookup rows default to `model = "inherit"` (`pass_model=no`, `pass_effort=no`), so both the
orchestrator and its subagents run on whatever model the operator configured in Antigravity.
Individual rows can still be overridden under `[antigravity.<row>]` in `.sikstack/config.toml`
(`model = "inherit" | "flash_lite" | "flash" | "pro"`). The code reader, the critic and the drafter default to a
model named by `sikstack-adapter run-agent` (`run_with=run-agent`), and a phase's `Models:` line picks theirs for that
phase (adapter_models.py). Tables belonging to other harnesses (`[claude.*]`, `[cloud]`, `[writer]`, ...) are ignored
so a shared workspace works in both."""
from __future__ import annotations

import re

from wf_store import ROOT
from wf_model import read_json
from wf_phases import require_phase, require_slice
from adapter_models import (
    CHOICE_ROWS, cross_off, NAMED, OFF, OFFERED, phase_choice, print_cross, print_off, ROLE_ROW, run_agent_lines)
from adapter_route_lines import grounding_advice, promise_advice, slice_plan_lines

CONFIG_NAME = "config.toml"
ADAPTER_CMD = "sikstack-adapter"

EXECUTOR_ROUTES = ("high", "research", "design", "critic", "code", "mid", "explore")
VALID_MODELS = ("inherit", "flash_lite", "flash", "pro")  # this harness's own subagents: every row takes them
RUN_AGENT_MODELS = tuple(m for m in NAMED if m != "fable")  # run by run-agent, for CHOICE_ROWS; Antigravity has no Fable
CROSS_MODEL = "opus"  # what run-agent's cross-reviewer runs from Antigravity, shown by route

ROUTE_AGENT = {
    "high": "slice-executor",
    "research": "slice-executor",
    "design": "design-drafter",
    "critic": "design-critic",
    "code": "code-reader",
    "mid": "slice-executor",
    "explore": "research",
}

DEFAULT_ROUTES = {row: {"model": "inherit"} for row in EXECUTOR_ROUTES}
DEFAULT_ROUTES.update(code={"model": "helium"}, critic={"model": "helium"}, design={"model": "neon"})

# Claude Code's PLAYBOOKS (adapters/claude_code/adapter_route.py), entry for entry: both harnesses run one playbook set,
# printed into each one's own plugin by adapter_route_lines.slice_plan_lines. scripts/build_antigravity_plugin.py
# --check fails the two apart, and a bundle lacking a file either names.
KIND_PLAYBOOKS = {"implementation": [], "docs": [], "fix": ["fix.md"], "research": ["investigation.md"],
                  "review": ["review.md"], "qa": ["verify.md"], "decomposition": ["decompose.md"], "co-work": []}

CONFIG_WARNINGS: list[str] = []


def _refuse_fable(where: str) -> None:
    raise SystemExit(f"{where} names fable, which Antigravity does not serve; name {', '.join(OFFERED[:-1])} or {OFFERED[-1]}")


def read_config_routes() -> dict:
    """Read optional `[antigravity.<row>]` tables from `.sikstack/config.toml`; ignore all other tables."""
    path = ROOT / CONFIG_NAME
    values: dict = {}
    CONFIG_WARNINGS.clear()
    if not path.exists():
        return values
    section = None
    foreign = False
    rows = ", ".join(sorted(EXECUTOR_ROUTES))
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and not re.match(r"^\[\s*antigravity\s*\.", line):
            foreign, section = True, None
            continue
        if foreign and not line.startswith("["):
            continue
        foreign = False
        m = re.match(r"^\[\s*antigravity\s*\.\s*([^\]\s]*)\s*\]\s*(?:#.*)?$", line)
        if m:
            name = m.group(1)
            if name not in EXECUTOR_ROUTES:
                CONFIG_WARNINGS.append(f"warning=config.toml line {n}: unknown [antigravity.{name}] (valid: {rows}"
                                       + ("; the cross-review's switch is the table [cross])" if name == "cross" else ")"))
                foreign, section = True, None
                continue
            section = name
            continue
        m = re.match(r'^model\s*=\s*"([^"]*)"\s*(?:#.*)?$', line)
        if m and section is not None:
            val = m.group(1)
            choice = section in CHOICE_ROWS
            if choice and val == "fable":
                _refuse_fable(f"config.toml line {n}: [antigravity.{section}] model")
            off = (OFF,) if section == "critic" else ()
            if val not in VALID_MODELS + (RUN_AGENT_MODELS if choice else ()) + off:
                raise SystemExit(
                    f"config.toml line {n}: [antigravity.{section}] model must be one of "
                    f"{', '.join(VALID_MODELS + (OFFERED if choice else ()) + off)} (got {val!r})"
                )
            values[(section, "model")] = val
            continue
        if section is not None and re.match(r"^model\s*=", line):
            raise SystemExit(
                f'config.toml line {n}: [antigravity.{section}] model must be a double-quoted TOML string '
                f'({", ".join(VALID_MODELS)})'
            )
    return values


def resolve_routes(overrides=None) -> dict:
    if overrides is None:
        overrides = read_config_routes()
    out = {}
    for row in EXECUTOR_ROUTES:
        default_m = DEFAULT_ROUTES[row]["model"]
        model = overrides.get((row, "model"), default_m)
        out[row] = {
            "model": model,
            "model_source": "config.toml" if (row, "model") in overrides else "default",
        }
    return out


def slice_route(kind, risk, retry: bool = False) -> tuple[str, str]:
    if retry:
        return "high", "retry escalates to high"
    if kind == "research":
        return "research", "research slice"
    if kind in ("decomposition", "review") or risk == "high":
        return "high", f"kind={kind or 'unset'} risk={risk or 'unset'}"
    return "mid", f"kind={kind or 'unset'} risk={risk or 'unset'}"


def _dispatch_lines(model: str) -> list[str]:
    if model not in VALID_MODELS:
        return run_agent_lines(model)
    pass_model = "no" if model == "inherit" else "yes"
    return [
        "run_with=agent",
        f"model={model}",
        f"pass_model={pass_model}",
        "pass_effort=no",
        f"attribution=Antigravity ({model})",
    ]


def cmd_route(args) -> None:
    if args.retry and args.slice is None:
        raise SystemExit("route: --retry requires <slice_id>")
    if args.phase and not (args.drafter or args.critic or args.code or args.cross):
        raise SystemExit("route: --phase reads the phase's models and goes with --drafter, --critic, --code or --cross")
    routes = resolve_routes()
    if args.slice is not None:
        sdir = require_slice(args.slice)
        sdata = read_json(sdir / "slice.json")
        kind, risk = sdata.get("kind"), sdata.get("risk")
        attempt = 2 if args.retry else 1
        row, reason = slice_route(kind, risk, args.retry)
        model = routes[row]["model"]
        print(f"slice={args.slice}")
        print(f"phase={args.slice.split('.', 1)[0]}")
        print(f"kind={kind if kind not in (None, '') else 'unset'}")
        print(f"risk={risk if risk not in (None, '') else 'unset'}")
        print(f"attempt={attempt}")
        print(f"route={row}")
        print(f"reason={reason}")
        print(f"subagent_type={ROUTE_AGENT[row]}")
        for line in (_dispatch_lines(model) + slice_plan_lines(kind, sdir, KIND_PLAYBOOKS, "antigravity")
                     + grounding_advice(kind, sdir, "antigravity") + promise_advice(kind, sdir)):
            print(line)
    elif args.cross:
        print_cross(CROSS_MODEL, ROOT / CONFIG_NAME, require_phase(args.phase) if args.phase else None)
    elif args.drafter or args.critic or args.code:
        role = "drafter" if args.drafter else "critic" if args.critic else "reader"
        row = ROLE_ROW[role]
        agent = ROUTE_AGENT[row]
        model, source, notes = phase_choice(require_phase(args.phase), role) if args.phase else (None, None, [])
        if model == "fable":
            _refuse_fable(f"route: {source}:")
        model = model or routes[row]["model"]
        if model == OFF:
            print_off(row, source or f"{CONFIG_NAME} [antigravity.{row}]")
        else:
            print(f"agent={agent}")
            print(f"route={row}")
            print(f"{role}_source={source or f'{row} row'}")
            print(f"subagent_type={agent}")
            for line in _dispatch_lines(model):
                print(line)
        for line in notes:
            print(line)
    elif args.explore:
        agent = ROUTE_AGENT["explore"]
        print(f"agent={agent}\nroute=explore\nsubagent_type={agent}")
        for line in _dispatch_lines(routes["explore"]["model"]):
            print(line)
    else:
        table = [("route", "subagent_type", "model", "source")]
        for row in EXECUTOR_ROUTES:
            agent, model = ROUTE_AGENT[row], routes[row]["model"]
            if model == OFF:
                agent = "-"
            elif model not in VALID_MODELS:
                agent, model = f"run-agent {agent}", f"{model} @ high"
            table.append((row, agent, model, routes[row]["model_source"]))
        table.append(("cross", "-", OFF, CONFIG_NAME) if cross_off(ROOT / CONFIG_NAME)
                     else ("cross", "run-agent cross-reviewer", f"{CROSS_MODEL} @ high", "default"))
        widths = [max(len(r[i]) for r in table) for i in range(3)]
        for r in table:
            print("  ".join(c.ljust(w) for c, w in zip(r, widths)) + "  " + r[3])
    for w in CONFIG_WARNINGS:
        print(w)
