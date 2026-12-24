---
name: rotate-backlog
description: "Archive every done phase, after syncing the open PRs; a phase with an open PR stays active and is reported. It creates and runs no phase. The word archive-only keeps the plain archive-and-report sweep."
argument-hint: "[archive-only]"
allowed-tools: Bash(sikstack:*), Read, Glob, Grep, Bash
disable-model-invocation: true
---

# rotate-backlog

Archiving is whole-phase only and never `--force` on the operator's behalf; a phase they ask to end as it stands goes by `pr`'s `reference/close.md`.

1. **Sync the open PRs.** For each phase on a `pr_open=` line of `next`, `sikstack pr sync <P>` (read-only on GitHub; it updates that phase's `pr` record). A failure writes nothing: relay its line, the phase stays held. Commit the changed `phase.json` files, naming each path.
2. **Archive:** `sikstack phase rotate` (with the word `archive-only`: `--archive-only`), and relay its report. Open-PR phases too, only on the operator's ask: add `--include-open-prs`.
3. **Commit** what the run wrote, naming its paths (`git add -- <paths>`, `git commit -- <paths>`, never a parked phase's folder): `chore(works): archive <ids> with phase rotate`.
4. **Report** what was archived, every phase still active and why (not done, `pr_open=`), each with the engine line that says so.
