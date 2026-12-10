# A phase stacked on an open PR

A phase that depends on another phase's open PR branches from it: `pr branch <P> --name <b> --base <lower branch>` (a branch name; `create-phase` proposes it), and its body opens with `> merges after #<n>`. **Its close waits:** accepting it while the base is unmerged defers its close until the lower PR merges and the steps `next` prints ran.

Before each review, `pr base-in` runs where its branch is checked out, and only there (`do-whole-phase`'s `reference/review.md`): the base is the lower branch, pushed with its PR, so its newest commits come in. A branch not checked out is reviewed and pushed as it is.

When the lower PR moves, `next` prints `pr_stack=… -- <steps>`: run them in the checkout holding the branch. **A merge conflict stops** for the operator (`--stop-kind decision`); never a rebase to dodge it.

A dependent PR is retargeted before its lower branch is deleted; the close deletes a merged head branch only when no open PR targets it (`close.md`).
