# Publishing

Explain publishes to the sikstack Library at https://sikstack.com through `sikstack library`, the sikstack plugin's own command (on the Bash tool's PATH inside Claude Code).

## Connect (once per machine)

`sikstack library --help` answers on plugin 0.18.0 or later. When it does not, the plugin is stale: ask the operator to update `sikstack@sikstack` (`/plugin`) and start a new session.

    sikstack library whoami

`whoami` exits 0 when this machine is signed in, and checks the key live. Otherwise the operator signs the machine in once, in their own terminal (after `/sikstack:setup` puts `sikstack` there) or as `! sikstack library login` in Claude Code:

    sikstack library login

It shows a short code and the connect page; the operator confirms the code there, and the org key is kept in `~/.config/sikstack/library-keys.json`. Never ask for, read, print or pass the key yourself; the command reads it from that file or `$SIKSTACK_LIBRARY_KEY`. A 401 means the key was revoked or its account left the org: ask the operator to run `sikstack library login` again (when the refusal names `$SIKSTACK_LIBRARY_KEY`, the key in the environment is the one refused: ask the operator to set it to a working key or unset it). A 403 on `share … public` is the owner rule (a member's key sets members or link), not a sign-in.

Keys are kept one per org, and `login` adds the org picked on the connect page beside the others. A command uses the key of the org `--org` names, else the org the current checkout is linked to, else the newest saved, and says which org when more than one is saved. Pass `--org` only for the org the operator named; one that matches no saved key is refused before anything is sent. When that note says no key is saved for this checkout's org, ask the operator to run `sikstack library login` and pick it before you save. One org key serves every repo of its org: each document goes to the project you name (by default the repo's folder name).

## Check, then save

Write the body to a scratch file (`body.md`: no front matter, no `# H1`), then dry-run it with the same flags you will publish with (`check` needs the 2 to 5 tags too). `check` writes nothing; exit 1 lists every refused line: fix them all and check again.

    sikstack library check body.md --format native --title "<Title>" --project <project> --tag <tag> --tag <tag>

    sikstack library save body.md --format native --share members --json \
      --title "<Title>" --summary "<one-line lede>" --tag <tag> --tag <tag> \
      --lang en --project <project> --co-authored-by "<model> <noreply@…>" \
      [--asset <name>=<path> ...]

- `--share members` goes on a **new** document only: it starts as Members, the org reads it, nobody else. Explain never sends any other state.
- Tags: 2 to 5, lowercase-kebab. The title says what the document explains, no trailing period.
- On a 201 (exit 0), report the `url` and `version` from the JSON. Warnings are not failures.
- **409** (a document already at that path): it is the same topic again. Tell the operator its title and `rel_path` and publish as a new version on their word.
- **422**: one list naming every violation by line and code; fix them all and publish once more. The same list twice: stop and report it.
- **A transport failure** (no response) does not mean the save failed: read the document back once (`sikstack library read <rel_path>`) before you publish again.

## Versions and refresh

A refresh of a loose document is its next version, never a new document:

    sikstack library list --project <project>          # its rel_path
    sikstack library read <rel_path>                   # the stored source: its header, ids, links and Sources commit
    sikstack library save body.md --format native --new-version --rel-path <rel_path> …

On a native document `read` prints the file as published (the `---` header, the `{#…}` ids, the `chapter:` and `doc:` links), never the flattened search text; edit that and save it back (`save` reads the header as defaults and strips it). `--source` prints the same. A markdown document prints its stored body.

A refresh sends no `--share`: the document keeps the sharing it has, its link included. A `--share` on it would set that state, and `members` would kill its link and unpublish it.

Keep the id of every heading and block that survives. A version inherits no images: attach again every `asset:` it still names.

A translation is a new document beside its source: `--slug <source slug>-<lang> --lang <lang> --translated-from <src lang>@<version>`, with every id, block and formula of the source kept.

## Books

A chapter is placed with `--book` and `--chapter` together; re-sending the same book, key and `--lang` is the chapter's next version.

    sikstack library save ch1.md --format native --json [--share members] \
      --title "<Chapter title>" --project <project> \
      --book <book-slug> --chapter <key> --position <n> --chapter-title "<Chapter title>" \
      [--book-title "<Book title>" --book-kind codebase|subject [--book-subject "<label>"]]

- `--position` and `--chapter-title` matter only for a new chapter; `--book-title`, `--book-kind` and `--book-subject` only when the book is new (send them with the first chapter).
- A chapter's 201 carries `book_url` and `chapter_url`, the book reader's addresses (`/@<org>/<project>/books/<book>` and `/@<org>/<project>/books/<book>/<chapter>`): report the `chapter_url`, the chapter in its book, rather than the loose `url`.
- The server keeps the book's manifest (its chapter order and titles) from these flags: publish chapters in order, first to last.
- The book's sharing covers its chapters. Send `--share members` only with a **new** book's first chapter, so the book starts as Members; every later chapter, and every chapter's next version, sends none and keeps the book's sharing.

## Sharing

Explain never changes sharing on its own. The operator does, per document or per book:

    sikstack library share <document rel_path | book slug> members|link|public [--project <project>]

- `members`: the org only (the default).
- `link`: anyone holding the printed URL, read-only, no sign-in. Turning it on mints a new link; turning it off kills the old one.
- `public`: listed and readable signed out.

The reader's share switch does the same.
