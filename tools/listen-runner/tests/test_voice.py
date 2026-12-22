"""The voice: the ids it renders, one Libra call per segment, and the language it passes."""
import numpy as np
import pytest

from listen_runner.voice import Unsupported, Voice, check_supported

PROFILE = "libra-0.3b/aac-lc-48k-mono"


def test_the_two_libra_voices_are_supported():
    assert check_supported("libra-maya", PROFILE) == "maya"
    assert check_supported("libra-sam", PROFILE) == "sam"


@pytest.mark.parametrize("voice, profile", [
    ("ming3-us_emma", PROFILE),
    ("libra-nina", PROFILE),
    ("", PROFILE),
    ("libra-maya", "ming3-0.5b/aac-lc-48k-mono"),
    ("libra-maya", ""),
])
def test_anything_else_is_unsupported(voice, profile):
    with pytest.raises(Unsupported):
        check_supported(voice, profile)


class FakeLibra:
    sample_rate = 24000
    languages = ["ar", "de", "en", "es", "fr", "ko", "zh"]

    def __init__(self):
        self.calls = []

    def synthesize(self, text, voice=None, lang="auto", seed=0, gap=0.3):
        self.calls.append(dict(text=text, voice=voice, lang=lang, seed=seed, gap=gap))
        return np.ones(len(text), dtype=np.float32)


def fake_voice(seed=7):
    v = Voice(seed=seed)
    v._model = FakeLibra()
    return v


LONG_KO = " ".join(["아주 긴 문장이 마침표도 없이 계속 이어지고 있습니다"] * 12)  # well past any old pack cap


@pytest.mark.parametrize("text", [
    "짧은 문장 하나.",
    LONG_KO,
    "오늘은 비가 왔다. 내일은 맑을까요? 정말 좋겠어요! 그럼 다시 만나요.",
    "Listen reads this aloud. It is one segment, and the voice splits it itself! Fine?",
    "Claude Code의 MCP 서버는 HTTP로 연결됩니다.",
])
def test_one_segment_is_one_synthesize_call(text):
    v = fake_voice(seed=7)
    checks = []
    out = v.render(text, "maya", "ko", 0.3, lambda: checks.append(1))
    m = v._model
    assert len(m.calls) == 1
    call = m.calls[0]
    assert call["text"] == " ".join(text.split())
    assert call["voice"] == "maya" and call["seed"] == 7 and call["gap"] == 0.3
    assert checks == [1]
    assert out.dtype == np.float32 and out.ndim == 1


def test_gap_and_seed_pass_through():
    v = fake_voice(seed=3)
    v.render("Hello there.", "sam", "en", 0.45, lambda: None)
    assert v._model.calls[0]["gap"] == 0.45 and v._model.calls[0]["seed"] == 3


def test_check_raising_stops_before_the_call():
    class Gone(Exception):
        pass

    v = fake_voice()

    def check():
        raise Gone()

    with pytest.raises(Gone):
        v.render("Hello.", "maya", "en", 0.3, check)
    assert v._model.calls == []


@pytest.mark.parametrize("lang, expected", [
    ("ko", "auto"), ("en", "auto"), ("ko-KR", "auto"), ("EN", "auto"), ("", "auto"),
    ("es", "es"), ("fr", "fr"), ("xx", "auto"),
])
def test_language(lang, expected):
    v = fake_voice()
    v.render("Hola.", "maya", lang, 0.3, lambda: None)
    assert v._model.calls[0]["lang"] == expected
