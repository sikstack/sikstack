# design-cowork — publishing a build to sikstack web

Every stop publishes (`SKILL.md`, **Show**): `design-publish` prints `url=`, the build's list page on sikstack, and
each refusal says what to fix.

**The workflow commit comes first.** Every stop commits its own workflow state after the draft commit and before the
build, by path, never `-A`: `git -C .sikstack add -- works/phases/active/<P> works/events.jsonl works/state.json
works/index.json works/backlog.md works/agenda.md`, then commit (in a phase's worktree, on its branch there). A change
the stop did not make stays out of it.

**No link yet.** When `design-publish` refuses naming `/sikstack:link`, the first stop links before it stops: run
`sikstack link --no-browser` in the background (the Bash tool's `run_in_background`), from where the stop runs. Your
message to the operator leads with the connect page and the code; the slice is not `pending` yet. Once they have
connected, publish and report `url=`, then stop `pending --stop-kind wave`. A refusal: relay it with the step it
names, never commit or discard a change the stop did not make; this stop uses the local URL below, and the next stop
tries again. Never ask for a key (`--paste-key` is the operator's, in their own terminal).

**An old `[design]` table:** each publish prints a note that it is retired; relay its `/sikstack:link` to the
operator rather than linking unasked.

**The local URL is only the fallback.** Report a local URL only when the operator has no account or declines one.
Serve the build on loopback (or give a Tailscale address when one exists), leave the server running, and stop it when
their words come back. The report names it the fallback, never the design's home.

**Sharing.** Report the `url=`: sharing is turned on in that viewer, by a member, and the share link copied there is
what a teammate with no account opens. The engine never turns it on.

**Versions.** `--slice <S>` records each publish; the slice's next one is that build's next version.
`--revises <build>|none` overrides.
