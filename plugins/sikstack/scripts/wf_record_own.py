"""R0's identity of a phase's own diff (`wf_record_git.own_diff_at` calls it): whether the diff `base_a..head_a` (at the
recorded head) and `base_b..head_b` (at the tip) are the same change, read-only and at read time (nothing is stored).

Two parts, both equal for the same change:

- every file but the release files: `git diff --binary <base> <head> | git patch-id --verbatim`, default context, so a
  main change inside a phase hunk's context lines is a change (0.56.0's rule);
- each release pair `wf_release.detect` finds at the tip (its version file and changelog), in memory (difflib):
  - the release's move: none; the bump level (major, minor, patch) when it is masked; else the two versions
    themselves. Masked only when both sides make a step the landing renumbers (both versions semver, no
    pre-release, the changelog adding one entry, at the new version) and the tip's new version is the one
    `wf_release.renumber` picks from the reviewed side's step over the tip's base version: the number base-in picks
    at the same level, never another number at that level, a level changed or a bump added or removed;
  - the version file's changed lines with three lines of context and no line numbers, its top-level `version` masked;
  - the changelog's own entries (each `## ` section whose heading the base lacks, as `wf_release.added_blocks` reads
    them) whole, the heading's version masked when the move is, each with its place (the base's sections above it,
    the lines since the last one); and the rest of the changelog's changed lines, with context.

So a base-in that renumbers the release, or puts main's new entry right below the phase's, keeps the identity; a
hand renumber, a level, a word of the entry's text, another key, or a line moved elsewhere does not.

None (never equal) when the own diff is empty, a rev is not a hex sha (never handed to git) or any read fails: R0 fails
closed. Imports stdlib and wf_release only: the guard hook reaches this through wf_record_git. Writes nothing."""
from __future__ import annotations

import difflib
import re
import subprocess

import wf_release

SHA_HEX_RE = re.compile(r"[0-9a-f]{4,64}")
MASK = wf_release.PLACEHOLDER
LEVELS = ("major", "minor", "patch")


def _own_toplevel(cwd):
    proc = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=str(cwd), capture_output=True, timeout=120)
    out = proc.stdout.decode("utf-8", "surrogateescape").strip() if proc.returncode == 0 else ""
    return out or None


def _other_patch_id(top, base: str, head: str, excluded: list):
    """The patch-id of the diff outside the release files: '' when that diff is empty, None on a git error."""
    spec = ["."] + [f":(exclude,literal){rel}" for rel in excluded]
    diff = subprocess.run(["git", "diff", "--binary", "--no-color", "--no-ext-diff", "--no-textconv", base, head, "--", *spec],
                          cwd=str(top), capture_output=True, timeout=120)
    if diff.returncode != 0:
        return None
    if not diff.stdout:
        return ""
    pid = subprocess.run(["git", "patch-id", "--verbatim"], cwd=str(top), input=diff.stdout, capture_output=True, timeout=120)
    parts = pid.stdout.split()
    return parts[0].decode("ascii", "replace") if pid.returncode == 0 and parts else None


def _release_text(top, rev: str, rel: str):
    """(present, text): `rel` at `rev`; ValueError when present and not UTF-8 (the caller fails closed)."""
    data = wf_release.blob(top, rev, rel)
    return (False, "") if data is None else (True, data.decode("utf-8"))


def _own_mask_version_file(text: str, rel: str) -> str:
    try:
        return wf_release._with_placeholder(text, rel)
    except wf_release.ReleaseConflict:  # no semver top-level version on this side: nothing to mask
        return text


def _own_level(v_old, v_new, old_cl: str, new_cl: str):
    """One side's bump level when its release move is a step the landing renumbers (module text), else None."""
    if (v_old and v_new and v_old != v_new and not (wf_release._pre(v_old) or wf_release._pre(v_new))
            and wf_release.semver_gt(v_new, v_old) and wf_release.added_entries(old_cl, new_cl) == [v_new]):
        (a0, a1, _), (b0, b1, _) = wf_release._core(v_old), wf_release._core(v_new)
        return "major" if b0 > a0 else "minor" if b1 > a1 else "patch"
    return None


def _own_masked(a: tuple, b: tuple) -> bool:
    """Whether one release pair's number is masked (module text): both sides' moves are steps at the same level and
    the tip's (`b`) new version is what `wf_release.renumber` picks from the reviewed side's (`a`) step over the tip's
    base version. `a`, `b`: (old version, new version, level)."""
    (a_old, a_new, a_level), (b_old, b_new, b_level) = a, b
    if a_level is None or a_level != b_level:
        return False
    try:
        return b_new == wf_release.renumber(a_old, a_new, b_old, "")
    except wf_release.ReleaseConflict:
        return False


def _own_changed_lines(a: str, b: str) -> tuple:
    """The changes from `a` to `b` as unified-diff lines with three lines of context and no line numbers (each hunk
    opens with a bare `@@`; endings kept, so a lost final newline counts)."""
    if a == b:
        return ()
    la, lb = a.splitlines(True), b.splitlines(True)
    out = []
    for group in difflib.SequenceMatcher(None, la, lb, autojunk=False).get_grouped_opcodes(3):
        out.append("@@")
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                out += [" " + ln for ln in la[i1:i2]]
            else:
                out += ["-" + ln for ln in la[i1:i2]] + ["+" + ln for ln in lb[j1:j2]]
    return tuple(out)


def _own_changelog(old: str, new: str, version) -> tuple:
    """(the own entries with their places, the rest's changed lines): module text; `version` is the heading's to mask."""
    lines = new.splitlines(True)
    added = wf_release.added_blocks(old, lines)
    drop = {i for s, e in added for i in range(s, e)}
    entries = []
    for s, e in added:
        before = [lines[i] for i in range(s) if i not in drop]
        heads = [k for k, ln in enumerate(before) if ln.startswith("## ")]
        block = list(lines[s:e])
        m = wf_release.ENTRY_RE.match(block[0])
        if version and m and m.group(1) == version:
            block[0] = block[0][:m.start(1)] + MASK + block[0][m.end(1):]
        entries.append((len(heads), len(before) - (heads[-1] if heads else 0), tuple(block)))
    rest = "".join(ln for i, ln in enumerate(lines) if i not in drop)
    return tuple(entries), _own_changed_lines(old, rest)


def _own_reads(top, base: str, head: str, pairs: list):
    """The own diff `base..head` read: (other files' patch-id, per release pair its texts on both sides and its
    (old version, new version, level)), or None when a git read failed."""
    rels = [rel for p in pairs for rel in (p["version_file"], p["changelog"])]
    other = _other_patch_id(top, base, head, rels)
    if other is None:
        return None
    reads = []
    for p in pairs:
        vf, cl = p["version_file"], p["changelog"]
        v = _release_text(top, base, vf), _release_text(top, head, vf)
        c = _release_text(top, base, cl), _release_text(top, head, cl)
        v_old, v_new = (wf_release.json_version(t) if t else None for t in (v[0][1], v[1][1]))
        reads.append((v, c, (v_old, v_new, _own_level(v_old, v_new, c[0][1], c[1][1]))))
    return other, reads


def own_identity(pairs: list, reads: tuple, masks: list):
    """One side's own diff (`_own_reads`) as (other files' patch-id, release parts), each pair's number masked when
    `masks` says so (`_own_masked`); None when the own diff is empty."""
    other, per_pair = reads
    parts = []
    for p, (v, c, (v_old, v_new, level)), masked in zip(pairs, per_pair, masks):
        vf, cl = p["version_file"], p["changelog"]
        ((had_v, old_v), (has_v, new_v)), ((had_c, old_c), (has_c, new_c)) = v, c
        move = ("none",) if v_old == v_new else (level,) if masked else ("exact", v_old, v_new)
        vf_lines = _own_changed_lines(_own_mask_version_file(old_v, vf), _own_mask_version_file(new_v, vf))
        if move != ("none",) or vf_lines or had_v != has_v:
            parts.append((vf, had_v, has_v, move, vf_lines))
        cl_id = _own_changelog(old_c, new_c, v_new if move[0] in LEVELS else None)
        if cl_id != ((), ()) or had_c != has_c:
            parts.append((cl, had_c, has_c, cl_id))
    if not other and not parts:
        return None
    return other, tuple(parts)


def same_own_diff(cwd, base_a: str, head_a: str, base_b: str, head_b: str) -> bool:
    """True when `base_a..head_a` (a: the reviewed head) and `base_b..head_b` (b: the tip, whose release pairs are
    read) are the same own diff (module text). False on an empty diff, a non-hex rev or any failure: R0 fails closed."""
    if not all(isinstance(x, str) and SHA_HEX_RE.fullmatch(x) for x in (base_a, head_a, base_b, head_b)):
        return False
    try:
        top = _own_toplevel(cwd)
        if top is None:
            return False
        pairs = wf_release.detect(top, head_b)
        a, b = _own_reads(top, base_a, head_a, pairs), _own_reads(top, base_b, head_b, pairs)
        if a is None or b is None:
            return False
        masks = [_own_masked(ra[2], rb[2]) for ra, rb in zip(a[1], b[1])]
        mine = own_identity(pairs, a, masks)
        return mine is not None and mine == own_identity(pairs, b, masks)
    except Exception:  # noqa: BLE001 - any failure (git, a non-UTF-8 release file, a timeout) fails closed
        return False
