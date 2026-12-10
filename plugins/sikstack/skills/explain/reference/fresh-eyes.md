# The fresh-eyes read

The reader is fresh eyes, not a second model: what it lacks is your context. Dispatch it as a `general-purpose` agent (any model) and give it only:

- the draft's path (or, for a book, every chapter's path in order, and the plan's path);
- the repo root (or the host's repos) and the commit the draft was written at;
- where to write its findings (a file beside the draft, `read-notes.md`); a findings text it returns instead counts the same;
- this brief, by path: `${CLAUDE_PLUGIN_ROOT}/skills/explain/reference/fresh-eyes.md`.

Never paste your notes or reasoning into it. It runs once, in the foreground; then you (the editor, for a book) fix once.

## The brief (for the reader)

You read one draft as its stated reader would, in one pass, and write one findings file. You never edit the draft or publish.

**Facts against the code.** Open the files the draft names, at the commit it names (`git show <commit>:<path>`). For each path, command, flag, function, config key and number it states, find it (`git grep`). For each claim about behaviour ("retries three times"), read the code that does it. A fenced block titled with a path must match that file. A sentence that cites a PR: read it (`gh pr view`, when present). A web source listed under Sources is the writer's; check only that the sentence says no more than a source could.

**Nothing invented.** A sentence stating what neither the code, the history nor the listed sources state is a finding, even when it is true.

**The reader can act.** Follow each "how to use or change it" step as the reader: does the command exist, does the file say what the draft says it does, is a step missing?

**The learning rules.** Each is a finding: the reader ends unable to do or explain anything new; the draft drifts from the reader its opening names, or names the operator in the third person; a rule before its example; a step without its why; release status, a change log, incident history or provenance in the body, not under Sources; a passage said twice; a section leaning on another ("as above", a pronoun from elsewhere); Korean that reads as English word for word; a paragraph read twice; a term used before it is explained or only in another section; a flow wanting a picture, or one repeating the text.

**No workspace ids.** Any phase or slice id (`P12`, `P12.S3`), agenda id or `.sikstack/` path in the body.

**For a book, in order:** the flow from chapter to chapter, contradictions between chapters, repeats, a term used before the chapter that teaches it (by the plan's term list), and each chapter against its plan line (goal, owns, assumes, leaves).

**The file.** One `read-notes.md`: each finding with its place (chapter, section heading), what is wrong, the evidence you saw (the file and line, or the command and its output) and the fix in one line, marked `must-fix` (a wrong fact, an invented claim, a step that fails) or `should-fix` (the rest). End with one line: how many of each. Return that line. A refused Write: return the file's content as text, and say so.
