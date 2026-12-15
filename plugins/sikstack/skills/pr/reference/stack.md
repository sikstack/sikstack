# Carved branches and stacks

## Carved branches

A repo with a `pr components` record runs the phase on one working branch. Before the review dispatch that writes the bodies, the orchestrator runs `sikstack pr carve <P> [--repo <name>] [--stack <upper>=<lower>]...` with each stack the plan or the `Branches:` line declares ("web on api" is `--stack web=api`). It writes and records one branch per component the commits touched, rebuilt by path from the working branch, which must hold its base; the checkout never moves, and the review reads the working branch. A commit crossing components splits by path.

- **The carve runs before the drafts open.** Until then, fixes and the base go on the working branch (`pr base-in` takes the base there), then `pr carve` again: it rebuilds every carved branch from scratch on the base's tip. A commit made on a carved branch stops it, naming the commit.
- **Their drafts open after the pass** (`close.md`): the guard holds a carved tip's push until then. Read their CI before `close`.
- **Nothing carves after that push**. Once a carved branch has a PR, `pr carve` refuses, and fixes, `pr base-in` and `phase reopen` (`--branch` the component's) go on the carved branches. It reads no remote state: run anyway, it rebuilds local branches only, and a plain `git push` of one rebuilt off its pushed tip is refused non-fast-forward, the remote untouched.
- **Each carved branch alone is built only by its PR's CI:** the carve runs no repo tests.
- An upper branch's body opens with the series line its `series=` line names (`body.md`).

## A phase stacked on an open PR

A phase that depends on another phase's open PR branches from it: `pr branch <P> --name <b> --base <lower branch>` (a branch name; `create-phase` proposes it), and its body opens with `> merges after #<n>`. **Its close waits:** accepting it while the base is unmerged defers its close until the lower PR merges and the steps `next` prints ran.

Before each review, `pr base-in` takes the base in where its branch is checked out, else in a temporary worktree it removes (`do-whole-phase`'s `reference/review.md`): the base is the lower branch, pushed with its PR, so its newest commits come in.

When the lower PR moves, `next` prints `pr_stack=… -- <steps>`. The orchestrator runs them as printed: they add a temporary `git worktree add`, which the guard denies an executor, and remove it. **A merge conflict stops** for the operator (`--stop-kind decision`); never a rebase to dodge it.

A stack lands bottom-up (`close.md`). A dependent PR is retargeted before its lower branch is deleted; the close deletes a merged head branch only when no open PR targets it.
