---
name: link
description: "Link this repo to sikstack and see its work on the web: with a project's address it links that project, with none the connect page lets you pick or make one; prints a code, opens the page, and links the repo once you confirm there. Run it in a repo with a .sikstack/ workspace; no setup needed."
argument-hint: "[<project address> | release]"
allowed-tools: Bash(sikstack link:*)
disable-model-invocation: true
---

# link

It links this repo's workspace to a sikstack project through the connect page, where the user confirms with their account. What the user gave: $ARGUMENTS

1. **Run the engine's link** with the plugin's data folder, exactly, with the Bash tool's timeout at its maximum (600000 ms). From a background agent the call moves to the background at 180 s whatever its timeout: relay the code from its output file, and its end only after the finish notice.

   ```
   sikstack link [<address>] [--release] --data-dir "${CLAUDE_PLUGIN_DATA}"
   ```

   Pass a project's address (`<server>/projects/<id>`) when the arguments hold one. Add `--release` when the arguments hold the word `release`, or when the user or the connect page says this install belongs to another account.

   As soon as it prints its code and the connect page's address, tell the user: open the page (if it did not open), check it shows the same code, sign in or create an account there, and press **Connect**.
2. **Wait for it**, and relay the lines it prints; each names its next step. `still waiting` (exit 3): run the same command again.
3. **Never print or ask for a key.** On a machine with no browser, the user can run `sikstack link <address> --paste-key` in their own terminal with a workspace key from the project's Keys, or open the page address on another device.
