"""The adapter's `meter` report: the table, the floor notes, the JSON form and cmd_meter."""
from __future__ import annotations

import json
from datetime import datetime

from wf_model import ACTIVE, ARCHIVED, PHASE_ID_RE, read_json
from wf_ids import archived_phase_ids, id_sort_key
import wf_cold

from adapter_route import METER_ROUTES, _slice_verdicts, _verdict_table, _VERDICTS
from adapter_meter import (
    _meter_add, _meter_collect, _meter_known_slices, _meter_new, METER_PRICES_SOURCE, _meter_project_dirs, _MeterWindows,
)


def _meter_ctx(agg: dict) -> int:
    return agg["input"] + agg["cache_read"] + agg["cache_write_5m"] + agg["cache_write_1h"]


def _meter_tok(n) -> str:
    if n >= 1e6:
        return f"{n / 1e6:.2f}M"
    if n >= 1e3:
        return f"{n / 1e3:.1f}k"
    return str(int(n))


def _meter_cost(agg: dict) -> str:
    if agg["requests"] and agg["unpriced"] == agg["requests"]:
        return "?"
    return f"{agg['cost']:.2f}" + ("+?" if agg["unpriced"] else "")


def _meter_fl(agg: dict) -> str:
    """`>=` for a group with requests that never logged a final usage: its output and $ are floors."""
    return "≥" if agg.get("no_final") else ""


def _meter_out(agg: dict) -> str:
    return _meter_fl(agg) + _meter_tok(agg["output"])


def _meter_usd(agg: dict) -> str:
    c = _meter_cost(agg)
    return c if c.startswith("?") else _meter_fl(agg) + c


def _meter_flagged(agg: dict) -> dict:
    """A copy of a usage group for --json, with `output_floor` true when its output and $ are floors."""
    return {**agg, "output_floor": bool(agg.get("no_final"))}


def _meter_columns(rows: list) -> list:
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return ["  ".join(c.ljust(w) if i == 0 else c.rjust(w) for i, (c, w) in enumerate(zip(r, widths))).rstrip() for r in rows]


def _meter_row(label: str, n, agg: dict, minutes=None, verdicts: str = "") -> list:
    return [label, "-" if n is None else str(n), str(agg["requests"]), _meter_tok(_meter_ctx(agg)), _meter_out(agg),
            _meter_usd(agg), "-" if minutes is None else f"{minutes:.1f}", str(agg["limit_hits"]), verdicts or "-"]


_METER_HEAD = ["row", "n", "requests", "context", "output", "$", "min", "limits", "verdicts"]


def _meter_report(res: dict, slices: list) -> dict:
    """The per-slice rows, the per-phase totals and the means, as plain data (the --json body)."""
    by_slice: dict = {}
    for sid in slices:
        by_slice[sid] = {"main": res["main"].get(sid, _meter_new()), "spans": [s for s in res["spans"] if s["slice"] == sid]}
    unattributed = [s for s in res["spans"] if s["slice"] not in by_slice]
    phases: dict = {}
    for sid, row in by_slice.items():
        ph = phases.setdefault(sid.split(".", 1)[0], {"main": _meter_new(), "by_agent": {}, "span_total": _meter_new()})
        _meter_add(ph["main"], row["main"])
        for s in row["spans"]:
            _meter_add(ph["by_agent"].setdefault(s["agent"], _meter_new()), s["usage"])
            _meter_add(ph["span_total"], s["usage"])
    for s in unattributed:
        ph = phases.setdefault("unattributed", {"main": _meter_new(), "by_agent": {}, "span_total": _meter_new()})
        _meter_add(ph["by_agent"].setdefault(s["agent"], _meter_new()), s["usage"])
        _meter_add(ph["span_total"], s["usage"])
    # means: per route (per span) and per slice kind (per slice, main thread included)
    routes: dict = {}
    for s in res["spans"]:
        r = routes.setdefault(s["route"], {"spans": 0, "minutes": 0.0, "cost": 0.0, "unpriced": 0})
        r["spans"] += 1
        r["minutes"] += s["minutes"] or 0.0
        r["cost"] += s["usage"]["cost"]
        r["unpriced"] += s["usage"]["unpriced"]
    kinds: dict = {}
    for sid, row in by_slice.items():
        if not row["spans"] and not row["main"]["requests"]:
            continue
        k = kinds.setdefault(res["kinds"].get(sid) or "unset", {"slices": 0, "spans": 0, "minutes": 0.0, "cost": 0.0})
        k["slices"] += 1
        k["spans"] += len(row["spans"])
        k["minutes"] += sum(s["minutes"] or 0.0 for s in row["spans"])
        k["cost"] += row["main"]["cost"] + sum(s["usage"]["cost"] for s in row["spans"])
    means = {
        "by_route": {r: {"spans": v["spans"], "min_per_span": round(v["minutes"] / v["spans"], 1),
                         "usd_per_span": round(v["cost"] / v["spans"], 2), "unpriced_requests": v["unpriced"]}
                     for r, v in sorted(routes.items(), key=lambda kv: (METER_ROUTES.index(kv[0]) if kv[0] in METER_ROUTES else 99, kv[0]))},
        "by_kind": {k: {"slices": v["slices"], "spans_per_slice": round(v["spans"] / v["slices"], 1),
                        "span_min_per_slice": round(v["minutes"] / v["slices"], 1), "usd_per_slice": round(v["cost"] / v["slices"], 2)}
                    for k, v in sorted(kinds.items())},
    }
    return {"slices": by_slice, "unattributed": unattributed, "phases": phases, "means": means}


def _meter_floor_note(res: dict):
    """The one `note=` line saying which requests never logged a final usage (None when none lack it)."""
    sp = [0, 0]
    for s in res["spans"]:
        sp[0] += s["usage"]["no_final"]
        sp[1] += s["usage"]["requests"]
    mn = [sum(v["no_final"] for v in res["main"].values()), sum(v["requests"] for v in res["main"].values())]
    if not sp[0] and not mn[0]:
        return None
    pct = f" ({100 * sp[0] / sp[1]:.0f}%)" if sp[1] else ""
    return (f"output_floor spans={sp[0]}/{sp[1]}{pct} main={mn[0]}/{mn[1]} — these requests never logged a final "
            "usage: their output and $ are floors (≥); context and cache are exact; the main thread's share is an upper bound")


def _meter_floor_json(res: dict) -> dict:
    sp_n = sum(s["usage"]["requests"] for s in res["spans"])
    sp_f = sum(s["usage"]["no_final"] for s in res["spans"])
    mn_n = sum(v["requests"] for v in res["main"].values())
    mn_f = sum(v["no_final"] for v in res["main"].values())
    return {"spans": {"requests": sp_n, "no_final": sp_f, "floor": sp_f > 0},
            "main": {"requests": mn_n, "no_final": mn_f, "floor": mn_f > 0},
            "note": _meter_floor_note(res)}


def _meter_print(res: dict, rep: dict, dirs: list) -> None:
    def hhmm(t):
        return datetime.fromtimestamp(t).astimezone().strftime("%Y-%m-%d %H:%M") if t else "-"
    print(f"transcripts={','.join(str(d) for d in dirs)}")
    print(f"sessions_read={len(res['sessions'])} of {res['found']}  spans={len(res['spans'])}")
    for s in res["sessions"]:
        m = s["main"]
        print(f"  session {s['session'][:8]} {hhmm(s['first'])} -> {hhmm(s['last'])}  main requests={m['requests']} "
              f"context={_meter_tok(_meter_ctx(m))} output={_meter_out(m)} ${_meter_usd(m)} limits={m['limit_hits']}  spans={s['spans']}")
    for pid, ph in rep["phases"].items():
        total = _meter_add(_meter_add(_meter_new(), ph["main"]), ph["span_total"])
        if not total["requests"] and not total["limit_hits"]:
            continue  # a phase none of the sessions read worked on
        rows = [["group", "requests", "context", "cache_read", "cache_write", "output", "$", "share"]]

        def line(label, agg):
            share = f"{100 * agg['cost'] / total['cost']:.0f}%" if total["cost"] else "-"
            if share != "-" and total["no_final"] and agg is not total:
                # the missing output sits in the spans: their share is a floor, the main thread's an upper bound
                share = ("≥" if agg["no_final"] else "≤" if agg is ph["main"] else "") + share
            return [label, str(agg["requests"]), _meter_tok(_meter_ctx(agg)), _meter_tok(agg["cache_read"]),
                    _meter_tok(agg["cache_write_5m"] + agg["cache_write_1h"]), _meter_out(agg), _meter_usd(agg), share]
        rows.append(line("main thread", ph["main"]))
        rows.append(line("spans", ph["span_total"]))
        for agent, agg in sorted(ph["by_agent"].items(), key=lambda kv: -kv[1]["cost"]):
            rows.append(line(f"  {agent}", agg))
        rows.append(line("total", total))
        print()
        print(f"[{pid}: main thread beside spans]")
        print("\n".join(_meter_columns(rows)))
    for sid, row in rep["slices"].items():
        if not row["spans"] and not row["main"]["requests"]:
            continue
        b = res["windows"].bounds.get(sid)
        window = f"  window {hhmm(b[0])} -> {hhmm(b[1]) if b[1] else 'open'}" if b else ""
        rows = [_METER_HEAD, _meter_row("main", None, row["main"])]
        groups: dict = {}
        for s in row["spans"]:
            label = s["agent"] + ("/judge" if s["route"] == "judge" else "")
            groups.setdefault(label, []).append(s)
        for label, spans in groups.items():
            agg = _meter_new()
            for s in spans:
                _meter_add(agg, s["usage"])
            outcomes: dict = {}
            for s in spans:
                outcomes[s["outcome"]] = outcomes.get(s["outcome"], 0) + 1
            verdicts = " ".join(f"{k}={v}" for k, v in sorted(outcomes.items()))
            resumes = sum(s["resumes"] for s in spans)
            if resumes:
                verdicts += f" resumes={resumes}"
            resets = [s["reset"] for s in spans if s["outcome"] == "limit" and s["reset"]]
            if resets:
                verdicts += f" (resets {resets[-1]})"
            rows.append(_meter_row(label, len(spans), agg, sum(s["minutes"] or 0.0 for s in spans), verdicts))
        print()
        print(f"[{sid}] {res['kinds'].get(sid) or ''}{window}")
        print("\n".join(_meter_columns(rows)))
    if rep["unattributed"]:
        print()
        print(f"[unattributed spans] {len(rep['unattributed'])}: " + ", ".join(f"{s['agent']} {s['id'][:8]}" for s in rep["unattributed"]))
    if res["outside"]:
        print()
        print("[main thread outside the selected windows, in the sessions read]")
        rows = [_METER_HEAD] + [_meter_row(k, None, v) for k, v in res["outside"].items()]
        print("\n".join(_meter_columns(rows)))
    means = rep["means"]
    if means["by_route"] or means["by_kind"]:
        print()
        print("[means] (metered; a DECOMP estimates time from these)")
        rows = [["route", "spans", "min/span", "$/span"]] + [
            [r, str(v["spans"]), f"{v['min_per_span']:.1f}", f"{v['usd_per_span']:.2f}" + ("+?" if v["unpriced_requests"] else "")]
            for r, v in means["by_route"].items()]
        print("\n".join(_meter_columns(rows)))
        rows = [["kind", "slices", "spans/slice", "span-min/slice", "$/slice"]] + [
            [k, str(v["slices"]), f"{v['spans_per_slice']:.1f}", f"{v['span_min_per_slice']:.1f}", f"{v['usd_per_slice']:.2f}"]
            for k, v in means["by_kind"].items()]
        print("\n".join(_meter_columns(rows)))
    else:
        print()
        print(_meter_means_none(res))
    print()
    floor = _meter_floor_note(res)
    if floor:
        print(f"note={floor}")
    for note in _METER_NOTES:
        print(f"note={note}")


def _meter_means_none(res) -> str:
    """The one line printed in place of the [means] block when no span was metered, saying why."""
    if res is None:
        why = "no transcripts folder found"
    elif not res["found"]:
        why = "no session found in the transcripts folders"
    elif not res["sessions"]:
        why = f"{res['found']} sessions found, none overlapping the selected slices' windows"
    else:
        why = f"{len(res['sessions'])} sessions read, none ran a span or a main-thread request in the selected slices' windows"
    return f"means=none (no metered span in the sessions read: {why})"


_METER_NOTES = (
    "context = input + cache read + cache write per request (volume processed, not window size); "
    "one request per message id, its largest output kept; <synthetic> API errors are not requests",
    f"$ = list price per model (PRICES: {METER_PRICES_SOURCE}); ? = a model PRICES does not list, never guessed",
    "compaction summaries are not in the transcript and are not counted: a main thread that compacted cost "
    "somewhat more than shown",
    "min = a span's first to last entry, wall clock (a limit wait included); limits = usage-limit hits; "
    "running = a span whose .meta.json lacks finished: true",
)


def cmd_meter(args: argparse.Namespace) -> None:
    """What a phase really cost: the main thread beside its subagent spans, metered from Claude Code's
    transcripts (deduplicated, attributed to slices, priced at list price), then each slice's verdict read
    from its result.md or slice.json. Read-only; no transcripts found is one line, never a failure."""
    events = wf_cold.logged_events()  # linked: sikstack's whole log (through the cache) and the lines not yet sent
    if args.phase is not None and not ((ACTIVE / args.phase).is_dir() or args.phase in archived_phase_ids()):
        raise SystemExit(f"meter: no such phase: {args.phase}")
    if args.slice is not None and not (ACTIVE / args.slice.split(".", 1)[0] / "slices" / args.slice).is_dir() \
            and not _slice_verdicts(slice_id=args.slice):
        raise SystemExit(f"meter: no such slice: {args.slice}")
    verdicts = _slice_verdicts(args.phase, args.slice)

    # --- metered, from the transcripts ---
    dirs, where = _meter_project_dirs(args.transcripts)
    dirs = [d for d in dirs if d.is_dir()]
    windows = _MeterWindows(events)
    known = _meter_known_slices(events)
    if args.slice is not None:
        slices = [args.slice]
    else:
        slices = [s for s in sorted(known, key=_meter_slice_order(windows)) if args.phase is None or s.split(".", 1)[0] == args.phase]
    selected_set = set(slices)
    lo = hi = None
    if args.phase is not None or args.slice is not None:
        bounds = [windows.bounds[s] for s in slices if s in windows.bounds]
        lo = min((b[0] for b in bounds if b[0] is not None), default=None)
        hi = None if any(b[1] is None for b in bounds) else max((b[1] for b in bounds), default=None)
        if not bounds:
            lo = hi = float("inf")  # never worked on: no session can overlap
    metered = None
    if dirs:
        everything = args.phase is None and args.slice is None
        res = _meter_collect(dirs, known, windows, lambda s: everything or s in selected_set or s == "unattributed", lo, hi)
        if args.phase is None and args.slice is None:
            slices = sorted(set(slices) | set(res["main"]) | {s["slice"] for s in res["spans"] if s["slice"] != "unattributed"},
                            key=_meter_slice_order(windows))
        rep = _meter_report(res, slices)
        metered = (res, rep)
    table = _verdict_table(verdicts)
    if args.json:
        body = {}
        if metered:
            res, rep = metered
            body["metered"] = {
                "transcripts": [str(d) for d in dirs], "sessions_found": res["found"],
                "sessions": [{k: v for k, v in s.items()} for s in res["sessions"]],
                "slices": {sid: {"main": _meter_flagged(row["main"]),
                                 "spans": [{**s, "usage": _meter_flagged(s["usage"])} for s in row["spans"]]}
                           for sid, row in rep["slices"].items()},
                "unattributed": [{**s, "usage": _meter_flagged(s["usage"])} for s in rep["unattributed"]],
                "phases": {pid: {"main": _meter_flagged(ph["main"]), "span_total": _meter_flagged(ph["span_total"]),
                                 "by_agent": {a: _meter_flagged(g) for a, g in ph["by_agent"].items()}}
                           for pid, ph in rep["phases"].items()},
                "outside": {k: _meter_flagged(v) for k, v in res["outside"].items()},
                "output_floor": _meter_floor_json(res),
                "means": rep["means"], "prices_source": METER_PRICES_SOURCE, "notes": list(_METER_NOTES)}
        else:
            body["metered"] = None
            body["transcripts"] = f"none found under {where}"
        body["verdicts"] = {"by_kind": table, "slices": {sid: {"kind": k, "verdict": v, "source": src}
                                                         for sid, (k, v, src) in sorted(verdicts.items())}}
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return
    if metered:
        _meter_print(metered[0], metered[1], dirs)
    else:
        print(f"transcripts=none found under {where} (pass --transcripts <projects/slug dir>); verdicts only")
        print(_meter_means_none(None))
    print()
    print("[verdicts] (each slice's result.md status: line, else its slice.json status)")
    if args.slice is not None:
        for sid, (kind, verdict, source) in sorted(verdicts.items()):
            print(f"slice={sid} kind={kind} verdict={verdict} source={source}")
        return
    print(f"slices={len(verdicts)}")
    if table:
        cols = ["n", *_VERDICTS, "other"]
        rows = [["kind", *("needs_op" if c == "needs_operator" else c for c in cols)]]
        rows += [[kind, *(str(row[c]) for c in cols)] for kind, row in table.items()]
        print("\n".join(_meter_columns(rows)))


def _phase_created_records() -> list:
    """`[{id, created_at}]` of every active and archived phase: what `id_sort_key` needs to order minted ids
    (an archived phase is read from its `phase.json`, a linked checkout's evicted one through the cache); an
    unreadable file is skipped."""
    out = []
    for root in (ACTIVE, ARCHIVED):
        for pj in ((root.glob("*/phase.json") if root.is_dir() else []) if root is ACTIVE else wf_cold.archived_glob("*/phase.json")):
            try:
                data = read_json(pj)
            except (OSError, ValueError):
                continue
            if isinstance(data, dict) and isinstance(data.get("id"), str):
                out.append({"id": data["id"], "created_at": data.get("created_at")})
    return out


def _meter_slice_order(windows: "_MeterWindows"):
    """A sort key for slice ids: the phase by `id_sort_key` (numbers first, minted ids after by creation; a
    slice of no known phase last), then the order they were worked (window end, an open window last), then
    never-worked slices by name."""
    created = {p["id"]: p["created_at"] for p in _phase_created_records()}

    def key(sid: str) -> tuple:
        pid = sid.split(".", 1)[0] if "." in sid else ""
        b = windows.bounds.get(sid)
        when = (0, b[1]) if b and b[1] is not None else (1, b[0] or 0.0) if b else (2, 0.0)
        return (id_sort_key(pid, created.get(pid)) if PHASE_ID_RE.fullmatch(pid) else (3, "", ""), when, sid)
    return key
