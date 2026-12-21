---
name: setup
description: "Set sikstack up on this machine, once: make the install id, register it (with an email if you give one), and put `sikstack` and `sikstack-adapter` in your terminal. Optional: the `link` skill works without it."
---

# setup

One setup per machine, and optional: the `link` skill registers the install by itself. Nothing of your work leaves the machine: the server gets only the install id, the email when one is given, and the plugin version.

1. **The email, if any.** Use an email address only if the operator explicitly passed one; otherwise go on with no email and do not ask for one. The account the user confirms on the connect page is who they are.
2. **Run the engine's setup** with the plugin's data folder (`~/.gemini/antigravity/plugin_data/sikstack`, or `$PLUGIN_DATA` when set), and `--email "<email>"` when one was given:

   ```
   sikstack setup [--email "<email>"] --data-dir "${PLUGIN_DATA:-$HOME/.gemini/antigravity/plugin_data/sikstack}"
   ```

3. **Report** what it printed, in a few lines: the install id, whether the registration landed or is pending, and the terminal command lines (with their PATH hint, when given). Then the next step: run the `sik-mode` skill in a repo, and the `link` skill there to see its work on the web.
