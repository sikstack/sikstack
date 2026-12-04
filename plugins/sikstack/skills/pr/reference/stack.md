# A phase stacked on an open PR

A phase that depends on another phase's open PR branches from it: `pr branch <P> --name <b> --base <lower branch>` (a branch name; `create-phase` proposes it), and its body opens with `> merges after #<n>`. **Its close waits:** accepting it while the base is unmerged defers its close until the lower PR merges and the steps `next` prints ran.

When the lower PR moves, `next` prints `pr_stack=… -- <steps>`: run them in the checkout holding the branch. **A merge conflict stops** for the operator (`--stop-kind decision`); never a rebase to dodge it.

A dependent PR is retargeted before its lower branch is deleted; the close deletes a merged head branch only when no open PR targets it (`close.md`).
