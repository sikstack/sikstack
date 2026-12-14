---
name: parallel-phase
description: "Run a phase in its own git worktree, the default for every phase: start it, add a repo, see every stream; it integrates back by the pr skill's close."
allowed-tools: Bash(sikstack:*), Read, Edit, Write, Glob, Grep, Bash
user-invocable: false
---

# parallel-phase

A phase can run on its own branch in its own git worktree, driven from the session that started it, while the default stream keeps `main` free for another phase. The unit is the **phase**; slices inside it run one at a time, or together as `do-whole-phase`'s wave in the phase's own checkout.

## When — every phase, by default

A phase starts in its own worktree at its first run, before its first `slice start`, without asking. It stays on the current checkout only:

- on the operator's word for that phase (`here`, `on this checkout`, `no worktree`);
- when it was already started on the current checkout.

A phase the operator stamped with `worktree start <P>` by hand is entered without starting again. `worktree teardown <P> --lost`, which frees a lost checkout's lease, runs only on the operator's word.

## Start

Run `sikstack worktree start <P>` from the default stream, before the phase's first `slice start`; then `EnterWorktree` with the printed path (nested: the host worktree), re-run `next` there, and work there.

**Nested:** the host branch is the `Branches:` line `create-phase` confirmed; with none, propose a name from `repo convention` with no phase or slice IDs and take it as recommended; it is the phase's PR branch. `git fetch` first when the custom says fresh main (the engine never fetches). Then `worktree start <P> --host-branch <name> [--host-base <ref>]`.

**A multi-repo host** starts a set: per repo, the `Branches:` line's name, else one proposed from `repo convention --repo <name>` (no IDs) and taken as recommended; fetch first if the custom says so; then `worktree start <P> --host-branch <name> --repo <name>=<branch> ...`. A repo needed later is added from inside the set with `worktree add-repo`, never a second `worktree start`.

## Work

Skills, agents and settings read through from the main checkout: never create `<host-wt>/.claude/`. **A worktree isolates files only:** containers, ports, databases and caches stay shared, so coordinate them. Do not merge or rebase against `main` mid-phase unless asked. Product commits go to each repo's branch in its convention (`git -C <repo> …` from the host worktree), never to the host folder; workflow commits `git -C .sikstack …`. Generated files are **regenerated, not merged**; in `phase.md` only the `## Slices` block is (take a side, `check`), and every other section and `topics/*.md` merge by hand, entry by entry.

**Retire** one (dropped, or done with its set up): `phase archive <P>`; run inside the set, `ExitWorktree` after (a no-op if you `cd`'d in: then `cd` to the path its last line prints). `phase restore <P>` brings an archived phase back, on the default stream.

## Integrate

By the close alone: `${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md`. The review runs on the branch as `review-phase` says, and an open `worktree gate` means the operator accepted the work. A reopened phase: `${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/reopen.md`. Never merge two phases into one quiet point at once.
