"""Antigravity adapter `route`: executor route table for `invoke_subagent`.

Every route defaults to `model = "inherit"` (`pass_model=no`, `pass_effort=no`), so both the
orchestrator and its subagents run on whatever model the operator configured in Antigravity.
Individual rows can still be overridden under `[antigravity.<row>]` in `.sikstack/config.toml`
(`model = "inherit" | "flash_lite" | "flash" | "pro"`). Tables belonging to other harnesses
(`[claude.*]`, `[cloud]`, `[writer]`, ...) are ignored so a shared workspace works in both."""
from __future__ import annotations

import re

from wf_store import ROOT
from wf_model import read_json
from wf_phases import require_phase, require_slice
from adapter_route_lines import grounding_advice, promise_advice, slice_plan_lines

CONFIG_NAME = "config.toml"
ADAPTER_CMD = "sikstack-adapter"

EXECUTOR_ROUTES = ("high", "research", "design", "critic", "code", "mid", "explore")
VALID_MODELS = ("inherit", "flash_lite", "flash", "pro")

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

# Claude Code's PLAYBOOKS (adapters/claude_code/adapter_route.py), entry for entry: both harnesses run one playbook set,
# printed into each one's own plugin by adapter_route_lines.slice_plan_lines. scripts/build_antigravity_plugin.py
# --check fails the two apart, and a bundle lacking a file either names.
KIND_PLAYBOOKS = {"implementation": [], "docs": [], "fix": ["fix.md"], "research": ["investigation.md"],
                  "review": ["review.md"], "qa": ["verify.md"], "decomposition": ["decompose.md"], "co-work": []}

CONFIG_WARNINGS: list[str] = []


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
                CONFIG_WARNINGS.append(f"warning=config.toml line {n}: unknown [antigravity.{name}] (valid: {rows})")
                foreign, section = True, None
                continue
            section = name
            continue
        m = re.match(r'^model\s*=\s*"([^"]*)"\s*(?:#.*)?$', line)
        if m and section is not None:
            val = m.group(1)
            if val not in VALID_MODELS:
                raise SystemExit(
                    f"config.toml line {n}: [antigravity.{section}] model must be one of "
                    f"{', '.join(VALID_MODELS)} (got {val!r})"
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
    pass_model = "no" if model == "inherit" else "yes"
    return [
        f"model={model}",
        f"pass_model={pass_model}",
        "pass_effort=no",
        f"attribution=Antigravity ({model})",
    ]


def cmd_route(args) -> None:
    if args.retry and args.slice is None:
        raise SystemExit("route: --retry requires <slice_id>")
    if args.phase and not args.drafter:
        raise SystemExit("route: --phase goes with --drafter only")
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
    elif args.drafter or args.critic or args.code or args.explore:
        row = "design" if args.drafter else "critic" if args.critic else "code" if args.code else "explore"
        agent = ROUTE_AGENT[row]
        model = routes[row]["model"]
        if args.phase:
            require_phase(args.phase)
        print(f"agent={agent}")
        print(f"route={row}")
        print(f"subagent_type={agent}")
        for line in _dispatch_lines(model):
            print(line)
    else:
        table = [("route", "subagent_type", "model", "source")] + [
            (row, ROUTE_AGENT[row], routes[row]["model"], routes[row]["model_source"])
            for row in EXECUTOR_ROUTES
        ]
        widths = [max(len(r[i]) for r in table) for i in range(3)]
        for r in table:
            print("  ".join(c.ljust(w) for c, w in zip(r, widths)) + "  " + r[3])
    for w in CONFIG_WARNINGS:
        print(w)
