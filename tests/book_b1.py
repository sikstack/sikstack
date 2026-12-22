"""B1: a synthetic two-chapter native book whose first chapter links 51 times into the second.

Chapter A (``a``) holds one bare ``chapter:<book>/b`` link and 50 section links
(``chapter:<book>/b#part-N``): parts 1 to 43 in a list, parts 44 to 50 in a table.
Chapter B (``b``) holds the 50 sections, every fifth one a ``####`` heading, the rest ``##``.
The reader's link resolution and the save's forward-link warnings are tested on it.
"""
from __future__ import annotations

PARTS = 50
TABLE_FROM = 44


def chapter_a(book: str = "demo-book") -> str:
    lines = [
        "Links to the next chapter.",
        "",
        "## Prose links {#prose}",
        "",
        f"See [the next chapter](chapter:{book}/b).",
        "",
    ]
    lines += [f"- [part {n}](chapter:{book}/b#part-{n})" for n in range(1, TABLE_FROM)]
    lines += ["", "## Table links {#table}", "", "| Part | Link |", "|---|---|"]
    lines += [
        f"| {n} | [part {n}](chapter:{book}/b#part-{n}) |" for n in range(TABLE_FROM, PARTS + 1)
    ]
    return "\n".join(lines) + "\n"


def chapter_b() -> str:
    lines = ["Second chapter body.", ""]
    for n in range(1, PARTS + 1):
        hashes = "####" if n % 5 == 0 else "##"
        lines += [f"{hashes} Part {n} {{#part-{n}}}", "", f"Text of part {n}.", ""]
    return "\n".join(lines)


if __name__ == "__main__":  # write both chapters to a folder, for a stack run
    import sys
    from pathlib import Path

    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    (out / "a.md").write_text(chapter_a(*(sys.argv[2:3] or [])), encoding="utf-8")
    (out / "b.md").write_text(chapter_b(), encoding="utf-8")
