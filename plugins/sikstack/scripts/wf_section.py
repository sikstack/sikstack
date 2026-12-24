"""`phase_section` (the notebook's one writer), `rebuild_index_and_state` and the default checkout's refresh."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import wf_refresh
from wf_net import _cloud_wait
from wf_store import ENGINE, NESTED_MARKER, ROOT, ROOT_ENV, shown
from wf_model import GIST_PLAIN_MIN, nested_repos, now_iso, PHASE_MD_BUDGET, read_json, slice_closed, WORKS
from wf_stamp import DEFAULT_REFRESH_ENV, engine_stale, write_json_stamped, write_text
from wf_host_block import refresh_host_block
from wf_ids import all_active_phases, h2_sections, phase_execution, phase_pinned
from wf_gitio import _repo_prefix
from wf_select import current_stream, operator_wait_target, resolve_current, selectable_slices, stream_phases
from wf_notebook import (
    entry_block_label, entry_gist, ENTRY_MARKER, entry_ranges, gist_plain_chars, h2_spans, notebook_entries,
    notebook_report, OQ_ENTRY, OQ_PARTS, paged_print, PHASE_SECTION_APPEND_ONLY, PHASE_SECTION_UNMOVABLE,
    refresh_phase_md_slices, resolve_entry_key, _topic_blocks_missing, TOPIC_INTRO, TOPIC_SLUG_RE,
)
from wf_streams import _iso_epoch, _phase_at_worktree, rebuild_backlog


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_repo_base": (
        '_find_phase_dir',
    ),
    "wf_agenda_cmds": (
        'agenda_index', 'rebuild_agenda_dashboard',
    ),
    "wf_agenda": (
        '_agenda_link_holders', 'agenda_links', 'agenda_read_all',
    ),
    "wf_card": (
        'AS_IT_STANDS',
    ),
    "wf_cold": (
        'readable',
    ),
    "wf_cloud_checkout": (
        'cloud_phases_leased_elsewhere',
    ),
}


def _phase_section_body(args: argparse.Namespace) -> str:
    """The text for --replace / --append: given inline, else `--file`, else stdin."""
    if getattr(args, "inline", None) is not None:
        return args.inline
    if args.file:
        try:
            body = Path(args.file).read_text(encoding="utf-8")
        except OSError as exc:
            raise SystemExit(f"cannot read --file {args.file}: {exc}")
    else:
        body = sys.stdin.read()
    return body


def _clean_section_body(body: str, heading: str) -> list:
    """The body as lines. A `## ` heading line inside it is refused (it would split the section),
    except the section's own heading as a first line, which is dropped."""
    lines = body.strip("\n").split("\n") if body.strip() else []
    if lines and lines[0].strip().lower() == f"## {heading}".lower():
        lines = lines[1:]
        while lines and not lines[0].strip():
            lines = lines[1:]
    if not lines:
        raise SystemExit("empty text: nothing to write")
    if h2_spans(lines):
        raise SystemExit("the text contains a `## ` heading line, which would split the section; use deeper headings (### ) or write the other section with its own call")
    return lines


def _phase_section_flags(args: argparse.Namespace, mode) -> None:
    """Refuse the flag combinations `section` has no meaning for, naming the right form."""
    if args.topic is not None and (mode or args.list or args.entry is not None or args.gist is not None or args.dry_run):
        raise SystemExit("--topic reads a topic file: give it a block name or nothing (a topic is written by --to-topic, or directly)")
    if args.list and (mode or args.entry is not None):
        raise SystemExit("--list is a read: it takes a section name, no --entry and no write flag")
    if (args.gist is not None or args.dry_run) and mode != "--to-topic":
        raise SystemExit(f"{'--gist' if args.gist is not None else '--dry-run'} works with --to-topic only")
    if args.entry is not None and mode == "--append":
        raise SystemExit("--append adds at the section's end and takes no --entry (to change one entry: --entry K --replace)")
    if args.entry is not None and mode == "--resolve":
        raise SystemExit("--resolve names its entry itself (--resolve OQ<n> --pointer <ref>) and takes no --entry")
    if args.page is not None:
        if mode:
            raise SystemExit(f"--page is a read: it takes no {mode}")
        if args.list or args.entry is not None:
            raise SystemExit(f"--page pages a whole section or topic block; it takes no {'--list' if args.list else '--entry'}")
        if args.page < 1:
            raise SystemExit(f"--page counts from 1, got {args.page}")
    if mode == "--remove" and args.entry is None:
        raise SystemExit("--remove needs --entry K: it deletes one entry, never a section")


def _phase_intent_read(args: argparse.Namespace, pdir: Path, modes: list) -> None:
    """`section <P> intent`: the phase's intent.md as it is (a notebook with its own `## Intent` keeps that section).
    Read only: intent.md is the operator's words, captured at phase creation, so every write flag is refused."""
    if modes:
        raise SystemExit(f"section {args.phase} intent is read only: intent.md holds the operator's words as captured "
                         f"(nothing was written); record a change of course in ## Decisions instead")
    if args.list or args.entry is not None or args.page is not None:
        raise SystemExit(f"section {args.phase} intent prints the whole intent.md: drop "
                         f"{'--list' if args.list else '--entry' if args.entry is not None else '--page'}")
    intent = pdir / "intent.md"
    if not intent.is_file():
        raise SystemExit(f"phase {args.phase} has no intent.md (expected {shown(intent)})")
    text = intent.read_text(encoding="utf-8")
    sys.stdout.write(text if text.endswith("\n") or not text else text + "\n")


def _phase_topic_read(args: argparse.Namespace, pdir: Path, name: str) -> None:
    """`section <P> [<block>] --topic <slug>`: the topic's index (its `## ` blocks with bytes, then
    the total), or one block, heading included, paged like a section (`paged_print`)."""
    slug = args.topic.strip()
    if not TOPIC_SLUG_RE.fullmatch(slug):
        raise SystemExit(f"--topic takes a slug [a-z0-9][a-z0-9-]{{0,63}} (the file topics/<slug>.md), got {args.topic!r}")
    topic = pdir / "topics" / f"{slug}.md"
    if not topic.is_file():
        have = sorted(p.stem for p in (pdir / "topics").glob("*.md")) if (pdir / "topics").is_dir() else []
        raise SystemExit(f"phase {args.phase} has no topics/{slug}.md; its topics: {', '.join(have) or 'none'}")
    text = topic.read_text(encoding="utf-8")
    if not name:
        if args.page is not None:
            raise SystemExit("--page pages one block: give the block name (the index is never paged)")
        for heading, size in h2_sections(text):
            print(f"{size:>8}  {heading}")
        print(f"{len(text.encode('utf-8')):>8}  total")
        return
    lines = text.split("\n")
    spans = h2_spans(lines)
    for heading, i, e in spans:
        if heading.lower() == name.lower():
            paged_print(lines, i, e, heading, f'section {args.phase} "{heading}" --topic {slug}', args.page)
            return
    blocks = ", ".join(f"`{h}`" for h, _, _ in spans) or "none"
    print(f"unknown block: {name!r} in topics/{slug}.md; its blocks are {blocks}", file=sys.stderr)
    raise SystemExit(1)


def _phase_section_entry_write(args: argparse.Namespace, path: Path, text: str, lines: list, heading: str, i: int, e: int) -> None:
    """`--entry K --replace` swaps exactly that entry's lines; `--entry K --remove` deletes it with its
    trailing separator (the last entry of a section takes the blank lines before it instead, so the
    section still ends with its blank line). Every other byte of the file stays identical."""
    key = heading.lower()
    flag = "--replace" if args.replace else "--remove"
    if key == "slices":
        raise SystemExit("`Slices` is generated from each slice.json by `check`; never write it")
    advice = None
    if key in PHASE_SECTION_APPEND_ONLY:
        advice = f"advice: {heading} is append-only by custom ({PHASE_SECTION_APPEND_ONLY[key]}), and --entry {flag} wrote it anyway"
    elif args.remove and key == "decisions":
        advice = "advice: Decisions keeps every decision by custom: a superseded one is replaced in place (--entry K --replace)"
    entries = notebook_entries(lines, i + 1, e)
    entry = resolve_entry_key(entries, args.entry, heading, args.phase)[0]
    old_size = len("\n".join(lines[entry["start"]:entry["end"]]).encode("utf-8"))
    if args.replace:
        new = _clean_section_body(_phase_section_body(args), heading)
        while new and not new[-1].strip():
            new.pop()
        if not ENTRY_MARKER.match(new[0]):
            new[0] = entry["marker"] + new[0].lstrip()  # text without a marker takes the old entry's marker
        parsed = notebook_entries(new, 0, len(new))
        if len(parsed) > 1:
            raise SystemExit(f"the text holds {len(parsed)} entries; --entry K --replace writes exactly one (add the others with --append)")
        if not parsed or parsed[0]["start"] != 0 or parsed[0]["end"] != len(new):
            raise SystemExit("the text is not one entry: a `###` heading or an unindented paragraph after a blank line would stand outside it; indent its continuation lines, or write the rest with --append")
        lines[entry["start"]:entry["end"]] = new
        after = notebook_entries(lines, i + 1, e + len(new) - (entry["end"] - entry["start"]))
        if len(after) != len(entries) or (after[entry["pos"] - 1]["start"], after[entry["pos"] - 1]["end"]) != (entry["start"], entry["start"] + len(new)):
            raise SystemExit("the text would change the entries around it (a fence it opens and never closes?); nothing written")
        verb, new_size = "replaced", len("\n".join(new).encode("utf-8"))
    else:
        if entry["sep_end"] < e:
            del lines[entry["start"]:entry["sep_end"]]
        else:
            first = entry["start"]
            while first > i + 1 and not lines[first - 1].strip():
                first -= 1
            del lines[first:entry["end"]]
        verb, new_size = "removed", 0
    updated = "\n".join(lines)
    if updated != text:
        write_text(path, updated)
    print(f"{verb}={heading} entry={entry['pos']} bytes={old_size}->{new_size} phase_md={len(updated.encode('utf-8'))}")
    if advice:
        print(advice)


def _phase_section_move(args: argparse.Namespace, pdir: Path, archived: bool, path: Path, lines: list, heading: str, i: int, e: int) -> None:
    """`--to-topic <slug> [--entry K] [--gist TEXT] [--dry-run]`: move entries to `topics/<slug>.md`,
    losslessly. Each entry is appended as a `## <Section> <label>` block holding its lines byte for
    byte, the topic is re-read and every block verified, and only then is phase.md rewritten, each
    entry replaced by one pointer line carrying a verbatim gist. A failure between the two writes
    leaves a duplicate, never a loss. Every refusal is named and nothing is written."""
    key = heading.lower()
    slug = args.to_topic.strip()
    if archived and not args.dry_run:
        raise SystemExit(f"phase {args.phase} is archived; its notebook is read-only (--dry-run still reads it)")
    if key in PHASE_SECTION_UNMOVABLE:
        raise SystemExit(f"`{heading}` cannot move to a topic: {PHASE_SECTION_UNMOVABLE[key]}")
    if not TOPIC_SLUG_RE.fullmatch(slug):
        raise SystemExit(f"--to-topic takes a slug [a-z0-9][a-z0-9-]{{0,63}} (the file is topics/<slug>.md), got {args.to_topic!r}")
    if slug == "breakdown":
        raise SystemExit("the slug `breakdown` is refused: each decomposition pass rewrites topics/breakdown.md whole, so entries moved there would be lost; pick another slug")
    entries = notebook_entries(lines, i + 1, e)
    if not entries:
        raise SystemExit(f"`{heading}` has no entries to move (an entry is a column-0 list item: `- `, `* `, `+ `, `1. `, `1) `)")
    reasons, skipped = [], []
    if args.entry is not None:
        chosen = resolve_entry_key(entries, args.entry, heading, args.phase, several=True)
        reasons += [f"entry {x['pos']} is already a pointer line: nothing to move" for x in chosen if x["pointer"]]
    else:  # the whole section: entries already moved stay as they are
        chosen = [x for x in entries if not x["pointer"]]
        skipped = [x["pos"] for x in entries if x["pointer"]]
        if not chosen:
            raise SystemExit(f"every entry of `{heading}` is already a pointer line: nothing to move")
    given = args.gist.strip() if args.gist is not None else None
    if given is not None and len(chosen) != 1:
        reasons.append(f"--gist gives one entry's gist, but this move takes {len(chosen)} entries: move that entry alone (--entry K --gist TEXT), or let the gists derive")
    if given is not None and ("\n" in given or not given):
        reasons.append("--gist must be one non-empty line")
    plans = []
    for x in chosen:
        if x["pointer"]:
            continue
        body = lines[x["start"]:x["end"]]
        gist = given if given is not None else entry_gist(body)
        plain = gist_plain_chars(gist, x)
        if plain < GIST_PLAIN_MIN:
            reasons.append(f"entry {x['pos']}: {'the given' if given is not None else 'its derived'} gist {gist!r} keeps {plain} characters of plain text once markdown, links and the label are stripped, under the {GIST_PLAIN_MIN}-character floor (a bare link): give it a gist that says what the entry holds (--entry {x['pos']} --gist TEXT)")
        plans.append((x, body, gist))
    if reasons:
        for reason in reasons:
            print(f"refused: {reason}", file=sys.stderr)
        raise SystemExit(f"--to-topic refused, nothing written ({len(reasons)} reason{'' if len(reasons) == 1 else 's'} above)")
    rel = f"topics/{slug}.md"
    topic = pdir / "topics" / f"{slug}.md"
    old_topic = topic.read_text(encoding="utf-8") if topic.is_file() else ""
    if old_topic.strip():
        base = old_topic if old_topic.endswith("\n") else old_topic + "\n"
    else:
        base = f"# {args.phase} — {slug}\n\n{TOPIC_INTRO}\n"
    taken = {h.lower() for h, _, _ in h2_spans(base.split("\n"))}
    blocks, added, pointers = [], [], []
    for x, body, gist in plans:
        label = f"{heading} {entry_block_label(x)}"
        name, n = label, 2
        while name.lower() in taken:
            name, n = f"{label} ({n})", n + 1
        taken.add(name.lower())
        blocks.append((name, body))
        added.append(f"\n## {name}\n\n" + "\n".join(body) + "\n")
        pointers.append(f"{x['marker']}{gist} → [{rel}]({rel}) § {name}")
    new_topic = base + "".join(added)
    new_lines = list(lines)
    for (x, _, _), pointer in reversed(list(zip(plans, pointers))):
        new_lines[x["start"]:x["end"]] = [pointer]
    end = e - sum(x["end"] - x["start"] - 1 for x, _, _ in plans)
    after = notebook_entries(new_lines, i + 1, end)
    if (_topic_blocks_missing(new_topic, blocks) or len(after) != len(entries)
            or any(not after[x["pos"] - 1]["pointer"] for x, _, _ in plans)):
        raise SystemExit(f"--to-topic refused, nothing written: the blocks would not read back from {rel} byte for byte, "
                         f"or a pointer line would not parse as one (an unclosed fence in the topic or the entry?)")
    updated = "\n".join(new_lines)
    keys = entry_ranges(x["pos"] for x, _, _ in plans)
    old_size = len("\n".join(lines[i:e]).encode("utf-8"))
    new_size = len("\n".join(new_lines[i:end]).encode("utf-8"))
    tail = f"to={rel} bytes={old_size}->{new_size} phase_md={len(updated.encode('utf-8'))}"
    note = f"skipped={entry_ranges(skipped)} (already pointer lines)" if skipped else ""
    if args.dry_run:
        for pointer in pointers:
            print(pointer)
        print(f"would_move={heading} entries={keys} {tail} saved={old_size - new_size} (dry run: nothing written)")
        if note:
            print(note)
        return
    write_text(topic, new_topic)
    missing = _topic_blocks_missing(topic.read_text(encoding="utf-8"), blocks)
    if missing:
        raise SystemExit(f"{rel} does not hold {', '.join(missing)} byte for byte after the write; phase.md is unchanged, "
                         f"so nothing is lost (check the topic for a partial copy)")
    write_text(path, updated)
    print(f"moved={heading} entries={keys} {tail}")
    if note:
        print(note)


def phase_section(args: argparse.Namespace) -> None:
    """Read or write ONE `## ` section of a phase's phase.md (v61), or one entry of it: the
    notebook is an index, so a reader prints a section or an entry and a writer replaces, appends,
    removes or moves one, never the whole file.

    No name prints the index (a line per heading with its bytes, then the total). `--replace`
    keeps the heading and every other byte of the file; the generated `Slices` section refuses it,
    and the two append-only sections take it with one advice: line. `--append` / `--replace` on a
    heading the notebook lacks creates it before `## Now`. `--resolve OQ<n> --pointer <ref>`
    collapses one Operator Questions entry to a single resolved line (entries are never deleted).
    `--list` lists a section's entries (`notebook_entries`); `--entry K` prints one, and with
    `--replace` / `--remove` writes only it. `--to-topic <slug>` moves entries verbatim into
    `topics/<slug>.md`, leaving one pointer line each; `--topic <slug>` reads that file.
    A write happens only when the text changes; an archived phase is read-only.
    """
    pdir, archived = _find_phase_dir(args.phase)
    inline = next((v for v in (args.replace, args.append) if isinstance(v, str)), None)
    # each flag is None when absent, True bare, TEXT inline ("" too, refused later as empty text)
    args.replace, args.append, args.inline = args.replace not in (None, False), args.append not in (None, False), inline
    if inline is not None and args.file:
        raise SystemExit(f"{'--replace' if args.replace else '--append'} TEXT and --file are two sources of the text: give one (nothing was written)")
    name = " ".join(args.name).strip().lstrip("#").strip() if args.name else ""
    modes = [flag for flag, on in (("--replace", args.replace), ("--append", args.append), ("--resolve", bool(args.resolve)),
                                   ("--remove", args.remove), ("--to-topic", args.to_topic is not None)) if on]
    if len(modes) > 1:
        raise SystemExit(f"choose one of {', '.join(modes)}")
    _phase_section_flags(args, modes[0] if modes else None)
    if args.topic is not None:
        _phase_topic_read(args, pdir, name)
        return
    path = pdir / "phase.md"
    if not path.exists():
        raise SystemExit(f"phase {args.phase} has no phase.md")
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    spans = h2_spans(lines)
    headings = ", ".join(f"`{h}`" for h, _, _ in spans)
    advice = None
    if name.lower() == "intent" and not any(h.lower() == "intent" for h, _, _ in spans):
        _phase_intent_read(args, pdir, modes)
        return

    def find(wanted: str):
        for heading, i, e in spans:
            if heading.lower() == wanted.lower():
                return heading, i, e
        print(f"unknown section: {wanted!r}; the headings are {headings}", file=sys.stderr)
        raise SystemExit(1)

    if not modes:
        if not name:
            if args.page is not None:
                raise SystemExit(f"--page needs a section name (the index is never paged); the headings are {headings}")
            if args.list or args.entry is not None:
                raise SystemExit(f"{'--list' if args.list else '--entry'} needs a section name; the headings are {headings}")
            report = notebook_report(args.phase, text)
            if not report["flagged"]:  # nothing over or long: the index exactly as before
                for sec in report["sections"]:
                    print(f"{sec['bytes']:>8}  {sec['heading']}")
            else:  # bytes, budget and flags per section, the heading still last
                for sec in report["sections"]:
                    flags = ",".join(f for f, on in (("over", sec["over"]), (f"long:{len(sec['long'])}", sec["long"])) if on) or "-"
                    budget = sec["budget"] if sec["budget"] is not None else "-"
                    print(f"{sec['bytes']:>8}  {budget:>6}  {flags:<12} {sec['heading']}")
            over = " \u2014 OVER BUDGET" if report["over"] else ""
            print(f"{report['bytes']:>8}  total (budget {PHASE_MD_BUDGET}){over}")
            for sec in report["flagged"]:
                if sec["move"]:
                    print(f"move: {sec['move']}")
                elif sec["remedy"]:
                    print(f"fix ## {sec['heading']}: {sec['remedy']}")
            return
        heading, i, e = find(name)
        if args.list:
            entries = notebook_entries(lines, i + 1, e)
            if not entries:
                print(f"`{heading}` has no entries", file=sys.stderr)
            for x in entries:
                flags = ",".join(f for f, on in (("long", x["long"]), ("nested", x["nested"]), ("pointer", x["pointer"])) if on) or "-"
                lead = x["lead"] if len(x["lead"]) <= 80 else x["lead"][:80] + "…"
                print(f"{x['pos']:>4}  {x['label'] or '-':<5} {x['bytes']:>7} B  {flags:<18} {lead}")
            return
        if args.entry is not None:
            entry = resolve_entry_key(notebook_entries(lines, i + 1, e), args.entry, heading, args.phase)[0]
            print("\n".join(lines[entry["start"]:entry["end"]]))
            return
        paged_print(lines, i, e, heading, f'section {args.phase} "{heading}"', args.page)
        return
    if args.to_topic is not None:
        if not name:
            raise SystemExit(f"--to-topic needs a section name; the headings are {headings}")
        heading, i, e = find(name)
        _phase_section_move(args, pdir, archived, path, lines, heading, i, e)
        return
    if archived:
        raise SystemExit(f"phase {args.phase} is archived; its notebook is read-only")
    if args.entry is not None:
        if not name:
            raise SystemExit(f"--entry needs a section name; the headings are {headings}")
        heading, i, e = find(name)
        _phase_section_entry_write(args, path, text, lines, heading, i, e)
        return
    if args.resolve:
        if name and name.lower() != "operator questions":
            raise SystemExit("--resolve works on `Operator Questions` only; omit the section name")
        if not args.pointer:
            raise SystemExit("--resolve needs --pointer <ref> (where the answer landed: a Decisions line, an agenda item, a slice)")
        heading, i, e = find("Operator Questions")
        want = re.fullmatch(r"OQ(\d+)", args.resolve.strip(), re.I)
        if not want:
            raise SystemExit(f"--resolve takes OQ<n>, got {args.resolve!r}")
        n = want.group(1)
        entry = None
        for k in range(i + 1, e):
            m = OQ_ENTRY.match(lines[k])
            if m and m.group(1) == n:
                entry = k
                break
        if entry is None:
            have = ", ".join(f"OQ{OQ_ENTRY.match(ln).group(1)}" for ln in lines[i + 1:e] if OQ_ENTRY.match(ln)) or "none"
            raise SystemExit(f"no Operator Questions entry OQ{n}; entries: {have}")
        if re.match(r"^- \*\*OQ\d+\*\* \(resolved", lines[entry]):
            raise SystemExit(f"OQ{n} is already resolved")
        end = entry + 1
        while end < e and not lines[end].startswith("- "):
            end += 1
        block = lines[entry:end]
        while len(block) > 1 and not block[-1].strip():  # blank separators stay where they were
            block.pop()
            end -= 1
        parts = OQ_PARTS.match(block[0])
        question = (parts.group(1).strip() if parts else "")
        if not question:
            question = next((ln.strip() for ln in block[1:] if ln.strip()), "")
        if len(question) > 160:
            question = question[:157].rstrip() + "..."
        lines[entry:end] = [f"- **OQ{n}** (resolved \u2192 {args.pointer}): {question}"]
        updated, label = "\n".join(lines), f"OQ{n}"
        old_size = len("\n".join(block).encode("utf-8"))
        new_size = len(lines[entry].encode("utf-8"))
    else:
        if not name:
            raise SystemExit(f"{modes[0]} needs a section name; the headings are {headings}")
        created = not any(h.lower() == name.lower() for h, _, _ in spans)
        body = _clean_section_body(_phase_section_body(args), name)
        if created:  # any heading: a new one goes at the end, before ## Now
            now = next((s for h, s, _ in spans if h.lower() == "now"), None)
            at = now if now is not None else len(lines) - 1 if lines and lines[-1] == "" else len(lines)
            lines[at:at] = ([""] if at and lines[at - 1].strip() else []) + [f"## {name}", ""]
            spans = h2_spans(lines)
        heading, i, e = find(name)
        key = heading.lower()
        if key == "slices":
            raise SystemExit("`Slices` is generated from each slice.json by `check`; never write it")
        if args.replace and key in PHASE_SECTION_APPEND_ONLY:
            advice = f"advice: {heading} is append-only by custom; --resolve collapses an answered entry"
        old_section = [] if created else lines[i:e]
        if created or args.replace:
            new_section = [lines[i], ""] + body + [""]
        else:
            new_section = list(old_section)
            while new_section and not new_section[-1].strip():
                new_section.pop()
            new_section += body + [""]
        lines[i:e] = new_section
        updated, label = "\n".join(lines), heading
        old_size = len("\n".join(old_section).encode("utf-8"))
        new_size = len("\n".join(new_section).encode("utf-8"))
    if updated != text:
        write_text(path, updated)
    verb = "replaced" if args.replace else "appended" if args.append else "resolved"
    print(f"{verb}={label} bytes={old_size}->{new_size} phase_md={len(updated.encode('utf-8'))}")
    if advice:
        print(advice)


HELD_BRANCHES = "held_branches"  # works/index.json's key, absent when nothing is held; hooks/guard_hold.py reads it by name


def _phase_record(holder: dict) -> dict:
    """The phase.json of an `_agenda_link_holders` dict: its worktree's copy while that is on this disk (the live one), an
    evicted archive's through the cache; {} when it cannot be read."""
    try:
        data = read_json(readable(holder["path"]))
    except (OSError, ValueError):
        return {}
    execution = phase_execution(data) if isinstance(data, dict) and holder["place"] == "active" else None
    live = _phase_at_worktree(execution["worktree"], holder["id"]) if isinstance((execution or {}).get("worktree"), str) else None
    return live[0] if live else data if isinstance(data, dict) else {}


def held_branches(holders: list) -> list:
    """The branches the guard goes on holding, by name, after `phase archive <P> --force --words`: [{phase, since, repo,
    branch, url}] from the archived phases' AS_IT_STANDS blocks, nothing else. Left out: a phase that is active again, one
    the hold never covered (its review had passed, or it has no `pass_record` stamp), and a branch another phase recorded
    since, before any pass of its own: that phase's hold applies."""
    active, rows, taken = {h["id"] for h in holders if h["place"] == "active"}, [], []
    for holder in holders:
        if holder["place"] == "active" or holder["status"] == "done" or holder["id"] in active:  # "done": its review passed
            continue
        data = _phase_record(holder)
        block = data.get(AS_IT_STANDS) if data.get("pass_record") else None
        branches = block.get("branches") if isinstance(block, dict) else None
        rows += [{"phase": holder["id"], "since": block.get("at"), "repo": b.get("repo"), "branch": b["branch"], "url": b.get("url")}
                 for b in (branches if isinstance(branches, list) else []) if isinstance(b, dict) and isinstance(b.get("branch"), str)]
    for holder in holders if rows else []:
        data = _phase_record(holder)
        pr, review = (data.get(key) if isinstance(data.get(key), dict) else {} for key in ("pr", "review"))
        passed = _iso_epoch(review.get("reviewed_at")) if review.get("status") == "pass" else None
        for b in pr["branches"] if isinstance(pr.get("branches"), list) else []:
            at = _iso_epoch(b.get("recorded_at")) if isinstance(b, dict) else None
            if at is not None and (passed is None or passed >= at):
                taken.append((holder["id"], b.get("repo"), b.get("branch"), at))
    return [r for r in rows if not any(pid != r["phase"] and (repo, branch) == (r["repo"], r["branch"])
                                       and at >= (_iso_epoch(r["since"]) or at + 1) for pid, repo, branch, at in taken)]


def rebuild_index_and_state() -> None:
    if engine_stale():  # an older engine than the stamp rebuilds nothing (the command ends with one warning line)
        return
    phases = all_active_phases()
    # Selection (pointer + operator halt) is scoped to this checkout's stream; the
    # dashboards below still list every active phase, parallel ones included.
    stream = current_stream(phases)
    selectable = stream_phases(phases, stream)
    current_phase, current_slice, next_slice = resolve_current(selectable)
    waiting_on = operator_wait_target(selectable, current_phase, current_slice)
    holders = _agenda_link_holders()  # read once per rebuild: every phase, active and archived
    agenda_links_now, held = agenda_links(holders), held_branches(holders)
    agenda_counts, agenda_rows = agenda_index(agenda_read_all()[0], agenda_links_now)  # lenient: one bad item never stops it
    rebuilt_at = now_iso()
    index = {
        "active_phases": [
            {
                "id": p["id"], "name": p["name"], "objective": p["objective"], "status": p["status"],
                "order": p.get("order"), "path": p["path"],
                "review_status": p.get("review", {}).get("status"),
                "current_slice": next((s["id"] for s in selectable_slices(p)), None),
                "slice_count": len(p["slices"]),
                "done_slice_count": sum(1 for s in p["slices"] if slice_closed(s)),  # progress: done or dropped
                **({"execution": phase_execution(p)} if phase_execution(p) else {}),
                **({"pinned": True} if phase_pinned(p) else {}),
            } for p in phases
        ],
        "agenda_counts": agenda_counts,
        "agenda": agenda_rows,
        **({HELD_BRANCHES: held} if held else {}),
        "last_rebuilt_at": rebuilt_at,
    }
    write_json_stamped(WORKS / "index.json", index, "last_rebuilt_at", rebuilt_at)
    mode = "waiting" if waiting_on else ("phase" if current_phase else "idle")
    state = {"current_phase": current_phase, "current_slice": current_slice, "next_slice": next_slice, "waiting_on_operator": waiting_on, "mode": mode}
    if stream:  # only ever present in a parallel-phase checkout
        state["stream"] = stream
    write_json_stamped(WORKS / "state.json", state, "updated_at", rebuilt_at)
    rebuild_backlog(phases, state, index)
    rebuild_agenda_dashboard(agenda_counts, agenda_rows, agenda_links_now)
    elsewhere = cloud_phases_leased_elsewhere(phases)  # a linked checkout never writes a phase another checkout holds
    for p in phases:  # only the marker-delimited ## Slices block; archived phases are never touched
        if p["id"] not in elsewhere:
            refresh_phase_md_slices(ROOT / p["path"], p)
    refresh_host_block(nested_repos())  # a multi-repo host's CLAUDE.local.md repo lines, only on a difference
    if stream and REFRESH_DEFAULT:  # a parallel stream's state just changed: the default checkout's dashboards follow it live
        refresh_default_checkout()


# False while a fail-open hook command runs (wf_cloud_boundary.cloud_run, wf_cloud.CLOUD_FAIL_OPEN): the session hook
# never waits on the default checkout's `check`; the stream's next ordinary command refreshes it.
REFRESH_DEFAULT = True


def _default_checkout_root():
    """The workspace root in this repo's main checkout when this checkout is one of its linked
    worktrees, else None (the main checkout itself, no git, or a common dir that is not a plain
    `.git`, as in `_main_host_checkout_agents`)."""
    return _default_checkout()[0]


def _default_checkout() -> tuple:
    """(`_default_checkout_root()`, that checkout's `.git` folder), or (None, None)."""
    try:
        proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                              cwd=str(ROOT), capture_output=True, text=True, timeout=10)
    except Exception:  # noqa: BLE001 - best effort: no refresh is the honest fallback
        return None, None
    common = Path(proc.stdout.strip()) if proc.returncode == 0 and proc.stdout.strip() else None
    if common is None or common.name != ".git":
        return None, None
    root = (common.parent / _repo_prefix()).resolve()
    return (None, None) if root == ROOT.resolve() else (root, common)


def refresh_default_checkout() -> None:
    """Rerun `check` on the default checkout's workspace from a parallel stream (workspace v67), with this same
    engine pointed there by SIKSTACK_ROOT, so its `backlog.md` follows this phase whether or not anything runs there. Its rebuild reads
    this phase from this worktree's files (`streams_section`); the files it rewrites are generated
    and stay uncommitted there. A linked default checkout runs it on its disk only (wf_cloud_boundary.cloud_refresh), so
    its backlog follows a leased phase too. The stream never waits on it: wf_refresh hands it to a detached, coalesced
    refresher. Every install `init` makes carries the nested marker, one product repo or a multi-repo host,
    so each gets it. Best effort and silent, and the env guard stops a refresh from refreshing again."""
    if os.environ.get(DEFAULT_REFRESH_ENV):
        return
    root, git_dir = _default_checkout()
    if root is None or not (root / NESTED_MARKER).is_file():
        return
    try:  # its stamp and lock sit in the workflow repo's .git folder: nothing in the workspace's tree
        wf_refresh.refresh_request(root, git_dir, ENGINE, {**os.environ, DEFAULT_REFRESH_ENV: "1", ROOT_ENV: str(root)},
                                   write_text, _cloud_wait(wf_refresh.REFRESH_DEADLINE))
    except Exception:  # noqa: BLE001 - never block the stream on the default checkout's dashboards
        pass
