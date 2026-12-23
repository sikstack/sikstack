# A phase stacked on an open PR

A phase that depends on another phase's open PR branches from it: `pr branch <P> --name <b> --base <lower branch>` (a branch name; `create-phase` proposes it), and its body opens with `> merges after #<n>`. **Its close waits**, accepted or not: run no `close <P>` until the lower PR merged and the steps `next` prints ran.

The base is the lower branch, pushed with its PR, so the review's `pr base-in` brings its newest commits in.

When the lower PR moves, `next` prints `pr_stack=… -- <steps>`. The orchestrator runs them as printed, the push in a call of its own (the guard reads the commit it sends), never an executor (they add and remove a temporary worktree). **A merge conflict stops** for the operator (`--stop-kind decision`); never a rebase to dodge it.

A stack lands bottom-up (`close.md`). A dependent PR is retargeted before its lower branch is deleted.
