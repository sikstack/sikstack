# design-cowork — applying a signed design, and verifying it

## Applying — a file move

An apply slice moves the signed design's files from the design folder into production's component tree, and
production's page imports them in place of what it drew before. A component's next version (`folder.md`, *Changing a
production component*) moves over the original, its imports turned back to production's own, and its build alias is
dropped; production's tests that pin what the original drew change with it. Nothing is redrawn.

**Ship what was signed**, every element and state: never drop, simplify or "improve" one. What the design needs and
production lacks (an API field, a write) is built as backing and named. The plan names the signed slice's
`design-signoff.json` and `## Operator Runtime`; the design folder's page stays, or is updated to production.

## Verifying — matches the design, and works

Both are mandatory: it **matches the signed design** (side by side with the design build, each state), and it
**works as a product**.

**The functional sweep, on real wiring.** Each item is a defect when it fails, even with perfect pixels:
- every visible control does something observable;
- focus, hover and the keyboard path on every control, browser defaults included;
- liveness: watch a timer tick; polling never destroys input in progress;
- anything live (search, validation, autosave) is exercised by typing and waiting.

**When the design never drew it** (a focus treatment, a state for waiting, nothing, refused or off): build it in the
form of the nearest drawn state, and list it with its words in `result.md`. With nothing near it drawn, or signed copy
that reads wrong in the product, it is a one-line question on `phase.md`'s `## Operator Questions`. **Signing a design
is not accepting the product**: the operator meets the wired thing at the phase's acceptance gate.

## The browser

**Where it runs.** In the runtime `## Operator Runtime` (the operations doc) names, and also in the production
build when the two differ, each page at its widths in the design folder's `TASTE.md` (`folder.md`, *The taste file*).
A section absent or still `UNFILLED` is `needs_operator`.

**How to call it.** `playwright-cli`, on a throwaway profile, never the operator's; pick each action from what the page
shows. Call it plainly, with no leading environment variable, `cd … &&` chain or pipe: the permission rule matches only
the bare command. It writes to `.playwright-cli/` in the current directory: run from scratch
(`${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/scratch.md`) or an evidence folder, never a product tree. It
echoes what it ran: send a password's `fill` to `/dev/null`. `file:` URLs are blocked: serve a folder to open it.

**It is never a blocker.** Missing: `playwright-cli install-browser chrome-for-testing`. Use a named session
(`-s=<name>`) and close what you open; stuck, `kill-all`, unless another agent's session runs. Only a credential, a
sign-in or a paid account you cannot have is `needs_operator`.

**The hand-off**, for a step only a person can do (a sign-in, a code), is the orchestrator's. Make the sign-in file
outside every repo, mode 600 (`touch`, `chmod` first: `state-save` writes 644). Open `playwright-cli -s=<name> open
--headed <url>`; set the stop (`--stop-kind operator-action`, `--on-words` naming the session and the file) and tell the
operator what to do. On their word: `-s=<name> state-save <file>`,
`-s=<name> close` (a bare `close` leaves the window open), the path into `## Operator Runtime`'s `Saved sign-in:`
(a worktree phase: into the `plan.md` of each slice that needs it, and that line by the review's pass), re-dispatch.
**Executors reuse it**, each step on `-s=<name>`: `open`, `state-load <file>`, `goto <url>`, `close`. Never type their
password or print the file. `state-save` keeps cookies and localStorage: a sign-in in IndexedDB or sessionStorage needs
`open --profile <dir>`.
