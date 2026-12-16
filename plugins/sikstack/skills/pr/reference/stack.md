# Carved branches and stacks

## Carved branches

A repo with a `pr components` record runs the phase on one working branch. Before the review dispatch that writes the bodies, the orchestrator runs `sikstack pr carve <P> [--repo <name>] [--stack <upper>=<lower>]...` with each stack the plan or the `Branches:` line declares ("web on api" is `--stack web=api`). It writes and records one branch per component the commits touched, rebuilt by path from the working branch, which must hold its base; the checkout never moves, and the review reads the working branch. A commit crossing components splits by path.

- **The carve runs before the branches open.** Until then, fixes and the base go on the working branch (`pr base-in` takes the base there), then `pr carve` again: it rebuilds every carved branch from scratch on the base's tip. A commit made on a carved branch stops it, naming the commit.
- **They are previewed with the rest and open on the word**, bottom-up (`close.md`), each from its own body; the guard reads a carved tip as its working head. `close` reads their CI.
- **Nothing carves after that push**. Once a carved branch has a PR, `pr carve` refuses, and fixes, `pr base-in` and `phase reopen` (`--branch` the component's) go on the carved branches. It reads no remote state: run anyway, it rebuilds local branches only; a plain `git push` of one rebuilt off its pushed tip is refused non-fast-forward.
- **Each carved branch alone is built only by its PR's CI:** the carve runs no repo tests.
- An upper branch's body opens with the series line its `series=` line names (`body.md`).

### A strict record: one component per PR

A team that allows one component per PR has its record marked on the operator's word (`pr components --record --strict`). Paths inside one component that every component's change carries (each service's migrations, a generated schema in one service's folder) are named shared on the same word (`--shared <path>[,<path>...]`; `recorded_shared=` shows them): they count for no component and go with the branch the commit's scope names, else the lowest. Then `pr check` fails a branch touching two or more (`component_fail=`), and `pr carve` stops on every commit touching two or more after shared routing (its `crossing=` lines), writing nothing. **Rewrite a crossing commit** on the working branch while it is unpushed, with no merge after the first crossing commit, by this script: write it to a file (the Write tool) and run it with one plain `bash <file>`, never line by line (it holds its own state). Fill in the repo's checkout, `X` (the first crossing commit) and one `case` arm per crossing commit: one `part` per component its `crossing=` line lists after the last ` -- `, in that order, with that component's files as the line quotes them (shared files and deletions included) and the subject with that component as the scope (`<type>(<component>): <summary>`).

```bash
set -euo pipefail
part() { # <commit> <subject> <files>...
  git restore --source="$1" --staged --worktree -- "${@:3}"
  git commit -q -C "$1"
  { printf '%s\n\n' "$2"; git log -1 --format=%b "$1"; } | git commit -q --amend --cleanup=whitespace -F -
}
rewrite() {
  cd <the repo's checkout>
  X=<the first crossing commit>
  repo=$(pwd) old=$(git rev-parse HEAD) t=$(mktemp -d "${TMPDIR:-/tmp}/sikstack-split-XXXXXX")
  echo "old tip: $old, scratch checkout: $t (after any non-zero exit: git -C $repo worktree remove --force $t)"
  git worktree add -q --detach "$t" "$X^"
  cd "$t"
  for C in $(git rev-list --reverse "$X^..$old"); do
    case $C in
      # <sha>*) part "$C" '<subject 1>' <files 1>; part "$C" '<subject 2>' <files 2> ;;
      *) git cherry-pick --cleanup=verbatim "$C" >/dev/null ;;
    esac
  done
  git diff --quiet "$old" HEAD # the tree must be byte-identical
  new=$(git rev-parse HEAD)
  cd "$repo"
  git worktree remove "$t"
  git reset -q --soft "$new" # the same tree: only the branch moves
}
rewrite # the only call: a file that does not parse runs nothing
```

Each part takes its own subject and keeps the author, the trailers (`Signed-off-by:`, `Co-Authored-By:`) and the body as git's whitespace cleanup leaves it, `#` lines included. A `'` in a subject is written `'\''`. A file that does not parse runs nothing (a syntax error, a non-zero exit). The script prints the old tip and its scratch checkout (a temp folder, in `${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/scratch.md`'s form) first, works only there, then moves the branch to a tip with the same tree: no file or index entry in the checkout changes, ignored files included. Exit 0: run `pr carve` again. Any non-zero exit: the checkout and its branch were never touched; run the printed `git worktree remove --force <tmp>` and report the branch unchanged, with the script's output. A hook that needs the checkout's installed dependencies fails in the scratch checkout, a safe stop: then `--split` on the operator's word.

A pushed branch, a merge in the range, a path holding ` | ` or ` -- ` (which the `crossing=` line cannot carry) or anything else: `--split` on the operator's word. That word covers the phase's later re-carves (after a `pr base-in`) of the same crossing commits; a new crossing commit needs it again.

## A phase stacked on an open PR

A phase that depends on another phase's open PR branches from it: `pr branch <P> --name <b> --base <lower branch>` (a branch name; `create-phase` proposes it), and its body opens with `> merges after #<n>`. **Its close waits**, accepted or not, until the lower PR merges and the steps `next` prints ran.

Before each review, `pr base-in` takes the base in where its branch is checked out, else in a temporary worktree it removes (`do-whole-phase`'s `reference/review.md`): the base is the lower branch, pushed with its PR, so its newest commits come in.

When the lower PR moves, `next` prints `pr_stack=… -- <steps>`. The orchestrator runs them as printed: they add a temporary `git worktree add`, which the guard denies an executor, and remove it. **A merge conflict stops** for the operator (`--stop-kind decision`); never a rebase to dodge it.

A stack lands bottom-up (`close.md`). A dependent PR is retargeted before its lower branch is deleted; the close deletes a merged head branch only when no open PR targets it.
