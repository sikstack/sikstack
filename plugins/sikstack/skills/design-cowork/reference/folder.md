# design-cowork — the design folder

## What it is

A second build of the product inside its own repo: pages at production's addresses, drawn by the same component
files production imports, on data recorded from the real API, with a browser store standing in for writes. It is
held to the product's lint and typecheck, and the production build never contains it. So a design is real code
from the first draft, and applying it moves files.

The repo's rules file declares it on one `Design:` line: the folder, its commands (record, build, serve, and a
production-exclusion check that holds the design out of production) and its taste file.

**A product without one** gets it in its first design slice, modelled on platform's: the same shape (a second build
config beside production's, its pages importing production's components, a recording, a manifest, a
production-exclusion check), in the product's own toolchain, and a `Design:` line in its rules file. The design build
imports the product's own CSS pipeline config (PostCSS, Tailwind: platform's `web/design/postcss.config.mjs`
re-exports `web/postcss.config.mjs`), never a copy, so a plugin production runs (one that enlarges text) runs in the
design too. Only where the toolchain cannot import it, the folder's build script compares the two configs and warns
on a plugin production runs that the design build skips. A product
starting from zero, with no components yet, starts from an options page (below).

**Page files.** Each page's file sits in the build at `<route>.html` or `<route>/index.html` (the manifest's `entry`
is the route).

## Data

- **Real recordings from the real API**, by default: the folder's record command against a sample project.
- **A committed recording comes only from a sample project.** A real project's recording goes to the folder's
  gitignored place (platform: `web/design/data/local/`).
- **Synthesize only what no API answers**, and say so where it is made (platform: `web/design/lib/answers.ts`).

## States

Every page lists only its own states in the design-only state widget (platform: `web/design/lib/states.tsx`,
`pageStates` and `StatePage`; the operator's bar rule), each read from a branch production draws (`from` names the
file and line), never invented. A state opens as `?state=<key>`, so it can be linked and checked. A state the API
answers is recorded; one no API answers is made, and says so. The widget carries `data-design-states` (the layout
check never measures it), each listed state `data-design-state="<key>"` with `aria-pressed`, and the state on screen
`data-design-current="<key>"`; the page with no `state` shows the first listed state. On sikstack web the review
frame's bar holds the states: it hides the widget and clicks it, so the pill is the root's first child button, opening
the list (`aria-expanded`), and a pick moves the address in place (`?state=<key>`, no reload); a widget that does not
is framed by a reload.

## Changing a production component

A design that changes what a production component draws writes the component's **next version** in the design
folder, under the same file and export names (platform: `web/design/next/<path under src/sikstack>/`, e.g.
`next/workspace/agenda/parts.tsx`), its imports pointing at production's modules. The design build draws it in
place of the original: a page that imports the component imports the next version; one drawn inside another
production component is swapped by the folder's build alias (platform: one `turbopack.resolveAlias` entry in
`web/design/next.config.ts` per swapped file, keyed by the import as production writes it, e.g. `"./parts"`; a key
catches every import written that way in the build, so name each one the key catches). Never a CSS override over
production's classes, and never an edit under production's tree. Applying it moves the file over the original and
drops the alias (`build.md`). Two next versions of different `./parts` modules cannot coexist: the one `"./parts"`
key catches every `./parts` import, so the first design that needs two has to change how the alias is keyed first.

## The layout check

The layout check, `${CLAUDE_PLUGIN_ROOT}/templates/design/check.mjs`, drives `playwright-cli` over a served build. It
is not the folder's production-exclusion check, which measures no page:

```
node "${CLAUDE_PLUGIN_ROOT}/templates/design/check.mjs" --base http://127.0.0.1:<port> --manifest <folder>/out/manifest.json --out <evidence folder> [--shots <dir>]
```

Its `--help` says what it measures, at which widths, and its exit codes; each failure line names what failed.
`--shots <dir>` also saves every measured run as viewport-height tiles for the critic (it runs
`--shots <slice folder>/shots`). Beside it, `canvas.mjs` walks the same runs into a claude.ai canvas copy
(`claude-canvas.md`). The drafter answers every failure before it returns; you run it again before a stop.

## Options

Options exist only for a **named decision** (no decision, no options). When the direction is open, gather
references first and let the operator pick the directions before anything is built. Then copy
`${CLAUDE_PLUGIN_ROOT}/templates/design/options.html` into the design folder: two or three labelled directions on
the same sample screens behind one switcher, the decision at the top, each direction a token set with its type
choices. After the pick, the chosen tokens move into the product and the options page is deleted.

## The taste file

`<folder>/TASTE.md`, one page, from `${CLAUDE_PLUGIN_ROOT}/templates/design/TASTE.md`: the operator's standing
rules quoted with their dates, and the product's look in a few lines, each with its source. When the operator
states a new standing rule, add it verbatim with its date; never add your own taste.
