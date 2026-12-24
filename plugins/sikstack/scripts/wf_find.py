"""`sikstack find <word>...`: past work as ranked record cards (0.40.0). Imports the store's modules, wf_cold and wf_agenda.

A record is a phase (active, or archived: its phase.json read through wf_cold.archived_phase_files, so a linked
checkout reads the checked cache copy the rebuild already keeps), a task (works/tasks/<T>.json) or an agenda item
(works/agenda/<AID>/agenda.json and its entries). `--versions` adds the docs/versions/ files (through wf_cold.paths);
without it no doc copy is read. find itself writes only the cache copies wf_cold keeps (a linked checkout's evicted
reads): no record, no event, no rebuild of its own. In a linked checkout it runs inside the same sync step as every
command (wf_cloud_boundary: pull before, send after), so it may send this checkout's pending edits.

Matching: the words (every argument, split on whitespace) are casefolded and ANDed; each must begin a word somewhere in
the record's fields (a prefix counts: `voice` finds "voices"). A word starts after the text's start or after a
character that is not a letter or digit (`_` separates). A phase's fields include its PR label (`repo#N`); the full
sha its card shows a prefix of is matched only by a word of 7 or more hex characters that begins it. Ranking, first to
last: the words adjacent in the order typed in one field; then more of the words in the title; then newest first by
the card's date: the close stamp the record holds when readable (a phase's completed_at, which a reopened phase keeps;
a task's closed_at; a solved or dropped agenda item's changed_at), else the created date, printed `opened <date>`
(_dated); then the id, so equal records print in one order."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from wf_store import (  # noqa: E402
    ROOT, shown,
)
from wf_model import (  # noqa: E402
    _one_line, AGENDA, read_json, TASKS,
)
from wf_ids import (  # noqa: E402
    agenda_folder_ids, phase_dirs, task_file_ids,
)
from wf_agenda import (  # noqa: E402
    _agenda_instant, agenda_entries, AGENDA_SHOWN,
)
from wf_card import AS_IT_STANDS  # noqa: E402
import wf_cold  # noqa: E402

FIND_LIMIT = 10
FIND_LINE = 200  # a card's one-line objective or note is cut to this
VERSIONS_REL = "docs/versions/"
_SEP = r"[\W_]"  # what ends a word: anything but a letter or a digit
_PR_URL_RE = re.compile(r"https?://[^/\s]+/[^/\s]+/([^/\s]+)/pull/([0-9]+)/?$")
_SHA_WORD_RE = re.compile(r"[0-9a-f]{7,40}")  # a query word that may name a sha: 7 or more hex characters


def _words(raw: list) -> list:
    return [w for w in " ".join(raw).casefold().split() if w]


def _cut(text) -> str:
    text = _one_line(text or "")
    return text if len(text) <= FIND_LINE else text[: FIND_LINE - 3].rstrip() + "..."


def _date(value) -> str:
    return value[:10] if isinstance(value, str) and len(value) >= 10 else "-"


def _find_when(*values) -> float:
    """The first readable stamp among `values` as a POSIX time, else -inf (sorts last, newest first)."""
    for value in values:
        instant = _agenda_instant(value) if isinstance(value, str) else None
        if instant is not None:
            return instant
    return float("-inf")


def _dated(closed, created) -> dict:
    """A card's date and sort key, one stamp for both: the close stamp the record holds (a reopened phase keeps its
    old one), printed bare; without a readable one the created stamp, printed `opened <date>`."""
    when = _find_when(closed)
    if when != float("-inf"):
        return {"date": _date(closed), "when": when}
    day = _date(created)
    return {"date": day if day == "-" else f"opened {day}", "when": _find_when(created)}


def _find_str(data: dict, *keys):
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, str) else None


class _Matcher:
    """One query: `hits(text, shas)` is True when every word begins a word in the text or, a word of 7 or more hex
    characters only, begins one of `shas`; `adjacent(fields)` when the words follow each other as typed (each a
    word's start, only separators between) in one field; `in_title` counts the words that begin a word of the title."""

    def __init__(self, words: list):
        self.words = words
        self.each = [re.compile(rf"(?<![^\W_]){re.escape(w)}") for w in words]
        self.sha_word = [bool(_SHA_WORD_RE.fullmatch(w)) for w in words]
        self.phrase = re.compile(rf"(?<![^\W_])" + rf"[^\W_]*{_SEP}+".join(re.escape(w) for w in words))

    def hits(self, text: str, shas=()) -> bool:
        return all(rx.search(text) or (hexy and any(s.startswith(w) for s in shas))
                   for rx, w, hexy in zip(self.each, self.words, self.sha_word))

    def adjacent(self, fields: list) -> bool:
        return any(self.phrase.search(f) for f in fields)

    def in_title(self, title: str) -> int:
        return sum(1 for rx in self.each if rx.search(title))


def _fields(*values) -> list:
    return [v.casefold() for v in values if isinstance(v, str) and v.strip()]


def _find_label(entry: dict) -> str:
    """`repo#N` from a pull request's GitHub address, else the address, else the branch (`unopened`)."""
    url = entry.get("url") if isinstance(entry.get("url"), str) else None
    match = _PR_URL_RE.match(url) if url else None
    return f"{match.group(1)}#{match.group(2)}" if match else (url or f"{entry.get('branch') or '?'} (unopened)")


def _find_sha(entry: dict):
    """("merged", the merge commit) when pr sync recorded it, else ("head", the last head) when one is recorded,
    else None."""
    for word, key in (("merged", "merge_sha"), ("head", "head")):
        if isinstance(entry.get(key), str) and entry[key]:
            return word, entry[key]
    return None


def _find_pr(entry: dict) -> str:
    """A card's PR: its label, with `merged <sha7>` or `head <sha7>` (_find_sha)."""
    sha = _find_sha(entry)
    return f"{_find_label(entry)} {sha[0]} {sha[1][:7]}" if sha else _find_label(entry)


def _phase_records() -> list:
    """(phase.json data, place) for every active phase and every readable archived one."""
    found = []
    for pdir in phase_dirs():
        try:
            data = read_json(pdir / "phase.json")
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            found.append((data, "active"))
    for _name, path in wf_cold.archived_phase_files():
        try:
            data = read_json(path) if path is not None else None
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict):
            found.append((data, "archived"))
    return found


def _phase_card(data: dict, place: str) -> dict:
    pid = str(data.get("id") or "?")
    branches = data.get("pr", {}).get("branches") if isinstance(data.get("pr"), dict) else None
    branches = [b for b in branches if isinstance(b, dict)] if isinstance(branches, list) else []
    agenda = data.get("agenda") if isinstance(data.get("agenda"), str) and data.get("agenda") else None
    title = _find_str(data, "name") or ""
    status = _find_str(data, "status") or "?"
    shas = [sha[1] for sha in map(_find_sha, branches) if sha]  # the full sha the card prints a prefix of
    closing = _find_str(data, AS_IT_STANDS, "words")  # the operator's, on a phase closed as it stands
    return {
        "id": pid, "kind": "phase", "status": status if place == "active" else f"{status}, archived",
        **_dated(_find_str(data, "completed_at"), _find_str(data, "created_at")), "title": title,
        "fields": _fields(pid, title, _find_str(data, "objective"), _find_str(data, "review", "note"),
                          _find_str(data, "acceptance", "note"), closing, agenda, *[b.get("url") for b in branches],
                          *[b.get("branch") for b in branches], *[_find_label(b) for b in branches]),
        "shas": _fields(*shas),
        "lines": [("pr", ", ".join(_find_pr(b) for b in branches)), ("agenda", agenda or ""),
                  ("closed as it stands", _cut(closing)), ("objective", _cut(_find_str(data, "objective")))],
        "open": f"sikstack cold fetch {pid}", "agenda": agenda,
    }


def _task_card(tid: str, data: dict) -> dict:
    prs = [p for p in data.get("prs") or [] if isinstance(p, dict)] if isinstance(data.get("prs"), list) else []
    shown_prs = [f"{p.get('repo')}#{p.get('number')}" for p in prs]
    title = _find_str(data, "title") or ""
    note = _find_str(data, "note")
    return {
        "id": tid, "kind": "task", "status": _find_str(data, "status") or "?",
        **_dated(_find_str(data, "closed_at"), _find_str(data, "created_at")), "title": title,
        "fields": _fields(tid, title, _find_str(data, "words"), note, *[p.get("url") for p in prs], *shown_prs),
        "lines": [("pr", ", ".join(shown_prs)), ("note", _cut(note)) if note else ("words", _cut(_find_str(data, "words")))],
        "open": shown(TASKS / f"{tid}.json"),
    }


def _agenda_card(aid: str, data: dict) -> dict:
    title = _find_str(data, "title") or ""
    bodies = [_find_str(entry, "body") for _name, entry in agenda_entries(aid) if isinstance(entry, dict)]
    status = _find_str(data, "status") or "?"
    return {
        "id": aid, "kind": "agenda", "status": AGENDA_SHOWN.get(status, status),
        **_dated(_find_str(data, "changed_at") if status in ("solved", "dropped") else None, _find_str(data, "created_at")),
        "title": title,
        "fields": _fields(aid, title, _find_str(data, "note"), _find_str(data, "reason"), _find_str(data, "outcome"), *bodies),
        "lines": [("phases", ""), ("note", _cut(_find_str(data, "note") or _find_str(data, "outcome") or _find_str(data, "reason")))],
        "open": shown(AGENDA / aid / "agenda.json"),
    }


def _version_rels() -> list:
    """Every docs/versions/ file: on disk, and (linked) every one sikstack holds, sorted."""
    rels = set()
    top = ROOT / VERSIONS_REL
    if top.is_dir():
        rels |= {p.relative_to(ROOT).as_posix() for p in top.rglob("*") if p.is_file() and not p.name.startswith(".")}
    if wf_cold.linked():
        files = wf_cold.base_files()
        rels |= {r for r in files if r.startswith(VERSIONS_REL) and wf_cold._held(r, files)}
    return sorted(rels)


def _version_cards(matcher: _Matcher) -> tuple:
    """(cards, count read) of the doc versions holding every word: through wf_cold.paths (one batched fetch of what
    a linked checkout lacks, then its checked cache copy)."""
    meta = {}
    for doc, entry in wf_cold._doc_index().items():
        for v in entry.get("versions") or [] if isinstance(entry, dict) else []:
            if isinstance(v, dict) and isinstance(v.get("path"), str):
                meta[v["path"]] = (doc, v)
    rels = _version_rels()
    cards = []
    for rel, path in sorted(wf_cold.paths(rels).items()):
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        low = text.casefold()
        if not matcher.hits(low):
            continue
        doc, v = meta.get(rel, (rel[len(VERSIONS_REL):].split("/", 1)[0], {}))
        vid = v.get("id") if isinstance(v.get("id"), str) else Path(rel).stem
        heading = next((ln.lstrip("#").strip() for ln in text.splitlines() if ln.startswith("#")), "")
        title = next((v[k] for k in ("title", "summary") if isinstance(v.get(k), str) and v[k].strip()), heading)
        stamp = next((v[k] for k in ("created_at", "date") if isinstance(v.get(k), str)), None)
        cards.append({"id": f"{doc}@{vid}", "kind": "doc-version", "status": "version", "date": _date(stamp),
                      "when": _find_when(stamp), "title": title, "fields": [low], "lines": [("path", shown(ROOT / rel))],
                      "open": f"sikstack cold fetch {doc}@{vid}"})
    return cards, len(rels)


def _print_card(card: dict) -> None:
    print(f"{card['id']}  {card['kind']}  {card['status']}  {card['date']}  {_one_line(card['title'])}")
    for key, value in card["lines"]:
        if value:
            print(f"  {key}: {value}")
    print(f"  open: {card['open']}")


def cmd_find(args: argparse.Namespace) -> None:
    """`find <word>... [--versions] [--limit N]`: the records holding every word, as ranked cards."""
    words = _words(args.words)
    if not words:
        raise SystemExit("find: name at least one word to look for (nothing was read)")
    if args.limit < 1:
        raise SystemExit("find: --limit must be 1 or more (nothing was read)")
    matcher = _Matcher(words)
    phases = [_phase_card(data, place) for data, place in _phase_records()]
    tasks = []
    for tid in sorted(task_file_ids()):
        try:
            data = read_json(TASKS / f"{tid}.json")
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            tasks.append(_task_card(tid, data))
    agendas = []
    for aid in sorted(agenda_folder_ids()):
        try:
            data = read_json(AGENDA / aid / "agenda.json")
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            agendas.append(_agenda_card(aid, data))
    linked: dict = {}
    for card in phases:
        if card["agenda"]:
            linked.setdefault(card["agenda"], []).append(card["id"])
    for card in agendas:
        card["lines"][0] = ("phases", ", ".join(dict.fromkeys(linked.get(card["id"], []))))
    cards = [c for c in phases + tasks + agendas if matcher.hits("\n".join(c["fields"]), c.get("shas", ()))]
    searched = f"{len(phases)} phase(s), {len(tasks)} task(s), {len(agendas)} agenda item(s)"
    if args.versions:
        versions, read = _version_cards(matcher)
        cards += versions
        searched += f", {read} doc version(s)"
    cards.sort(key=lambda c: c["id"])
    cards.sort(key=lambda c: (not matcher.adjacent(c["fields"]), -matcher.in_title(c["title"].casefold()), -c["when"]))
    if not cards:
        print(f"find: no record holds every word of {' '.join(words)!r} at a word's start (searched {searched}"
              + ("" if args.versions else "; doc versions only with --versions") + ")")
        return
    for i, card in enumerate(cards[:args.limit]):
        if i:
            print()
        _print_card(card)
    if len(cards) > args.limit:
        print(f"\nfind: {len(cards) - args.limit} more record(s) hold every word: raise --limit (the first {args.limit} shown)")


def add_find_parsers(sub) -> None:
    """find, registered by the entry's build_parser."""
    p = sub.add_parser("find", help="Past work as ranked record cards: every phase (active and archived), task and agenda "
                       "item holding every WORD at a word's start (a prefix counts; any case), with the words adjacent as "
                       "typed first, then more of them in the title, then newest first by date. Each card: id, kind, "
                       "status, date (the record's close stamp when readable, an ISO stamp with an offset as the engine "
                       "writes it, kept by a reopened phase; else `opened <created date>`), title, PR(s) as repo#N with the merge (or last head) sha (on a phase, repo#N is "
                       "searchable and the sha by a word of its first 7 or more hex characters), a phase's agenda or an agenda item's "
                       "phases, a one-line objective or note, and how to open it. Adds no record of its own; in a linked "
                       "checkout it runs the same sync step as every command (it may send this checkout's pending edits)")
    p.add_argument("words", nargs="+", metavar="WORD", help="the words to find (all of them must hold)")
    p.add_argument("--versions", action="store_true", help="also the docs/versions/ copies holding every word "
                   "(never read without it)")
    p.add_argument("--limit", type=int, default=FIND_LIMIT, help=f"at most this many cards (default {FIND_LIMIT})")
    p.set_defaults(func=cmd_find)
