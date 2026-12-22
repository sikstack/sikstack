"""The runner's log: the `claimed` line names the voice and profile it was asked for, and
no line ever carries the document's text or the key. Drives Runner.handle with a fake API
and a fake voice (no model load, no ffmpeg)."""
import numpy as np
import pytest

import listen_runner.__main__ as runner_main
from listen_runner.api import Reply
from listen_runner.voice import Voice

PROFILE = "libra-0.3b/aac-lc-48k-mono"
KEY = "vk_secret_key_never_logged"
TEXT = "A sentence only the listener should ever see."


class FakeLibra:
    sample_rate = 24000
    languages = ["en", "ko"]

    def synthesize(self, text, voice=None, lang="auto", seed=0, gap=0.3):
        return np.ones(len(text), dtype=np.float32)


class FakeVoice(Voice):
    def __init__(self):
        super().__init__(seed=0)
        self._model = FakeLibra()

    def peak_gb(self) -> float:  # the real one asks MLX
        return 0.0


class FakeApi:
    def __init__(self):
        self.calls = []

    def heartbeat(self, job):
        return Reply(200, {})

    def upload(self, part_key, data, seconds):
        self.calls.append("upload")
        return Reply(201, {})

    def finish(self, job, seconds, segment_seconds):
        self.calls.append("finish")
        return Reply(200, {"seconds": seconds, "units": []})

    def fail(self, job, error):
        self.calls.append("fail")
        return Reply(200, {"state": "failed"})


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.setattr(runner_main, "find_ffmpeg", lambda explicit=None: "/nonexistent/ffmpeg")
    monkeypatch.setattr(runner_main, "encode_part", lambda ffmpeg, audio, sr, tmp: b"m4a")
    cfg = runner_main.Config(url="http://kb.invalid", key=KEY, poll_s=30.0, pause_s=0.35,
                             section_pause_s=0.9, sentence_gap_s=0.3, idle_unload_s=1800.0,
                             seed=0, model="fake", ffmpeg=None)
    r = runner_main.Runner(cfg)
    r.api = FakeApi()
    r.voice = FakeVoice()
    return r


def job(voice, profile=PROFILE):
    return {"job": "j1", "part_key": "abcdef0123456789", "lang": "en", "voice": voice,
            "profile": profile, "segments": [{"text": TEXT}], "attempt": 1, "max_attempts": 3,
            "est_seconds": 4, "lease_seconds": 600}


def claimed_line(out: str) -> str:
    lines = [ln for ln in out.splitlines() if ln.split(" ", 2)[1:2] == ["claimed"]]
    assert len(lines) == 1, out
    return lines[0]


@pytest.mark.parametrize("voice", ["libra-maya", "libra-sam"])
def test_claimed_names_the_voice_and_profile(runner, capsys, voice):
    assert runner.handle(job(voice)) == "finished"
    out = capsys.readouterr().out
    fields = claimed_line(out).split(" ")[2:]
    assert f"voice={voice}" in fields
    assert f"profile={PROFILE}" in fields
    # the fields it carried before stay as they were
    for f in ("job=j1", "part=abcdef012345", "lang=en", "segments=1", "attempt=1/3", "est_s=4"):
        assert f in fields
    assert TEXT not in out and KEY not in out


def test_a_refused_voice_is_named_too(runner, capsys):
    assert runner.handle(job("libra-nina", "ming3-0.5b/aac-lc-48k-mono")) == "failed"
    out = capsys.readouterr().out
    fields = claimed_line(out).split(" ")[2:]
    assert "voice=libra-nina" in fields and "profile=ming3-0.5b/aac-lc-48k-mono" in fields
    assert runner.api.calls == ["fail"]
    assert TEXT not in out and KEY not in out
