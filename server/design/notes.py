"""Reviewers' feedback on a design build: plain-text notes and the numbered pins they mention.

The design host (``server.design_serve``) answers the review frame's routes under
``/_review/api/`` from here; the app API (``server.design_api``) reads a build's notes for a
workspace key or a member (what the stop's pull reads). Rows: ``design_pins`` and
``design_notes`` (revision ``0028``), both gone with their build.

**A pin travels with its note.** While a reviewer writes, the frame keeps the note's pins itself
(placed, outlined, numbered by its own guess); the host holds no pin that no note mentions. Send
is one write: the note's text and its pins (``note_pins``: each with the number the frame gave it,
its page among the frame's pages, ``manifest.Reading.shown_pages``, one of that page's states or
none, and the element it marks, ``anchor``: ``{css, text?}``, a CSS path in the framed page and,
optionally, the element's opening words). The host numbers them under the build row's lock (``SELECT ... FOR
UPDATE``), next after the build's last (``design_builds.last_pin``, revision ``0030``, so a number
once given is never given again, even after its note is removed), and rewrites the note's ``@N``
from the frame's numbers to the build's. So two reviewers whose frames guessed the same numbers get pins of their
own, and each note names its own.

**A note** is plain text (``MAX_TEXT`` characters at most, as the reviewer wrote it) that mentions
pins as ``@N`` (ASCII digits, as the frame's ``mentions`` reads them): each ``@N`` names a pin of
its own draft or, failing that, a pin of this build another note sent; every pin it carries is one
it mentions; it mentions at most ``MAX_PINS_PER_NOTE``. Its author is a member, under the short
name the frame shows them by (their address before the ``@``), or a share-link visitor under a name
they type (``MAX_NAME`` characters), marked ``guest``. A note is never edited; any member removes
any note, and with it the pins no other note mentions; a visitor removes none, their own included.

**Reviewer words are input to workspace state** (the stop's pull, ``design-feedback``, quotes them
into a slice's ``feedback.md``, which line-based readers split as ``str.splitlines`` does). So a
note's line breaks are stored as ``\n`` (CR, CRLF, NEL, U+2028 and U+2029 become ``\n``; the
others ``BREAK`` holds are control characters, refused), and a name, a pin's words and its CSS path
are one line: any ``BREAK`` in them is refused. The pull quotes and folds again on its side.

**Who writes** (``writer``): ``u:<user id>`` for a member, ``g:<id>`` for a visitor, the random
id their share cookie carries (``tokens.share_cookie``; opening the link again in the same browser
keeps it, and a cookie minted before writer ids gets a new one at its first write); it marks a
reader's own notes and keys the rate limit (``RateLimit``): ``WRITER_BURST`` writes per
``WINDOW_S`` per writer **and per kind of write** (``ACTIONS``: notes, removals), so a member
clearing notes still writes. **Each budget of a build is kept twice, once for its members and once
for its guests**, so visitors (who can always come back as a new writer by dropping the cookie)
never spend the members': ``BUILD_BURST`` writes of each kind per window, ``MAX_NOTES`` notes and
``MAX_PINS`` pins (a pin counts for the kind of the writer whose note brought it). Each of them is
in a note a member reads and may remove, so what guests fill, a member's removal frees. The limit
lives in the worker's memory: the design host runs one worker, so a restart forgets at most one
window.

Every note renders as plain text: the frame draws it as text nodes, and nothing here writes HTML.
"""

from __future__ import annotations

import json
import re
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError

from server.design import manifest as manifests
from server.design.store import DesignStoreError
from server.persistence.engine import get_session_maker
from server.persistence.models import DesignBuildModel, DesignNoteModel, DesignPinModel

MAX_TEXT = 2000
MAX_NAME = 60
MAX_PINS_PER_NOTE = 20
MAX_ANCHOR_CSS = 1000
MAX_ANCHOR_TEXT = 200
#: Per kind of writer (members, guests): the notes a build holds, and the pins their notes brought.
MAX_NOTES = 500
MAX_PINS = 2000
#: The largest pin number (Postgres ``integer``): a mention past it names no pin of any build.
MAX_PIN_N = 2**31 - 1
#: A write's body, read whole only up to this size: room for a note at its caps carrying ``MAX_PINS_PER_NOTE``
#: pins at theirs, as UTF-8 (2,000 characters of text and 20 anchors of 1,000 + 200, four bytes each, ~105 KB).
MAX_BODY = 128 * 1024

WINDOW_S = 60.0
WRITER_BURST = 30
#: Per build and kind of writer.
BUILD_BURST = 120

#: ``@N`` as the frame reads it (``review-model.ts`` ``mentions``): ASCII digits only.
MENTION = re.compile(r"@([0-9]+)")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
#: Every line boundary ``str.splitlines`` honours (CRLF as one): LF, CR, CRLF, VT, FF, FS, GS, RS, NEL, U+2028, U+2029.
BREAK = re.compile("\r\n|[\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")
#: The breaks a note keeps, as ``\n`` (the rest are control characters, which a note refuses).
_NOTE_BREAK = re.compile("\r\n|[\r\x85\u2028\u2029]")


class Refused(ValueError):
    """A write refused: ``status`` and one line that says why."""

    def __init__(self, status: int, line: str) -> None:
        super().__init__(line)
        self.status = status


def writer_of(kind: str, user_id: str | None, guest_writer: str | None) -> str | None:
    """The writer's key: a member's user id, else the share cookie's writer id; ``None`` for a share cookie
    without one (minted before writer ids: it names the link, which every holder shares, so never a writer)."""

    if kind == "member" and user_id:
        return f"u:{user_id}"
    return f"g:{guest_writer}" if guest_writer else None


def _kind(writer: str) -> str:
    """``members`` or ``guests``: whose budgets a writer spends."""

    return "members" if writer.startswith("u:") else "guests"


def mentions(text: str) -> list[int]:
    """The numbers a note mentions, in the order written, each once."""

    seen: dict[int, None] = {}
    for m in MENTION.finditer(text):
        seen.setdefault(int(m.group(1)), None)
    return list(seen)


# -- validation (pure) ---------------------------------------------------------------------------


def parse_body(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_BODY:
        raise Refused(413, f"A write is at most {MAX_BODY:,} bytes.")
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise Refused(400, "The body must be one JSON object.") from None
    if not isinstance(body, dict):
        raise Refused(400, "The body must be one JSON object.")
    try:
        # A JSON ``\ud83d`` escape decodes to a lone surrogate, which no text column takes (the store would fail).
        json.dumps(body, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        raise Refused(422, "A write is text: half of a character (a lone surrogate) is not.") from None
    return body


@dataclass(frozen=True, slots=True)
class PinAsked:
    entry: str
    state: str | None
    anchor: dict[str, str]


def pin_asked(body: dict[str, Any], manifest: Any) -> PinAsked:
    """A pin's page, state and anchor, checked against the build's frame pages and the caps."""

    entry = body.get("entry")
    page = next((p for p in manifests.read(manifest).shown_pages if p.entry == entry), None)
    if not isinstance(entry, str) or page is None:
        raise Refused(422, "A pin is placed on one of this build's pages.")
    state = body.get("state")
    keys = [s.key for s in page.states]
    if keys:
        if not isinstance(state, str) or state not in keys:
            raise Refused(422, "A pin is placed in one of its page's states.")
    elif state is not None:
        raise Refused(422, "This page has no states.")
    anchor = body.get("anchor")
    if not isinstance(anchor, dict) or set(anchor) - {"css", "text"}:
        raise Refused(422, "A pin's anchor is {css, text?}.")
    css = anchor.get("css")
    if not isinstance(css, str) or not css.strip() or len(css) > MAX_ANCHOR_CSS or _CONTROL.search(css):
        raise Refused(422, f"A pin's element is a CSS path of 1 to {MAX_ANCHOR_CSS:,} characters.")
    if BREAK.search(css):
        raise Refused(422, "A pin's CSS path is one line.")
    kept: dict[str, str] = {"css": css}
    words = anchor.get("text")
    if words is not None:
        if not isinstance(words, str) or len(words) > MAX_ANCHOR_TEXT:
            raise Refused(422, f"A pin's words are at most {MAX_ANCHOR_TEXT} characters.")
        if BREAK.search(words):
            raise Refused(422, "A pin's words are one line.")
        if _CONTROL.search(words):
            raise Refused(422, f"A pin's words are at most {MAX_ANCHOR_TEXT} characters, without control characters.")
        if words:
            kept["text"] = words
    return PinAsked(entry=entry, state=state if keys else None, anchor=kept)


def note_pins(body: dict[str, Any], manifest: Any) -> dict[int, PinAsked]:
    """The pins a note carries (``pins``: none when absent), each checked as ``pin_asked`` does, keyed by the number
    the reviewer's frame gave it, in the order sent; ``Refused`` (422) past ``MAX_PINS_PER_NOTE``, or for a number
    that is not a pin number, or one given twice."""

    raw = body.get("pins")
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise Refused(422, "A note's pins are a list.")
    if len(raw) > MAX_PINS_PER_NOTE:
        raise Refused(422, f"A note carries at most {MAX_PINS_PER_NOTE} pins; this one carries {len(raw)}.")
    drafts: dict[int, PinAsked] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise Refused(422, "A pin is {n, entry, state, anchor}.")
        n = item.get("n")
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MAX_PIN_N:
            raise Refused(422, "A pin's number is a whole number from 1.")
        if n in drafts:
            raise Refused(422, f"A note carries one pin @{n}, not two.")
        drafts[n] = pin_asked({k: v for k, v in item.items() if k != "n"}, manifest)
    return drafts


def note_text(body: dict[str, Any]) -> str:
    text = body.get("text")
    if not isinstance(text, str):
        raise Refused(422, "A note is plain text.")
    text = _NOTE_BREAK.sub("\n", text).strip()
    if not text:
        raise Refused(422, "A note says something.")
    if len(text) > MAX_TEXT:
        raise Refused(422, f"A note is at most {MAX_TEXT:,} characters; this one is {len(text):,}.")
    if _CONTROL.search(text):
        raise Refused(422, "A note is plain text, without control characters.")
    said = mentions(text)
    if len(said) > MAX_PINS_PER_NOTE:
        raise Refused(422, f"A note mentions at most {MAX_PINS_PER_NOTE} pins; this one mentions {len(said)}.")
    past = [n for n in said if n > MAX_PIN_N]
    if past:
        named = str(past[0]) if len(str(past[0])) <= 12 else f"{str(past[0])[:12]}…"
        raise Refused(422, f"This build has no pin @{named}: a note mentions only this build's pins.")
    return text


def guest_name(body: dict[str, Any]) -> str:
    name = body.get("name")
    name = name.strip() if isinstance(name, str) else ""
    if not name:
        raise Refused(422, "A note on a share link is sent under a name: give yours.")
    if BREAK.search(name):
        raise Refused(422, "A name is one line.")
    if len(name) > MAX_NAME or _CONTROL.search(name):
        raise Refused(422, f"A name is 1 to {MAX_NAME} characters.")
    return name


# -- the rate limit (the worker's memory) ---------------------------------------------------------


class RateLimit:
    """At most ``burst`` writes per key in any ``window`` seconds."""

    def __init__(self) -> None:
        self._seen: dict[str, deque[float]] = {}

    def allow(self, keys: list[tuple[str, int]], now: float | None = None, window: float | None = None) -> bool:
        """``True`` and counted when every key is under its burst; ``False`` (nothing counted) otherwise."""

        at = time.monotonic() if now is None else now
        span = WINDOW_S if window is None else window
        if len(self._seen) > 10_000:
            self._seen = {k: q for k, q in self._seen.items() if q and q[-1] > at - span}
        queues = []
        for key, burst in keys:
            q = self._seen.setdefault(key, deque())
            while q and q[0] <= at - span:
                q.popleft()
            if len(q) >= burst:
                return False
            queues.append(q)
        for q in queues:
            q.append(at)
        return True

    def clear(self) -> None:
        self._seen.clear()


LIMIT = RateLimit()


#: The writes that keep their own bursts: a member clearing notes never spends their notes'.
ACTIONS = ("note", "remove")


def allow(build_id: str, writer: str, action: str) -> bool:
    """Whether ``writer`` may make one more ``action`` (one of ``ACTIONS``) on the build now: under the writer's
    ``WRITER_BURST`` and their kind's ``BUILD_BURST`` for that action."""

    if action not in ACTIONS:
        raise ValueError(f"unknown write: {action}")
    return LIMIT.allow([
        (f"w:{build_id}:{writer}:{action}", WRITER_BURST),
        (f"b:{build_id}:{_kind(writer)}:{action}", BUILD_BURST),
    ])


# -- rows ------------------------------------------------------------------------------------------


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _pin_json(pin: DesignPinModel) -> dict[str, Any]:
    return {"n": pin.n, "entry": pin.entry, "state": pin.state, "anchor": pin.anchor}


def _mentioned(texts: Any) -> set[int]:
    return {n for t in texts for n in mentions(t)}


def _renumbered(text: str, given: dict[int, int]) -> str:
    """The text with each ``@N`` the frame numbered (``given``'s keys) as the build's number for that pin."""

    def put(m: re.Match[str]) -> str:
        n = int(m.group(1))
        return f"@{given[n]}" if n in given else m.group(0)

    return MENTION.sub(put, text)


async def add_note(
    build_id: str,
    text: str,
    drafts: dict[int, PinAsked],
    *,
    writer: str,
    name: str,
    guest: bool,
    user_id: UUID | None,
) -> dict[str, Any]:
    """Store a note and the pins it carries, in one transaction under the build row's lock: each pin is given the
    build's next number (after ``last_pin``), and the note's ``@N`` from its draft are rewritten to them. Every
    ``@N`` names a pin of ``drafts`` or, else, a pin this build already holds, and every pin of ``drafts`` is
    mentioned; ``Refused`` otherwise (422), past ``MAX_NOTES`` or past the writer's kind's ``MAX_PINS`` (409).
    Answers the stored note and the pins it mentions, with the build's numbers."""

    said = mentions(text)
    loose = [n for n in drafts if n not in said]
    if loose:
        raise Refused(
            422, f"Pin @{loose[0]} is not in the note: a pin is sent with the note that mentions it."
        )
    kind = _kind(writer)
    try:
        async with get_session_maker()() as session, session.begin():
            last = await session.scalar(
                select(DesignBuildModel.last_pin).where(DesignBuildModel.id == build_id).with_for_update()
            )
            if last is None:
                raise Refused(404, "This design build does not exist, or was deleted.")
            held = await session.scalar(
                select(func.count())
                .select_from(DesignNoteModel)
                .where(DesignNoteModel.build_id == build_id, DesignNoteModel.guest.is_(guest))
            )
            if (held or 0) >= MAX_NOTES:
                raise Refused(409, f"This build holds the most notes it takes ({MAX_NOTES:,}).")
            named = [n for n in said if n not in drafts]
            if named:
                found = set(
                    await session.scalars(
                        select(DesignPinModel.n).where(
                            DesignPinModel.build_id == build_id, DesignPinModel.n.in_(named)
                        )
                    )
                )
                unknown = [n for n in named if n not in found]
                if unknown:
                    listed = ", ".join(f"@{n}" for n in unknown)
                    raise Refused(422, f"This build has no pin {listed}: a note mentions only this build's pins.")
            given: dict[int, int] = {}
            if drafts:
                pins = (
                    await session.execute(
                        select(DesignPinModel.writer, DesignPinModel.n).where(DesignPinModel.build_id == build_id)
                    )
                ).all()
                ours = sum(1 for w, _n in pins if _kind(w) == kind)
                if ours + len(drafts) > MAX_PINS:
                    raise Refused(
                        409,
                        f"This build holds the most pins its notes can name ({MAX_PINS:,}): this note brings "
                        f"{len(drafts)} more.",
                    )
                # The build's last number, or past it a pin's (a row written before ``last_pin`` counted).
                top = max([int(last), *(int(n) for _w, n in pins)])
                for i, (draft_n, asked) in enumerate(drafts.items(), start=1):
                    given[draft_n] = top + i
                    session.add(
                        DesignPinModel(
                            build_id=build_id, n=top + i, entry=asked.entry, state=asked.state, anchor=asked.anchor,
                            writer=writer,
                        )
                    )
                await session.execute(
                    update(DesignBuildModel)
                    .where(DesignBuildModel.id == build_id)
                    .values(last_pin=top + len(drafts))
                )
            note = DesignNoteModel(
                id=uuid4(), build_id=build_id, author_user_id=user_id, author_name=name, guest=guest,
                writer=writer, text=_renumbered(text, given),
            )
            session.add(note)
            await session.flush()
            await session.refresh(note)
            final = mentions(note.text)
            carried = list(
                await session.scalars(
                    select(DesignPinModel)
                    .where(DesignPinModel.build_id == build_id, DesignPinModel.n.in_(final))
                    .order_by(DesignPinModel.n)
                )
            ) if final else []
            return {"note": _note_json(note, writer), "pins": [_pin_json(p) for p in carried]}
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not store the note") from exc


async def remove_note(build_id: str, note_id: str) -> bool:
    """Remove one note of this build and the pins it mentioned that no other note mentions; ``False`` when it holds
    no such note. Under the build row's lock, as a note's write: a note naming a pin never lands as it leaves."""

    try:
        nid = UUID(note_id)
    except ValueError:
        return False
    try:
        async with get_session_maker()() as session, session.begin():
            await session.scalar(
                select(DesignBuildModel.id).where(DesignBuildModel.id == build_id).with_for_update()
            )
            gone = await session.scalar(
                delete(DesignNoteModel)
                .where(DesignNoteModel.id == nid, DesignNoteModel.build_id == build_id)
                .returning(DesignNoteModel.text)
            )
            if gone is None:
                return False
            left = set(mentions(gone)) - _mentioned(
                await session.scalars(select(DesignNoteModel.text).where(DesignNoteModel.build_id == build_id))
            )
            if left:
                await session.execute(
                    delete(DesignPinModel).where(DesignPinModel.build_id == build_id, DesignPinModel.n.in_(left))
                )
            return True
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not remove the note") from exc


def _note_json(note: DesignNoteModel, reader: str | None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": str(note.id),
        "by": {"name": note.author_name, "guest": note.guest},
        "at": _iso(note.created_at),
        "text": note.text,
    }
    if reader is not None:
        body["mine"] = note.writer == reader
    return body


async def read(build_id: str, reader: str | None = None) -> dict[str, Any]:
    """The build's notes, oldest first, and the pins they mention (``mine`` per note when ``reader``)."""

    try:
        async with get_session_maker()() as session:
            notes = list(
                await session.scalars(
                    select(DesignNoteModel)
                    .where(DesignNoteModel.build_id == build_id)
                    .order_by(DesignNoteModel.created_at, DesignNoteModel.id)
                )
            )
            said = sorted({n for note in notes for n in mentions(note.text)})
            pins = (
                list(
                    await session.scalars(
                        select(DesignPinModel)
                        .where(DesignPinModel.build_id == build_id, DesignPinModel.n.in_(said))
                        .order_by(DesignPinModel.n)
                    )
                )
                if said
                else []
            )
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the notes") from exc
    return {"notes": [_note_json(n, reader) for n in notes], "pins": [_pin_json(p) for p in pins]}


async def read_for_api(build_id: str) -> dict[str, Any]:
    """The app API's read: each note with its author, the guest mark, its text and the pins it mentions."""

    got = await read(build_id)
    pins = {p["n"]: p for p in got["pins"]}
    return {
        "notes": [
            {
                "id": n["id"],
                "author": n["by"]["name"],
                "guest": n["by"]["guest"],
                "at": n["at"],
                "text": n["text"],
                "pins": [pins[k] for k in mentions(n["text"]) if k in pins],
            }
            for n in got["notes"]
        ],
    }
