"""Which model runs the code reader, the critic and the drafter, and whether the cross-reviewer runs: what both
harnesses' adapter_route.py share.

A role's model is the phase's choice (intent.md), else its row in config.toml, else the row's default. The rows are each
adapter's own; here are the phase's lines, config.toml's `[cross]` table, and the dispatch lines of a role that
`sikstack-adapter run-agent` runs because the harness's own subagent tool has no such model.

Helium, neon, sonnet and opus are offered. Fable and carbon run only when the operator names them: they are read, and
no message, help or example lists them."""
from __future__ import annotations

import re
from pathlib import Path

ROLE_ROW = {"reader": "code", "critic": "critic", "drafter": "design"}  # a role's name on the phase's line -> its row
CHOICE_ROWS = tuple(ROLE_ROW.values())
AGY_ONLY = ("helium", "neon", "carbon")  # no Claude Code subagent runs these
OFFERED = ("helium", "neon", "sonnet", "opus")
NAMED = OFFERED + ("carbon", "fable")
OFF = "off"  # the critic's and the cross-reviewer's

# One line in intent.md, `Models: reader neon; critic off; drafter sonnet; cross off`, any subset, only what departs
# from the defaults. `Drafter: <model>` (before this line there was only that one) is still read. Both are read plain,
# in bold or as a list item, the label's capital required, and never in a `>` quote or a code fence: intent.md quotes
# the operator. A label line that is prose (`Drafter:` with more than one word after it, `Models:` naming no role and
# no model) is no setting, and a warning= line says so; anything else unreadable is refused with how to write it.
LABEL_RE = re.compile(r"(Models|Drafter):\s*(.*)$")
ITEM_RE = re.compile(r"^(?:[-+*]\s+|\d+[.)]\s+)")
FENCE_RE = re.compile(r"(`{3,}(?=[^`]*$)|~{3,})")
HOW = ('; write one line such as "Models: reader neon; critic off; drafter sonnet; cross off", naming only what departs '
       f"from the defaults (reader, critic, drafter: {', '.join(OFFERED)}; critic, cross: {OFF}), or delete it")


def _label_lines(text: str):
    """(line number, label, value, quoted) of each `Models:` / `Drafter:` line outside a `>` quote and a code fence.
    `quoted`: a plain line right under a quoted one, which Markdown shows inside that quote."""
    fence, quote = None, False
    for n, line in enumerate(text.splitlines(), start=1):
        raw = line.strip()
        body = ITEM_RE.sub("", raw)
        if fence:
            if raw and not raw.strip(fence[0]) and len(raw) >= len(fence):
                fence = None
            continue
        opened = FENCE_RE.match(body)
        if opened:
            fence, quote = opened.group(1), False
            continue
        if body.startswith(">"):
            quote = True
            continue
        quote = quote and bool(raw) and body == raw and not raw.startswith("#")
        found = LABEL_RE.match(body.replace("*", "").replace("`", "").strip())
        if found:
            yield n, found.group(1), found.group(2).strip(), quote


def _models_line(value: str, where: str) -> dict:
    """{role: model or off} of one `Models:` line, {} for prose; refuses what it cannot read."""
    if not set(re.findall(r"[a-z]+", value.lower())) & {*ROLE_ROW, "cross", *NAMED}:
        return {}
    out: dict = {}
    for part in filter(None, (p.strip() for p in value.rstrip(". ").split(";"))):
        role, _, model = part.lower().partition(" ")
        model = model.strip()
        allowed = (OFF,) if role == "cross" else NAMED + ((OFF,) if role == "critic" else ()) if role in ROLE_ROW else ()
        if model not in allowed:
            raise SystemExit(f"route: {where} Models: cannot read {part!r}{HOW}")
        if out.setdefault(role, model) != model:
            raise SystemExit(f"route: {where} Models: names two models for the {role}{HOW}")
    return out


def phase_choice(pdir: Path, role: str) -> tuple:
    """(model or `off`, where it was set, warning= lines) for `role` (`reader`, `critic`, `drafter`, `cross`) from the
    phase's intent.md; (None, None, warnings) when it names none."""
    try:
        text = (pdir / "intent.md").read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, None, []
    found, warnings = [], []
    for n, label, value, quoted in _label_lines(text):
        if label == "Drafter" and role != "drafter":
            continue
        where = f"{pdir.name}'s intent.md line {n}:"
        if quoted:
            warnings.append(f"warning={where} {label}: stands right under a quoted line, so it was read as part of the "
                            "quote; to set it, put a blank line above it")
            continue
        words = value.lower().split()
        if label == "Models":
            choice = _models_line(value, where)
            prose, model = not choice, choice.get(role)
        else:
            prose, model = len(words) != 1, words[0] if words else None
            if not prose and model not in NAMED:
                raise SystemExit(f"route: {where} names the drafter {value!r}{HOW}")
        if prose:
            warnings.append(f"warning={where} {label}: was read as prose, not as a setting; to set a model,{HOW[1:]}")
        elif model:
            found.append((model, f"phase {pdir.name} {label}: {model if label == 'Drafter' else f'{role} {model}'}"))
    if len({model for model, _source in found}) > 1:
        raise SystemExit(f"route: {pdir.name}'s intent.md names two models for the {role} "
                         f"({', '.join(source for _model, source in found)}){HOW}")
    return (*found[0], warnings) if found else (None, None, warnings)


def cross_off(config: Path):
    """`config.toml [cross]` when that table turns the cross-reviewer off, else None. The table holds `model = "off"`
    and nothing else: the model is the other provider's strong one. It is one for both harnesses and no
    `[<harness>.cross]` row, which would stop every `route` of an older engine."""
    if not config.is_file():
        return None
    inside, off = False, None
    for n, raw in enumerate(config.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if line.startswith("["):
            inside = bool(re.match(r"\[\s*cross\s*\]\s*(?:#.*)?$", line))
        elif inside and line and not line.startswith("#"):
            if not re.match(r'model\s*=\s*"off"\s*(?:#.*)?$', line):
                raise SystemExit(f'config.toml line {n}: [cross] takes model = "off" and nothing else (got {line!r}); '
                                 "delete the table to run the cross-review")
            off = f"{config.name} [cross]"
    return off


def print_off(row: str, source: str) -> None:
    """A role that is off: where it was set, and no line to dispatch by."""
    print(f"route={row}\noff={source}")


def run_agent_lines(model: str, effort: str = "high", attribution: bool = True) -> list:
    """The dispatch lines of a role `run-agent` runs. pass_*=no: the harness's subagent tool takes neither value (an
    older skill, which does not read run_with=, then passes neither). A model id there always holds an effort, so an
    empty one (pass no effort) is `high`, run-agent's own default."""
    return ["run_with=run-agent", f"model={model}", "pass_model=no", f"effort={effort or 'high'}", "pass_effort=no",
            *([f"attribution=Antigravity ({model})"] if attribution else [])]


def print_cross(model: str, config: Path, pdir=None) -> None:
    """`route --cross`: the cross-reviewer's lines, `model=` for display only (run-agent picks it), or `off=`. While it
    is on, always the advice= line: nothing records that the operator was told, so it cannot say they were."""
    _off, source, warnings = phase_choice(pdir, "cross") if pdir else (None, None, [])
    source = source or cross_off(config)
    if source:
        print_off("cross", source)
    else:
        print("\n".join(["agent=cross-reviewer", "route=cross", "cross_source=default",
                         *run_agent_lines(model, attribution=False),
                         "advice=before this phase's first cross-review the orchestrator tells the operator, in one "
                         "plain line and with no stop: when it can run, it sends the phase's plan and the repo's code "
                         f"to the other provider ({model}); `Models: cross off` in the phase's intent.md turns it off, "
                         f'or `model = "off"` under [cross] in {config.name} for every phase']))
    for line in warnings:
        print(line)
