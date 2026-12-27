"""The build host's page list (``server.design.share_list``): pure, no database.

A build with a round lists only the round's pages (the options only when the round names
them), with no link to any other list; a build with no round lists every manifest page in
its order, each page's route and states as ``?state=`` links; each page and state stands after the
number the review frame's lists give it; the options
page's directions; a manifest lacking ``states``, ``route`` or ``options`` still renders;
every manifest string is escaped; entries that are not paths on the host are dropped;
nothing left is said in one line.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

from server.design.pages import frame_href, is_host_path
from server.design.share_list import build_title, render

FULL = {
    "pages": [
        {"name": "All pages", "route": "/", "entry": "/"},
        {
            "name": "Feedback item",
            "route": "/projects/[id]/feedback/[item]",
            "entry": "/feedback-item/",
            "states": [{"key": "default", "label": "Default"}, {"key": "confirm new", "label": "Confirm new"}],
        },
        {"name": "Query page", "entry": "/q/?tab=1", "states": [{"key": "a&b", "label": "A and B"}]},
    ],
    "options": {
        "name": "Header",
        "entry": "/options/",
        "directions": [
            {"key": "a", "label": "Calm", "entry": "/options/?direction=a"},
            {"key": "b", "label": "Loud", "entry": "/options/?direction=b"},
        ],
    },
    "round": {"pages": ["/feedback-item/"]},
}


def _hrefs(html: str) -> list[str]:
    return re.findall(r'href="([^"]*)"', html)


def test_no_round_lists_every_page_in_the_manifests_order_with_routes_states_and_directions():
    html = render({k: v for k, v in FULL.items() if k != "round"}, title="Build c0ffee1")
    assert "<h1>Build c0ffee1</h1>" in html and "<title>Build c0ffee1 · Pages</title>" in html
    assert _hrefs(html) == [
        "/options/?direction=a",
        "/options/?direction=b",
        "/",
        "/feedback-item/",
        "/feedback-item/?state=default",
        "/feedback-item/?state=confirm%20new",
        "/q/?tab=1",
        "/q/?tab=1&amp;state=a%26b",
    ]
    for words in (">Pages<", "3 pages", ">Header<", "2 directions", 'aria-label="States of Feedback item"',
                  "/projects/[id]/feedback/[item]", ">Calm<", ">All pages<"):
        assert words in html, words
    assert "<script" not in html and ">This round<" not in html


def test_a_round_lists_only_its_pages_with_no_whole_design():
    html = render(FULL, title="Build c0ffee1")
    assert _hrefs(html) == [
        "/feedback-item/",
        "/feedback-item/?state=default",
        "/feedback-item/?state=confirm%20new",
    ]
    for words in (">This round<", "1 page<"):
        assert words in html, words
    assert ">Header<" not in html and ">All pages<" not in html  # the round does not name the options or /
    for words in ("whole design", "Every page", "_pages"):
        assert words not in html, words


def test_a_round_lists_its_pages_in_the_rounds_order():
    html = render({**FULL, "round": {"pages": ["/q/?tab=1", "/feedback-item/", "/q/?tab=1"]}}, title="t")
    assert [h for h in _hrefs(html) if "state=" not in h] == ["/q/?tab=1", "/feedback-item/"]
    assert "2 pages<" in html

    old = render({**FULL, "round": {"pages": ["/feedback-item/", "/q/?tab=1"]}}, title="t")
    assert [h for h in _hrefs(old) if "state=" not in h] == ["/feedback-item/", "/q/?tab=1"]


def _numbered(html: str) -> list[tuple[str, str]]:
    """Each page and state as it stands in the list: the number, then the link's own text."""

    return re.findall(r'<span class="meta[^"]*">(\d+)</span><a [^>]*>([^<]*)</a>', html)


def test_each_page_and_state_stands_after_its_number_in_the_frames_order():
    def page(name: str, order: int | None, *states: str) -> dict:
        numbers = [{} if order is None else {"order": 10 - i} for i, _ in enumerate(states)]
        return {"name": name, "entry": f"/{name}/", **({} if order is None else {"order": order}),
                "states": [{"key": s, "label": s.upper(), **n} for s, n in zip(states, numbers)]}

    # By their `order`, counted from 1 whatever the numbers are; a page with no states has its number alone.
    pages = [page("late", 9, "c", "b", "a"), page("bare", 7), page("early", 2, "y", "x")]
    assert _numbered(render({"pages": pages}, title="t", frame=True)) == [
        ("1", "early"), ("1", "X"), ("2", "Y"), ("2", "bare"), ("3", "late"), ("1", "A"), ("2", "B"), ("3", "C"),
    ]
    # A build stored before the numbers were required: as the file lists them.
    old = [page("late", None, "c", "b"), page("early", None)]
    assert _numbered(render({"pages": old}, title="t")) == [("1", "late"), ("1", "C"), ("2", "B"), ("2", "early")]
    # A round: its pages in its order; the states it names first, in its order, one count over them and the rest.
    round_ = {"pages": ["/late/", "/early/"], "states": {"/late/": ["c", "a", "c"]}}
    assert _numbered(render({"pages": pages, "round": round_}, title="t", frame=True)) == [
        ("1", "late"), ("1", "C"), ("2", "A"), ("3", "B"), ("2", "early"), ("1", "X"), ("2", "Y"),
    ]


def test_a_changed_versions_states_are_counted_as_the_frame_counts_them():
    """The changed states first (the round's before others), then the round's others, then the rest: as ``stateTiers``."""

    from server.design_serve import _page_list

    page = {"name": "P", "entry": "/p/", "states": [{"key": k, "label": k.upper()} for k in "abcde"]}
    round_ = {"pages": ["/p/"], "states": {"/p/": ["d", "b", "c"]}}

    def listed(manifest: dict, *changed: str, revises: str | None = "older") -> str:
        build = SimpleNamespace(manifest=manifest, title=None, source_commit=None, id="babcdefghijk", revises=revises,
                                changes={"pages": ["/p/"], "states": {"/p/": list(changed)} if changed else {}})
        numbered = _numbered(_page_list(SimpleNamespace(build=build), frame=True).body.decode())
        assert [n for n, _ in numbered] == ["1", "1", "2", "3", "4", "5"]
        return "".join(label for _, label in numbered[1:])

    assert listed({"pages": [page], "round": round_}, "a", "c") == "CADBE"
    assert listed({"pages": [page]}, "d", "b") == "DBACE"
    # A page changed whole names no state; a first version has no changes.
    assert listed({"pages": [page], "round": round_}) == "DBCAE"
    assert listed({"pages": [page]}, "d", revises=None) == "ABCDE"


def test_render_has_no_whole_design_list():
    import inspect

    from server.design import share_list

    assert "whole" not in inspect.signature(render).parameters and not hasattr(share_list, "WHOLE")


def test_a_round_shows_the_options_only_when_it_names_them():
    named = {**FULL, "round": {"pages": ["/feedback-item/", "/options/"]}}
    html = render(named, title="t")
    assert _hrefs(html)[:2] == ["/options/?direction=a", "/options/?direction=b"] and ">This round<" in html

    only = render({**FULL, "round": {"pages": ["/options/"]}}, title="t")
    assert ">The options above<" in only and 'class="row design-page"' not in only
    assert _hrefs(only) == ["/options/?direction=a", "/options/?direction=b"]


def test_no_valid_round_lists_every_page():
    for round_ in (None, {}, {"pages": []}, {"pages": "x"}, {"pages": [1, None]}, {"pages": ["/missing/"]}, "r"):
        html = render({**FULL, "round": round_}, title="t")
        assert ">Pages<" in html and "3 pages" in html and "_pages" not in html, round_


def test_a_manifest_lacking_states_route_or_options_still_renders():
    html = render({"pages": [{"name": "Home", "entry": "/"}, {"name": "One", "entry": "/one/"}]}, title="Build x")
    assert _hrefs(html) == ["/", "/one/"]
    assert "2 pages" in html and "Options" not in html and "States of" not in html and 'class="mono' not in html
    one = render({"pages": [{"entry": "/only/"}]}, title="Build x")
    assert "1 page<" in one and ">/only/<" in one  # a page with no name is named by its entry


def test_options_with_no_valid_direction_link_once_to_the_options_page():
    html = render({"options": {"entry": "/options/", "directions": [{"key": "a", "label": "A", "entry": "//evil"}]}}, title="t")
    assert _hrefs(html) == ["/options/"] and ">Options<" in html and "0 directions" in html
    assert "This build lists no pages." not in html and ">Pages<" not in html


def test_every_manifest_string_is_escaped():
    evil = '<img src=x onerror=alert(1)>"'
    html = render(
        {
            "pages": [
                {
                    "name": evil,
                    "route": evil,
                    "entry": '/a"b/<x>',
                    "states": [{"key": '"><script>', "label": evil}],
                }
            ],
            "options": {"name": evil, "entry": "/o/", "directions": [{"key": "k", "label": evil, "entry": "/o/?d='x'"}]},
        },
        title=evil,
    )
    assert "<img" not in html and "<script" not in html and evil not in html and "<x>" not in html
    assert "&lt;img src=x onerror=alert(1)&gt;&quot;" in html
    assert 'href="/a&quot;b/&lt;x&gt;"' in html
    assert "state=%22%3E%3Cscript%3E" in html
    assert "href=\"/o/?d=&#x27;x&#x27;\"" in html


def test_entries_that_are_not_paths_on_the_host_are_dropped():
    bad = ["https://evil.example/", "//evil.example/", "/\\evil", "relative/", "/a\x01b", "/a\x7fb", "", None, 3]
    manifest = {
        "pages": [{"name": f"bad{i}", "entry": e} for i, e in enumerate(bad)]
        + ["not a dict", {"name": "Good", "entry": "/good/", "states": ["x", {"key": 1, "label": "n"}, {"key": "ok"}]}],
        "options": {"name": "Opts", "entry": "/o/", "directions": [{"key": "a", "label": "A", "entry": e} for e in bad]
                    + [{"key": "b", "label": "B", "entry": "/o/?direction=b"}, {"label": "C", "entry": "/o/?c"}]},
    }
    html = render(manifest, title="t")
    assert _hrefs(html) == ["/o/?direction=b", "/good/"]
    assert "bad" not in html and "1 page<" in html and "1 directions" in html and "States of" not in html


def test_entries_the_host_answers_itself_are_dropped():
    # A build published before the upload refused them may still name one: the host answers that
    # path itself (this list, a ticket, a share link, its health), so the list never links there.
    reserved = ["/_pages", "/%5Fpages", "/%5fpages?x=1", "/_pages#top", "/_open", "/_open?t=x", "/_share/tok", "/_healthz"]
    manifest = {
        "pages": [{"name": f"Zres{i}", "entry": e} for i, e in enumerate(reserved)]
        + [{"name": "Beside", "entry": "/_pages/"}, {"name": "Good", "entry": "/good/"}],
        "options": {"name": "Opts", "entry": "/o/", "directions": [{"key": f"k{i}", "label": f"Zdir{i}", "entry": e}
                                                                    for i, e in enumerate(reserved)]
                    + [{"key": "b", "label": "B", "entry": "/o/?direction=b"}]},
    }
    html = render(manifest, title="t")
    assert _hrefs(html) == ["/o/?direction=b", "/_pages/", "/good/"]
    assert "Zres" not in html and "Zdir" not in html and "2 pages" in html and "1 directions" in html
    reserved_options = render({"pages": [{"entry": "/"}], "options": {"name": "Opts", "entry": "/_pages", "directions": []}}, title="t")
    assert _hrefs(reserved_options) == ["/"] and "Opts" not in reserved_options


def test_nothing_left_says_so_in_one_line():
    for manifest in ({}, {"pages": []}, {"pages": [{"entry": "//x"}], "options": {"entry": "x"}}, None, [], "pages"):
        html = render(manifest, title="Build abc")
        assert "This build lists no pages." in html and "<a " not in html, manifest


def test_host_paths_and_the_title():
    assert is_host_path("/") and is_host_path("/a/?state=b")
    assert not any(is_host_path(v) for v in ("//a", "a/", "/\\", "/\n", None, 1))
    assert build_title("c0ffee1234", "babc") == "Build c0ffee1"
    assert build_title(None, "babcdefghijk") == "Build babcdefg"


def test_with_the_frame_each_page_and_state_opens_in_it_and_the_directions_stay_the_builds():
    """The host serves the review frame: a page's link and its states' open the frame there (``frame_href``, each
    value escaped as ``encodeURIComponent`` does); the options' directions stay links to the build's own pages."""

    html = render({k: v for k, v in FULL.items() if k != "round"}, title="Build c0ffee1", frame=True)
    assert _hrefs(html) == [
        "/options/?direction=a",
        "/options/?direction=b",
        "/_review/?page=%2F",
        "/_review/?page=%2Ffeedback-item%2F",
        "/_review/?page=%2Ffeedback-item%2F&amp;state=default",
        "/_review/?page=%2Ffeedback-item%2F&amp;state=confirm%20new",
        "/_review/?page=%2Fq%2F%3Ftab%3D1",
        "/_review/?page=%2Fq%2F%3Ftab%3D1&amp;state=a%26b",
    ]
    round_ = render(FULL, title="Build c0ffee1", frame=True)
    assert _hrefs(round_) == [
        "/_review/?page=%2Ffeedback-item%2F",
        "/_review/?page=%2Ffeedback-item%2F&amp;state=default",
        "/_review/?page=%2Ffeedback-item%2F&amp;state=confirm%20new",
    ]
    assert frame_href("/a b/", "x'y") == "/_review/?page=%2Fa%20b%2F&state=x'y"


def test_subtitle_renders_meta_mono_under_h1_for_titled_builds_and_omits_when_none():
    titled = render(FULL, title="Header & Navigation", subtitle="Build c0ffee1")
    assert "<h1>Header &amp; Navigation</h1><p class=\"meta mono\">Build c0ffee1</p>" in titled
    assert "<title>Header &amp; Navigation · Pages</title>" in titled

    escaped = render(FULL, title="<b>Round</b>", subtitle="<script>x</script>")
    assert "<h1>&lt;b&gt;Round&lt;/b&gt;</h1><p class=\"meta mono\">&lt;script&gt;x&lt;/script&gt;</p>" in escaped

    untitled = render({"pages": [{"name": "Home", "entry": "/"}]}, title="Build c0ffee1", subtitle=None)
    assert "<h1>Build c0ffee1</h1>" in untitled
    assert 'class="meta mono"' not in untitled
