---
name: read-code
description: "Blind-read a product change before it is pushed (outside a phase, or a PR asked for mid-phase): dispatch the sikstack:code-reader on the range its step 1 resolves, or a named one, and report its findings for the operator to decide on."
argument-hint: "[<base>..<head> | <ref>]"
allowed-tools: Bash(sikstack-adapter route:*), Bash(sikstack repo list), Bash(sikstack phase scope --pathspec), Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git rev-parse:*), Bash(git symbolic-ref:*), Bash(git merge-base:*), Bash(git ls-files:*), Bash(git config --get:*), Bash(mktemp -d:*), Bash(git worktree add --detach --no-checkout:*), Bash(git worktree remove --force:*), Bash(sikstack-adapter keep-read:*), Read, Write, Agent
user-invocable: false
---

# read-code

For a change made outside a phase, or, in a phase, the branch of a PR asked for before the review. A phase's review read comes from its review executor, never from here.

1. **The range: one base commit.** In each repo with changes (`sikstack repo list` lists them on a multi-repo host), find the upstream (`git rev-parse -q --verify '@{u}'`) and the default branch (`git symbolic-ref -q --short refs/remotes/origin/HEAD`, else the first of `origin/main`, `main`, `origin/master`, `master` that resolves). Then:
   - **no argument:** `bu = git merge-base <upstream> HEAD`, `bd = git merge-base <default> HEAD`; `base` is `bu` when `git merge-base --is-ancestor <bd> <bu>` exits 0, else `bd` (with one, that one). `head` is `working-tree`: the diff from `base` plus untracked, unignored files;
   - **`<base>..<head>`:** `base = git merge-base <base> <head>`, `head` its commit sha;
   - **one `<ref>`:** the default branch as base, `<ref>` as head.

   Nothing resolves, or no common commit: say which and ask for an explicit `<base>..<head>`; never guess. An empty read: say so and stop.
2. **The pathspec:** the `pathspec=` value `sikstack phase scope --pathspec` prints (on a multi-repo host, that repo's `repo=<name> pathspec=` line), verbatim; never one written by hand.
3. **Show what will be read**, one line per repo: the base (short sha, and what it came from), the commits (`git log --oneline --no-merges <base>..<head>`), and the uncommitted and untracked count. With no argument, a commit by another author (`git log --no-merges --format=%ae <base>..HEAD` against `git config --get user.email`) is a one-line question: read it as is, or give a range.
4. **Dispatch** from `sikstack-adapter route --code`'s lines, in the background. The prompt's first line is `read-code: <repo> <range>`, with no phase or slice id anywhere; then the repo, `base`, `head`, the pathspec, one plain sentence on what the change is for (ask if nothing says), and the output path: `code-read-<branch>-<short sha>.md` (in a phase `code-read-<sha7>.md`, the head's short sha) in a fresh scratch folder per reader (`${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/scratch.md`, `mktemp -d` as `sikstack-read-XXXXXX`, added `--no-checkout`), removed at the end. In a phase, copy the file and its probes into it first: `sikstack-adapter keep-read <file> <phase folder>` (`<file>`: that output path).
5. **Report:** its two-sentence read against the purpose, each finding in one line (id, lens, severity, confirmed or suspected, effect), its coverage. The operator decides: fix and ask for the read again; push as it is (their push); or carry it as an agenda item, on their word. **In a phase**, write `topics/review-record.json` (fields: `${CLAUDE_PLUGIN_ROOT}/scripts/wf_record.py`'s docstring): `kind: read`, `heads` at the tip, and `rulings`, one per finding, each `run` as that docstring says; an upheld one in changed lines is `fix` by a done fix slice, whose diff is read again, or on a waived gate `agenda` with their `words` (a required gate: a `decision`). The push waits until the record holds at the tip.

Never push, commit, fix or edit anything but those phase files; never substitute another agent when the session has no `sikstack:code-reader` type (say a restart loads it, and stop).
