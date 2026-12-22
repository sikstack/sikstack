# Playbook: investigation (kind `research`)

**How it usually goes.**
- Findings only: **write no product code.** What you learned is the deliverable; a code change the findings need is the next slice's.
- Answer by a run (read the code, probe the engine, run an experiment), never by argument. Search the web when the plan says to, citing each external contract with its URL and the date you read it.
- Put the findings **where the next slice reads them**; a finding left only in `result.md` or in your context is lost.
- `result.md` is the log: what you tried, the dead ends, the commands and their output. It points at the notebook by path instead of restating it.

**What done proves.** Every question the plan asks is answered by a run or a cited source, or named as still open and why.

A `DECOMP2` usually follows to re-cut the remaining work: write for it, and when the findings change nothing about the breakdown, say that plainly (no re-cut needed).
