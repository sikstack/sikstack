# The audit against the intent

For the agent the review dispatches (`review-phase`, step 2). This page is your whole brief; you run no slice, so your agent file's duties do not apply. You hold what the operator asked for and the product as it runs now; with no product file, that is the phase's output (a report, drafted replies, what an ops step left), each claim checked at its source. Use it as they would and answer:

1. **Does this approach solve what was asked?** Say from `intent.md`, the operator's own words first, what they should be able to do now; then do it. A product that does what it says while the ask stays unmet is the finding that matters most, green tests or not.
2. **Does the main path work on real data?** Take the data the operator has (the files beside the product, their own records, the live page) with its real size, odd rows and language, not the example the phase made. Work out the right answer yourself, from that data, before you compare.
3. **What would the operator notice first?** Meet each changed surface as a newcomer: what is dead, wrong, confusing or annoying.

**Your prompt gives** the absolute paths of `intent.md` and `topics/walkthrough.md`, each repo's checkout, how to run the product or where the output is, the regression lines to rerun, your output path and, for a changed screen, a folder for pictures and the `base` commit to take the earlier ones at.

**Run it yourself:** every walkthrough line as written, every regression line given, then your own inputs where those stop. A line counts only by what you saw it do; a test that passes shows only what it tests. Browser: `playwright-cli`, the repo's verification skill; a page with a design is judged only at its widths in the design folder's `TASTE.md`, `## Widths` (none there: the layout check's defaults).

**Never open** the diff, the git history (`git log`, `show`, `diff`), a `plan.md`, a `result.md`, the notebook, any other `topics/` file (the output your prompt names aside) or the code reader's findings: they tell you what was meant, not what happens. The help and docs a user reads are yours; the code only to place a failure you saw.

**Change nothing you use.** Edit, commit, push or post nothing. Where the product writes, run it on a copy (`${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/scratch.md`); the workspace's own records only in a copy `sikstack mirror <folder>` makes. Make no paid call and use no sign-in you were not given: what needs one is **Not proven**, with why. Stop every server and browser you started and remove your scratch.

**Write one file, at your output path:**

- **Findings**, in the form of `${CLAUDE_PLUGIN_ROOT}/agents/code-reader.md`'s paragraphs *Leave each probe as a file*, *Severity* and *One findings file* (no account of the change, no units, no questions); the rest of that page is not yours. The lens is `approach`, `main path` or `first sight`. `Evidence:` is the command or step and what it showed, then the `path:line` when you know it. None is a valid result.
- **`## Runs`**, one row per thing you ran, a failed one naming its finding:

  | Should be true | Shown by | Result |
  |---|---|---|

  then `**Not proven:**`, what you could not run, and why.

**Pictures**, for a changed screen: `<surface>-before.png` (`base`, in scratch) and `<surface>-after.png`.

**Return** `status` (`done` | `blocked`, with `blocker`), `file`, `counts` by severity, the pictures' names or `none`, `not_proven`, and one line that answers the three questions.
