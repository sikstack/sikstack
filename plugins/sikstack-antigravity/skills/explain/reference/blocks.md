# Native blocks: what a light document uses

A native document is CommonMark plus GFM (tables, strikethrough, autolinks) and three extensions: **callouts**, **typed fenced blocks** and **heading ids**. `sikstack library check` names each line that is anything else, and the server rejects it at publish.

## Ids

`[a-z0-9][a-z0-9-]{0,63}`, unique in the document. Give every `##` and `###` heading one (`## How a write lands {#write-path}`), and every typed block (`` ```diagram #write-flow ``). These ids are the section anchors search and links use: keep them across versions and translations.

## Callouts

A blockquote whose first line is `[!TYPE]` and an optional title; a `-` right after the type collapses it. Types: `NOTE`, `IMPORTANT` (the key-idea box, used for "In one paragraph"), `WARNING`, `CAUTION`, `SKIP` (skip this if you know), `DEFINITION`.

````markdown
> [!IMPORTANT] In one paragraph
> After this you can add a route and its test. Every route goes through one auth dependency.

> [!NOTE]- Why the lock is per project
> Secondary depth goes in a collapsed note so the main line reads fast.
````

## Code

A standard fence whose first line carries the code's location, so the prose need not repeat it, and an optional id: `` ```python title="server/main.py" #save-route ``.

## Diagrams

Drawn by the reader from data. Every diagram has `kind` and `title`; `caption` is optional Markdown. The title and caption are what Listen reads aloud, so together they say the point in a sentence ("A request goes to the cache first and reaches the database only on a miss"), never "diagram showing boxes". Tones: `default`, `muted`, `accent`, `ok`, `warn`, `bad`, `store`, `series-1`…`series-6`.

- `flow`: `nodes[{id, label, sub?, at?: [row, col], shape?: box|pill|store|entity, fields?[], tone?}]`, `groups?[{id, label, nodes[]}]`, `edges[{from, to, label?, style?: solid|dashed, tone?}]`, `direction?: down|right`.
- `state`: a `flow` plus `initial` and `final`.
- `sequence`: `actors[{id, label}]`, `steps[{from, to, label, style?, note?}]`.
- `stack`: `layers[{label, items?[], tone?}]`, `nested?: bool`.
- `timeline`: `axis{kind?: number|date|time, unit, from, to, ticks?}`, `lanes[{label, bars?[{from, to, label?, tone?}], marks?[{at, label}]}]`. A `date` axis takes ISO dates (`2026-11-16`, ticks drawn `11/16`) and a `time` axis `HH:MM` times, in `from`, `to`, `ticks`, bars and marks; `unit` is then optional. A tick is a value or `{at, label}`. A lane needs `bars`, `marks` or both. Give the ticks that matter, keep tick labels short, and give a short bar a short label.
- `chart`: `type: bar|line|interval`, `x{label, categories? | numeric{from, to}}`, `y{label, min?, max?}`, `series[{name, values[], tone?}]`.

Quote a `{…}` value that holds a comma: `sub: "links, titles, dates"`.

**Flows and states** are laid out by the reader to fit each width; any `at` makes the whole diagram your grid, drawn exactly as placed and never fitted, so use it only when the placement is the point. When a flow would turn down far, or tells two stories, split it into two diagrams; when it must stay one, put its stages in `groups` so the turned-down drawing reads in bands. Keep labels short (two to four words), and branch labels shorter.

**Before publishing**, run `sikstack library check FILE` (it warns, with its numbers, of each drawing that does not read well; fix what it names) and `sikstack library render FILE --out DIR`, then open `DIR/<id>-1152.png`, `DIR/<id>-612.png` and `DIR/<id>-358.png` and look at each drawing as a reader will.

````markdown
```diagram #write-flow
kind: flow
title: A save goes through the API, which indexes it before it answers
direction: right
nodes:
  - {id: cli, label: sikstack library save, shape: pill}
  - {id: api, label: API}
  - {id: db, label: Index, shape: store, tone: store}
edges:
  - {from: cli, to: api, label: POST}
  - {from: api, to: db, label: index}
```
````

A `mermaid` fence is just code; do not use it for a picture.

## On request only

- **Glossary:** one `` ```glossary #glossary `` block before Sources, `terms: [{id, term, aliases?, short}]`; link a term's first use with `[text](term:<id>)`.
- **Quiz:** a `` ```quiz #quiz `` block; run `sikstack library check` on it, which names any field it refuses.
- **Formula:** `` ```formula #id `` with `tex` (in a `|` block scalar), `alt` (spoken), `reading` (no math) and `where: [{sym, means}]`; inline math is `` $`…`$ ``.
- **Figure** (`src`, `alt`, `caption`) and **figures** rows for an image the operator gave you; an `svg` block (one `<svg>` with a `viewBox`, colour only via `currentColor` or `kb-fill-<tone>` classes, no script or style) when no diagram kind fits.
