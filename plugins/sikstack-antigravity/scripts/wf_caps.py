"""The size caps, one table: every size cap sikstack holds comes from a limit Claude Code documents.

Per kind: `hard` is Claude Code's documented limit (its `source` URL, read on READ_ON); `soft` is half of it, where a
cut lands; `near` is 80% of it, the line that asks for a split or a cut to the soft cap. A file that nears its hard
cap is split, or cut down to the soft cap, never trimmed to sit just under the hard cap. Soft and near are derived
here, never typed elsewhere: every reader imports them.

- read: any file an agent reads. Read returns at most 25,000 tokens per call; held in bytes as 61,440 B (about 2.6
  bytes per token measured over Markdown and Python; dense shell or CSS runs nearer 2.0, so the near line, 49,152 B,
  stays inside the real limit for every kind measured).
- skill_body: a `SKILL.md` body, in lines ("Keep SKILL.md under 500 lines").
- claude_md: a `CLAUDE.md` or rules file, in lines ("target under 200 lines per CLAUDE.md file").
- description: a skill's or agent's `description` plus `when_to_use`, in characters (cut at 1,536 in the listing).
- hook_output: a hook's output, in characters (shown up to 10,000, else a file path and a preview).

Readers: tests/text_budget.py (the plugin's own files: above hard fails, above near warns), wf_release (the
changelog roll: above near, down to soft), wf_model (the notebook budget: the read kind's near line), the
session-start hook (the card: the hook kind's soft cap; the hook's whole output: its hard cap)."""
from __future__ import annotations

from typing import NamedTuple

READ_ON = "2026-12-15"
DOCS = "https://code.claude.com/docs/en/"


class Cap(NamedTuple):
    kind: str
    unit: str  # "B" (bytes), "lines" or "characters"
    hard: int
    source: str

    @property
    def soft(self) -> int:
        return self.hard // 2

    @property
    def near(self) -> int:
        return self.hard * 4 // 5


READ = Cap("read", "B", 61_440, DOCS + "tools-reference")
SKILL_BODY = Cap("skill_body", "lines", 500, DOCS + "skills")
CLAUDE_MD = Cap("claude_md", "lines", 200, DOCS + "memory")
DESCRIPTION = Cap("description", "characters", 1_536, DOCS + "skills")
HOOK_OUTPUT = Cap("hook_output", "characters", 10_000, DOCS + "hooks")
CAPS = (READ, SKILL_BODY, CLAUDE_MD, DESCRIPTION, HOOK_OUTPUT)


if __name__ == "__main__":
    for c in CAPS:
        print(f"{c.kind}: hard {c.hard} {c.unit}, near {c.near}, soft {c.soft} ({c.source}, read {READ_ON})")
