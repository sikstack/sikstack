---
name: link
description: "Link this repo to sikstack and see its work on the web: with a project's address it links that project, with none the connect page lets you pick or make one; prints a code, opens the page, and links the repo once you confirm there. Run it in a repo with a .sikstack/ workspace; no setup needed."
argument-hint: "[<project address> | release]"
allowed-tools: Bash(sikstack link:*)
disable-model-invocation: true
---

# link

It links this repo's workspace to a sikstack project through the connect page, where you confirm with your account. The first link also connects this machine's install to that account; no setup or email is needed first. What the user gave: $ARGUMENTS

1. **Run the engine's link** with the plugin's data folder, exactly, with the Bash tool's timeout at its maximum (600000 ms):

   ```
   sikstack link [<address>] [--release] --data-dir "${CLAUDE_PLUGIN_DATA}"
   ```

   - `<address>`: when the arguments hold a project's address (`<server>/projects/<id>`, such as the one a project's page shows with a copy button), pass it as given. With an address, a key this machine already holds for that project links at once, with no page; otherwise the page offers that project. With none, the page lets the user pick the org and an existing project, or make a new one named after the repo's folder; a linked checkout whose key was lost gets a new key for its own project the same way.
   - `--release`: when the arguments hold the word `release`, when the user says this install belongs to the wrong account, or when the connect page said it is connected to another account. It first frees the install from that account (one `released:` or `release:` line), then goes on with a new code. A server that cannot release says so in one line and nothing changes.

   It prints a short code and the connect page's address and opens the page in the browser. As soon as those two lines appear, tell the user: open the page (if it did not open), check it shows the same code, sign in or create an account there, and press **Connect**.
2. **Wait for it.** It ends by itself once the page is answered:
   - `linked:` and `store=cloud` lines (and `on the web:`): the repo is linked; its earlier work was uploaded, or it joined the project's work. Relay the web address.
   - `still waiting` (exit 3): run the same command again; it keeps the same code while it lives.
   - a line naming `sikstack link <server>/projects/<id>`: the key was kept but a check after it failed. Run that line (with `--data-dir` as above) once sikstack answers; it links with no page.
   - a declined or expired code, or a refusal (an already linked checkout, uncommitted changes in `.sikstack/`): relay the one line it printed.
   - a line saying the request was `blocked before it reached sikstack`: something in front of sikstack refused it, not the account or the key. Relay the line. When it says the code is kept, the same command resumes that code later.
3. **Never print or ask for a key.** The key comes from the server once and goes straight into your user config; the command never shows it. On a machine with no browser, the user can run `sikstack link <address> --paste-key` in their own terminal with a workspace key from the project's Keys, or open the page address on another device.

Linking makes the workspace cloud mode. The phases in flight come along: each keeps running in its worktree, leased to that worktree's checkout. Link refuses, in one line with nothing written, a phase worktree with uncommitted changes, a path both sides changed, or joining a non-empty project while a phase is in flight. The link publishes design builds too (`design-cowork`'s publish step). With no address, a workspace holding an old `[design]` table (the retired design-link's) gets that table's project offered on the page, and linking drops the table in its own commit.
