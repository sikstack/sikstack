# Translations and Korean documents

A translation is one pass over the published body: every `{#id}`, every fenced block and the front matter kept byte for byte, the Korean written as Korean, and no fresh-eyes read. When the operator asks for the writer (`[writer]` in `.sikstack/config.toml`), that pass, or the body of a Korean document, comes from `sikstack-adapter write`; you still gather the facts, draft and check. Otherwise write it yourself.

## The writer pass

1. Put the body in a file (the published body, or your English draft of a Korean document) and its context in another. A translation: the document's summary (its first section or the front matter's description), its audience, and a glossary of terms kept as they are (product names, commands, ids). A Korean document: the brief.
2. Write this job's instruction and run it:

   ```bash
   sikstack-adapter write --context-file ctx.md --instruction "Translate this Markdown guide into natural Korean for <its audience>. Keep every {#id}, fenced block and the front matter byte for byte, and the glossary's terms as written. Write as a Korean author would, never word for word." body.md > body.ko.md 2> err.txt
   ```

   It can take minutes: run it with `timeout: 600000`; if it moves to the background, read its output only after its finish notice, and only on exit 0 with `usage=` in `err.txt`. `--model <id>` only when the operator named one ("neon": `gemini-4-neon-high`); a refused model is reported, never swapped.
3. Check the reply: the same `{#id}`s in order, every fenced block identical (a short script).
4. Set the front matter's `lang`, then `sikstack library check`.

## When it fails

A non-zero exit (one `reason=` line) or an id or block mismatch: write the body yourself under the same rules and report the fallback with its reason. Report the `usage=` line's tokens and seconds.
