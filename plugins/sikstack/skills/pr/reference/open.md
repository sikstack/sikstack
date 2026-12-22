# Opening a draft: a refusal, no drafts, a stack

`close.md`'s *Open the drafts*, when it goes wrong or opens more than one branch.

1. **A refusal** (no `gh`, auth, the network, a refused push or `gh pr create`): the `REVIEW` slice `pending --stop-kind operator-action --on-words "<what fixing it resumes>"`, quote the one-line error, and STOP. Never a second `gh pr create` for a branch that has a PR, and no URL recorded until it opened. The operator may waive instead (`pr record <P> --waive`), for the whole phase.
2. **A repo whose GitHub plan takes no drafts:** no plain PR before the pass. Give the operator the branch to read; on their accept record the pass (`review <P> --verdict pass`), then the same steps without `--draft`, and `close <P>`.
3. **A stack or series** (`stack.md`): bottom-up, each through all four steps before the next. A refusal stops the open at that branch; the ones opened stay open, and the open goes on from the refused one once it is fixed.
