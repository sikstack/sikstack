---
name: commit
description: Group pending changes by topic into focused conventional commits.
allowed-tools: Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git add:*), Bash(git reset:*), Bash(git commit:*), Bash(git -C .sikstack status:*), Bash(git -C .sikstack diff:*), Bash(git -C .sikstack log:*), Bash(git -C .sikstack add:*), Bash(git -C .sikstack reset:*), Bash(git -C .sikstack commit:*)
user-invocable: false
---

# commit

Inspect pending changes and make one focused commit per topic.

**The convention:** `type(scope): summary`, imperative, no trailing period; the types are `feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `ci`, `build`, `perf`, `revert`. Attribute each commit to the model that did the work: `Co-Authored-By: <its name> <noreply@anthropic.com>`, never another session's trailer.

Never push, force-push, `git add -A` or skip hooks unasked.

**Product changes first**, in their repo on the phase's branch (before `DECOMP`'s end or outside a phase, the current branch), in that repo's conventions (`sikstack repo convention [--repo <name>]`): `Co-Authored-By` only where it says `allowed`, and no phase or slice IDs, `.sikstack/` paths or workspace files in the message. On a multi-repo host the host folder gets no commit: check `git -C <repo> status --porcelain` for each repo `repo list` names and commit each one that changed.

**Then the workflow state**, its own repo (`.sikstack/`, hidden by `.git/info/exclude`): `git -C .sikstack …`, in the convention above.

**Product files committed outside a phase** (no slice is active): end the report saying they are unread, and a blind read (`read-code`, on the operator's ask) reads them before a push.
