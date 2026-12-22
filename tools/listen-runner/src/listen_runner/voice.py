"""Libra-TTS 0.3B on MLX: loaded once, lazily, and unloaded after a long idle.

The claim's ``voice`` and ``profile`` are inside every part key, so the runner renders
exactly the pairs it knows and refuses any other (``Unsupported`` → the job's ``fail``).
"""
from __future__ import annotations

import gc
import time
from typing import Callable, Optional

import numpy as np

# The claim's voice → Libra's own voice name.
VOICES = {"libra-maya": "maya", "libra-sam": "sam"}
# The profiles this runner encodes to (B2's packaging pin; the server's KB_LISTEN_PROFILE).
PROFILES = {"libra-0.3b/aac-lc-48k-mono"}
# The weights, pinned: the repo id and its revision, and the files the MLX backend reads.
MODEL_REPO = "Ekam/Libra-TTS"
MODEL_REVISION = "a29b9e64155bffd08966f180502ca412cb358c92"
DEFAULT_MODEL = f"{MODEL_REPO}@{MODEL_REVISION}"
ALLOW_PATTERNS = ["config.json", "tokenizer.json", "frontend/*", "model.safetensors", "codec.safetensors"]
# Languages Libra reads sentence by sentence by script ("auto": Latin = English, Hangul = Korean).
AUTO_LANGS = {"ko", "en"}


class Unsupported(Exception):
    """The claim asks for a voice or profile this runner cannot render."""


class Lost(Exception):
    """The lease was lost while rendering: drop the job without calling fail."""


def check_supported(voice: str, profile: str) -> str:
    if voice not in VOICES:
        raise Unsupported(f"this runner renders voice {sorted(VOICES)}, not {voice!r}")
    if profile not in PROFILES:
        raise Unsupported(f"this runner encodes profile {sorted(PROFILES)}, not {profile!r}")
    return VOICES[voice]


def libra_lang(lang: str, known: Optional[set] = None) -> str:
    """The claim's document language → Libra's ``lang``: ``auto`` for Korean and English
    (a Korean text with English terms reads each sentence by its script), any other
    language Libra knows as is, and ``auto`` for one it does not."""
    code = (lang or "").strip().lower().replace("_", "-").split("-")[0]
    if not code or code in AUTO_LANGS:
        return "auto"
    if known is not None and code not in known:
        return "auto"
    return code


def split_model(model: str) -> tuple[str, Optional[str]]:
    """``repo@revision`` → (repo, revision); a bare repo id or a local folder has none."""
    repo, sep, rev = model.partition("@")
    return (repo, rev) if sep and rev else (model, None)


class Voice:
    def __init__(self, model_id: str = DEFAULT_MODEL, seed: int = 0):
        self.model_id = model_id
        self.seed = seed
        self._model = None
        self.last_used = time.monotonic()
        self.load_seconds: Optional[float] = None

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def resolve(self) -> str:
        """The model folder: a local folder as is, else the pinned snapshot from the
        Hugging Face cache, online only when the cache misses it."""
        import os

        if os.path.isfile(os.path.join(self.model_id, "config.json")):
            return self.model_id
        from huggingface_hub import snapshot_download

        repo, rev = split_model(self.model_id)
        kw = dict(revision=rev, allow_patterns=ALLOW_PATTERNS)
        try:  # the weights are in the Hugging Face cache: load offline
            return snapshot_download(repo, local_files_only=True, **kw)
        except Exception:
            return snapshot_download(repo, **kw)

    def load(self):
        if self._model is None:
            from libra_tts import LibraTTS

            t0 = time.perf_counter()
            self._model = LibraTTS(model=self.resolve(), backend="mlx")
            self.load_seconds = time.perf_counter() - t0
        self.last_used = time.monotonic()
        return self._model

    def unload(self) -> None:
        if self._model is None:
            return
        self._model = None
        gc.collect()
        import mlx.core as mx

        mx.clear_cache()

    @property
    def sample_rate(self) -> int:
        return int(self.load().sample_rate)

    def peak_gb(self) -> float:
        import mlx.core as mx

        return round(mx.get_peak_memory() / 1e9, 2)

    def render(self, text: str, voice_name: str, lang: str, gap: float,
               check: Callable[[], None]) -> np.ndarray:
        """One segment's speech (float32 mono, the model's rate) from one ``synthesize``
        call; Libra splits it into utterances joined by ``gap`` s. ``check`` runs before
        the call and raises ``Lost`` to abandon the job."""
        m = self.load()
        text = " ".join(text.split())
        check()
        if not text:
            return np.zeros(0, dtype=np.float32)
        audio = m.synthesize(text, voice=voice_name, lang=libra_lang(lang, set(m.languages)),
                             seed=self.seed, gap=gap)
        self.last_used = time.monotonic()
        return np.asarray(audio, dtype=np.float32).reshape(-1)
