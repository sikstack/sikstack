"""The section heuristic: which segment reads as a heading.

The claim carries each segment's text and nothing about its block kind, so the runner
infers a heading from the text alone and puts the longer pause before it. Sentence
splitting is the voice's own: Libra-TTS reads a whole segment in one call.
"""
from __future__ import annotations

import re

_TERMINAL = re.compile(r"[.?!。…:;,\"'”’」』)\]]$")


def looks_like_heading(text: str) -> bool:
    """A short line with no closing punctuation reads as a heading (a title or a section
    heading), and the pause before it is the longer one."""
    text = text.strip()
    return 0 < len(text) <= 80 and len(text.split()) <= 12 and not _TERMINAL.search(text)
