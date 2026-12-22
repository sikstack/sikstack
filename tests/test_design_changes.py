"""Unit tests for ``server.design.changes``: title normalization and deterministic manifest diffing."""

from __future__ import annotations

import pytest

from server.design.changes import (
    MAX_TITLE_CHARS,
    ChangeRefused,
    compute_changes,
    inherit_round,
    normalize_title,
    resolve_title,
    validate_explicit_changes,
)

BASE_MANIFEST = {
    "$design": "sikstack-design-build",
    "pages": [
        {"name": "All pages", "entry": "/"},
        {
            "name": "System",
            "route": "/system",
            "entry": "/system/",
            "states": [
                {"key": "empty", "label": "Empty"},
                {"key": "full", "label": "Full"},
            ],
        },
        {
            "name": "Feedback",
            "entry": "/feedback/",
            "states": [{"key": "default", "label": "Default"}],
        },
    ],
    "options": {
        "name": "Header",
        "entry": "/options/",
        "directions": [
            {"key": "a", "label": "Calm", "entry": "/options/?direction=a"},
            {"key": "b", "label": "Loud", "entry": "/options/?direction=b"},
        ],
    },
    "round": {"pages": ["/feedback/", "/system/"]},
}


def test_normalize_title_trims_collapses_and_rejects_bad_inputs():
    assert normalize_title(None) is None
    assert normalize_title("") is None
    assert normalize_title("   \t\n\u2028  ") is None
    assert normalize_title("  Header\n  polish\tround 2 ") == "Header polish round 2"
    assert normalize_title("a" * MAX_TITLE_CHARS) == "a" * MAX_TITLE_CHARS
    assert normalize_title("  " + "a" * MAX_TITLE_CHARS + "  ") == "a" * MAX_TITLE_CHARS
    assert normalize_title("디자인 라운드 이름 개선") == "디자인 라운드 이름 개선"

    for bad in (
        123,
        ["title"],
        "a" * (MAX_TITLE_CHARS + 1),
        "bad\x00null",
        "bad\x07bell",
        "bad\x1fsep",
        "bad\x7fdel",
        "bad\x9fc1",
        "bad\ud800surrogate",
    ):
        with pytest.raises(ChangeRefused):
            normalize_title(bad)


def test_resolve_title_precedence_and_inheritance():
    manifest_with_title = {**BASE_MANIFEST, "round": {"pages": ["/feedback/"], "title": "From Manifest"}}
    assert resolve_title("From Query", manifest_with_title, "From Parent") == "From Query"
    assert resolve_title("   ", manifest_with_title, "From Parent") == "From Manifest"
    assert resolve_title(None, manifest_with_title, "From Parent") == "From Manifest"
    assert resolve_title(None, BASE_MANIFEST, "From Parent") == "From Parent"
    assert resolve_title("", BASE_MANIFEST, "From Parent") == "From Parent"
    assert resolve_title(None, BASE_MANIFEST, None) is None

    bad_manifest = {**BASE_MANIFEST, "round": {"pages": ["/feedback/"], "title": "x" * 121}}
    with pytest.raises(ChangeRefused):
        resolve_title(None, bad_manifest, "Parent")


def test_validate_explicit_changes_accepts_valid_and_rejects_invalid():
    assert validate_explicit_changes(None, BASE_MANIFEST) is None
    assert validate_explicit_changes({}, BASE_MANIFEST) is None
    assert validate_explicit_changes({"pages": [], "states": {}}, BASE_MANIFEST) is None

    # Round including options accepts options and round pages, deduplicating entries and states.
    with_options_round = {**BASE_MANIFEST, "round": {"pages": ["/feedback/", "/system/", "/options/"]}}
    valid = validate_explicit_changes(
        {
            "pages": ["/options/", "/options/"],
            "states": {"/system/": ["full", "full", "empty"]},
        },
        with_options_round,
    )
    assert valid == {
        "pages": ["/options/", "/system/"],
        "states": {"/system/": ["full", "empty"]},
    }

    # Manifest without a round accepts any kept page and options.
    no_round = {k: v for k, v in BASE_MANIFEST.items() if k != "round"}
    assert validate_explicit_changes({"pages": ["/", "/options/"]}, no_round) == {
        "pages": ["/", "/options/"],
        "states": {},
    }

    for bad in (
        "not-a-dict",
        ["/system/"],
        {"pages": ["/system/"], "extra": 1},
        {"pages": "/system/"},
        {"pages": [1]},
        {"pages": ["/unknown/"]},
        {"pages": ["/"]},  # exists in manifest.pages, outside BASE_MANIFEST's round
        {"pages": ["/options/"]},  # exists in manifest.options, outside BASE_MANIFEST's round
        {"states": ["full"]},
        {"states": {"/unknown/": ["full"]}},
        {"states": {"/options/": ["a"]}},
        {"states": {"/system/": "full"}},
        {"states": {"/system/": [1]}},
        {"states": {"/system/": ["missing"]}},
    ):
        with pytest.raises(ChangeRefused):
            validate_explicit_changes(bad, BASE_MANIFEST)


def test_validate_explicit_changes_refuses_out_of_round_states():
    narrow_round = {**BASE_MANIFEST, "round": {"pages": ["/feedback/"]}}
    with pytest.raises(ChangeRefused, match="outside this round"):
        validate_explicit_changes({"pages": ["/system/"]}, narrow_round)
    with pytest.raises(ChangeRefused, match="outside this round"):
        validate_explicit_changes({"states": {"/system/": ["full"]}}, narrow_round)
    with pytest.raises(ChangeRefused, match="outside this round"):
        validate_explicit_changes({"pages": ["/options/"]}, narrow_round)


def test_compute_changes_returns_none_on_v1_or_empty_diff():
    explicit = {"pages": ["/feedback/"], "states": {"/system/": ["full"]}}
    assert compute_changes(BASE_MANIFEST, None, explicit) is None
    assert compute_changes(BASE_MANIFEST, BASE_MANIFEST, None) is None
    assert compute_changes(BASE_MANIFEST, BASE_MANIFEST, {"pages": [], "states": {}}) is None


def test_compute_changes_unions_explicit_and_structural_manifest_diff():
    base_with_options = {**BASE_MANIFEST, "round": {"pages": ["/feedback/", "/system/", "/options/"]}}
    new_manifest = {
        **base_with_options,
        "pages": [
            {"name": "All pages", "entry": "/"},
            {
                "name": "System",
                "route": "/system",
                "entry": "/system/",
                "states": [
                    {"key": "empty", "label": "Empty state"},  # relabeled
                    {"key": "full", "label": "Full"},
                    {"key": "error", "label": "Error"},  # added
                ],
            },
            {
                "name": "Feedback",
                "entry": "/feedback/",
                "states": [{"key": "default", "label": "Default"}],
            },
            {
                "name": "New Page",
                "entry": "/new/",
                "states": [{"key": "one", "label": "One"}],
            },
        ],
        "options": {
            "name": "Header",
            "entry": "/options/",
            "directions": [
                {"key": "a", "label": "Calm (v2)", "entry": "/options/?direction=a"},  # relabeled
                {"key": "b", "label": "Loud", "entry": "/options/?direction=b"},
            ],
        },
        "round": {"pages": ["/feedback/", "/system/", "/new/", "/options/"]},
    }
    explicit = {"pages": ["/feedback/"], "states": {"/system/": ["full"]}}
    got = compute_changes(new_manifest, base_with_options, explicit)
    # Round order preserved (/feedback/, /system/, /new/), options last (/options/).
    assert got == {
        "pages": ["/feedback/", "/system/", "/new/", "/options/"],
        "states": {"/system/": ["full", "empty", "error"]},
    }


def test_compute_changes_scopes_to_round_and_ignores_pages_entering_it():
    v1 = {
        "$design": "sikstack-design-build",
        "pages": [
            {"name": "Feedback", "entry": "/feedback/", "states": [{"key": "open", "label": "Open"}]},
            {"name": "Unrelated", "entry": "/unrelated/", "states": [{"key": "a", "label": "A"}]},
        ],
        "options": {
            "name": "Header",
            "entry": "/options/",
            "directions": [{"key": "a", "label": "Calm", "entry": "/options/?direction=a"}],
        },
        "round": {"pages": ["/feedback/"]},
    }
    # Out-of-round churn (new state on /unrelated/, new page /other-new/, new option direction) -> None.
    v2_churn = {
        **v1,
        "pages": [
            {"name": "Feedback", "entry": "/feedback/", "states": [{"key": "open", "label": "Open"}]},
            {
                "name": "Unrelated",
                "entry": "/unrelated/",
                "states": [{"key": "a", "label": "A"}, {"key": "b", "label": "B"}],
            },
            {"name": "Other New", "entry": "/other-new/", "states": []},
        ],
        "options": {
            "name": "Header",
            "entry": "/options/",
            "directions": [
                {"key": "a", "label": "Calm", "entry": "/options/?direction=a"},
                {"key": "b", "label": "Loud", "entry": "/options/?direction=b"},
            ],
        },
        "round": {"pages": ["/feedback/"]},
    }
    assert compute_changes(v2_churn, v1, None) is None

    # A page or the options the parent drew outside its round is no change when it enters the round, or when the
    # revision has no round at all; a flag still marks it.
    v2_expand_page = {**v1, "round": {"pages": ["/feedback/", "/unrelated/"]}}
    assert compute_changes(v2_expand_page, v1, None) is None
    assert compute_changes(v2_expand_page, v1, {"pages": ["/unrelated/"], "states": {}}) == {
        "pages": ["/unrelated/"],
        "states": {},
    }
    assert compute_changes({**v1, "round": {"pages": ["/feedback/", "/options/"]}}, v1, None) is None
    assert compute_changes({k: v for k, v in v1.items() if k != "round"}, v1, None) is None

    # What the parent never drew is a change once the round shows it.
    shown = {**v2_churn, "round": {"pages": ["/feedback/", "/unrelated/", "/other-new/", "/options/"]}}
    assert compute_changes(shown, v1, None) == {
        "pages": ["/unrelated/", "/other-new/", "/options/"],
        "states": {"/unrelated/": ["b"]},
    }


def test_compute_changes_names_no_state_for_a_page_flagged_whole():
    more = {**BASE_MANIFEST, "pages": [dict(p) for p in BASE_MANIFEST["pages"]]}
    more["pages"][1]["states"] = [*more["pages"][1]["states"], {"key": "error", "label": "Error"}]
    # Naming the added state alone would read as the rest of the page unchanged.
    assert compute_changes(more, BASE_MANIFEST, {"pages": ["/system/"], "states": {}}) == {
        "pages": ["/system/"],
        "states": {},
    }
    assert compute_changes(more, BASE_MANIFEST, {"pages": ["/system/"], "states": {"/system/": ["full"]}}) == {
        "pages": ["/system/"],
        "states": {"/system/": ["full", "error"]},
    }
    assert compute_changes(more, BASE_MANIFEST, None) == {"pages": ["/system/"], "states": {"/system/": ["error"]}}


def test_inherit_round_keeps_the_parents_round_and_adds_changed_pages():
    parent = {
        **BASE_MANIFEST,
        "round": {
            "pages": ["/system/", "/options/", "/gone/"],
            "states": {"/system/": ["full", "lost"], "/gone/": ["x"]},
            "title": "Parent",
        },
    }
    bare = {k: v for k, v in BASE_MANIFEST.items() if k != "round"}
    assert inherit_round(bare, parent)["round"] == {
        "pages": ["/system/", "/options/"],
        "states": {"/system/": ["full"]},
    }
    # A changed page outside the inherited round joins it before the options; title and changes stay the build's own.
    changes = {"pages": ["/feedback/", "/system/"], "states": {"/": ["zz"]}}
    revised = inherit_round({**bare, "round": {"title": "Mine", "changes": changes}}, parent)
    assert revised["round"] == {
        "pages": ["/system/", "/feedback/", "/", "/options/"],
        "states": {"/system/": ["full"]},
        "title": "Mine",
        "changes": changes,
    }
    assert "round" not in bare

    # A state this version adds, or names changed, joins the page's round states: the next version inherits it.
    grown = {**bare, "pages": [dict(p) for p in bare["pages"]]}
    grown["pages"][1]["states"] = [*grown["pages"][1]["states"], {"key": "error", "label": "Error"}]
    grown["round"] = {"changes": {"states": {"/system/": ["empty"]}}}
    first = inherit_round(grown, parent)
    assert first["round"]["states"] == {"/system/": ["full", "empty", "error"]}
    again = inherit_round({k: v for k, v in grown.items() if k != "round"}, first)
    assert again["round"]["states"] == {"/system/": ["full", "empty", "error"]}

    # What the build adds joins the round flagged or not, options last, and is marked changed.
    no_options = {k: v for k, v in parent.items() if k != "options"}
    no_options["round"] = {"pages": ["/system/"]}
    added = {**bare, "pages": [*bare["pages"], {"name": "New", "entry": "/new/"}]}
    for flags in ({}, {"round": {"changes": {"pages": ["/system/"]}}}):
        kept = inherit_round({**added, **flags}, no_options)
        assert kept["round"]["pages"] == ["/system/", "/new/", "/options/"]
        marked = compute_changes(kept, no_options, kept["round"].get("changes"))
        assert marked["pages"][-2:] == ["/new/", "/options/"]

    # Its own round, a first version, a parent without a round, or nothing left of the parent's: unchanged.
    for manifest, before in (
        (BASE_MANIFEST, parent),
        (bare, None),
        (bare, bare),
        (bare, {**bare, "pages": [{"name": "Gone", "entry": "/gone/"}], "round": {"pages": ["/gone/"]}}),
    ):
        assert inherit_round(manifest, before) is manifest

    # A malformed change list is not read here: validation still refuses it.
    odd = inherit_round({**bare, "round": {"changes": {"pages": "/feedback/"}}}, parent)
    assert odd["round"]["pages"] == ["/system/", "/options/"]
    with pytest.raises(ChangeRefused):
        validate_explicit_changes(odd["round"]["changes"], odd)


def test_compute_changes_detects_added_options_page_and_added_direction():
    no_round = {k: v for k, v in BASE_MANIFEST.items() if k != "round"}
    without_options = {k: v for k, v in no_round.items() if k != "options"}
    assert compute_changes(no_round, without_options, None) == {
        "pages": ["/options/"],
        "states": {},
    }

    added_dir = {
        **no_round,
        "options": {
            **no_round["options"],
            "directions": [
                *no_round["options"]["directions"],
                {"key": "c", "label": "Compact", "entry": "/options/?direction=c"},
            ],
        },
    }
    assert compute_changes(added_dir, no_round, None) == {
        "pages": ["/options/"],
        "states": {},
    }
