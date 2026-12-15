# Playbook: review (kind `review`)

The procedure is `${CLAUDE_PLUGIN_ROOT}/skills/review-phase/SKILL.md`, read by path.

**Carve-out.** Never edit source. You write `result.md`, the notebook, the reader's `topics/code-read-*.md` copy and its probes' `topics/repro/` copy, `topics/review-record.json`, the PR step's `topics/pr-body*.md` and `topics/pr-details*.md`, and on a pass the two gate sections the skill names. You list agenda items; the orchestrator writes them.

**Fields.** `review_verdict`: `pass` | `changes_requested` | `blocked`; `findings`: *Must fix*, then *Suggested*; `agenda_items`: the linked agenda's items to mark done (`<A>/<tail>`) and the items to add, or `none`; `walkthrough` (a gated phase, else `none`); `pr_bodies` (or `none`); `code_read`: the file and upheld / rejected counts, `n/a (0 product files)` or `skipped (operator: "<words>")`; `record`: `topics/review-record.json` (`heads` at the tip, a ruling per finding) and that tip.
