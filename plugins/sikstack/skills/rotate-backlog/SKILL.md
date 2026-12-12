---
name: rotate-backlog
description: "Archive every done phase, after syncing the open PRs; a phase with an open PR stays active and is reported. It creates and runs no phase. The word archive-only keeps the plain archive-and-report sweep."
argument-hint: "[archive-only]"
allowed-tools: Bash(sikstack:*), Read, Glob, Grep, Bash
disable-model-invocation: true
---

# rotate-backlog

Archives the done phases and reports the rest. Archiving is whole-phase only and never `--force` on the operator's behalf.

**First, sync the open PRs (both paths).** For each phase on a `pr_open=` line of `next`, `sikstack pr sync <P>` (read-only on GitHub; it updates that phase's `pr` record; a phase leased elsewhere: printed only). A failure writes nothing: relay its line, the phase stays held. Commit the changed `phase.json` files, naming each path.

1. **`archive-only`:** `sikstack phase rotate --archive-only`, relay its report, STOP.
2. **Otherwise** `sikstack phase rotate`, and relay its report (refused on a parallel stream: run it from the main checkout). Open-PR phases too, only on the operator's ask: add `--include-open-prs` (either path).
3. **Commit** what the run wrote, naming its paths (`git add -- <paths>`, `git commit -- <paths>`, never `git add -A`, never a parked phase's folder): `chore(works): archive <ids> with phase rotate`.
4. **Report** what was archived, every phase still active and why (not done, `pr_open=`), each with the engine line that says so.
