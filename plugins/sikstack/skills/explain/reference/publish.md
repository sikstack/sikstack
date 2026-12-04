# Publishing

Explain publishes to the sikstack Library at https://sikstack.com through `sikstack library`, the sikstack plugin's own command (a self-hosted platform: `--server` or `SIKSTACK_SERVER`). `sikstack library guide` is its whole agent contract: signing in, the keys, `check` and `save`, versions, books, images, `read` and `share`. Read it before the first publish in a session.

Explain's own rules on top of it:

- **The key is never yours:** never ask for, read, print or pass it; the command reads it itself. With none, the operator signs the machine in.
- **`--share members` goes on a new document only, and on a new book's first chapter only.** A refresh, a next version and every later chapter send no `--share`, so the item keeps the sharing it has, its link included. Explain never sends any other state.
- **A 409** (a document already at that path) is the same topic again: tell the operator its title and `rel_path`, and publish as a new version on their word.
- **Sharing is the operator's:** explain never changes it; they run `sikstack library share <document rel_path | book slug> members|link|public` or use the reader's share switch.
