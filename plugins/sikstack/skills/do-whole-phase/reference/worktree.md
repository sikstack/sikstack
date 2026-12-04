# A phase in its own worktree

**Only the operator's word starts a worktree.**

**Start.** On the operator's word (`worktree`, `in a worktree`, `in parallel`, `on its own branch`) and with the phase still `planned`: `sikstack worktree start <P>` (nested: `--host-branch <name>`, the name proposed from `repo convention` and confirmed), `EnterWorktree` into the printed path (nested: the host worktree), re-run `next` there and run the whole loop in that session. The same when the operator ran `worktree start` themselves. `worktree teardown <P> --lost` runs only on the operator's word.

**Integrate after a `pass`** by `${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md`.

**When the merge cannot run**, leave the branch `done` and unmerged and say so.
