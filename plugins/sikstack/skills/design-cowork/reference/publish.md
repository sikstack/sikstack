# design-cowork — publishing a build to sikstack web

Every stop publishes (`SKILL.md`, **Show**); each refusal says what to fix.

**The workflow commit comes first.** Every stop commits its own workflow state after the draft commit and before the
build, by path, never `-A`: `git -C .sikstack add -- works/phases/active/<P> works/events.jsonl works/state.json
works/index.json works/backlog.md works/agenda.md`, then commit (in a phase's worktree, on its branch there). A change
the stop did not make stays out of it.

**The round's title (`--title`).** On v1, derive a concise human-readable title (single-line, ≤ 120 chars) from
`brief.md`'s topic so the round stays recognizable when looking back later, and pass `--title '<round title>'`. On a
revise pass, omit `--title` to inherit the chain's title, or pass `--title '<new title>'` to override it on that
version.

**The round's states and per-version changes.** Keys of the page's manifest `states`, in review order:
`--page '/d/' --state 'empty' --state 'full'`. On a revise pass, omit both: the version keeps the round of the build it
revises. Name what this pass edited: `--changed-page '<entry or route>'`, then `--changed-state '<key>'` for each state
of it (attaches to the most recent `--changed-page`); a changed page outside the round joins it. Reviewers open on those
and see them alone until they pick All, so an edit left unnamed is one they are not shown. Never narrow the round with
`--page` to show what changed; name `--page` again only to change what the round covers, and flag a page you bring into
it with `--changed-page`, or the reviewer is not shown that it is there.

**No link yet.** When `design-publish` refuses naming `/sikstack:link`, the first stop links before it stops: run
`sikstack link --no-browser` in the background (the Bash tool's `run_in_background`), from where the stop runs. Your
message to the operator leads with the connect page and the code; the slice is not `pending` yet. Once they have
connected, publish and report `url=`, then stop `pending --stop-kind wave`. A refusal: relay it with the step it
names, never commit or discard a change the stop did not make; this stop uses the local URL below, and the next stop
tries again. Never ask for a key (`--paste-key` is the operator's, in their own terminal).

**An old `[design]` table:** each publish prints a note that it is retired; relay its `/sikstack:link` to the
operator rather than linking unasked.

**The local URL is only the fallback** (no account, or one declined), and the report says so. Serve the build on
loopback (or give a Tailscale address when one exists), leave the server running, and stop it when their words come
back.

**Sharing.** Report the `url=`: sharing is turned on in that viewer, by a member, and the share link copied there is
what a teammate with no account opens. The engine never turns it on.

**Versions and `design-publishes.json`.** `--slice <S>` records each publish in the slice's `design-publishes.json`;
the slice's next publish revises that build (omitting `--slice` infers a single active `co-work` slice in the current
stream; a new slice with an overlapping `--page` or `--changed-page` chains onto a sibling slice's newest held build
unless `--revises none` is passed). `--revises <build>|none` overrides. In cloud mode (`store=cloud`), `design-publish` syncs
`design-publishes.json` automatically; in local mode, commit `<slice>/design-publishes.json` by path after
`design-publish` so version history stays recorded across stops.
