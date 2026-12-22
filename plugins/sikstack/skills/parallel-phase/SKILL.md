---
name: parallel-phase
description: "Run a phase in its own git worktree, the default for every phase: start it, add a repo, see every stream; it integrates back by the pr skill's close."
allowed-tools: Bash(sikstack:*), Read, Edit, Write, Glob, Grep, Bash
user-invocable: false
---

# parallel-phase

**Every phase runs on its own branch in its own git worktree by default**, driven from the session that started it, while the default stream keeps `main` free for another phase. Start it without asking. It stays on the current checkout only on the operator's word for that phase (`here`, `on this checkout`, `no worktree`), or when it was already started there.

## Start

While the phase is `planned`, before its first `slice start`, from the default stream (one already stamped with `worktree start` is entered at step 3):

1. **Name the branches** (nested; a multi-repo host, one per repo): `intent.md`'s `Branches:` line; with none, propose names from `repo convention [--repo <name>]`, no phase or slice IDs, and take them as recommended. `git fetch` first when the custom says fresh main: the engine never fetches.
2. **`sikstack worktree start <P>`**; nested adds `--host-branch <name>`, and a multi-repo host also `--repo <name>=<branch>` for each repo the phase changes; a branch with a recorded `base:` starts there by `--host-base <base>` or `--repo-base <name>=<base>`. A repo needed later is added from inside the set with `worktree add-repo`, never a second `worktree start`.
3. **`EnterWorktree`** with the printed path (nested: the host worktree), re-run `next` there, and run the whole loop in that session.

## Work

- Skills, agents and settings read through from the main checkout: never create `<host-wt>/.claude/`.
- **A worktree isolates files only:** containers, ports, databases and caches stay shared, so coordinate them.
- Do not merge or rebase against `main` mid-phase unless asked.
- Generated files are **regenerated, not merged**; in `phase.md` only the `## Slices` block is (take a side, `check`), and every other section and `topics/*.md` merge by hand, entry by entry.

## Integrate

After a `pass`, by the close alone: `${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md`. Never merge two phases into one quiet point at once. When the merge cannot run, leave the branch `done` and unmerged and say so.

## Retire

`sikstack phase archive <P>`, never by hand; `phase restore <P>` brings an archived phase back, on the default stream. A close or retire line saying `ExitWorktree`: if that is a no-op (you `cd`'d in), `cd` to the path it prints and go on from there. `worktree teardown <P> --lost`, which frees a lost checkout's lease, runs only on the operator's word.
