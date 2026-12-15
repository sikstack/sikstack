# A refused draft

GitHub refuses a draft PR in a private repo on a free plan; the error names draft pull requests. A plain PR is ready for review at once (it requests code-owner reviews, notifies watchers and can be merged), so only the operator's word opens one.

1. **Stop.** That branch's one `gh pr create` was refused; attempt no second one before the operator's word. Set the `REVIEW` slice `pending --stop-kind decision --on-words "plain opens it as a plain PR (ready for review at once: it requests code-owner reviews and notifies watchers; no reviewers are requested); waive records pr record --waive and the pass"`, quote GitHub's one-line error, and STOP. No URL is recorded, so a pass meanwhile prints `advice: pr_draft=due`; record none until the operator answers.
2. **`plain`:** the same `gh pr create` without `--draft`, and no `--reviewer`. Then *Open the drafts* steps 3 to 5 (`close.md`), and the gate or the pass.
3. **`waive`:** `sikstack pr record <P> --waive --note "GitHub refused the draft; the operator chose no PR"`, then the gate or the pass. The waiver covers the whole phase.
4. **A stack, series or carved branches** (`stack.md`): a refusal stops the open at that branch. A carved branch with a PR, draft or plain, ends the carve. Drafts already opened stay open. On `plain`, the open continues bottom-up from the refused one, and a later refusal stops again. On `waive`, no further branch opens.
