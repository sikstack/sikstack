"""The section heuristic: a short line without closing punctuation reads as a heading."""
from listen_runner.split import looks_like_heading


def test_short_unpunctuated_line_is_a_heading():
    assert looks_like_heading("Listen in two voices")
    assert looks_like_heading("두 목소리로 듣기")


def test_sentences_and_long_lines_are_not_headings():
    assert not looks_like_heading("This is a sentence.")
    assert not looks_like_heading("오늘은 비가 왔다.")
    assert not looks_like_heading(" ".join(["word"] * 13))
    assert not looks_like_heading("")
