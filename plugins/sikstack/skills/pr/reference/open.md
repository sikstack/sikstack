# Opening on the word: a refusal, a stack, a legacy draft

`close.md`'s *Open on the word*, when it goes wrong or opens more than one branch.

1. **A refusal** (no `gh`, auth, the network, a refused push or `gh pr create`): the `REVIEW` slice `pending --stop-kind operator-action --on-words "<what fixing it resumes>"`, quote the one-line error, and STOP. Never `--force`, never a second `gh pr create` for a branch that has a PR, and no URL recorded until it opened. The operator may waive instead: `sikstack pr record <P> --waive --note "<why>"`, for the whole phase.
2. **A stack, series or carved branches** (`stack.md`): bottom-up, each through all four steps before the next. A refusal stops the open at that branch; the ones opened stay open, and the open goes on from the refused one once it is fixed. A carved branch with a PR ends the carve.
3. **A body or tip changed after its preview** (a fix, a base-in): `close`'s reread says so and prints that branch's `pr preview` line: run it and show the operator; their word on the new preview opens it. No other branch is previewed again.
4. **A legacy draft** (opened at a pass before previews): never created again; close's `ready` step flips it (`gh pr ready <url>`).
