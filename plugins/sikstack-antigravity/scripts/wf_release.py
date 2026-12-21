"""Where a repo releases, and how a release-version clash with a PR branch's base settles (0.33.0: `pr base-in`).

Detected, the one layout: a folder holding a tracked UTF-8 `CHANGELOG.md` whose entries are `## <semver>` headings (or
`## [<semver>]`), paired with one tracked JSON file in that folder or one folder below whose top-level `version` is
semver: the only such file, else the one whose version is the changelog's newest entry. A lock file
(`package-lock.json`, `npm-shrinkwrap.json`) is never the version file, so an npm package's `package.json` pairs;
platform's plugin pairs `plugins/sikstack/.claude-plugin/plugin.json` with `plugins/sikstack/CHANGELOG.md`. A changelog
that pairs with nothing (not UTF-8, no entry, no candidate, several) is kept with why (`survey`), so an abort says what
was found; `pr base-in --release <version file>:<changelog>` names the pairs instead. Detected, never stored.

The branch touched a release when its version moved since the merge-base. Its number is picked against the base
(0.51.0, `renumber`): the branch's bump level, major, minor or patch of its version against the merge-base's, applied
to the base's version (`0.43.x` -> `0.44.0` minor, `0.43.(x+1)` patch, `1.0.0` major), every time, so a reserved
gap closes and a patch stays a patch; a branch version below or equal to the merge-base's is a ReleaseConflict (raised
by hand), never a guess. A moved release the rule cannot number (`unnumbered`: no version at the merge-base, a
pre-release, or a changelog that does not add exactly one entry, at that version) is not the engine's: the landing
leaves it to the repo's custom, and `pr base-in` keeps the rule before 0.51.0 for it (kept when above the base, else
the next minor above it). The branch's changelog entries (the
headings the merge-base lacks) move above the base's newest entry, the renamed one's heading given the new number
(`## <old> — ` becomes `## <new> — `); every other line of both sides is kept by git's own three-way merge (`git
merge-file`), whose conflict is a real one. That is all it settles: the version file's top-level `version`, the
changelog's entry order and the renamed entry's heading, in one release folder. No other file or line is rewritten: a
version mention elsewhere (a lock file, a docs line, the entry's own text) is its author's. Only release files
that are UTF-8 with LF endings on all three sides are settled; any other is a ReleaseConflict, never rewritten.
Read-only here: git reads and `git merge-file -p` on temp files; the caller (wf_pr_record's `pr base-in`, which the
landing, wf_land, runs) writes, stages and commits.

The archive (0.55.0): a branch never moves releases out of a changelog; the landing does (`roll_commit`). When the
changelog at the landing merge is above ROLL_ABOVE B and a `changelog/` folder beside it reads 01..N (wf_stamp's
reader: its digit-named `.md` files, numbered 1 to N without a gap), its oldest releases move, cut at a release heading,
byte for byte, into one new `changelog/<N+1>.md` until it is at most ROLL_TO B (its newest release always stays), in
one commit on top of the merge: the bytes of both files together read as before. Text that would move and holds a
`## ` line inside a fenced block or a Markdown link reference definition (such as Keep a Changelog's `[1.0.0]: <url>`
lines) moves nothing and the landing goes on, as beside an archive with a gap, with one note line why. A release that
would move whose heading is not `## <semver>` (or the old `## v<N>`), or that the set holds more than once, is a
ReleaseConflict: nothing moves. The
roll writes git objects only (a temp index, `git commit-tree`): never a ref, an index or a checkout."""
from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import tempfile
from pathlib import Path

from wf_caps import READ

SEMVER = r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?"
SEMVER_RE = re.compile(rf"^{SEMVER}$", re.ASCII)
ENTRY_RE = re.compile(rf"^## \[?({SEMVER})\]?(?=\s|$)", re.ASCII)
PLACEHOLDER = "@@sikstack-release-version@@"
LOCKFILES = {"package-lock.json", "npm-shrinkwrap.json"}
# The landing's roll (module text): above the read kind's near line, down to its soft cap; pr base-in's warning line
# is the same near line, so it never warns below the roll's trigger.
ROLL_ABOVE, ROLL_TO, WARN_LINE = READ.near, READ.soft, READ.near
ROLL_HEAD_RE = re.compile(rf"^## \[?(v[1-9]\d*|{SEMVER})\]?(?=\s|$)", re.ASCII)
LINK_REF_RE = re.compile(r"^ {0,3}\[[^\]]+\]:")  # a Markdown link reference definition (`[1.0.0]: <url>`)
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


class ReleaseConflict(Exception):
    """A release file the engine cannot settle: `.file` (repo-relative) and `.why`."""

    def __init__(self, file: str, why: str):
        super().__init__(f"{file}: {why}")
        self.file, self.why = file, why


class NotWhole(ReleaseConflict):
    """The roll's text that would move holds a fenced `## ` line or a link reference definition (module text): nothing
    moves, the landing goes on."""


def _fenced(lines: list) -> set:
    """The indexes of the lines inside a fenced code block (CommonMark's ``` or ~~~ fences; an unclosed one runs to
    the end), the fence lines included."""
    inside, fence = set(), None
    for i, ln in enumerate(lines):
        m = FENCE_RE.match(ln)
        if fence is None and m:
            fence = m.group(1)
            inside.add(i)
        elif fence is not None:
            inside.add(i)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not ln[m.end():].strip():
                fence = None
    return inside


def _release_git(path, *args, env=None, data=None) -> subprocess.CompletedProcess:
    """git's output as bytes: a file's content or a path is never decoded here (`data` on stdin)."""
    return subprocess.run(["git", "--literal-pathspecs", *args], cwd=str(path), capture_output=True, env=env, input=data)


def blob(path, rev: str, rel: str):
    """The bytes of `rel` at `rev`, or None when it is not there."""
    proc = _release_git(path, "show", f"{rev}:{rel}")
    return proc.stdout if proc.returncode == 0 else None


def show(path, rev: str, rel: str):
    """The file `rel` at `rev` as text, or None when it is not there or not UTF-8 (detection's read: never raises)."""
    data = blob(path, rev, rel)
    try:
        return data.decode("utf-8") if data is not None else None
    except UnicodeDecodeError:
        return None


def unsettled_why(data: bytes):
    """Why a release file's bytes are not settled (not UTF-8, a CR in its line endings), else None."""
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "not UTF-8 text"
    return "CRLF or CR line endings" if b"\r" in data else None


def show_settled(path, rev: str, rel: str):
    """The release file `rel` at `rev` as text for the settle, None when it is not there; ReleaseConflict when it is
    not UTF-8 with LF endings (the only text the settle writes back unchanged but for the version)."""
    data = blob(path, rev, rel)
    why = unsettled_why(data) if data is not None else None
    if why:
        raise ReleaseConflict(rel, f"{why} at {rev[:7]}: pr base-in settles only UTF-8 release files with LF endings")
    return data.decode("utf-8") if data is not None else None


# --- semver (https://semver.org §11: precedence) ----------------------------------------------------------------


def _key(v: str):
    core, _, pre = v.split("+", 1)[0].partition("-")
    nums = tuple(int(x) for x in core.split("."))
    if not pre:
        return nums, (1,)
    ids = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return nums, (0, ids)


def semver_gt(a: str, b: str) -> bool:
    return _key(a) > _key(b)


def _core(v: str) -> tuple:
    return tuple(int(x) for x in v.split("+", 1)[0].split("-", 1)[0].split("."))


def next_minor(v: str) -> str:
    major, minor, _ = _core(v)
    return f"{major}.{minor + 1}.0"


def renumber(v_mb: str, v_ours: str, v_base: str, rel: str) -> str:
    """The branch's version picked against the base: its bump level from the merge-base (major, minor or patch)
    applied to the base's version (the caller checked `unnumbered` first). ReleaseConflict, with the fix, when the
    branch's version is not a step above the merge-base's."""
    (a0, a1, a2), (b0, b1, b2), (c0, c1, c2) = _core(v_mb), _core(v_ours), _core(v_base)
    if (b0, b1, b2) <= (a0, a1, a2):
        raise ReleaseConflict(rel, f"the branch's version {v_ours} is not a major, minor or patch step above {v_mb} at its "
                                   f"merge-base; number it by hand: raise it to one, its changelog entry's heading with it")
    if b0 > a0:
        return f"{c0 + 1}.0.0"
    return f"{c0}.{c1 + 1}.0" if b1 > a1 else f"{c0}.{c1}.{c2 + 1}"


def json_version(text):
    """The top-level semver `version` of a JSON text, else None."""
    try:
        data = json.loads(text) if text is not None else None
    except ValueError:
        return None
    v = data.get("version") if isinstance(data, dict) else None
    return v if isinstance(v, str) and SEMVER_RE.match(v) else None


def release_entries(text) -> list:
    return [m.group(1) for m in (ENTRY_RE.match(ln) for ln in (text or "").splitlines()) if m]


# --- detection -------------------------------------------------------------------------------------------------


def _candidate(cl: str, f: str) -> bool:
    """`f` is a JSON file a version file for changelog `cl` may be: in its folder or one below, never a lock file."""
    folder = posixpath.dirname(cl)
    prefix = f"{folder}/" if folder else ""
    return (f.endswith(".json") and f.startswith(prefix) and f[len(prefix):].count("/") <= 1
            and posixpath.basename(f) not in LOCKFILES)


def survey(path, rev: str) -> tuple:
    """`(pairs, missed)` at `rev`: every release pair, `[{"folder", "version_file", "changelog"}]` sorted by changelog,
    and `{changelog: why}` for each tracked CHANGELOG.md that pairs with nothing (not UTF-8, no `## <semver>` entry,
    no candidate, several). Never raises on a file's content."""
    proc = _release_git(path, "ls-tree", "-r", "--name-only", "-z", rev)
    files = [os.fsdecode(f) for f in proc.stdout.split(b"\0") if f] if proc.returncode == 0 else []
    pairs, missed = [], {}
    for cl in sorted(f for f in files if posixpath.basename(f).lower() == "changelog.md"):
        text = show(path, rev, cl)
        entries = release_entries(text)
        if text is None or not entries:
            missed[cl] = "it is not UTF-8 text" if text is None else "it has no `## <semver>` entry"
            continue
        versioned = [(f, v) for f in files if _candidate(cl, f) for v in [json_version(show(path, rev, f))] if v]
        at_newest = [(f, v) for f, v in versioned if v == entries[0]] if len(versioned) > 1 else versioned
        if len(at_newest) == 1:
            pairs.append({"folder": posixpath.dirname(cl) or ".", "version_file": at_newest[0][0], "changelog": cl})
        elif not versioned:
            missed[cl] = "no JSON file with a top-level semver version in its folder or one below (lock files aside)"
        else:
            names = ", ".join(f for f, _v in (at_newest or versioned))
            missed[cl] = (f"{len(at_newest)} JSON files at its newest entry {entries[0]} ({names})" if at_newest else
                          f"{len(versioned)} JSON files with a semver version, none at its newest entry {entries[0]} ({names})")
    return pairs, missed


def detect(path, rev: str) -> list:
    """Every release pair tracked at `rev` (`survey`'s pairs)."""
    return survey(path, rev)[0]


def missed_lines(missed: dict, files: list) -> list:
    """`<changelog>: <why>` for each changelog that paired with nothing (`survey`) whose own file or a candidate
    version file of it is among `files` (a merge's conflicts): what the abort line says about a release not settled."""
    return [f"{cl}: no release detected there, {why}" for cl, why in missed.items()
            if any(f == cl or _candidate(cl, f) for f in files)]


def declared(specs: list) -> list:
    """`--release <version file>:<changelog>` values as pairs; SystemExit on a malformed one."""
    pairs = []
    for spec in specs or []:
        vf, sep, cl = spec.partition(":")
        if not sep or not vf.strip() or not cl.strip():
            raise SystemExit(f"pr base-in --release {spec!r}: refused -- write it as <version file>:<changelog>, repo-relative")
        cl = cl.strip()
        pairs.append({"folder": posixpath.dirname(cl) or ".", "version_file": vf.strip(), "changelog": cl})
    return pairs


# --- the plan for one release ----------------------------------------------------------------------------------


def moved(path, pair: dict, mb: str, head: str) -> bool:
    """True when the branch moved this release's version since the merge-base (read-only, never raises)."""
    v_mb, v_ours = (json_version(show(path, r, pair["version_file"])) for r in (mb, head))
    return v_ours is not None and v_ours != v_mb


def _pre(v: str) -> bool:
    return "-" in v.split("+", 1)[0]


def _blocks(lines: list) -> list:
    """`[(start, end)]` of every `## ` section: its heading line to the line before the next one."""
    heads = [i for i, ln in enumerate(lines) if ln.startswith("## ")]
    return [(s, heads[k + 1] if k + 1 < len(heads) else len(lines)) for k, s in enumerate(heads)]


def added_blocks(mb_text, lines: list) -> list:
    """`[(start, end)]` of the branch's own entries in its changelog `lines` (kept ends): each `## <semver>` section
    whose heading line, whole, the merge-base's text lacks. The one count of added entries: `unnumbered` routes by it
    and `resolve_changelog` settles by it, so a release the settle cannot rename is never routed to it."""
    mb_heads = {ln.rstrip("\n") for ln in (mb_text or "").splitlines(True) if ln.startswith("## ")}
    return [(s, e) for s, e in _blocks(lines) if ENTRY_RE.match(lines[s]) and lines[s].rstrip("\n") not in mb_heads]


def added_entries(mb_text, ours_text) -> list:
    """The versions of the entries the branch's changelog text adds over the merge-base's (`added_blocks`), in the
    branch's order."""
    lines = (ours_text or "").splitlines(True)
    return [ENTRY_RE.match(lines[s]).group(1) for s, _e in added_blocks(mb_text, lines)]


def unnumbered(path, pair: dict, mb: str, head: str):
    """Why the rule cannot number the release `head` moved since `mb` (module text), else None (also when it did not
    move): what makes it the repo's custom's, never the engine's. Read-only, never raises."""
    v_mb, v_ours = (json_version(show(path, r, pair["version_file"])) for r in (mb, head))
    if v_ours is None or v_ours == v_mb:
        return None
    if v_mb is None:
        return f"{pair['version_file']} has no version at {mb[:7]} to read the bump to {v_ours} from"
    if _pre(v_ours) or _pre(v_mb):
        return f"{pair['version_file']} moves {v_mb} -> {v_ours}, a pre-release"
    added = added_entries(show(path, mb, pair["changelog"]), show(path, head, pair["changelog"]))
    if added != [v_ours]:
        return (f"{pair['changelog']} adds {len(added)} entries ({', '.join(added) or 'none'}), not one at {v_ours}")
    return None


def plan(path, pair: dict, mb: str, head: str, theirs: str):
    """None when the branch did not move this release's version; else the pair plus `old` (the branch's version),
    `base` (the base's, or None), `new` (`renumber`'s pick; `old` when the base has no version; for an `unnumbered`
    release, `hand` its why and `new` the rule before 0.51.0: `old` when above the base, else the next minor above it)
    and `settle` (the engine rewrites the release files from the three sides). ReleaseConflict when the branch's
    version is not a step above the merge-base's."""
    vf, cl = pair["version_file"], pair["changelog"]
    v_mb, v_ours, v_base = (json_version(show(path, r, vf)) for r in (mb, head, theirs))
    if v_ours is None or v_ours == v_mb:
        return None
    if v_base is None:
        return {**pair, "old": v_ours, "base": None, "new": v_ours, "settle": False}
    hand = unnumbered(path, pair, mb, head)
    if hand:
        new = v_ours if semver_gt(v_ours, v_base) else next_minor(v_base)
    else:
        new = renumber(v_mb, v_ours, v_base, vf)
    base_moved = any(blob(path, theirs, f) != blob(path, mb, f) for f in (vf, cl))
    return {**pair, "old": v_ours, "base": v_base, "new": new, "settle": base_moved or new != v_ours,
            **({"hand": hand} if hand else {})}


def clash(path, pair: dict, base_ref: str, tip: str):
    """`(branch version, base version, new version)` when the branch moved this release's version and taking the base
    in renumbers it (`renumber`), and its files are ones the settle reads (UTF-8, LF) on all three sides: what `pr
    base-in` settles. Else None. Read-only, never raises on a file's content."""
    proc = _release_git(path, "merge-base", base_ref, tip)
    if proc.returncode != 0:
        return None
    mb = proc.stdout.decode("ascii", "replace").strip()
    try:
        got = plan(path, pair, mb, tip, base_ref)
    except ReleaseConflict:
        return None
    if got is None or got["base"] is None or got["new"] == got["old"]:
        return None
    try:
        for rev in (mb, tip, base_ref):
            for rel in (pair["version_file"], pair["changelog"]):
                show_settled(path, rev, rel)
    except ReleaseConflict:
        return None
    return got["old"], got["base"], got["new"]


def _roll_dir(pair: dict) -> str:
    folder = posixpath.dirname(pair["changelog"])
    return f"{folder}/changelog" if folder else "changelog"


def changelog_set(path, rev: str, pair: dict) -> list:
    """The pair's changelog and every `changelog/*.md` beside it at `rev` (older releases rolled out of it)."""
    roll_dir = _roll_dir(pair)
    proc = _release_git(path, "ls-tree", "--name-only", "-z", f"{rev}:{roll_dir}")
    names = [os.fsdecode(n) for n in proc.stdout.split(b"\0") if n] if proc.returncode == 0 else []
    return [pair["changelog"], *(f"{roll_dir}/{n}" for n in sorted(names) if n.endswith(".md"))]


def heading_count(path, rev: str, pair: dict, version: str) -> int:
    """How many `## <version>` entries the changelog set (`changelog_set`) holds at `rev`."""
    return sum(release_entries(show(path, rev, rel)).count(version) for rel in changelog_set(path, rev, pair))


# --- the archive: the landing's roll (module text) ----------------------------------------------------------------


def archive_top(path, rev: str, pair: dict):
    """N when the pair's `changelog/` folder at `rev` reads 01..N (wf_stamp.changelog_text's rule), else None."""
    proc = _release_git(path, "ls-tree", "-z", f"{rev}:{_roll_dir(pair)}")
    nums = []
    for rec in proc.stdout.split(b"\0") if proc.returncode == 0 else []:
        meta, _tab, name = rec.partition(b"\t")
        m = re.fullmatch(rb"([0-9]+)\.md", name)
        if m and meta.split()[1:2] == [b"blob"]:
            nums.append(int(m.group(1)))
    return len(nums) if nums and sorted(nums) == list(range(1, len(nums) + 1)) else None


def roll(path, rev: str, pair: dict):
    """The landing's roll of the pair's changelog at `rev` (module text): None when nothing moves; else `(files,
    moved)`, `files` {repo-relative path: bytes} (the changelog's kept head, the new archive file holding the rest) and
    `moved` the versions moved, newest first. NotWhole when the text that would move holds a fenced `## ` line or a link
    reference definition; ReleaseConflict when a release that would move is not one or is held more than once in the
    changelog set."""
    cl = pair["changelog"]
    data = blob(path, rev, cl)
    top = archive_top(path, rev, pair) if data is not None and len(data) > ROLL_ABOVE else None
    if top is None:
        return None
    why = unsettled_why(data)
    if why:
        raise ReleaseConflict(cl, f"{why} at {rev[:7]}: the landing moves releases only out of UTF-8 text with LF endings")
    lines = data.decode("utf-8").splitlines(True)
    blocks = _blocks(lines)
    first = next((k for k, (s, _e) in enumerate(blocks) if ENTRY_RE.match(lines[s])), None)
    if first is None or first + 1 >= len(blocks):
        return None  # no release, or only the newest: it always stays
    offsets, at = [], 0
    for ln in lines:  # each line's byte offset: the bytes moved are exactly the file's tail from a block's heading
        offsets.append(at)
        at += len(ln.encode("utf-8"))
    starts = [offsets[s] for s, _e in blocks]
    cut = max((k for k in range(first + 1, len(blocks)) if starts[k] <= ROLL_TO), default=first + 1)
    fenced, tail = _fenced(lines), range(blocks[cut][0], len(lines))
    why = next((f"`{lines[i].rstrip()[:80]}` sits in a fenced block" for i in tail if lines[i].startswith("## ")
                and i in fenced), None) or next((f"`{lines[i].rstrip()[:80]}` is a link reference definition"
                                                for i in tail if LINK_REF_RE.match(lines[i])), None)
    if why:
        raise NotWhole(cl, f"{why} at {rev[:7]}")
    moved = []
    for s, _e in blocks[cut:]:
        m = ROLL_HEAD_RE.match(lines[s])
        if not m:
            raise ReleaseConflict(cl, f"`{lines[s].rstrip()[:80]}` at {rev[:7]} is not a release heading (`## <semver>`): "
                                      f"the landing cuts only at a release heading, so nothing moved")
        moved.append(m.group(1))
    texts = [show(path, rev, rel) or "" for rel in changelog_set(path, rev, pair)]
    held = {}
    for ln in (ln for t in texts for ln in t.splitlines()):
        m = ROLL_HEAD_RE.match(ln)
        if m:
            held[m.group(1)] = held.get(m.group(1), 0) + 1
    twice = [v for v in moved if held.get(v) != 1]
    if twice:
        raise ReleaseConflict(cl, f"the changelog set holds `## {twice[0]}` {held.get(twice[0], 0)} times at {rev[:7]}: "
                                  f"the landing moves a release held once only, so nothing moved")
    return {cl: data[:starts[cut]], f"{_roll_dir(pair)}/{top + 1:02d}.md": data[starts[cut]:]}, moved


def roll_commit(path, merge: str, plans: list) -> tuple:
    """`(tip, notes)`: the roll (module text) of each plan's changelog at `merge`, in one commit on top of it (`merge`
    and [] when nothing moves); a note per moved set, `<new file> (<oldest> to <newest>, <n> releases)`. A changelog
    whose text to move holds a fenced `## ` line or a link reference definition (`roll`'s NotWhole) moves nothing and prints one `land:` line saying why.
    ReleaseConflict as `roll`; RuntimeError when git fails (nothing but loose objects was written)."""
    files, notes = {}, []
    for p in plans:
        try:
            got = roll(path, merge, p)
        except NotWhole as exc:
            print(f"land: {exc.file} keeps its oldest releases ({exc.why}): nothing moved and it lands "
                  f"as it is", flush=True)
            continue
        if got:
            files.update(got[0])
            new = next(r for r in got[0] if r != p["changelog"])
            notes.append(f"{new} ({got[1][-1]} to {got[1][0]}, {len(got[1])} releases)")
    if not files:
        return merge, []
    with tempfile.TemporaryDirectory(prefix="sikstack-roll-") as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index"), "LC_ALL": "C", "LANGUAGE": "C"}

        def git(*args, data=None) -> str:
            proc = _release_git(path, *args, env=env, data=data)
            if proc.returncode != 0:
                raise RuntimeError(f"git {args[0]}: {proc.stderr.decode('utf-8', 'replace').strip()}")
            return proc.stdout.decode("utf-8", "replace").strip()

        git("read-tree", merge)
        for rel, data in files.items():
            mode = git("ls-tree", merge, "--", rel).split(" ", 1)[0] or "100644"
            git("update-index", "--add", "--cacheinfo", f"{mode},{git('hash-object', '-w', '--stdin', data=data)},{rel}")
        message = f"chore(release): move the oldest releases to {'; '.join(notes)}\n"
        tip = git("commit-tree", git("write-tree"), "-p", merge, "-F", "-", data=message.encode("utf-8"))
    return tip, notes


# --- the resolution --------------------------------------------------------------------------------------------


def merge_file(ours: str, base: str, theirs: str):
    """`(text, clean)`: git's own three-way merge of three texts (`git merge-file -p`)."""
    with tempfile.TemporaryDirectory(prefix="sikstack-release-") as tmp:
        names = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            p = Path(tmp) / name
            p.write_bytes(text.encode("utf-8"))
            names.append(str(p))
        proc = subprocess.run(["git", "merge-file", "-p", "-L", "branch", "-L", "merge-base", "-L", "base", *names],
                              capture_output=True)
    return proc.stdout.decode("utf-8"), proc.returncode == 0


def _with_placeholder(text: str, rel: str) -> str:
    """The JSON text with its top-level `version` value swapped for PLACEHOLDER (the one occurrence that moves the
    parsed top-level key), every other byte as it was."""
    v = json_version(text)
    if v is None:
        raise ReleaseConflict(rel, "its top-level version is not a semver string on one side")
    for m in re.finditer(rf'("version"\s*:\s*)"{re.escape(v)}"', text):
        cand = text[:m.start()] + m.group(1) + f'"{PLACEHOLDER}"' + text[m.end():]
        try:
            if json.loads(cand).get("version") == PLACEHOLDER:
                return cand
        except ValueError:
            continue
    raise ReleaseConflict(rel, "its top-level version could not be found in the text")


def resolve_version_file(mb, ours: str, theirs: str, rel: str, new: str) -> str:
    merged, ok = merge_file(*(_with_placeholder(t, rel) if t is not None else "" for t in (ours, mb, theirs)))
    if not ok:
        raise ReleaseConflict(rel, "lines beside its version changed on both sides")
    out = merged.replace(PLACEHOLDER, new)
    if json_version(out) != new:
        raise ReleaseConflict(rel, "the merged file does not parse with the new version")
    return out


def resolve_changelog(mb, ours: str, theirs: str, rel: str, old: str, new: str) -> str:
    """The base's changelog with every other line of the branch's merged in by git, and the branch's own entries (the
    `## <semver>` headings the merge-base lacks) above the base's newest entry; the one at `old` renamed to `new` in
    its heading's version only (`## <old> — ` becomes `## <new> — `): a number in the entry's text, a dependency's
    version included, is its author's and stays byte-for-byte. A renamed release needs exactly one such entry."""
    lines = ours.splitlines(True)
    added = added_blocks(mb, lines)
    renamed = [b for b in added if ENTRY_RE.match(lines[b[0]]).group(1) == old]
    if new != old and (len(added) != 1 or len(renamed) != 1):
        raise ReleaseConflict(rel, f"the branch adds {len(added)} changelog entries, {len(renamed)} of them at {old}; "
                                   f"a renamed release needs exactly one")
    drop = {i for s, e in added for i in range(s, e)}
    rest = "".join(ln for i, ln in enumerate(lines) if i not in drop)
    merged, ok = merge_file(rest, mb or "", theirs)
    if not ok:
        raise ReleaseConflict(rel, "a conflict in its older entries (lines both sides changed)")
    block = []
    for s, e in added:
        part = lines[s:e]
        m = ENTRY_RE.match(part[0])
        if new != old and m.group(1) == old:
            part = [part[0][:m.start(1)] + new + part[0][m.end(1):]] + part[1:]
        if part and not part[-1].endswith("\n"):
            part[-1] += "\n"
        if part and part[-1].strip():
            part.append("\n")
        block += part
    out = merged.splitlines(True)
    at = next((i for i, ln in enumerate(out) if ENTRY_RE.match(ln)), None)
    if at is None:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        return "".join(out + (["\n"] if out and out[-1].strip() else []) + block)
    return "".join(out[:at] + block + out[at:])


def resolve(path, p: dict, mb: str, head: str, theirs: str) -> dict:
    """`{repo-relative path: text}` for the release's two files, settled. ReleaseConflict when they cannot be: one
    that is not UTF-8 with LF endings on any side (`show_settled`), or a real conflict."""
    vf, cl = p["version_file"], p["changelog"]
    sides = {(rev, rel): show_settled(path, rev, rel) for rel in (vf, cl) for rev in (mb, head, theirs)}
    files = {vf: resolve_version_file(sides[mb, vf], sides[head, vf], sides[theirs, vf], vf, p["new"])}
    ours_cl, theirs_cl = sides[head, cl], sides[theirs, cl]
    if ours_cl is not None and theirs_cl is not None:
        files[cl] = resolve_changelog(sides[mb, cl], ours_cl, theirs_cl, cl, p["old"], p["new"])
    elif ours_cl is not None:
        files[cl] = ours_cl
    return files
