"""The adapter's `route`: the executor route table (the defaults overlaid by `.sikstack/config.toml`), a slice's
dispatch row, its playbook and claims advice, and the slices' verdicts the meter reads."""
from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlparse

from wf_store import ROOT
from wf_model import ACTIVE, ARCHIVED, read_json
from wf_phases import require_phase, require_slice
import wf_cold

from adapter_writer import writer_config_file, writer_read_table, WriterFail


ADAPTER = Path(__file__).resolve()  # a file of the adapter folder, as in adapter.py: parents[2] is the plugin
METER_VERDICT_RE = re.compile(r"(?im)^[\s>*-]*[`*_]*(status|verdict)[`*_]*\s*:\s*[`*_]*([a-z][a-z_]*)")
# The retired canvas flow's record root (2.0.0 retired it): only the meter reads it, to attribute old design spans.
OLD_DESIGN_ROOT_REL = "docs/reference/design"

ADAPTER_CMD = "sikstack-adapter"  # the plugin's bin/ command for this file
CONFIG_NAME = "config.toml"  # .sikstack/config.toml: the [claude.<row>] tables are this adapter's
PLUGIN_NAME = "sikstack"  # Claude Code namespaces every plugin agent: subagent_type is `sikstack:<agent>`


RETIRED_EXECUTOR_TIERS = ("low",)  # [claude.low]: dropped in workspace v23, still refused with its migration
# [claude.cheap]: the Haiku row for docs and qa, retired in workspace v83 (those slices run on the mid row);
# refused with its migration. The meter still reads old spans as `cheap` (METER_ROUTES).
RETIRED_ROUTES = ("cheap",)
# The executor route table (workspace v53): ONE table, owned here, that the orchestrator dispatches
# from. A row is a (model, effort) pair the dispatch passes per call; `route` prints the
# resolved row for a slice; the plugin agent's frontmatter is only the fallback. Each row is overridable, key by
# key, under [claude.<row>] in .sikstack/config.toml. There is no Haiku slice row: v83 retired `cheap`
# (docs and qa rated low ran on Haiku); every slice rated low runs on the mid row.
# `explore` is the read-only lookup agent (.claude/agents/Explore.md), not a slice route.
# `design` is the design subagent's own row (.claude/agents/design-drafter.md, workspace v60): never
# a slice's route -- only `route --drafter` dispatches on it.
# `critic` owns .claude/agents/design-critic.md and judges one design build when the operator asks for a critic.
# Not a slice route; `route --critic` dispatches it, and it may run on the drafter's model (v75). The `judge` row
# (the critic's judge mode, v60) retired in 2.0.0: a [claude.judge] table left in config.toml is a warning, never
# an error (RETIRED_WARN_ROUTES); the meter still labels old judge spans.
# The `reader` row (P51), the fresh-eyes PR reader's, retired in 0.24.0 with its agent, never once dispatched: a
# [claude.reader] table left in config.toml is a warning, never an error (RETIRED_WARN_ROUTES).
# `code` owns .claude/agents/code-reader.md, the blind code reader: it reads one code change cold (the
# diff over the product pathspec and the files at head, never the workspace's records), reproduces each
# suspicion with a throwaway script and writes one findings file. Not a slice route; `route --code`
# dispatches it. Its own row, so the operator can repoint it alone.
# One executor (workspace v66): the three slice rows -- high, research and mid -- all run the
# one `slice-executor` file, whose frontmatter carries the mid row (the default route). The two
# executor tiers of v23-v65 (slice-executor-mid / -high, split because the Agent tool could not set
# effort per dispatch before Claude Code 2.1.292) are retired, and so is the `tier` they carried:
# a dispatch names its row (`route=`), and the verdict records it (`route:`).
# Every row takes an Agent-tool alias only: the model is passed per dispatch (sync-agents, which wrote a row into an
# agent file's frontmatter, retired with the installer: a plugin agent takes the per-dispatch override, R1).
# effort = "" is the escape hatch for a model that rejects the parameter: no per-dispatch effort. The named modes of
# v29-v52 (a top-level `mode` key) are retired; read_config_routes refuses one.
# The defaults are the operator's own routes (workspace v80, v83): every opus row at high, mid on opus at
# medium, haiku at xhigh for explore only.
EXECUTOR_ROUTES = ("high", "research", "design", "critic", "code", "mid", "explore")  # print order
# Skipped with a warning= line, so an older config.toml still reads: the release and what the row ran.
RETIRED_WARN_ROUTES = ("judge", "reader")
RETIRED_WARN_WHY = {"judge": "2.0.0 (the design critic's judge mode)", "reader": "0.24.0 (the fresh-eyes PR reader)"}
CONFIG_WARNINGS: list = []  # read_config_routes' warning= lines, printed by route
# v88 (P47-p5.S4): a per-page design round's spans carry `pass: frame | page <slug> | join` (drafter) or
# `scope: page | cross` (critic) in their prompt; the meter labels them apart so the means estimate a round.
# They run the design / critic rows: no route row of their own.
METER_PASS_ROUTES = ("design-frame", "design-page", "design-join", "critic-page", "critic-cross")
METER_ROUTES = EXECUTOR_ROUTES + METER_PASS_ROUTES + RETIRED_WARN_ROUTES + RETIRED_ROUTES  # the meter's order: history still holds judge and cheap spans
ROUTE_DEFAULTS = {
    "high": {"model": "opus", "effort": "high"},
    "research": {"model": "opus", "effort": "high"},
    "design": {"model": "fable", "effort": "high"},
    "critic": {"model": "opus", "effort": "high"},
    "code": {"model": "opus", "effort": "high"},
    "mid": {"model": "opus", "effort": "medium"},
    "explore": {"model": "haiku", "effort": "xhigh"},
}
# The plugin agent each row dispatches to (`plugin_agent` adds the namespace). The design row owns design-drafter and follows no other row, so one [claude.design]
# override governs it alone (before v60 it followed the high row). The critic row owns
# design-critic, the code row code-reader.
SLICE_AGENT = "slice-executor"
ROUTE_AGENT = {"high": SLICE_AGENT, "research": SLICE_AGENT, "design": "design-drafter", "critic": "design-critic",
               "code": "code-reader", "mid": SLICE_AGENT,
               "explore": "Explore"}
# The executor pair v66 retired (last shipped in v65): old transcripts still name them, so the meter
# keeps reading them (`_meter_route`, `_meter_collect`'s canon map).
RETIRED_AGENTS = ("slice-executor-high", "slice-executor-mid")
AGENT_MODEL_ALIASES = ("opus", "sonnet", "haiku", "fable")  # the Agent tool's `model` enum
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")  # the Agent tool's `effort` enum
# Commit attribution follows the model a slice actually ran on; anything else prints verbatim.
MODEL_ATTRIBUTION = {"opus": "Claude Opus 5.5", "sonnet": "Claude Sonnet 5.5",
                     "haiku": "Claude Haiku 5.5", "fable": "Claude Fable 5.2"}
# A loopback ANTHROPIC_BASE_URL is a local proxy (ocx's Kiro sidecar listens on 127.0.0.1:10100)
# that serves no Haiku 5.5: there the explore row falls back to EXPLORE_PROXY_MODEL, printed as a
# `fallback=` line by route.
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
EXPLORE_PROXY_MODEL = "sonnet"
# The same proxy serves no Fable either. The drafter must run, so a Fable design dispatch behind it falls back to DESIGN_PROXY_MODEL
# (a `fallback=` line), whether Fable came from [claude.design] or from the phase's `Drafter:` line.
DESIGN_PROXY_MODEL = "opus"
# The phase's drafter (v96): a `Drafter: <alias>` line under intent.md's `## Design Style`, recorded at
# /create-phase (or with DECOMP's style question) from the orchestrator's suggestion and the operator's
# answer. `route --drafter --phase <P>` dispatches every drafter pass of that phase's jobs on it,
# the effort staying the design row's; no line is the design row. `opus` or `fable` only (passed per dispatch as
# an Agent-tool alias, and the two a design drafter is offered). The engine reads no markdown structure (headings
# and fences take too many forms to read safely): a line anywhere in intent.md that STARTS with the label counts,
# after list, quote, bold and table markup (`- **Drafter:** fable`, `> Drafter = fable`, `| Drafter | fable |`,
# `Drafter model: fable`); prose that only mentions the drafter is not a label line. The value must be exactly
# one of the two (`fable | opus` is refused), and two label lines that disagree are refused.
DRAFTER_CHOICES = ("opus", "fable")
DRAFTER_LINE_RE = re.compile(r"drafter(?:\s+model)?\s*[:=|]\s*(.*)$", re.IGNORECASE)


def read_config_routes() -> dict:
    """{(row, key): value} from `.sikstack/config.toml`'s [claude.<row>] tables: the per-row overrides of the route
    table.

    Strict subset of TOML inside those tables -- a row of EXECUTOR_ROUTES holding model/effort keys with
    double-quoted string values; '#' comments and blanks ignored. Anything else there is an error naming its line, so
    a typo surfaces instead of silently keeping a default. Any other table ([cloud], ...) belongs to another part of
    sikstack and is skipped whole. A retired shape (the v29-v52 `mode` key, [claude.low], [codex.*]) is refused with
    its migration."""
    path = ROOT / CONFIG_NAME
    values: dict = {}
    CONFIG_WARNINGS.clear()
    if not path.exists():
        return values
    section = None
    foreign = False  # inside a table that is not [claude.<row>]: not ours to read
    rows = ", ".join(sorted(EXECUTOR_ROUTES))
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and not re.match(r"^\[\s*(claude|codex)\s*\.", line):
            foreign, section = True, None
            continue
        if foreign and not line.startswith("["):
            continue
        foreign = False
        if re.match(r"^mode\s*=", line):
            raise SystemExit(
                f"config.toml line {n}: the economy/flex presets were retired in workspace v53 — delete this line; "
                "the route table replaces them (flex was xhigh on both executor rows: set effort = \"xhigh\" under [claude.mid] "
                f"and [claude.high] to keep it); run: {ADAPTER_CMD} route"
            )
        if re.match(r"^\[\s*codex\s*\.\s*[^\]]*\]\s*(?:#.*)?$", line):
            raise SystemExit(
                f"config.toml line {n}: Codex support was removed in workspace v31 — "
                "this workspace ships Claude Code only, so drop this section"
            )
        m = re.match(r"^\[\s*claude\s*\.\s*([^\]\s]*)\s*\]\s*(?:#.*)?$", line)
        if m:
            name = m.group(1)
            if name in RETIRED_WARN_ROUTES:
                CONFIG_WARNINGS.append(f"warning=config.toml line {n}: the [claude.{name}] row retired in sikstack "
                                       f"{RETIRED_WARN_WHY[name]}; its table is skipped -- drop it")
                foreign, section = True, None
                continue
            if name in RETIRED_ROUTES:
                raise SystemExit(
                    f"config.toml line {n}: the {name} row was retired in workspace v83 — docs and qa slices "
                    "rated low now run on the mid row; drop this section (to change their model, set [claude.mid])"
                )
            if name in RETIRED_EXECUTOR_TIERS:
                raise SystemExit(
                    f"config.toml line {n}: the {name} executor tier was retired in workspace v23 — "
                    "drop this section or move its settings to [claude.mid]"
                )
            if name not in EXECUTOR_ROUTES:
                raise SystemExit(f"config.toml line {n}: unknown route {name} (valid: {rows})")
            section = name
            continue
        m = re.match(r'^(model|effort)\s*=\s*"([^"]*)"\s*(?:#.*)?$', line)
        if m:
            key, value = m.group(1), m.group(2)
            if section is None:
                raise SystemExit(f"config.toml line {n}: key outside a section — put it under [claude.<row>] ({rows})")
            if (section, key) in values:
                raise SystemExit(f"config.toml line {n}: duplicate {key} for [claude.{section}]")
            if key == "model" and not value:
                raise SystemExit(f"config.toml line {n}: [claude.{section}] model must not be empty (efforts may be empty; models may not)")
            if key == "effort" and value and value not in EFFORT_LEVELS:
                raise SystemExit(
                    f"config.toml line {n}: [claude.{section}] effort must be one of {', '.join(EFFORT_LEVELS)} "
                    f"— or \"\" to write no effort line (got {value!r})"
                )
            if key == "model" and value not in AGENT_MODEL_ALIASES:
                raise SystemExit(
                    f"config.toml line {n}: [claude.{section}] model {value!r}: every row's model is passed per dispatch, "
                    f"so it must be an Agent-tool alias ({', '.join(AGENT_MODEL_ALIASES)})"
                )
            values[(section, key)] = value
            continue
        if re.match(r"^(model|effort)\s*=", line):
            raise SystemExit(f'config.toml line {n}: values must be double-quoted TOML strings, e.g. model = "sonnet" under [claude.<row>]')
        raise SystemExit(f"config.toml line {n}: cannot parse {line!r} (expected [claude.<row>] with row one of {rows}, or model/effort = \"...\")")
    return values


def resolve_routes(overrides=None) -> dict:
    """{row: {model, effort, model_source, effort_source}} in EXECUTOR_ROUTES order: the engine
    defaults overlaid key by key with config.toml. A source is `default` or `config.toml`."""
    if overrides is None:
        overrides = read_config_routes()
    resolved: dict = {}
    for row in EXECUTOR_ROUTES:
        entry: dict = {}
        for key in ("model", "effort"):
            if (row, key) in overrides:
                entry[key], entry[f"{key}_source"] = overrides[(row, key)], CONFIG_NAME
            else:
                entry[key], entry[f"{key}_source"] = ROUTE_DEFAULTS[row][key], "default"
        resolved[row] = entry
    return resolved


def route_overrides(routes: dict) -> list:
    """`override=` lines for the rows config.toml sets: what each pins against the default, or that it repeats the
    default (and so would stop following a later one); the operator decides whether to drop each [claude.<row>]."""
    def pair(model, effort):
        return f"{model}@{effort or '(no effort)'}"
    lines = []
    for row in EXECUTOR_ROUTES:
        entry, default = routes[row], ROUTE_DEFAULTS[row]
        if CONFIG_NAME not in (entry["model_source"], entry["effort_source"]):
            continue
        if (entry["model"], entry["effort"]) == (default["model"], default["effort"]):
            lines.append(f"override={row} {pair(entry['model'], entry['effort'])} same as the default "
                         f"(drop [claude.{row}] to follow later defaults)")
        else:
            lines.append(f"override={row} {pair(entry['model'], entry['effort'])} "
                         f"(default {pair(default['model'], default['effort'])})")
    return lines


def route_source(entry: dict) -> str:
    """One source for a resolved row, or `model <s> / effort <s>` when its two keys differ."""
    if entry["model_source"] == entry["effort_source"]:
        return entry["model_source"]
    return f"model {entry['model_source']} / effort {entry['effort_source']}"


def plugin_agent(name: str) -> str:
    """The `subagent_type` a dispatch names: the plugin's namespace, then the agent (`sikstack:slice-executor`). A bare
    name would reach a built-in agent of that name (`Explore`) or none."""
    return f"{PLUGIN_NAME}:{name}"


def _loopback_base_url():
    """ANTHROPIC_BASE_URL when its host is loopback (a local proxy such as ocx's Kiro sidecar), else None."""
    url = os.environ.get("ANTHROPIC_BASE_URL", "").strip()
    if not url:
        return None
    try:
        host = urlparse(url if "://" in url else f"http://{url}").hostname
    except ValueError:
        return None
    return url if host in LOOPBACK_HOSTS else None


def _route_fallback(row: str, routes: dict, proxy) -> tuple:
    """(model, effort, `fallback=` line or None) to dispatch one row under the environment: behind a
    loopback proxy (no Haiku 5.5, no Fable) the explore row takes EXPLORE_PROXY_MODEL and a Fable
    design row DESIGN_PROXY_MODEL."""
    model, effort = routes[row]["model"], routes[row]["effort"]
    if row == "design" and proxy is not None and model_family(model) == "fable":
        return DESIGN_PROXY_MODEL, effort, (f"fallback=design model {model} -> {DESIGN_PROXY_MODEL} "
                                            f"(loopback ANTHROPIC_BASE_URL {proxy}: ocx/Kiro serves no Fable)")
    if row != "explore" or proxy is None or model == EXPLORE_PROXY_MODEL:
        return model, effort, None
    return EXPLORE_PROXY_MODEL, effort, (f"fallback=explore model {model} -> {EXPLORE_PROXY_MODEL} "
                                         f"(loopback ANTHROPIC_BASE_URL {proxy}: ocx/Kiro serves no Haiku 5.5)")


def model_family(model: str):
    """The model family a row's model names, for the drafter's proxy fallback and the meter's routes: an
    alias is its own family; a full id names one (`claude-opus-5-5`, a provider id such as `us.anthropic.claude-opus-…`, a
    `[1m]` suffix -> opus). `inherit` and an id naming no family are None: unknown here."""
    m = (model or "").strip().lower()
    if m in AGENT_MODEL_ALIASES:
        return m
    found = re.search(r"(?<![a-z])(" + "|".join(AGENT_MODEL_ALIASES) + r")(?![a-z])", m)
    return found.group(1) if found else None


def phase_drafter(pdir: Path):
    """The model the phase's intent.md names on its `Drafter:` line (`opus` or `fable`; written under
    `## Design Style`), or None when no line names one. Never silently replaced by the default: a label line with
    another value, or two that disagree, is refused (DRAFTER_LINE_RE's comment has the forms read)."""
    intent = pdir / "intent.md"
    if not intent.is_file():
        return None
    hint = "; write one line `Drafter: fable` or `Drafter: opus` under ## Design Style, or delete it for the design row"
    found = []
    for line in intent.read_text(encoding="utf-8").split("\n"):
        bare = re.sub(r"^(?:>\s*)*(?:[-+*]\s+|\d+[.)]\s+)?", "", line.strip())
        bare = bare.replace("*", "").replace("`", "").strip()
        if bare.startswith("|"):
            bare = bare.strip("|").strip()
        m = DRAFTER_LINE_RE.match(bare)
        if not m:
            continue
        value = m.group(1).strip().rstrip("|").strip().lower()
        if value not in DRAFTER_CHOICES:
            raise SystemExit(f"route: {pdir.name}'s intent.md names the drafter {m.group(1).strip()!r}{hint}")
        found.append(value)
    if len(set(found)) > 1:
        raise SystemExit(f"route: {pdir.name}'s intent.md names two drafters ({', '.join(found)}){hint}")
    return found[0] if found else None


def _route_env_warnings() -> list:
    """`warning=` lines for the environment variables that outrank a per-dispatch model or effort."""
    lines = []
    level = os.environ.get("CLAUDE_CODE_EFFORT_LEVEL", "").strip()
    if level:
        lines.append(f"warning=CLAUDE_CODE_EFFORT_LEVEL={level} is set and outranks every per-dispatch effort "
                     "(and every agent file's effort line); unset it for the route table's efforts to apply")
    force = os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL_FORCE", "").strip()
    if force and force.lower() not in ("0", "false", "no"):
        lines.append(f"warning=CLAUDE_CODE_SUBAGENT_MODEL_FORCE={force} is set and overrides every model "
                     "(per-dispatch and frontmatter alike); unset it for the route table's models to apply")
    return lines


def slice_route(kind, risk, retry: bool) -> tuple:
    """(row, reason) for one dispatch: kind first, then risk, then attempt -- bump up, never down.
    A second attempt is always the high row; review, decomposition and co-work (the mockup span)
    route high by kind and research to the research row, whatever `risk` says; otherwise only a
    risk of exactly `low` reaches the mid row (implementation, fix, docs and qa; v83 retired the
    Haiku cheap row that docs and qa rated low ran on)."""
    if retry:
        return "high", "second attempt"
    if kind in ("review", "decomposition", "co-work"):
        return "high", f"kind {kind}"
    if kind == "research":
        return "research", "kind research"
    if risk != "low":
        return "high", f"risk {risk if risk not in (None, '') else 'unset'} (not low)"
    if kind in ("implementation", "fix", "docs", "qa"):
        return "mid", f"kind {kind} rated low"
    return "high", f"unknown kind {kind if kind not in (None, '') else 'unset'}"


# The executor's playbook per slice kind (0.24.0): `route <slice>` prints it as `playbook=`, the absolute path in the
# plugin this adapter runs from (an executor's Bash has no ${CLAUDE_PLUGIN_ROOT}), and the orchestrator pins it under
# ## Dispatch with the other lines. A co-work slice runs inline on the orchestrator (the design-cowork skill), never
# on an executor; implementation and docs have none (an ablation found the plan the whole brief). A plan.md carrying
# `## Wave` adds wave.md beside it.
PLAYBOOK_DIR = ADAPTER.parents[2] / "skills" / "do-whole-phase" / "playbooks"
PLAYBOOKS = {"implementation": None, "docs": None, "fix": "fix.md", "research": "investigation.md",
             "review": "review.md", "qa": "verify.md", "decomposition": "decompose.md", "co-work": None}
CLAIMS_KINDS = ("implementation", "fix")  # a plan of these kinds carries `## Claims and contracts`
CLAIMS_RE = re.compile(r"^##[ \t]+Claims and contracts[ \t]*$", re.M | re.I)
WAVE_RE = re.compile(r"^##[ \t]+Wave[ \t]*$", re.M)
# With a [writer] table, a slice of these kinds also gets writer.md, so prose it writes for a reader (a runbook,
# Korean copy) reaches the writer whether or not its plan says so.
WRITER_KINDS = ("implementation", "fix", "docs")


def _writer_configured() -> bool:
    """True when the workspace's config.toml has a [writer] table; an unreadable one counts as none here."""
    try:
        return writer_read_table(writer_config_file()) is not None
    except WriterFail:
        return False


def slice_plan_lines(kind, sdir: Path) -> list:
    """`route <slice>`'s playbook= line(s) and its plan advice: the kind's playbook, wave.md when plan.md carries
    `## Wave`, and one advice: line for an implementation or fix plan without `## Claims and contracts`."""
    try:
        plan = (sdir / "plan.md").read_text(encoding="utf-8")
    except OSError:
        plan = ""
    if kind == "co-work":
        lines = ["playbook=none (co-work runs inline on the orchestrator: the design-cowork skill)"]
    elif PLAYBOOKS.get(kind):
        lines = [f"playbook={PLAYBOOK_DIR}/{PLAYBOOKS[kind]}"]
    elif kind in PLAYBOOKS:
        lines = [f"playbook=none ({kind}: the plan is the whole brief)"]
    else:
        lines = [f"playbook=none (unknown kind {kind if kind not in (None, '') else 'unset'})"]
    if WAVE_RE.search(plan):
        lines.append(f"playbook={PLAYBOOK_DIR}/wave.md")
    if kind in WRITER_KINDS and _writer_configured():
        lines.append(f"playbook={PLAYBOOK_DIR}/writer.md")
    if kind in CLAIMS_KINDS and not CLAIMS_RE.search(plan):
        lines.append("advice: plan.md has no ## Claims and contracts" + ("" if plan else " (no plan.md yet)"))
    elif kind in CLAIMS_KINDS:
        lines += claims_advice(plan)
    return lines


UNCHANGED_LINE_RE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?\**Unchanged\b", re.M | re.I)
CONTRACT_ITEM_RE = re.compile(r"^([ \t]*)(?:[-*][ \t]+)?\**External contracts?\b\**[ \t]*:?\**[ \t]*(.*)$", re.I)
CONTRACT_RUN_RE = re.compile(r"\brun:|https?://", re.I)
CONTRACT_UNREAD_SOURCE_RE = re.compile(r"tool description|sibling file", re.I)


def claims_advice(plan: str) -> list:
    """P125: advice: for a `## Claims and contracts` with no `Unchanged:` line (the case the review runs on the base
    and the head; `Unchanged: none -- <why>` when nothing can stay the same), and one per external contract that names
    no run (`run: <command> -> <what it printed>`) and no vendor URL: read from a tool description or a sibling file,
    it is `unread`."""
    m = CLAIMS_RE.search(plan)
    section = plan[m.end():]
    nxt = re.search(r"^##[ \t]", section, re.M)
    section = section[:nxt.start()] if nxt else section
    out = []
    if not UNCHANGED_LINE_RE.search(section):
        out.append("advice: plan.md names no unchanged case: add `Unchanged:` under ## Claims and contracts (a case the "
                   "change must not affect, run on the base and the head), or `Unchanged: none -- <why>`")
    lines = section.splitlines()
    for i, line in enumerate(lines):
        cm = CONTRACT_ITEM_RE.match(line)
        if not cm:
            continue
        indent = len(cm.group(1).expandtabs())
        item = [line]
        for nxt_line in lines[i + 1:]:
            if nxt_line.strip() and (len(nxt_line) - len(nxt_line.lstrip(" \t")) <= indent):
                break
            item.append(nxt_line)
        text = " ".join(" ".join(item).split())
        what = " ".join(cm.group(2).replace("**", "").split())
        if CONTRACT_RUN_RE.search(text) or re.match(r"none\b", what, re.I) or (not what and len(item) == 1):
            continue  # it names its run or a vendor page; there is none; or a bare heading whose items follow as their own
        what = what or " ".join(" ".join(item[1:]).split()).lstrip("-* ")
        what = what if len(what) <= 80 else what[:79] + "…"
        why = "its source is a tool description or a sibling file" if CONTRACT_UNREAD_SOURCE_RE.search(text) else "it names no run and no vendor URL"
        out.append(f"advice: external contract unread: \"{what}\" -- {why}; name the run that shows it "
                   f"(run: <command> -> <what it printed>) or the vendor's page")
    return out


def _dispatch_lines(row: str, routes: dict, proxy) -> tuple:
    """(the model..attribution lines for one dispatch on `row`, its fallback line or None)."""
    model, effort, fallback = _route_fallback(row, routes, proxy)
    lines = [
        f"model={model}",
        f"pass_model={'yes' if model in AGENT_MODEL_ALIASES else 'no'}",
        f"effort={effort}",
        f"pass_effort={'yes' if effort else 'no'}",
        f"attribution={MODEL_ATTRIBUTION.get(model, model)}",
    ]
    return lines, fallback


def cmd_executor_route(args: argparse.Namespace) -> None:
    """Print the deterministic routing decision the orchestrator dispatches from, one key=value per
    line: bare, the resolved route table with any override, fallback and proxy lines; with a slice id, that
    slice's route (--retry: its second attempt); --drafter / --critic / --code /
    --explore, the design subagent's (the design row), the design critic's (the critic row), the blind code reader's
    (the code row, running code-reader) and the lookup agent's (the explore row). Every form names the
    agent file it dispatches to as `subagent_type=`; the three slice rows all run slice-executor.

    The critic may share the drafter's model (v75).
    Reads config.toml (a malformed one errors here) and writes nothing."""
    forms = [f for f, on in (("<slice_id>", args.slice is not None), ("--drafter", args.drafter), ("--critic", args.critic),
                             ("--code", args.code),
                             ("--explore", args.explore)) if on]
    if len(forms) > 1:
        raise SystemExit(f"route: {' and '.join(forms)} are mutually exclusive; give at most one")
    if args.retry and args.slice is None:
        raise SystemExit("route: --retry needs a <slice_id> (a second attempt is a slice's)")
    if args.phase and not args.drafter:
        raise SystemExit("route: --phase reads the phase's drafter and goes with --drafter only")
    routes = resolve_routes()
    drafter = phase_drafter(require_phase(args.phase)) if args.phase else None
    if drafter:
        routes = {**routes, "design": {**routes["design"], "model": drafter}}
    proxy = _loopback_base_url()
    if args.slice is not None:
        sdir = require_slice(args.slice)
        sdata = read_json(sdir / "slice.json")
        kind, risk = sdata.get("kind"), sdata.get("risk")
        attempt = 2 if args.retry else 1
        row, reason = slice_route(kind, risk, args.retry)
        lines, fallback = _dispatch_lines(row, routes, proxy)
        print(f"slice={args.slice}")
        print(f"phase={args.slice.split('.', 1)[0]}")
        print(f"kind={kind if kind not in (None, '') else 'unset'}")
        print(f"risk={risk if risk not in (None, '') else 'unset'}")
        print(f"attempt={attempt}")
        print(f"route={row}")
        print(f"reason={reason}")
        print(f"subagent_type={plugin_agent(ROUTE_AGENT[row])}")
        print("\n".join(lines))
        print("\n".join(slice_plan_lines(kind, sdir)))
        extra = [fallback] if fallback else []
    elif args.drafter or args.critic or args.code or args.explore:
        row = ("design" if args.drafter else "critic" if args.critic else "code" if args.code else "explore")
        agent = ROUTE_AGENT[row]
        lines, fallback = _dispatch_lines(row, routes, proxy)
        print(f"agent={agent}")
        print(f"route={row}")
        if args.drafter:
            print(f"drafter_source={'phase ' + args.phase + ' Drafter: ' + drafter if drafter else 'design row'}")
        print(f"subagent_type={plugin_agent(agent)}")
        print("\n".join(lines))
        extra = [fallback] if fallback else []
    else:
        table = [("route", "agent", "model", "effort", "source")] + [
            (row, plugin_agent(ROUTE_AGENT[row]), routes[row]["model"], routes[row]["effort"] or "(no effort line)", route_source(routes[row]))
            for row in EXECUTOR_ROUTES
        ]
        widths = [max(len(r[i]) for r in table) for i in range(4)]
        for r in table:
            print("  ".join(c.ljust(w) for c, w in zip(r, widths)) + "  " + r[4])
        extra = route_overrides(routes) + [f for f in (_route_fallback(row, routes, proxy)[2] for row in EXECUTOR_ROUTES) if f]
        if proxy is None:
            extra.insert(0, "proxy=none")
        else:
            extra.insert(0, f"proxy={proxy} (loopback)")
    for line in extra + CONFIG_WARNINGS + _route_env_warnings():
        print(line)


_VERDICTS = ("done", "escalate", "needs_operator", "blocked")  # the verdict table's columns; anything else is `other`


def _slice_verdicts(phase=None, slice_id=None) -> dict:
    """{slice id: (kind, verdict, source)} of every active and archived slice (one phase's, or one slice): the
    verdict is the `status:` line of its result.md (the executor's verdict block), else its slice.json status. A
    linked checkout's evicted archived slices are read through the cache, their result.md beside them (wf_cold)."""
    out = {}
    archived = sorted(wf_cold.archived_glob("*/slices/*/slice.json", siblings=("result.md",)), key=wf_cold.truth_rel)
    for root in (ACTIVE, ARCHIVED):
        for sj in ((sorted(root.glob("*/slices/*/slice.json")) if root.is_dir() else []) if root is ACTIVE else archived):
            try:
                data = read_json(sj)
            except (OSError, ValueError):
                continue
            sid = data.get("id") if isinstance(data, dict) else None
            if not isinstance(sid, str) or (slice_id and sid != slice_id) or (phase and sid.split(".", 1)[0] != phase):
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


def _verdict_table(verdicts: dict) -> dict:
    """{kind: {n, done, escalate, needs_operator, blocked, other}} over _slice_verdicts' values."""
    table: dict = {}
    for kind, verdict, _source in verdicts.values():
        row = table.setdefault(kind, {"n": 0, **{v: 0 for v in _VERDICTS}, "other": 0})
        row["n"] += 1
        row[verdict if verdict in _VERDICTS else "other"] += 1
    return dict(sorted(table.items()))
