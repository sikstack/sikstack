# A phase in its own worktree

**Every phase runs in its own worktree by default.** It stays on this checkout only on the operator's word for it (`here`, `no worktree`), or when it already started here.

**Start**, while the phase is `planned`, before its first `slice start`: `sikstack worktree start <P>` (nested: `--host-branch <name>`, multi-repo also `--repo <name>=<branch>`, from `intent.md`'s `Branches:` line, else proposed from `repo convention` and taken; `git fetch` first when the custom says so), explicit worktree paths (`cd <wt> && ...` / `git -C <wt>`) or a fresh Antigravity session in `<wt>` into the printed path (nested: the host worktree), re-run `next` there and run the whole loop in that session. A stamped phase is entered without starting again. `worktree teardown <P> --lost` runs only on the operator's word.

**Integrate after a `pass`** by `../../pr/reference/close.md`.

**When the merge cannot run**, leave the branch `done` and unmerged and say so.

**Retire**: `sikstack phase archive <P>`, never by hand; inside the set, return to the main checkout path after. A close or retire line saying return to the main checkout path: if that is a no-op (you `cd`'d in), `cd` to the path it prints and go on from there.
