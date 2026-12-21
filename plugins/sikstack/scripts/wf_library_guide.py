"""`sikstack library guide`: the agent-readable contract of the Library from a terminal, the knowledge CLI's guide
(cli/src/knowledge_cli/guide.py) on the new names: every `knowledge <verb>` is `sikstack library <verb>`, the env names
are SIKSTACK_LIBRARY_KEY and SIKSTACK_SERVER, the key file is $XDG_CONFIG_HOME/sikstack/library-keys.json, and the
email and password sign-in is gone (the connect page, --paste-key and the web's sign-up). Imports nothing."""

GUIDE = """\
# sikstack library — the agent-readable contract

`sikstack library` is the Library on the hosted service at https://sikstack.com, from a terminal: it signs this
machine in, then saves and searches knowledge, and the website is never required after the one sign-in. It runs in
any folder, with or without a sikstack workspace. This is the full machine-readable contract: if you are a coding
agent driving it on a user's behalf, everything you need to run the whole lifecycle is below.

Every command prints human-readable text by default and the server's JSON payload verbatim with `--json`. Errors go
to **stderr** as one line with a non-zero exit, never as JSON. Branch on the **exit code**; parse stdout only after a
zero exit.

## 1. Install

`sikstack` is the sikstack Claude Code plugin's command (`/plugin install sikstack@sikstack`). Inside Claude Code it is
on the Bash tool's PATH; each session start also puts it in your terminal (`~/.local/bin/sikstack`). It needs only
Python 3 (the standard library). The old `knowledge` CLI (`knowledge-cli`) is now a shim that prints the
`sikstack library …` form of each command and runs it.

## 2. Sign in — once per machine

    sikstack library login                  # the connect page: confirm the code, done
    sikstack library login --no-browser     # print the page's address instead of opening it
    sikstack library login --paste-key      # keep a key made on the web instead (prompt, or one stdin line)
    sikstack library signup                 # no account yet: the web's sign-up, then the same sign-in

`login` prints a short code and the connect page's address (and opens it, unless `--no-browser`), then waits while
the person signed in on the web confirms the same code there, picking one of their orgs. On approval this machine gets
that org's org-level `vk_` key, kept with the email and the org's name beside the keys of other orgs saved here, and the
command prints the email and the org, never the key. It waits at most
`--wait` seconds a run (default 540): **exit 3** means the code is still pending; run the same command again and it
goes on with the same code (the pending code is kept per machine and server). A declined or expired code ends with one
line. `login` again for the same org replaces its key (the earlier one is revoked); for another org it adds that
org's key and keeps the others; no logout is needed first. `--release` first frees
this install from an account that claimed it by mistake, with a new code. `init` is `login` under the old name.

Any **member** of an org signs a machine in to it. Only an org key an owner made may make an item Public; a member's
key sets Members or Link, and its 403 on Public names that rule (signing in again does not change it).
`sikstack library login --paste-key` keeps a key made on the web's Keys page instead: the key is read at a prompt, or
from one line of stdin when stdin is not a terminal, **never from argv**, and it is kept only after one Library read
accepts it. A project's workspace key (the one `/sikstack:link` makes) is refused there with the server's 403: it
reaches no Library route.

There is no email and password sign-in in the terminal: a person signs up and signs in on the web
(`sikstack library signup` opens the sign-up page, which goes on to the connect page). If the service holds new
sign-ups on a waitlist, the account opens later by mail; then run `sikstack library login`.

## 3. The keys — one per machine and org

- The keys live in `$XDG_CONFIG_HOME/sikstack/library-keys.json` (default `~/.config/sikstack/library-keys.json`),
  one per server and org: `{key, org_id, org_name, email, saved_at}` under the server's `orgs` (a pasted key, whose
  org is not known here, under `""`), the folder 0700 and the file 0600. An old file with one entry per server still
  reads as it is, and the next save rewrites it in this shape. A key is **org-level**: it reads and writes every
  project of its org, so it serves every repo you save from, and it does not expire.
- **Which key a command uses:** the key of the org `--org` names (its id or name), else the key of the org the current
  checkout is linked to (`/sikstack:link`'s `[cloud] org_id`), else the newest saved. With more than one saved, a
  `note:` names the org used and why, so a document lands in the org you named, else in the org of the project it
  runs from. A `--org` that matches no saved key is refused before any request: a command never writes to an org
  other than the one named.
- The CLI **never prints, logs or echoes it**, not on success and not in an error. `sikstack library config` shows only
  its shape (`vk_…9f2c`) and where it came from.
- `sikstack library whoami` prints the server, email and org, and checks the key live (one Library read); with more
  than one key saved, it and `config` list each (`saved:` lines, the one used marked). A key that no longer works
  says so (a 401: it was revoked, or its account was removed from the org), names the key it sent (its org and its
  tail, `vk_…9f2c`, and where it came from), and exits non-zero. A saved key names `sikstack library login`; when it
  is the key of the org this checkout is linked to, it also names the workspace's two ways on (`sikstack link` for a
  new key, or going back to local mode offline). A key from `$SIKSTACK_LIBRARY_KEY` (or `$KB_API_TOKEN`) is named by
  that variable and its tail, with no saved org's name, and the way on is to set it to a working key or unset it.
- `sikstack library logout` forgets this server's keys on this machine, or with `--org` only that org's (other
  servers' keys stay). A key itself works until it is revoked on the web's Keys page (Org API keys): a member
  revokes a key they made there, and an owner any key of the org.
- A machine the old `knowledge` CLI signed in keeps working: with no key saved here for the server and
  `~/.config/knowledge-kb/config.json` holding `api.token`, the first command that needs a key imports it once, with
  one `note:` line, and never writes the old file. The project its `init --project` set (`api.project`) comes with it,
  as the default project outside a git repo (that note names it).

This key is also what `/sikstack:explain` publishes with: that Claude Code skill publishes through
`sikstack library save`, so it writes to the same Library with no extra setup.

## 4. Save a document

    sikstack library save NOTE.md --tag python --tag testing
    sikstack library save - --tag python,testing   # body from stdin

- **The body starts at the `# H1`, with no YAML frontmatter.** The API writes its own convention-exact frontmatter; a
  body that carries its own would end up with two headers. A leading `---…---` block is stripped with a warning:
  hand-written frontmatter is the only thing that trips it, and a `read` → `save` round-trip never does.
- **2-5 tags, lowercase-kebab** (`a-z`, `0-9`, single dashes). This is a hard server rule checked before sending, so
  `--tag Auth`, `--tag "web api"`, and fewer than 2 or more than 5 tags are each rejected with a sentence rather than a
  raw 422. Tags are repeatable and comma-splittable (`--tag a,b` == `--tag a --tag b`).
- **The project defaults to the git repo's directory name**, verbatim — the same default `/sikstack:explain` uses, so
  both file a repo's notes under one project. Override with `--project`. Outside a git repo it falls back to the
  project the old `knowledge` CLI's `init --project` set, when its key was imported (section 3), else `default`. Any
  name is fine — the server get-or-creates the project on first save, so you never pre-create one. If
  the repo's directory name is not a usable project name (a space in it, say), the command stops and suggests a
  `--project` value instead of guessing.
- **The title** defaults to the body's first `# H1`; override with `--title`.
- **The slug** (the URL's last part, and how a re-publish without `--slug` finds its document) defaults to the title
  in lowercase-kebab, keeping only `a-z`, `0-9` and `-`. When that drops words of the title (`Mail and 알림톡` gives
  `mail-and`; `알림톡` alone gives `untitled`), `save` and `check` print a `note: warning:` naming the dropped words:
  pass `--slug <lowercase-kebab>` to name it yourself, and the same `--slug` on every re-publish.
- A document already at the same path is a **409**; pass `--overwrite` to replace it, or `--slug`/`--date` to save
  alongside it.
- **A timeout on `save` is not a failed save.** If the request was sent and the reply never came back, the document may
  well be written — so the command reads the target path back and tells you what actually happened: exit 0 with a
  `note:` when the write landed (nothing is re-sent, so there is no duplicate), and a non-zero error that says *may or
  may not have landed* — plus the `sikstack library list`/`sikstack library read` command to settle it — when it
  cannot confirm. Only a failure before the connection was set up, where nothing left this machine, is reported as
  not sent. **Never re-run a `save` on a timeout without checking first**: a blind retry is a duplicate, or a new
  version of a document that was already fine.
- A redirect is never followed (the key stays with its server); a move to another address names it.

### Native chapters, books and images

    sikstack library save chapter.md --format native --title "Why caches work" --tag caching,basics \\
      --book phases --book-kind codebase --book-title "myrepo, phase by phase" \\
      --chapter p8 --chapter-title "P8: Caching" --chapter-source phase=P8 --position 8 \\
      --lang en --asset arch=./arch.png

- **`--format native`** (or a file whose `---` header says `format: native`): the body has no `# H1` and no header of
  its own. The header is read first (title, tags, summary, lang, translated_from, subject become defaults; a flag wins)
  and stripped, because the server writes the header. `--format html` is retired: sikstack no longer accepts HTML
  explainers.
- **Placement**: `--book SLUG --chapter KEY` go together; a NEW book also needs `--book-kind codebase|subject`.
  `--position`, `--chapter-title`, `--chapter-source` only seed a NEW chapter. Re-sending the same
  `(book, chapter, lang)` is its next version, so a re-explain needs no `--new-version`. A translation adds
  `--lang ko --translated-from en@2` and must keep the source's quiz ids.
- **`--asset NAME=PATH`** (repeatable) attaches an image the body references as `asset:NAME`; png, jpeg, webp or gif,
  by magic bytes. A version inherits no images: re-send them on every publish.
- **`--subject LABEL`** files a loose document by subject (general-learning mode).
- **A rejected chapter** prints every violation as `line N: [code] message`; the 201's `warnings` go to stderr as
  `note: warning: ...`. A re-explain starts from `sikstack library read <id or rel_path>`: on a native document it
  prints the whole stored file (the `---` header, the `{#…}` ids, the `chapter:` links), ready to edit and save back.
  `--source` is the same, kept as an alias.
- **`sikstack library check FILE`** takes `save`'s exact flags and validates the publish without making it: nothing is
  written, versioned or metered. Exit **0** prints `OK — would publish <rel_path> (v<N>)`; exit **1** means the publish
  would be refused (every violation as `line N: [code] message`, or the 409 conflict); exit **2** means no verdict
  (auth, transport, or a server without `check`). Check while drafting, then `save` once.
- **Drawn diagrams.** On a native document, `check` (and `save`, before it posts) then lays the diagrams out as the
  reader does, in the 1152 px broad box (a figure out of the text column on a desktop window), the 612 px desktop
  column and the 358 px phone column, and prints a `note: warning:` per drawing that still does not draw well, with
  its numbers: `#f2 renders 3691 px wide in a 612 px column (min 3124 at 11 px)`, an `at` grid wider than the column,
  more than 3 edge crossings, overlapping or cut labels, edges through a node, a timeline's tick labels on top of each
  other, a timeline bar label drawn outside its bar (longer than the bar). Warnings keep exit 0; `check --strict`
  exits 1 on them; `--verbose` also notes each flow the fit laid out again and each timeline's thinned ticks.
  **`sikstack library render FILE --out DIR`** (check's flags, none needed for a draft: a file with no header, a
  diagram block and no `#` heading is native, and no title or tags means "Draft", tagged draft, render) writes
  `<block-id>-1152.png`, `<block-id>-612.png` and `<block-id>-358.png`
  per diagram, at the widths the reader draws them, in WebKit (Node.js needed; the driver installs once into the
  user's cache). Both reach the web app's `/api/documents/layout` routes at the server's address, or at
  `$SIKSTACK_LIBRARY_WEB` when the web app runs apart (a local stack); a route that cannot be reached is one note.

`save` prints the new document's `id`, `rel_path`, the direct `url` (a working doc page — shareable when the item is
shared), and a `sikstack library read <id>` hint. A chapter of a book also gets `book:` and `chapter:` lines, the
server's `book_url` and `chapter_url`: the book reader's addresses, `/@<org>/<project>/books/<book>` and
`/@<org>/<project>/books/<book>/<chapter>` (absolute; `null` in `--json` for a loose document). Link a reader to a
chapter by its `chapter_url`. `--json` carries the full 201 payload — except after a lost reply,
where it carries the read-back document instead (no `url`/`committed`/`push_pending`), with the `note:` on stderr
saying so.

## 5. Read back — search, list, read, projects, usage, share

    sikstack library search "vector index"      # full-text + semantic; any query is safe to type
    sikstack library list --project myrepo      # newest first; --limit / --offset to page
    sikstack library read 42                    # a document as saved, by id …
    sikstack library read myrepo/2026-07-17-a-note.md   # … or by rel_path
    sikstack library projects                   # projects you have saved under, with counts
    sikstack library usage                      # your org's usage totals (the same key)
    sikstack library share myrepo/2026-07-17-a-note.md link   # a document's rel_path or a book's slug, then
                                                # members | link | public (public: the org owner's key)

Two response-shape facts that bite an agent parsing `--json`:

- `list` returns `{total, items}`; `search` returns `{total, results}`. Different key, same idea — one shared parser
  gets one of them wrong.
- `projects` is a `GROUP BY` over your documents, not a project registry. A project with no document yet does **not**
  appear here until its first `save`.

`read` prints a document as saved. A markdown document prints its stored body verbatim (H1-first, no frontmatter),
so `sikstack library read 42 > note.md && sikstack library save note.md` round-trips cleanly. A native document
prints its stored source (header, ids and links included), never the flattened search text.

## 6. The agent contract — how to drive this from code

- `--json` on every command above prints the server's payload **verbatim** — every field, nothing dropped or
  reformatted. Use it whenever a machine reads the output.
- Errors are **never** JSON. They go to stderr as one line and the process exits non-zero (`1` for a handled failure,
  `2` for a usage error; `login`'s `3` means still waiting). So stdout under `--json` is always "valid JSON or
  nothing".
- Therefore: **branch on the exit code.** On zero, parse stdout. On non-zero, read stderr as prose; do not try to parse
  it as JSON.
- Notes (an old env name read, a key imported, `$SIKSTACK_LIBRARY_KEY` or `$KB_API_TOKEN` overriding a different
  key saved here) go to stderr as `note: …` and do **not** change the exit code, so stdout stays clean.

## 7. Config

    sikstack library config      # the resolved server and key, each with where it came from

`config` prints the server and where it came from, and the key's shape (`vk_…last4`, never its value) and where it
came from. Exit 0 means a key is there to use; exit 1 means none.

The server: `--server URL`, else `$SIKSTACK_SERVER`, else the old `$KB_API_BASE_URL` (read only when
`$SIKSTACK_SERVER` is absent, with a `note:`), else the server of the newest key saved here, else the server
`/sikstack:setup` registered this machine with (`registration.json` in the plugin's data folder, `--data-dir` or
`$CLAUDE_PLUGIN_DATA`: the server `/sikstack:link` uses), else
https://sikstack.com. It must be https:// (plain http:// only to localhost); an old hi2vi host reads as
https://sikstack.com. A local stack's API listens on `http://localhost:8766`.

The key: `$SIKSTACK_LIBRARY_KEY`, else the old `$KB_API_TOKEN` (read only when `$SIKSTACK_LIBRARY_KEY` is absent;
`config` and `whoami` add a `note:` naming the new name), else the key saved for the server in `$XDG_CONFIG_HOME/sikstack/library-keys.json`:
`--org`'s, else this checkout's org's, else the newest. Beside an environment key, a `--org` naming another org than
that key's (a key saved here for that org) is refused: unset the variable to use `--org`'s key.

## 8. One hazard — `$SIKSTACK_LIBRARY_KEY`

`$SIKSTACK_LIBRARY_KEY` (or the old `$KB_API_TOKEN`), if set, overrides the saved key for every command. It is **not**
an innocent override: if its value is the server's master bearer, an exact match short-circuits to **tenant #1**, the
operator's own library, where a new item in a public project starts **Public** (anyone can read it). Someone who
exported it once and forgot has a shell where every `sikstack library save` writes there. If you did not mean to write
to the operator's library, **unset it** and let the command use the key saved for this machine. A note on stderr says
whenever `$SIKSTACK_LIBRARY_KEY` (or `$KB_API_TOKEN`) is displacing a different key saved for the server, naming that
key's shape (`vk_…last4`). `$SIKSTACK_LIBRARY_KEY` gets no note when it is the saved key itself, or when nothing is
saved; `$KB_API_TOKEN`'s note naming the new name is printed only by `config` and `whoami`, which show where the key
came from (`key: … (from KB_API_TOKEN)`).
"""
