# The writer

This workspace has a writer (`[writer]` in `.sikstack/config.toml`). It writes the prose this slice makes for a reader: documents, runbooks, translations and any Korean text, such as web copy, mail or a message for someone else. English mail and messages go to it only when the plan asks. Code, comments, commit messages and your verdict stay yours.

1. Gather the facts and draft the text in a file yourself.
2. Run, with `timeout: 600000`:

   ```bash
   sikstack-adapter write --context-file <slice>/plan.md --instruction "<the job: polish, translate into natural Korean for <reader>, ...; keep every name, number, key and fenced block>" draft.md > out.md 2> err.txt
   ```

   If it moves to the background, read `out.md` only after its finish notice, and use it only on exit 0 with `usage=` in `err.txt`.
3. Check the reply keeps every fact, name, number, id and fenced block of your draft, and the plan's other checks still hold on it.
4. A non-zero exit (one `reason=` line) or a lost fact: keep your own draft. Your verdict names each text the writer wrote, its `usage=` line, or the fallback and its reason.
