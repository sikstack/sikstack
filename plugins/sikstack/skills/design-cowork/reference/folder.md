# design-cowork — the design folder

## What it is

A second build of the product inside its own repo: pages at production's addresses, drawn by the same component
files production imports, on recorded data, with a browser store standing in for writes. It passes the product's lint
and typecheck, and production never contains it, so applying a design moves files. One `Design:` line in the repo's
rules file declares the folder, its commands (record, build, serve, and a production-exclusion check) and its taste file.

**A product without one** gets it in its first design slice, in the product's own toolchain: a second build config beside
production's, pages importing production's components, a recording, a manifest, a production-exclusion check and the
`Design:` line. The design build imports the product's own CSS pipeline config (PostCSS, Tailwind), never a copy; where
the toolchain cannot, the build script warns on a plugin the design build skips. A product with no components yet starts
from an options page (below).

**The manifest,** `<folder>/out/manifest.json`, written by the build: `"$design": "sikstack-design-build"`, `source`
(`commit`, `dirty`), `recording` (`file`), `pages` (each `entry`, `route`, `order` and `states`, each state `{key, label,
order}`), and with an options page `options` (`entry`, and `directions` of `{key, label, entry}`). A page's file sits at
`<route>.html` or `<route>/index.html`, its `entry` the route.

**The order:** every page, and every state of a page, has its own `order`, a whole number from 1, gaps allowed, none
twice; `design-publish` is refused without it. Write the numbers by hand in the folder's page list, never from a file
walk or a sort: the pages as a person meets them, a page's states from the usual one to the empty, full and failed ones.

## Data

- **Recorded from the real API**, by the folder's record command. Only a sample project's recording is committed; a real
  project's goes under the gitignored `<folder>/data/local/`: that path in `recording.file` keeps the build private.
- **At the amount the product holds or will hold.** Draw each page with its usual amount, with nothing, and full, with
  the longest text and the oldest item it can meet. Make what the recording lacks, and mark it as made where it is made.
- **Every figure and control names its source** (a field, a call), or `draft.md` lists it for the build to add.

## States

Every page lists only its own states in the design-only state widget. A page production has: each state is a branch
production draws (name the file and line). A page or part it does not have: the states are the answers its data can
give, one of each kind it can meet (waiting, nothing, refused, off, unknown).

A state opens as `?state=<key>`, so it can be linked and checked; the page with no `state` shows the first by `order`.
The widget carries `data-design-states` (the layout check never measures it), each listed state
`data-design-state="<key>"` with `aria-pressed`, and the state on screen `data-design-current="<key>"`. On sikstack web
the review frame's bar hides the widget and clicks it, so the pill is the root's first child button, opening the list
(`aria-expanded`), and a pick moves the address in place (`?state=<key>`, no reload).

## Changing a production component

A design that changes what a production component draws writes the component's **next version** in the design
folder's `next/`, under the same path, file and export names, its imports pointing at production's modules. A page
imports it in place of the original; one drawn inside another production component is swapped by the folder's build
alias, an entry per swapped file, keyed by the import as production writes it (e.g. `"./parts"`). A key catches every
import written that way: name each, and key the alias another way before a second next version imported the same way.
Never a CSS override over production's classes, nor an edit under production's tree.

## The layout check

Over a served build, each page at its widths in the taste file:

```
node "${CLAUDE_PLUGIN_ROOT}/templates/design/check.mjs" --base http://127.0.0.1:<port> --manifest <folder>/out/manifest.json --out <evidence folder> [--shots <dir>]
```

`--help` says what it measures and the exit codes.

## Options

Only for a **named decision**. When the direction is open, gather references first and let the operator pick the
directions before anything is built. Then copy `${CLAUDE_PLUGIN_ROOT}/templates/design/options.html` into the design
folder: two or three labelled directions on the same sample screens behind one switcher, the decision at the top, each
direction a token set with its type choices. A direction with states of its own is a page in `pages` instead, at its own
path. After the pick, the chosen tokens move into the product and the options are deleted.

## The taste file

`<folder>/TASTE.md`, one page, from `${CLAUDE_PLUGIN_ROOT}/templates/design/TASTE.md`: the operator's standing
rules, verbatim with their dates, and the product's look in a few lines, each with its source; never your own taste.

**`## Widths`** is the one place that says at which widths a page is judged, for the check, the critic and the review:
`- every page: <widths>`, then `- <entry pattern>: <widths>` where a page differs (`*` matches anything, the last line
that matches wins), the ruling after ` — `. Without it, the check's own defaults.
