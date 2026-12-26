"""A design build's page list, as its host serves it at ``/_pages`` (``server.design_serve``).

Pure: a manifest (``manifest.json``, as stored on the build's row) and the build's facts in,
one HTML page out; no database, no file. The list is where a share link with no ``next``
lands, so a signed-out recipient opens what the members' viewer opens: a build published
with a round (``manifest.round``, ``design-publish --page``) lists only the round's pages,
in the round's order (and the options page only when the round names it) and links to no other list; a build
with no round lists every page, by their ``order``, and the options page's
directions. Each page has its route
and its states (each a link at ``<entry>?state=<key>``, as the web viewer links them). Before each page and each state is its
number, counted down the list as the review frame's lists count theirs with everything shown: of a page's states, the ones
the version changed come first, then the others the round names, in the round's order, and the count runs on over the rest
(``_first``, ``_states``). Its words and look mirror the viewer's list
(``web/src/content/design.ts``, ``web/src/sikstack/styles/design/design.css``), in an inline
``<style>`` and no script.

What it lists is what ``server.design.manifest.read`` keeps. Every
manifest string is HTML-escaped. Every link is an absolute path on the build's own host.
The list is not a manifest page: it never lists itself (the upload refuses a manifest
naming it; one published before that is read without it).

When the host serves the review frame (``render(..., frame=True)``), a page's link and its
states' links open it inside the frame (``pages.frame_href``: ``/_review/?page=<entry>`` and
``&state=<key>``, ``server.design.review``); the options page's directions stay links to
the build's own pages (the frame moves between pages, not directions).
"""

from __future__ import annotations

from html import escape
from typing import Any

from server.design import manifest as manifests
from server.design import pages as host_pages
from server.design.manifest import Options, Page, State
from server.design.pages import component, frame_href

PATH = host_pages.LIST


def build_title(commit: str | None, build_id: str) -> str:
    """``Build <short commit>``, or the id's head when the build has no commit (the viewer's ``buildTitle``)."""

    short = commit[:7] if commit else build_id[:8]
    return f"Build {short}"


def _state_href(entry: str, key: str) -> str:
    sep = "&" if "?" in entry else "?"
    return f"{entry}{sep}state={component(key)}"


def _a(href: str, label: str, cls: str) -> str:
    return f'<a class="{cls}" href="{escape(href, quote=True)}">{escape(label)}</a>'


def _options_section(options: Options) -> str:
    name, directions = options.name or "Options", options.directions
    if directions:
        items = "".join(f'<li class="row">{_a(d.entry, d.label, "link-strong")}</li>' for d in directions)
    else:
        items = f'<li class="row">{_a(options.entry, name, "link-strong")}</li>'
    return (
        '<section aria-labelledby="design-options">'
        f'<div class="section-head"><h2 id="design-options">{escape(name)}</h2>'
        f'<p class="meta">{len(directions)} directions</p></div>'
        f'<div class="panel"><ul class="design-pages">{items}</ul></div>'
        "</section>"
    )


def _states(page: Page, named: tuple[str, ...]) -> tuple[State, ...]:
    """The page's states in the review frame's order: the ``named`` ones (``_first``), in that order, then the others
    (``stateTiers`` in ``web/src/sikstack/design/review-model.ts``)."""

    first = {s.key: s for s in reversed(page.states)}
    return (*(first[key] for key in named if key in first), *(s for s in page.states if s.key not in named))


def _page_row(page: Page, frame: bool = False, *, n: int = 1, named: tuple[str, ...] = ()) -> str:
    entry = page.entry
    link = _a(frame_href(entry) if frame else entry, page.name, "link-strong")
    parts = [f'<div class="design-page-name"><span class="meta design-page-n">{n}</span>{link}</div>']
    if page.route is not None:
        parts.append(f'<span class="mono meta">{escape(page.route)}</span>')
    if page.states:
        label = escape(f"States of {page.name}", quote=True)
        states = "".join(
            f'<li><span class="meta">{i}</span>'
            f"{_a(frame_href(entry, s.key) if frame else _state_href(entry, s.key), s.label, 'link')}</li>"
            for i, s in enumerate(_states(page, named), 1)
        )
        parts.append(f'<ul class="design-page-states" aria-label="{label}">{states}</ul>')
    return f'<li class="row design-page">{"".join(parts)}</li>'


def _first(named: dict[str, tuple[str, ...]], changes: Any) -> dict[str, tuple[str, ...]]:
    """By entry, the states listed first: the changed ones (the round's before others), then the round's others."""

    changed = (changes or {}).get("states") or {}
    out = dict(named)
    for entry, keys in changed.items():
        of_round = named.get(entry, ())
        out[entry] = tuple(dict.fromkeys([*(k for k in of_round if k in keys), *keys, *of_round]))
    return out


def _count(n: int) -> str:
    return "1 page" if n == 1 else f"{n:,} pages"


def _pages_section(
    pages: tuple[Page, ...], heading: str = "Pages", frame: bool = False, states: dict[str, tuple[str, ...]] | None = None
) -> str:
    """A list of pages under ``heading``, numbered; a round of the options alone says so in place of a count, over no
    list. ``states``: by entry, the states to list first (``_first``)."""

    named = states or {}
    meta = _count(len(pages)) if pages else "The options above"
    items = "".join(_page_row(p, frame, n=n, named=named.get(p.entry, ())) for n, p in enumerate(pages, 1))
    rows = f'<div class="panel"><ul class="design-pages">{items}</ul></div>' if pages else ""
    return (
        '<section aria-labelledby="design-pages">'
        f'<div class="section-head"><h2 id="design-pages">{escape(heading)}</h2><p class="meta">{meta}</p></div>'
        f"{rows}"
        "</section>"
    )


_STYLE = """
:root { color-scheme: light dark; --bg: #f2f4f7; --surface: #ffffff; --ink: #14171c; --ink-2: #4a5362;
  --line: #d9dde3; --accent: #1d4ed8; --space-1: 4px; --space-2: 8px; --space-3: 12px; --space-4: 16px;
  --space-5: 24px; --space-6: 32px; --control-h: 36px; --radius-m: 8px; }
@media (prefers-color-scheme: dark) { :root { --bg: #14171c; --surface: #1c2027; --ink: #e9ecf1; --ink-2: #a7b0bd;
  --line: #2f3541; --accent: #8fb0ff; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 14px/1.5 system-ui, sans-serif; }
main { display: flex; flex-direction: column; gap: var(--space-5); width: 100%; max-width: 960px; margin-inline: auto;
  padding: var(--space-5) var(--space-4); }
h1 { margin: 0; font-size: 24px; line-height: 1.25; font-weight: 600; }
h1 + .meta { margin-top: calc(-1 * var(--space-4)); }
h2 { margin: 0; font-size: 16px; line-height: 1.4; font-weight: 600; overflow-wrap: anywhere; }
section { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; }
.section-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;
  gap: var(--space-1) var(--space-4); }
.meta { margin: 0; color: var(--ink-2); font-size: 12px; line-height: calc(16 / 12); }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.panel { min-width: 0; border: 1px solid var(--line); border-radius: var(--radius-m); background: var(--surface); }
.design-pages { margin: 0; padding: 0; list-style: none; }
.row { padding: 0 var(--space-4); border-top: 1px solid var(--line); }
.design-pages > .row:first-child { border-top: 0; }
.link { color: var(--accent); text-decoration: underline; text-underline-offset: 2px; overflow-wrap: anywhere; }
.link-strong { display: flex; align-items: center; width: fit-content; max-width: 100%; min-height: var(--control-h);
  color: var(--ink); font-weight: 500; text-decoration: none; overflow-wrap: anywhere; }
.link-strong:hover { text-decoration: underline; text-underline-offset: 2px; }
.design-page { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;
  gap: 0 var(--space-4); }
.design-page-name { display: flex; align-items: baseline; gap: var(--space-3); min-width: 0; }
.design-page-n { flex: none; min-width: calc(var(--space-6) - var(--space-3)); text-align: right; }
.design-page-n, .design-page-states .meta { font-variant-numeric: tabular-nums; }
.design-page > .mono { min-width: 0; padding-block: var(--space-3); overflow-wrap: anywhere; text-align: right; }
.design-page-states { display: flex; flex: 1 0 100%; flex-wrap: wrap; gap: 0 var(--space-3); min-width: 0;
  margin: 0; padding: 0 0 var(--space-2) var(--space-6); list-style: none; }
.design-page-states > li { display: flex; align-items: baseline; gap: var(--space-1); min-width: 0; }
.design-page-states .meta { flex: none; }
.design-page-states a { display: inline-flex; align-items: center; min-height: 1.5rem; }
@media (max-width: 40em) {
  .design-page { flex-direction: column; align-items: flex-start; }
  /* the name's line sits where it did in the 36px control (7 + 21 + 8), and a wrapped name keeps its 8px under it,
     which the route's lift takes back: the route never climbs onto the name */
  .design-page-name > .link-strong { padding-block: 7px var(--space-2); }
  .design-page > .mono { margin-top: calc(-1 * var(--space-2)); padding: 0 0 var(--space-3) var(--space-6); text-align: left; }
}
"""


def render(manifest: Any, *, title: str, subtitle: str | None = None, frame: bool = False, changes: Any = None) -> str:
    """The build's page list: ``title`` (round title or ``build_title``) over its optional
    ``subtitle``, options, and pages.

    A build with a round lists only the round's pages (the options only when the round names
    them); a build with no round lists every page and the options. With ``frame``, each page
    and state opens in the review frame (``frame_href``). ``changes``: what the version changed
    (the build row's ``changes``), ``None`` on a first version. When ``subtitle`` is set (titled builds),
    renders ``<p class="meta mono">{subtitle}</p>`` under ``<h1>``; when ``None``, keeps exact
    untitled markup.
    """

    kept = manifests.read(manifest)
    first = _first(kept.round.states if kept.round is not None else {}, changes)
    body = []
    if kept.shown_options is not None:
        body.append(_options_section(kept.shown_options))
    if kept.round is not None:
        body.append(_pages_section(kept.shown_pages, "This round", frame, first))
    elif kept.pages:
        body.append(_pages_section(kept.pages, frame=frame, states=first))
    if not body:
        body.append('<p class="meta">This build lists no pages.</p>')
    head = escape(title)
    sub = f'<p class="meta mono">{escape(subtitle)}</p>' if subtitle else ""
    return (
        '<!doctype html>\n<html lang="en">\n<head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{head} · Pages</title><style>{_STYLE}</style></head>\n"
        f"<body><main><h1>{head}</h1>{sub}{''.join(body)}</main></body>\n</html>\n"
    )
