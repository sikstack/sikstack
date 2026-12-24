"""Which model runs the code reader, the critic and the drafter, and whether the cross-reviewer runs: what both
harnesses' adapter_route.py share.

A role's model is the phase's choice (intent.md), else its row in config.toml, else the row's default. The rows are each
adapter's own; here are the phase's lines, config.toml's `[cross]` table, and the dispatch lines of a role that
`sikstack-adapter run-agent` runs because the harness's own subagent tool has no such model.

Helium, neon, sonnet and opus are offered. Fable and carbon run only when the operator names them: they are read, and
no message, help or example lists them."""
from __future__ import annotations

import re
from difflib import get_close_matches
from pathlib import Path

ROLE_ROW = {"reader": "code", "critic": "critic", "drafter": "design"}  # a role's name on the phase's line -> its row
CHOICE_ROWS = tuple(ROLE_ROW.values())
AGY_ONLY = ("helium", "neon", "carbon")  # no Claude Code subagent runs these
OFFERED = ("helium", "neon", "sonnet", "opus")
NAMED = OFFERED + ("carbon", "fable")
OFF = "off"  # the critic's and the cross-reviewer's

# One line in intent.md, `Models: reader neon; critic off; drafter sonnet; cross off`, any subset, only what departs
# from the defaults. `Drafter: <model>` (before this line there was only that one) is still read. Both are read plain,
# in bold or as a list item, in any case, and never in a `>` quote or a code fence: intent.md quotes the operator.
# What tells a mistyped setting from prose is its words (_reads_as_setting): only a line made of nothing but the words
# a setting is written with is refused. Every other one is passed over with a warning= line, and so is a choice in a
# quote, a fence or another form (OTHER_RE: `Drafter = opus`, `| Drafter | opus |`). A `Models:` line passed over that
# holds a word starting with `cross` keeps the cross-review off, prose about something else too: a wrong guess must send
# nothing to the other provider.
LABEL_RE = re.compile(r"(Models|Drafter):\s*(.*)$", re.IGNORECASE)
OTHER_RE = re.compile(r"(?:[\W_]|\d+[.)])*(Models|Drafter)(?:\s+models?)?\s*[:=|\uff1a]\s*(.*)$", re.IGNORECASE)
WORDS = {"role": (*ROLE_ROW, "cross"), "model": (*NAMED, OFF, "haiku")}  # haiku: a model, though no role takes it
CROSS_RE = re.compile(r"\bcross", re.IGNORECASE)
ITEM_RE = re.compile(r"^(?:[-+*]\s+|\d+[.)]\s+)")
FENCE_RE = re.compile(r"(`{3,}(?=[^`]*$)|~{3,})")
HOW = ('; write one line such as "Models: reader neon; critic off; drafter sonnet; cross off", naming only what departs '
       f"from the defaults (reader, critic, drafter: {', '.join(OFFERED)}; critic, cross: {OFF}), or delete it")


def _label_lines(text: str):
    """(line number, label, value, why it is not read or None) of each `Models:` / `Drafter:` line, and of each line in
    a quote, a fence or another form that has such a label and a word of a setting, or one starting with `cross`."""
    fence, quote = None, False
    for n, line in enumerate(text.splitlines(), start=1):
        raw = line.strip()
        body = ITEM_RE.sub("", raw)
        bare = re.sub(r"[*_`]", "", body).strip()
        ignored = "is not in the form a setting is read in"
        if fence:
            if raw and not raw.strip(fence[0]) and len(raw) >= len(fence):
                fence = None
                continue
            ignored = "stands in a code fence, which is not read"
        elif FENCE_RE.match(body):
            fence, quote = FENCE_RE.match(body).group(1), False
            continue
        elif body.startswith(">"):
            quote, ignored = True, "stands in a quote, which is not read"
        else:
            # A plain line right under a quoted one: Markdown shows it inside that quote.
            quote = quote and bool(raw) and body == raw and not raw.startswith("#")
            found = LABEL_RE.match(bare)
            if found:
                yield (n, found.group(1).capitalize(), found.group(2).strip(),
                       "stands right under a quoted line, so it was read as part of the quote" if quote else None)
                continue
        found = OTHER_RE.match(bare)
        if found and (any(_kinds(found.group(2))) or CROSS_RE.search(found.group(2))):
            yield n, found.group(1).capitalize(), found.group(2).strip(), ignored


def _kinds(value: str) -> list:
    """`role`, `model` or None for each word: what it names, a slip of a letter or two allowed."""
    return [next((kind for kind, names in WORDS.items() if get_close_matches(word, names, 1, 0.75)), None)
            for word in re.findall(r"\w+", value.lower())]


def _reads_as_setting(label: str, value: str) -> bool:
    """True for a line of nothing but a setting's words: after `Models:` roles and models (or off), at least one of
    each, after `Drafter:` one model. One other word makes it prose, which must not stop a route."""
    kinds = _kinds(value)
    return kinds == ["model"] if label == "Drafter" else set(kinds) == {"role", "model"}


def _models_line(value: str, where: str) -> dict:
    """{role: model or off} of one `Models:` line that reads as a setting; refuses a mistyped one."""
    out: dict = {}
    for part in filter(None, (p.strip() for p in value.rstrip(". ").split(";"))):
        role, _, model = " ".join(part.lower().split()).partition(" ")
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
    for n, label, value, ignored in _label_lines(text):
        if label == "Drafter" and role != "drafter":
            continue
        where = f"{pdir.name}'s intent.md line {n}:"
        if not ignored and not _reads_as_setting(label, value):
            ignored = "was read as prose, not as a setting"
        if ignored and role == "cross" and CROSS_RE.search(value):
            found.append((OFF, f"phase {pdir.name} intent.md line {n} names the cross-review and {ignored}"))
            warnings.append(f"warning={where} {label}: {ignored}, but it names the cross-review, which stays off; to run "
                            "it, reword the line without a word that starts with `cross`, or delete the line")
        elif ignored:
            warnings.append(f"warning={where} {label}: {ignored}, and sets nothing; to set a model,{HOW[1:]}")
        elif label == "Models":
            model = _models_line(value, where).get(role)
            if model:
                found.append((model, f"phase {pdir.name} Models: {role} {model}"))
        else:
            model = value.lower().rstrip(". ")
            if model not in NAMED:
                raise SystemExit(f"route: {where} names the drafter {value!r}{HOW}")
            found.append((model, f"phase {pdir.name} Drafter: {model}"))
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
