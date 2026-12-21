"""The adapter's transcript meter: the transcripts' scan, the slice windows and the spans' attribution (the
collection `meter` reports)."""
from __future__ import annotations

import bisect
import json
import os
import re
from pathlib import Path

from wf_store import HOST_ROOT, ROOT
from wf_model import ACTIVE, ARCHIVED, MAIN_HOST, PHASE_ID_PATTERN, read_json, SLICE_SUFFIX_PATTERN
from wf_ids import _meter_ts
import wf_cold

from adapter_route import (
    METER_VERDICT_RE, model_family, OLD_DESIGN_ROOT_REL, plugin_agent, resolve_routes, RETIRED_AGENTS, ROUTE_AGENT, SLICE_AGENT,
)


def _meter_main_bucket(res: dict, sid, ts, selected, lo, hi, one: dict) -> None:
    """One main-thread request into its slice's row, else `before` / `after` the selected windows, or
    `other` (inside them, in another stream's slice)."""
    if sid is not None and selected(sid) and sid != "unattributed":
        _meter_add(res["main"].setdefault(sid, _meter_new()), one)
        return
    lo = lo if lo is not None else res["windows"].first_start
    where = "before" if (lo is not None and ts is not None and ts < lo) else "after" if (hi is None or ts is None or ts > hi) else "other"
    _meter_add(res["outside"].setdefault(where, _meter_new()), one)


# ---------------------------------------------------------------------------------------------------
# The transcript meter (workspace v61). `meter` -- and nothing else: no hook, no other
# command -- reads Claude Code's own session transcripts, `<config>/projects/<slug>/<session>.jsonl`
# (the main thread) and `<session>/subagents/agent-*.jsonl` + `.meta.json` (one file per span), and
# meters what each actually processed:
# - a request is an assistant entry, counted ONCE per `message.id` (else `requestId`): Claude Code
#   writes one entry per content block, the usage repeating with a growing `output_tokens`, so the
#   entry with the largest output is kept (the first undercounts output ~20x);
# - most subagent requests never log a final usage (`stop_reason` stays null, `output_tokens` 2-20):
#   those are counted per group (`no_final`), their output and $ are FLOORS (marked `>=`, never
#   estimated), the main thread's share is an upper bound, and context and cache are exact;
# - `message.model == "<synthetic>"` is an API error, not a request; when its text or error names a
#   usage / rate limit it is a limit hit, and a span whose LAST assistant entry is one ended on it;
# - cache writes split by `usage.cache_creation` into 5 m and 1 h (the main thread writes 1 h,
#   subagents 5 m); no split counts as 5 m;
# - context = input + cache read + cache write per request: volume processed, not window size.
# Spans go to slices by their first prompt (a `slice:` line, then a known slice id, then a design
# round address through its round.json), then by time; main-thread requests go by time into slice
# windows from `slice_status_changed` -- a slice's window runs from the previous slice's finish to its
# own finish, so planning time counts toward the slice it plans.
#
# List prices in $/MTok per model id: (input, 5 m cache write, 1 h cache write, cache read, output).
# Source: https://platform.claude.com/docs/en/about-claude/pricing (fetched 2026-10-20). A model not
# listed is never guessed: it is shown unpriced as `?`.
PRICES = {
    "claude-fable-5-2": (8.0, 10.0, 16.0, 0.20, 40.0),  # v96: list price from the claude-api skill (cached 2026-11-03)
    "claude-fable-5-1": (10.0, 12.5, 20.0, 0.25, 50.0),
    "claude-fable-5": (10.0, 12.5, 20.0, 1.0, 50.0),
    "claude-opus-5-5": (4.0, 5.0, 8.0, 0.20, 20.0),
    "claude-opus-5": (5.0, 6.25, 10.0, 0.50, 25.0),
    "claude-sonnet-5-5": (2.0, 2.5, 4.0, 0.10, 10.0),
    "claude-sonnet-5": (2.0, 2.5, 4.0, 0.20, 10.0),
    "claude-haiku-5-5": (0.10, 0.125, 0.20, 0.01, 0.50),
    "claude-haiku-4-5": (1.0, 1.25, 2.0, 0.10, 5.0),
}
# Priced by prompt length (same source): a request whose prompt -- input + cache read + cache write --
# is over the threshold pays the second row, cache hit or not.
PRICES_LONG_PROMPT = {"claude-haiku-5-5": (100_000, (0.50, 0.625, 1.0, 0.05, 2.50))}
METER_PRICES_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing, fetched 2026-10-20"
# Composed from the id block's patterns, so a tailed `P46-k2.S1` and a v73 `P-7kq2.S1` attribute beside `P12.S1`.
METER_SLICE_ID_RE = re.compile(rf"\b{PHASE_ID_PATTERN}\.{SLICE_SUFFIX_PATTERN}\b")
METER_SLICE_LINE_RE = re.compile(rf"(?im)^[\s>*`-]*slice[`*]*\s*:\s*[`*]*({PHASE_ID_PATTERN}\.[A-Za-z][A-Za-z0-9]*)")
METER_ROUND_RE = re.compile(r"\b(\d{2}-[a-z0-9][a-z0-9-]*)/(\d{2}-[a-z0-9][a-z0-9-]*)\b")
METER_LIMIT_RE = re.compile(r"(?i)\b(usage|rate|spend|session|weekly|monthly|daily|5-hour)\b[^.\n]{0,24}\blimit|\blimit (reached|exceeded)")
METER_RESET_RE = re.compile(r"(?i)\bresets?\s+(?:at\s+)?([^·\n]+?)\s*(?:·|$)")
METER_JUDGE_RE = re.compile(r"(?im)^\s*mode\s*:\s*judge\b")
METER_PASS_RE = re.compile(r"(?im)^[\s>*-]*[`*_]*pass[`*_]*\s*:\s*[`*_]*(frame|page|join)\b")
METER_SCOPE_RE = re.compile(r"(?im)^[\s>*-]*[`*_]*scope[`*_]*\s*:\s*[`*_]*(page|cross)\b")


def _meter_price(model) -> "tuple | None":
    """The PRICES row for a transcript model id (a `[1m]` tag and a `-YYYYMMDD` date stripped), else None."""
    if not isinstance(model, str):
        return None
    mid = re.sub(r"-\d{8}$", "", re.sub(r"\[[^\]]*\]$", "", model.strip()))
    return PRICES.get(mid)


def _meter_new() -> dict:
    return {"requests": 0, "input": 0, "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 0,
            "output": 0, "cost": 0.0, "unpriced": 0, "limit_hits": 0, "no_final": 0}


def _meter_add(agg: dict, other: dict) -> dict:
    for k in agg:
        agg[k] += other.get(k, 0)
    return agg


def _meter_request(agg: dict, model, usage: dict, final: bool = True) -> None:
    """Add one deduplicated request's usage (and list-price cost) into `agg`. `final` = some entry of
    the request carried a stop_reason; without one its output (and so $) is a floor."""
    def num(v):
        return v if isinstance(v, (int, float)) else 0
    inp = num(usage.get("input_tokens"))
    cr = num(usage.get("cache_read_input_tokens"))
    cw = num(usage.get("cache_creation_input_tokens"))
    out = num(usage.get("output_tokens"))
    split = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
    w1h = num(split.get("ephemeral_1h_input_tokens"))
    w5 = num(split.get("ephemeral_5m_input_tokens"))
    w5 += max(cw - w1h - w5, 0)  # no split (or a short one): the rest is a 5 m write
    agg["requests"] += 1
    agg["no_final"] += 0 if final else 1
    agg["input"] += inp
    agg["cache_read"] += cr
    agg["cache_write_5m"] += w5
    agg["cache_write_1h"] += w1h
    agg["output"] += out
    price = _meter_price(model)
    if price is None:
        agg["unpriced"] += 1
        return
    long_prompt = PRICES_LONG_PROMPT.get(re.sub(r"-\d{8}$", "", re.sub(r"\[[^\]]*\]$", "", model.strip())))
    if long_prompt and inp + cr + w5 + w1h > long_prompt[0]:
        price = long_prompt[1]
    agg["cost"] += (inp * price[0] + w5 * price[1] + w1h * price[2] + cr * price[3] + out * price[4]) / 1e6


def _meter_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(x.get("text", "") for x in content if isinstance(x, dict) and x.get("type") == "text")
    return ""


def _meter_limit(entry: dict, text: str) -> bool:
    err = " ".join(str(entry.get(k) or "") for k in ("error", "apiError"))
    return bool(METER_LIMIT_RE.search(text)) or "limit" in err.lower()


def _meter_scan(path: Path, span: bool) -> dict:
    """One transcript file read once: its deduplicated requests and limit hits, and for a span its
    first prompt, resume count, final report and first / last timestamps. Unreadable lines are skipped."""
    reqs: dict = {}   # key -> [ts, model, usage, saw a stop_reason]
    limits: list = []  # (ts, reset text)
    out = {"reqs": reqs, "limits": limits, "prompt": None, "resumes": 0, "final": None, "first": None, "last": None,
           "last_limit": None, "models": {}}
    last_asst = None
    try:
        fh = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return out
    with fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            kind = d.get("type")
            if kind not in ("assistant", "user"):
                continue
            if not span and d.get("isSidechain") is True:
                continue  # an older transcript's inline sidechain: never the main thread's
            ts = _meter_ts(d.get("timestamp"))
            if span and ts is not None:
                out["first"] = ts if out["first"] is None else min(out["first"], ts)
                out["last"] = ts if out["last"] is None else max(out["last"], ts)
            msg = d.get("message") if isinstance(d.get("message"), dict) else {}
            if kind == "user":
                if not span or d.get("isCompactSummary"):
                    continue
                content = msg.get("content")
                if isinstance(content, list) and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in content):
                    continue
                origin = d.get("origin") if isinstance(d.get("origin"), dict) else {}
                if origin.get("kind") == "coordinator":
                    out["resumes"] += 1  # a SendMessage from the orchestrator continuing this span
                elif not d.get("isMeta") and _meter_text(content).strip():
                    if out["prompt"] is None:
                        out["prompt"] = _meter_text(content)
                    else:
                        out["resumes"] += 1
                continue
            model = msg.get("model")
            if model == "<synthetic>":
                text = _meter_text(msg.get("content"))
                hit = _meter_limit(d, text)
                if hit:
                    m = METER_RESET_RE.search(text)
                    limits.append((ts, m.group(1).strip() if m else None))
                last_asst = ("limit", limits[-1][1]) if hit else ("synthetic", None)
                continue
            last_asst = ("request", None)
            if span:
                for block in msg.get("content") or []:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "text" and block.get("text", "").strip():
                        out["final"] = block["text"]
                    elif block.get("type") == "tool_use" and block.get("name") == "SubagentHandback":
                        inp = block.get("input") if isinstance(block.get("input"), dict) else {}
                        if isinstance(inp.get("message"), str):
                            out["final"] = inp["message"]
            usage = msg.get("usage")
            if not isinstance(usage, dict):
                continue
            key = msg.get("id") or d.get("requestId") or d.get("uuid")
            prev = reqs.get(key)
            final = msg.get("stop_reason") is not None
            if prev is None:
                reqs[key] = [ts, model, usage, final]
            else:
                prev[3] = prev[3] or final
                if (usage.get("output_tokens") or 0) > (prev[2].get("output_tokens") or 0):
                    prev[2] = usage
    if last_asst and last_asst[0] == "limit":
        out["last_limit"] = last_asst[1] or ""
    for _ts, model, _u, _f in reqs.values():
        out["models"][model] = out["models"].get(model, 0) + 1
    return out


def _meter_session_range(path: Path) -> tuple:
    """(first, last) timestamp of a session file from its head and its tail -- never a full read."""
    first = last = None
    try:
        with path.open("rb") as fh:
            for _ in range(200):
                line = fh.readline()
                if not line:
                    break
                try:
                    first = _meter_ts(json.loads(line).get("timestamp"))
                except (ValueError, AttributeError):
                    continue
                if first is not None:
                    break
            size = path.stat().st_size
            fh.seek(max(0, size - 1_048_576))
            for line in reversed(fh.read().splitlines()):
                try:
                    last = _meter_ts(json.loads(line).get("timestamp"))
                except (ValueError, AttributeError):
                    continue
                if last is not None:
                    break
    except OSError:
        return None, None
    if last is None:
        try:
            last = path.stat().st_mtime
        except OSError:
            pass
    return first, last if last is not None else first


def _meter_project_dirs(explicit, own: bool = False) -> tuple:
    """(project dirs to read, how they were found). `--transcripts` overrides discovery; otherwise the main
    checkout's slug under `${CLAUDE_CONFIG_DIR:-~/.claude}/projects/` (MAIN_HOST, so a worktree phase's checkout
    reads the main host's sessions too), plus every worktree's sessions under it (`<slug>--claude-worktrees-*`).
    `own`: this checkout's slug instead (HOST_ROOT or ROOT), for a reader that wants only its own sessions."""
    if explicit:
        return [Path(p).expanduser() for p in explicit], "--transcripts"
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser() / "projects"
    slug = re.sub(r"[^A-Za-z0-9]", "-", str((None if own else MAIN_HOST) or HOST_ROOT or ROOT))
    dirs = []
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if d.is_dir() and (d.name == slug or d.name.startswith(slug + "--claude-worktrees-")):
                dirs.append(d)
    return dirs, str(base / slug)


def _meter_known_slices(events: list) -> tuple:
    """({slice id: kind or None}) from the phase folders (active and archived; a linked checkout's evicted ones
    through the cache) and the events."""
    kinds: dict = {}
    for root in (ACTIVE, ARCHIVED):
        if root is ACTIVE and not root.is_dir():
            continue
        for sj in (root.glob("*/slices/*/slice.json") if root is ACTIVE else wf_cold.archived_glob("*/slices/*/slice.json")):
            try:
                kinds[sj.parent.name] = read_json(sj).get("kind")
            except (OSError, ValueError):
                kinds.setdefault(sj.parent.name, None)
    for ev in events:
        sid = ev.get("slice")
        if isinstance(sid, str) and sid:
            if kinds.get(sid) is None and ev.get("kind"):
                kinds[sid] = ev.get("kind")
            kinds.setdefault(sid, None)
    return kinds


class _MeterWindows:
    """Slice windows from `slice_status_changed`: each finished slice owns (previous finish, own finish];
    the first finished slice starts at its own start; after the last finish, the latest-started open
    slice owns the time. `at(t)` is the slice id, or None outside every window."""

    def __init__(self, events: list):
        st: dict = {}
        for ev in events:
            if ev.get("type") != "slice_status_changed" or not isinstance(ev.get("slice"), str):
                continue
            t = _meter_ts(ev.get("ts"))
            if t is None:
                continue
            s = st.setdefault(ev["slice"], {"start": None, "done": None, "status": None})
            if ev.get("new_status") == "in_progress" and s["start"] is None:
                s["start"] = t
            if ev.get("new_status") == "done":
                s["done"] = t
            s["status"] = ev.get("new_status")
        self.finished = sorted((s["done"], sid) for sid, s in st.items() if s["status"] == "done" and s["done"] is not None)
        self.ends = [f for f, _ in self.finished]
        # A dropped slice (0.66) is closed but landed nothing: never a finished window, never open either.
        self.open = sorted((s["start"], sid) for sid, s in st.items()
                           if s["status"] not in ("done", "dropped") and s["start"] is not None)
        self.first_start = None
        if self.finished:
            s0 = st[self.finished[0][1]]["start"]
            self.first_start = s0 if s0 is not None else self.finished[0][0]
        self.bounds: dict = {}
        prev = self.first_start
        for end, sid in self.finished:
            self.bounds[sid] = (prev, end)
            prev = end
        # The open slices that own the time after the last finish: those started since it (a slice
        # left open long before is stale), else every open one.
        last = self.ends[-1] if self.ends else float("-inf")
        self.current = [(start, sid) for start, sid in self.open if start >= last] or self.open
        for start, sid in self.current:
            self.bounds[sid] = (self.ends[-1] if self.ends else start, None)

    def at(self, t) -> "str | None":
        if t is None:
            return None
        i = bisect.bisect_left(self.ends, t)
        if i < len(self.ends):
            if i == 0 and self.first_start is not None and t < self.first_start:
                return None
            return self.finished[i][1]
        if not self.current:
            return None
        live = [sid for start, sid in self.current if start <= t]
        return live[-1] if live else self.current[0][1]  # before its slice start: planning it


def _meter_round_slice(job: str, rnd: str) -> "str | None":
    """The slice a design round belongs to: its round.json `slice`, else its job.json `slice`."""
    jobs = ROOT / OLD_DESIGN_ROOT_REL / "jobs" / job
    for path in (jobs / "rounds" / rnd / "round.json", jobs / "job.json"):
        try:
            sid = read_json(path).get("slice")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(sid, str) and sid:
            return sid
    return None


def _meter_attribute(prompt: str, start, known: dict, windows: _MeterWindows) -> tuple:
    """(slice id or 'unattributed', how) for a span from its first prompt, then its start time."""
    prompt = prompt or ""
    m = METER_SLICE_LINE_RE.search(prompt)
    if m:
        return m.group(1), "slice-line"
    for sid in METER_SLICE_ID_RE.findall(prompt):
        if sid in known:
            return sid, "named"
    for job, rnd in METER_ROUND_RE.findall(prompt):
        sid = _meter_round_slice(job, rnd)
        if sid:
            return sid, "round"
    sid = windows.at(start)
    if sid:
        return sid, "window"
    return "unattributed", "none"


def _meter_slice_families() -> tuple:
    """(high row's model family, mid row's, high row's effort, mid row's) from the resolved route
    table, for reading `slice-executor` spans; the defaults when config.toml cannot be read."""
    try:
        routes = resolve_routes()
    except (SystemExit, Exception):  # noqa: BLE001 - the meter reads history; a bad toml must not stop it
        routes = resolve_routes({})
    return (model_family(routes["high"]["model"]), model_family(routes["mid"]["model"]),
            routes["high"]["effort"], routes["mid"]["effort"])


def _meter_route(agent: str, prompt: str, model, kind, families=None, effort=None) -> str:
    """The route row a span most likely ran on, for the means: the agent type, the judge mode, the
    slice kind (research) and the model. Approximate by nature, and more so for the one
    `slice-executor` (v66), which every slice row runs: a research kind reads as research, review,
    decomposition and co-work as high (they route there by kind), a haiku model as cheap (the row v83
    retired: old spans keep the label), a model of
    the high row's family (and not the mid row's, `families`) as high; when the two rows share a family
    (opus at v80's defaults) the span's recorded effort tells them apart; anything else reads as mid.
    The retired pair (v23-v65, still in old transcripts) keeps its reading: slice-executor-high is
    research by kind, else high; slice-executor-mid is cheap on haiku, else mid. Other agents keep their name."""
    if agent == "design-drafter":  # v88: a per-page round's pass, from the prompt's `pass:` line
        found = METER_PASS_RE.search(prompt or "")
        return f"design-{found.group(1).lower()}" if found else "design"
    if agent == "design-critic":
        if METER_JUDGE_RE.search(prompt or ""):
            return "judge"
        found = METER_SCOPE_RE.search(prompt or "")
        return f"critic-{found.group(1).lower()}" if found else "critic"
    if agent == "code-reader":
        return "code"
    if agent == "Explore":
        return "explore"
    if agent == "slice-executor-high":
        return "research" if kind == "research" else "high"
    if agent == "slice-executor-mid":
        return "cheap" if isinstance(model, str) and "haiku" in model else "mid"
    if agent == SLICE_AGENT:
        if kind == "research":
            return "research"
        if kind in ("review", "decomposition", "co-work"):
            return "high"
        family = model_family(model) if isinstance(model, str) else None
        if family == "haiku":
            return "cheap"
        high, mid, high_effort, mid_effort = families if families is not None else _meter_slice_families()
        if not family or family != high:
            return "mid"
        if family != mid:
            return "high"
        return "high" if effort and effort == high_effort and effort != mid_effort else "mid"
    return agent or "?"


def _meter_verdict(agent: str, final) -> str:
    """The `status:` line (design spans: `verdict:` first) of a span's final report, else `?`."""
    found = {}
    for key, value in METER_VERDICT_RE.findall(final or ""):
        found.setdefault(key.lower(), value.lower())
    if agent.startswith("design-") and "verdict" in found:
        return found["verdict"]
    return found.get("status") or found.get("verdict") or "?"


def _meter_collect(dirs: list, known: dict, windows: "_MeterWindows", selected, lo, hi) -> dict:
    """Read the sessions overlapping [lo, hi] (None = unbounded) and meter them. `selected(slice)` says
    whether a slice is in the report; everything else is `before`, `after` or `other`."""
    canon = {a: a for a in (*ROUTE_AGENT.values(), *RETIRED_AGENTS)}
    canon.update({plugin_agent(a): a for a in ROUTE_AGENT.values()})  # a plugin span names its agent sikstack:<agent> (the retired sikstack:Explore reads as Explore)
    canon.update({f"wf-{a}": a for a in RETIRED_AGENTS})  # a nested rename the marker no longer records
    families = _meter_slice_families()
    res = {"sessions": [], "main": {}, "spans": [], "outside": {}, "found": 0, "windows": windows, "kinds": known}
    for d in dirs:
        for path in sorted(d.glob("*.jsonl")):
            res["found"] += 1
            first, last = _meter_session_range(path)
            if first is None or (lo is not None and last is not None and last < lo) or (hi is not None and first > hi):
                continue
            sess = {"session": path.stem, "dir": d.name, "first": first, "last": last, "main": _meter_new(), "spans": 0}
            scan = _meter_scan(path, span=False)
            for ts, model, usage, final in scan["reqs"].values():
                if model == "<synthetic>":
                    continue
                one = _meter_new()
                _meter_request(one, model, usage, final)
                _meter_add(sess["main"], one)
                _meter_main_bucket(res, windows.at(ts), ts, selected, lo, hi, one)
            for ts, _reset in scan["limits"]:
                one = _meter_new()
                one["limit_hits"] = 1
                _meter_add(sess["main"], one)
                _meter_main_bucket(res, windows.at(ts), ts, selected, lo, hi, one)
            for jl in sorted((path.parent / path.stem / "subagents").glob("agent-*.jsonl")):
                meta = {}
                mp = jl.with_name(jl.name[:-len(".jsonl")] + ".meta.json")
                if mp.exists():
                    try:
                        meta = json.loads(mp.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        meta = {}
                sp = _meter_scan(jl, span=True)
                agent = canon.get(meta.get("agentType"), meta.get("agentType") or "?")
                sid, how = _meter_attribute(sp["prompt"], sp["first"], known, windows)
                agg = _meter_new()
                for _ts, model, usage, final in sp["reqs"].values():
                    if model != "<synthetic>":
                        _meter_request(agg, model, usage, final)
                agg["limit_hits"] = len(sp["limits"])
                model = meta.get("model") or (max(sp["models"], key=sp["models"].get) if sp["models"] else None)
                if sp["last_limit"] is not None:
                    outcome = "limit"
                elif meta and meta.get("finished") is not True:
                    outcome = "running"
                else:
                    outcome = _meter_verdict(agent, sp["final"])
                minutes = round((sp["last"] - sp["first"]) / 60, 1) if sp["first"] is not None and sp["last"] is not None else None
                span = {"id": jl.stem[len("agent-"):], "session": path.stem, "agent": agent, "model": model,
                        "effort": meta.get("effort"), "route": _meter_route(agent, sp["prompt"], model, known.get(sid), families,
                                                                            meta.get("effort")),
                        "slice": sid, "attributed_by": how, "start": sp["first"], "minutes": minutes,
                        "resumes": sp["resumes"], "outcome": outcome, "reset": sp["last_limit"] or None,
                        "usage": agg}
                sess["spans"] += 1
                if selected(sid):
                    res["spans"].append(span)
            res["sessions"].append(sess)
    return res
