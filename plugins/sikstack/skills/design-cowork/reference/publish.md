# design-cowork — publishing a build to sikstack web

Every stop publishes (`SKILL.md`, **Show**), for every user. `sikstack design-publish --folder <folder>
[--repo <name>] --page '<entry or route>' …` (each value quoted) uploads the build to the project's Design service, from the main checkout
or a worktree; `--folder` needs a built `out/` that this checkout can see. It prints `url=`, the build's list page on
sikstack: only the round's pages (its share list, `/_pages` on the build's host, shows the same). The options page shows there only when the round names
its entry (`options.entry` in `out/manifest.json`); a round that made only the options names only that. A build made from another commit than the repo's HEAD is
refused: commit, then build again. One made from uncommitted changes publishes with one `stale:` line. A build whose manifest names a page the
host would not find is refused before anything is stored: put that page's file at `<route>.html` or
`<route>/index.html` (`folder.md`, **Page files**), build and publish again.

**The workflow commit comes first.** Every stop commits its own workflow state after the draft commit and before the
build, by path, never `-A`: `git -C .sikstack add -- works/phases/active/<P> works/events.jsonl works/state.json
works/index.json works/backlog.md works/agenda.md`, then commit (in a phase's worktree, on its branch there). A change
the stop did not make stays out of it. A linked checkout (`next` prints `store=cloud`) skips this commit.

**No link yet.** Publishing needs this checkout's link, `/sikstack:link` (the one link; `design-link` is retired and
only prints a line naming it). When `design-publish` refuses naming `/sikstack:link`, the first stop links before it
stops:

1. Run `sikstack link --no-browser` in the background (the Bash tool's `run_in_background`; it finds the plugin's
   data folder by itself), from where the stop runs. In a phase's worktree it links the default checkout, which takes
   the phase in flight and links this worktree as its own checkout. It prints a code and the connect page, then waits
   for the operator to confirm there; on the page they pick an existing project or make a new one, named after the
   repo by default (with a phase in a worktree, an empty one).
2. Your message to the operator leads with the connect page and the code; the slice is not `pending` yet. The
   background link's exit brings you back.
3. Exit 0 prints `linked:` and `store=cloud`. Exit 3 is still waiting: run it again, and it keeps the same code. Once
   they have connected, publish and report `url=`, then stop `pending --stop-kind wave`.
   A refusal is one line, for example an uncommitted change in `.sikstack/` the stop did not make (in the default
   checkout too, when the stop runs in a phase's worktree) or a declined code. Relay it with the step it names (commit
   that change first), never commit or discard it yourself; this stop uses the local URL below, and the next stop tries
   again.

When the operator names a project's address, run `sikstack link <server>/projects/<id> --no-browser` the same way: a
key this machine holds for that project links at once, else the page offers that project. When `design-publish` says
there is no key here and names `sikstack link <server>/projects/<id>`, run that line the same way; never ask for a key
(`--paste-key` is the operator's, in their own terminal). Linking makes the workspace cloud mode, and a phase's
worktree publishes through its own link.

**An old `[design]` table** (set by an older engine's design-link) keeps `design-publish` working until the checkout
links, from the main checkout and a phase's worktree; each publish prints one note saying it is retired. `link` with no
address then offers that table's project on the connect page and drops the table in its own commit; relay the note's
`/sikstack:link` to the operator rather than linking unasked.

**The local URL is only the fallback.** Report a local URL only when the operator has no account or declines one.
Serve the build on loopback (or give a Tailscale address when one exists), leave the server running, and stop it when
their words come back. In the report it is named as the fallback, never as the design's home.

**Sharing.** Report the `url=`: sharing is turned on in that viewer, by a member, and the share link copied there is
what a teammate with no account opens. The engine never turns it on.
