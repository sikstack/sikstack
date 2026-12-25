# design-cowork — a copy on a claude.ai canvas

One artboard per page and state holds its full-page shots side by side, one at each width the folder's `TASTE.md`
rules for the page (1440, 768 and 375 when it rules none), for teammates to comment on in claude.ai. The design folder
stays the source, and the clickable build stays the sikstack web viewer's share link.

It needs a session with the Artifact tool; without it, say so and offer sikstack web (`design-publish`). The tool takes
canvas files only when you write them with your own file tool, so the script writes a plan, and you write the files
from it.

1. **Shoot.** Build and serve the folder on a free loopback port, as for Show. Then run the canvas script beside the
   layout check (`--help` says its other flags), into scratch (`<scratch>`:
   `${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/scratch.md`'s form; never commit it), and act on its warnings:
   ```
   node "${CLAUDE_PLUGIN_ROOT}/templates/design/canvas.mjs" --base http://127.0.0.1:<port> --manifest <folder>/out/manifest.json --out <scratch>/canvas --title "<repo> design @ <commit>"
   ```
   It writes `shots/` and `plan.json`: `canvas` (the index), `artboards` (each one's file and whole text, an
   `@@shot:<file>@@` placeholder per image) and `uploads` (batches of shots).
2. **Open every shot.** The Artifact tool publishes nothing it has not seen. Say the cost before you start: one
   image read per shot and one Write per artboard.
3. **Create the canvas.** Find the Design type with the Artifact tool's quickstart, `intent: design`. Never use a
   hard-coded type link. Create the canvas with the script's title, then upload each batch of `plan.uploads` as its
   assets, one call per batch, and keep each shot's `/_blob/` url.
4. **Write and publish the entry.** Write `<scratch>/canvas/project/canvas.json` from `plan.canvas`, setting
   `createdOnFiles.at` to now, and `project/Main.dc.html` from its plan text with its upload urls in place of the
   placeholders. Publish those two in one call, with `root` = `<scratch>/canvas`.
5. **Write and publish the rest.** Write every other artboard the same way, with parallel Writes, about 25 to a
   message. Check what you wrote with `node "${CLAUDE_PLUGIN_ROOT}/tests/canvas_check.mjs" <scratch>/canvas` and fix
   what it names. Then publish with the same `url` and `root`: one new artboard as `file_path`, the others in `files`,
   each call carrying only files that no earlier call sent.
6. **Report the canvas link.** It is private until the operator shares it from claude.ai. Where the create result's
   instructions differed from the plan (a name, a limit, the skeleton), you followed them: say what you changed.
