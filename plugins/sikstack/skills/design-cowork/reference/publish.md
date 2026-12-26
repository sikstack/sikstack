# design-cowork — publishing a build: the cases beside the normal stop

The normal stop is `SKILL.md`'s **Show**; each `design-publish` refusal says what to fix.

**A screen's link**, for the report: `url=` is `<origin>/projects/<project>/design/<build>`; the screen is
`<origin>/api/design/open?project=<project>&build=<build>&path=<path>`. `<path>` is the page's `entry` as the manifest
writes it, then for a state `?state=` and its key, encoded twice: the key, then the whole. Print it (a page with no
states: the entry alone):

```
python3 -c 'import sys; from urllib.parse import quote as q; e, *k = sys.argv[1:]; print(q(e + "".join("?state=" + q(v, "") for v in k), ""))' '<entry>' '<key>'
```

`/orders/` and `q&a` give `%2Forders%2F%3Fstate%3Dq%2526a`. Clicked on another site, the link first opens a page of
sikstack's with one button to press. On the local URL a screen is `<entry>?state=<key>`, the key encoded once.

**No link yet.** When `design-publish` refuses naming `/sikstack:link`, the first stop links before it stops: run
`sikstack link --no-browser` in the background (the Bash tool's `run_in_background`), from where the stop runs. Your
message to the operator leads with the connect page and the code; the slice is not `pending` yet. Once they have
connected, publish and report `url=`, then stop `pending --stop-kind wave`. A refusal: relay it with the step it
names, never commit or discard a change the stop did not make; this stop uses the local URL below, and the next stop
tries again. Never ask for a key (`--paste-key` is the operator's, in their own terminal). A publish that prints a
note about an old `[design]` table still worked: relay its `/sikstack:link` rather than linking unasked.

**The local URL is only the fallback** (no account, or one declined), and the report says so. Serve the build on
loopback (or give a Tailscale address when one exists), leave the server running, and stop it when their words come
back.

**Sharing** is turned on in the viewer at `url=`, by a member, and the share link copied there is what a teammate with
no account opens.

**Versions.** `--slice <S>` records each publish in the slice's `design-publishes.json`, and the slice's next publish
revises that build. A new slice whose pages overlap a sibling slice's chains onto its newest held build;
`--revises <build>|none` overrides. In local mode (not `store=cloud`), commit `<slice>/design-publishes.json` by path
after `design-publish`, so the history stays recorded across stops. Later publishes remove a project's oldest builds,
never a shared one or one `design-sign` marked; `design-delete` removes any.
