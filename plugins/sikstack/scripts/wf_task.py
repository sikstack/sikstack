"""Tasks (0.17.0): standalone work done without a phase (one commit of understood work, or from 0.17.1 work that
changes no code and lands with no pull request), recorded like a phase but lighter: `task new`, `task done`,
`task drop`, one file per task, `works/tasks/<T>.json` (the file name is the id), holding the operator's words byte
for byte. No slices, no review, no gate. `next` prints one `open_task=` line per
open task (and the resume card one line), `check` validates every file. Imports the store's modules, wf_pr_sync and wf_agenda."""
from __future__ import annotations

import argparse
import re
import sys

from wf_store import (  # noqa: E402
    HOST_ROOT, ROOT, shown,
)
from wf_model import (  # noqa: E402
    _one_line, AGENDA_TITLE_MAX, nested_repo_path, nested_repos, now_iso, read_json, TASK_ID_RE, TASKS,
)
from wf_stamp import (  # noqa: E402
    write_json,
)
from wf_ids import (  # noqa: E402
    append_event, id_sort_key, mint_id, visible_phase_ids,
)
from wf_card import (  # noqa: E402
    _card_cut, _one_line_usage_errors,
)
from wf_pr_sync import (  # noqa: E402
    _pr_origin_repo,
)
from wf_agenda import (  # noqa: E402
    _agenda_instant, AGENDA_STAMP_FORM,
)

# The record. Its keys in the order every write gives them (any other key a later engine or a person adds is kept,
# after these). `prs` is a list of {repo, number, url}: url is the GitHub pull request's address when the repo's
# origin remote names GitHub, else null. `phase` is set only by `task drop --phase`: the phase the task grew into.
TASK_KEYS = ("id", "title", "words", "status", "created_at", "closed_at", "prs", "note", "phase")
TASK_STATUSES = ("open", "done", "dropped")
TASK_ID_HELP = "the task, in any brief form: 7, T7 or t7 (its number), 7-m3 or T7-m3 (the tail, typed only when two share the number)"
PR_ARG_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)#([1-9][0-9]{0,8})")
PR_ARG_FORM = "<repo>#<number> (platform#49)"


def task_path(tid: str):
    return TASKS / f"{tid}.json"


def _task_record(task: dict) -> dict:
    record = {key: task.get(key) for key in TASK_KEYS}
    record.update({key: value for key, value in task.items() if key not in TASK_KEYS})
    return record


def _task_title(raw) -> str:
    title = raw.strip() if isinstance(raw, str) else ""
    if not title or len(title) > AGENDA_TITLE_MAX or len(title.splitlines()) != 1:
        raise SystemExit(f"task new refused: the title must be one line of 1 to {AGENDA_TITLE_MAX} characters (nothing was written)")
    return title


def _task_note(raw, verb: str) -> str:
    note = raw.strip() if isinstance(raw, str) else ""
    if not note:
        what = "what was done and checked, and whether it deployed" if verb == "done" else "why it is dropped"
        raise SystemExit(f"task {verb} refused: --note must say {what} (nothing was written)")
    return note


def read_task(tid: str, verb: str) -> dict:
    """The stored task `tid`, or a one-line refusal: no such file, or a file that is not a task's JSON object."""
    path = task_path(tid)
    if not path.is_file():
        raise SystemExit(f"task {verb} refused: {tid} names no task (no {shown(path)}; nothing was written)")
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"task {verb} refused: {shown(path)} is unreadable ({_one_line(str(exc))}): fix it, `check` names "
                         "what is wrong (nothing was written)")
    if not isinstance(data, dict):
        raise SystemExit(f"task {verb} refused: {shown(path)} is not a JSON object (nothing was written)")
    if data.get("status") != "open":
        raise SystemExit(f"task {verb} refused: {tid} is {data.get('status')!r}, not open; only an open task is "
                         f"done or dropped (nothing was written)")
    return data


def _repo_checkout(repo: str):
    """Where the repo a `--pr` names is checked out, or None: a multi-repo host's registered repo of that name, else
    the one product repo (the nested host, or the repo around an at-root `.sikstack/`) when its folder or its origin's
    repository has that name."""
    for entry in nested_repos():
        if isinstance(entry, dict) and entry.get("name") == repo and isinstance(entry.get("path"), str):
            return nested_repo_path(entry)
    if nested_repos():
        return None
    host = HOST_ROOT if HOST_ROOT is not None else ROOT.parent
    if host.name.casefold() == repo.casefold():
        return host
    origin = _pr_origin_repo(host)
    return host if origin and origin[1].rsplit("/", 1)[-1].casefold() == repo.casefold() else None


def pr_url(repo: str, number: int):
    """The pull request's address on GitHub when the repo's checkout has a github.com origin, else None. No network."""
    try:
        path = _repo_checkout(repo)
        origin = _pr_origin_repo(path) if path is not None and path.is_dir() else None
    except Exception:  # noqa: BLE001 - a link is a convenience: the record is written without one
        origin = None
    if not origin or origin[0] != "github.com":
        return None
    return f"https://github.com/{origin[1]}/pull/{number}"


def _task_prs(raws) -> list:
    """`--pr` values as stored: each `<repo>#<number>`, in the order typed, a repeat kept once; refused whole on the
    first malformed one."""
    prs, seen = [], set()
    for raw in raws or []:
        match = PR_ARG_RE.fullmatch(raw.strip()) if isinstance(raw, str) else None
        if match is None:
            raise SystemExit(f"task done refused: --pr {raw!r} is not {PR_ARG_FORM} (nothing was written)")
        repo, number = match.group(1), int(match.group(2))
        if (repo, number) not in seen:
            seen.add((repo, number))
            prs.append({"repo": repo, "number": number})
    return prs


def _task_words(args: argparse.Namespace) -> str:
    """The operator's ask as stored: `--words` as typed, or `--words-file`'s bytes (`-`: stdin) decoded as UTF-8 with
    every byte kept (line endings, edge whitespace). The file form is the one an agent follows: it writes the ask with
    its own file tool, so no shell ever reads it. Refused when the source is unreadable, not UTF-8, empty or blank."""
    path = getattr(args, "words_file", None)
    if path is None:
        words = args.words
    else:
        try:
            if path == "-":
                data = sys.stdin.buffer.read()
            else:
                with open(path, "rb") as f:
                    data = f.read()
        except OSError as exc:
            raise SystemExit(f"task new refused: --words-file {path} is unreadable ({_one_line(exc.strerror or str(exc))}; "
                             "nothing was written)")
        try:
            words = data.decode("utf-8")
        except UnicodeDecodeError:
            raise SystemExit(f"task new refused: --words-file {path} is not UTF-8 text (nothing was written)")
    if not isinstance(words, str) or not words.strip():
        source = "--words" if path is None else f"--words-file {path}"
        raise SystemExit(f"task new refused: {source} must hold the operator's ask, verbatim (nothing was written)")
    return words


def task_new(args: argparse.Namespace) -> None:
    title = _task_title(args.title)
    words = _task_words(args)
    tid = mint_id("T")
    record = {"id": tid, "title": title, "words": words, "status": "open", "created_at": now_iso(), "closed_at": None,
              "prs": [], "note": None, "phase": None}
    write_json(task_path(tid), _task_record(record))
    append_event("task_created", task=tid)
    print(f"created {tid}: {title}")


def task_done(args: argparse.Namespace) -> None:
    """Done with the PRs the work landed in, or with none (0.17.1): work that changed no code, a deploy or an
    install, lands with its note alone."""
    tid = args.task_id
    prs = _task_prs(args.pr)
    note = _task_note(args.note, "done")
    task = read_task(tid, "done")
    for pr in prs:
        pr["url"] = pr_url(pr["repo"], pr["number"])
    task.update(status="done", prs=prs, note=note, closed_at=now_iso())
    write_json(task_path(tid), _task_record(task))
    append_event("task_done", task=tid)
    print(f"done {tid}: " + ", ".join(f"{pr['repo']}#{pr['number']}" for pr in prs) if prs
          else f"done {tid} (no pull request)")


def task_drop(args: argparse.Namespace) -> None:
    tid = args.task_id
    note = _task_note(args.note, "drop")
    phase = getattr(args, "into_phase", None)
    if phase is not None and phase not in visible_phase_ids():
        raise SystemExit(f"task drop refused: --phase {phase} names no phase, active or archived (nothing was written)")
    task = read_task(tid, "drop")
    task.update(status="dropped", note=note, closed_at=now_iso())
    if phase is not None:
        task["phase"] = phase
    write_json(task_path(tid), _task_record(task))
    append_event("task_dropped", task=tid, **({"phase": phase} if phase else {}))
    print(f"dropped {tid}" + (f" (grew into {phase})" if phase else ""))


def _open_tasks() -> list:
    """`(id, title)` of every readable open task, in id order (a file `check` would refuse is skipped here)."""
    out = []
    if not TASKS.is_dir():
        return out
    for path in TASKS.glob("*.json"):
        try:
            data = read_json(path)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("status") == "open":
            title = data.get("title") if isinstance(data.get("title"), str) else ""
            out.append((path.name[:-5], _one_line(title)))
    return sorted(out, key=lambda item: id_sort_key(item[0]))


def task_next_lines() -> list:
    return [f"open_task={tid} {title}".rstrip() for tid, title in _open_tasks()]


def task_card_line():
    tasks = _open_tasks()
    if not tasks:
        return None
    return "open tasks: " + "; ".join(f"{tid} {_card_cut(title, 80)}".rstrip() for tid, title in tasks[:5]) \
        + (f" +{len(tasks) - 5} more" if len(tasks) > 5 else "") + " -- task done/drop each when it lands"


def _task_problems(path, data) -> list:
    stem = path.name[:-5]
    if not isinstance(data, dict):
        return ["is not a JSON object"]
    problems = []
    if not TASK_ID_RE.fullmatch(stem):
        problems.append("its name is not a task id (T<n>-<tail>, T7-m3)")
    if data.get("id") != stem:
        problems.append(f"id {data.get('id')!r} is not the file's name ({stem})")
    status = data.get("status")
    if status not in TASK_STATUSES:
        problems.append(f"status {status!r} is not one of {', '.join(TASK_STATUSES)}")
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        problems.append("title is empty")
    words = data.get("words")
    if not isinstance(words, str) or not words.strip():
        problems.append("words is empty (the operator's ask, verbatim)")
    prs = data.get("prs")
    if prs is not None and not isinstance(prs, list):
        problems.append("prs is not a list")
        prs = None
    for pr in prs or []:
        if not (isinstance(pr, dict) and isinstance(pr.get("repo"), str) and pr["repo"].strip()
                and isinstance(pr.get("number"), int) and not isinstance(pr.get("number"), bool) and pr["number"] > 0):
            problems.append(f"a pr is not {{repo, number}}: {_one_line(str(pr))[:80]}")
    if _agenda_instant(data.get("created_at")) is None:
        problems.append(f"created_at {data.get('created_at')!r} is not {AGENDA_STAMP_FORM}")
    closed = data.get("closed_at")
    if status in ("done", "dropped") and _agenda_instant(closed) is None:
        problems.append(f"closed_at {closed!r} is not {AGENDA_STAMP_FORM}")
    for key in ("note", "phase"):
        if data.get(key) is not None and not isinstance(data.get(key), str):
            problems.append(f"{key} is not text")
    return problems


def validate_tasks(errors: list, warnings: list) -> None:
    """Every `works/tasks/*.json`: an error per problem, naming the file."""
    if not TASKS.is_dir():
        return
    for path in sorted(TASKS.glob("*.json")):
        if not path.is_file():
            continue
        try:
            data = read_json(path)
        except (OSError, ValueError) as exc:
            errors.append(f"{shown(path)}: unreadable JSON ({_one_line(str(exc))})")
            continue
        errors.extend(f"{shown(path)}: {problem}" for problem in _task_problems(path, data))


def add_task_parsers(sub) -> None:
    """task new | done | drop, registered by the entry's build_parser."""
    p = sub.add_parser("task", help="Record standalone work done without a phase (one commit of understood work, or "
                       "work that changes no code): new when it starts, done when it lands (with its PRs, or none), "
                       "drop when it is abandoned or grows into a phase. One file per task, works/tasks/<T>.json; "
                       "each verb writes one event, and a refusal writes nothing. While a task is open, next prints "
                       "open_task=<T> <title>")
    _one_line_usage_errors(p)
    verbs = p.add_subparsers(dest="verb", required=True, metavar="{new,done,drop}")
    q = verbs.add_parser("new", help="Start a task: mints T<n>-<tail>, writes works/tasks/<T>.json (open) with the "
                         "operator's words byte for byte, and prints its id")
    q.add_argument("title", help="one line of 1 to 200 characters; in single quotes, an apostrophe written '\\''")
    src = q.add_mutually_exclusive_group(required=True)
    src.add_argument("--words-file", metavar="PATH", help="the file holding the operator's ask, verbatim, - for stdin: "
                     "the agent's form (write the ask with a file tool, so no shell rewrites a $, a backtick or a "
                     "quote); its bytes are stored as they are (UTF-8; must not be empty or blank)")
    src.add_argument("--words", help="the ask as one argument, for a plain ask typed by hand (in double quotes a "
                     "shell expands $ and runs backticks: an agent uses --words-file)")
    _one_line_usage_errors(q)
    q.set_defaults(func=task_new)
    q = verbs.add_parser("done", help="Land an open task: status done, its pull requests (each with its GitHub address "
                         "when the repo's origin names one), none for work that changed no code (a deploy, an "
                         "install), and the note")
    q.add_argument("task_id", metavar="TASK", help=TASK_ID_HELP)
    q.add_argument("--pr", action="append", metavar="REPO#N", help=f"a pull request the work landed in, {PR_ARG_FORM}; "
                   "repeatable; left out for work that changed no code, whose note says what was done")
    q.add_argument("--note", required=True, help="what was done and checked, and whether it deployed (must not be empty)")
    _one_line_usage_errors(q)
    q.set_defaults(func=task_done)
    q = verbs.add_parser("drop", help="Drop an open task: status dropped with why; --phase names the phase it grew into "
                         "(made by /sikstack:create-phase with the task's words as intent.md's Original Input)")
    q.add_argument("task_id", metavar="TASK", help=TASK_ID_HELP)
    q.add_argument("--note", required=True, help="why it is dropped (must not be empty)")
    q.add_argument("--phase", dest="into_phase", default=None, metavar="PHASE", help="the phase the task grew into, in any "
                   "brief form (46, P46-k2); refused when it names no phase")
    _one_line_usage_errors(q)
    q.set_defaults(func=task_drop)
