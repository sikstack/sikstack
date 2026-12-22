#!/usr/bin/env python3
"""Render the short's voice: one Ming-3.0 0.5B clip per spoken line, in one speaker.

Runs in this folder's own uv project (pyproject.toml, uv.lock: mlx-audio, scipy), from
the project folder:

    uv run --frozen --project . python tools/voice.py [--force]

The delivery is the freeform excited-YouTuber `instruct` with an empty speaker slot,
seed 0. That delivery has no fixed speaker, so the hook line (l01) is rendered first
and every other line clones it (`ref_audio` + `ref_text`, the instruct kept). Each
clip's median pitch and speaking rate are measured; a clip off the others' pitch, off
the sane rate band for its syllables, or rambling is re-rendered with the next seed.

Writes assets/audio/voice/<id>.wav (48 kHz stereo, gitignored) and voice.json (the
manifest, committed): line, spoken text, subtitle text, clip length, seed, pitch, rate.
A clip whose manifest entry already matches its text, seed and file is kept.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
OUT = HERE / "assets" / "audio" / "voice"
MANIFEST = HERE / "voice.json"
MODEL_ID = "mlx-community/Ming-3.0-tts-0.5B-bf16"
INSTRUCT = (
    "Speak like an excited, slightly exaggerated young YouTuber telling a funny story, "
    "playful and fast."
)
REF_LINE = "l01"
SEEDS = [0, 1, 2, 3, 4, 5]  # tried in order; the first clip that passes is kept

# Sanity bands (Hangul syllables per second of speech; pitch off the hook's median).
RATE_BAND = (4.0, 11.0)
PITCH_TOL = 0.22  # +-22% of the reference clip's median F0
RATE_TOL = 0.30  # +-30% of the reference clip's rate
TIMBRE_MIN = 0.90  # cosine of mean MFCC 1-12 vs the hook (uncloned lines measured 0.59-0.91)


def hangul_syllables(text: str) -> int:
    return len(re.findall(r"[가-힣]", text))


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, sr


def write_wav(path: Path, audio: np.ndarray, sr: int) -> None:
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def speech_span(audio: np.ndarray, sr: int) -> tuple[int, int]:
    """First and last sample above -40 dBFS (20 ms frames)."""
    hop = int(sr * 0.02)
    n = max(1, len(audio) // hop)
    rms = np.array([np.sqrt(np.mean(audio[i * hop:(i + 1) * hop] ** 2) + 1e-12) for i in range(n)])
    on = np.where(rms > 0.01)[0]
    if len(on) == 0:
        return 0, 0
    return int(on[0] * hop), int(min(len(audio), (on[-1] + 1) * hop))


def median_f0(audio: np.ndarray, sr: int) -> float:
    """Median F0 over voiced 40 ms frames, by normalized autocorrelation (70-500 Hz)."""
    frame, hop = int(sr * 0.04), int(sr * 0.01)
    lo, hi = int(sr / 500), int(sr / 70)
    f0s = []
    for s in range(0, len(audio) - frame, hop):
        x = audio[s:s + frame]
        if np.sqrt(np.mean(x ** 2)) < 0.02:
            continue
        x = x - x.mean()
        ac = np.correlate(x, x, mode="full")[frame - 1:]
        if ac[0] <= 0:
            continue
        ac = ac / ac[0]
        lag = lo + int(np.argmax(ac[lo:hi]))
        if ac[lag] > 0.5:
            f0s.append(sr / lag)
    return float(np.median(f0s)) if f0s else 0.0


def timbre(audio: np.ndarray, sr: int) -> np.ndarray:
    """Mean MFCC 1-12 over the louder frames: a crude speaker print for comparing clips."""
    from scipy.fft import dct
    from scipy.signal import stft

    _, _, z = stft(audio, sr, nperseg=1024, noverlap=768)
    power = np.abs(z) ** 2
    energy = power.sum(0)
    power = power[:, energy > np.percentile(energy, 40)]
    mel = lambda f: 2595 * np.log10(1 + f / 700)  # noqa: E731
    imel = lambda m: 700 * (10 ** (m / 2595) - 1)  # noqa: E731
    bins = np.floor(1025 * imel(np.linspace(mel(60), mel(8000), 42)) / sr).astype(int)
    fb = np.zeros((40, 513))
    for i in range(40):
        a, b, c = bins[i], bins[i + 1], bins[i + 2]
        fb[i, a:b] = (np.arange(a, b) - a) / max(1, b - a)
        fb[i, b:c] = (c - np.arange(b, c)) / max(1, c - b)
    return dct(np.log(fb @ power + 1e-9), axis=0, norm="ortho")[1:13].mean(1)


def measure(audio: np.ndarray, sr: int, spoken: str) -> dict:
    a, b = speech_span(audio, sr)
    speech_s = max(1e-3, (b - a) / sr)
    syl = hangul_syllables(spoken)
    return {
        "clip_s": round(len(audio) / sr, 3),
        "speech_s": round(speech_s, 3),
        "syllables": syl,
        "rate_syl_s": round(syl / speech_s, 2),
        "f0_hz": round(median_f0(audio[a:b], sr), 1),
        "_print": timbre(audio, sr),
    }


def verdict(m: dict, ref: dict | None) -> str:
    """'' when the clip passes, else why it is rejected. Sets m["timbre_cos"]."""
    pa, pb = m["_print"], (ref or m)["_print"]
    m["timbre_cos"] = round(float(pa @ pb / np.linalg.norm(pa) / np.linalg.norm(pb)), 3)
    if not RATE_BAND[0] <= m["rate_syl_s"] <= RATE_BAND[1]:
        return f"rate {m['rate_syl_s']} syl/s outside {RATE_BAND} (ramble or clipped)"
    if m["f0_hz"] <= 0:
        return "no voiced frames"
    if ref:
        if abs(m["f0_hz"] / ref["f0_hz"] - 1) > PITCH_TOL:
            return f"pitch {m['f0_hz']} Hz vs hook {ref['f0_hz']} Hz"
        if abs(m["rate_syl_s"] / ref["rate_syl_s"] - 1) > RATE_TOL:
            return f"rate {m['rate_syl_s']} vs hook {ref['rate_syl_s']} syl/s"
        if m["timbre_cos"] < TIMBRE_MIN:
            return f"timbre {m['timbre_cos']} vs hook (< {TIMBRE_MIN})"
    return ""


def public(m: dict) -> dict:
    return {k: v for k, v in m.items() if not k.startswith("_")}


def to_48k_stereo(src: Path, dst: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ar", "48000", "-ac", "2",
         "-c:a", "pcm_s16le", str(dst)],
        check=True,
    )


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


class Ming:
    def __init__(self) -> None:
        from huggingface_hub import snapshot_download
        from mlx_audio.tts.utils import load_model

        path = snapshot_download(MODEL_ID, local_files_only=True)  # cached weights only
        self.model = load_model(path)
        self.sr = int(self.model.sample_rate)

    def say(self, text: str, seed: int, ref: Path | None, ref_text: str | None) -> np.ndarray:
        import mlx.core as mx

        mx.random.seed(seed)
        kw = dict(instruct=INSTRUCT, use_zero_spk_emb=True, lang_code="ko", verbose=False)
        if ref is not None:
            kw.update(ref_audio=str(ref), ref_text=ref_text)
        parts = [np.array(r.audio, dtype=np.float32).reshape(-1) for r in self.model.generate(text, **kw)]
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="re-render every clip")
    args = ap.parse_args()

    lines = json.loads((HERE / "lines.json").read_text(encoding="utf-8"))["lines"]
    old = {}
    if MANIFEST.exists():
        old = {c["id"]: c for c in json.loads(MANIFEST.read_text(encoding="utf-8"))["clips"]}
    OUT.mkdir(parents=True, exist_ok=True)

    ming: Ming | None = None
    clips: list[dict] = []
    ref_line = next(l for l in lines if l["id"] == REF_LINE)
    ref_raw = OUT / f"{REF_LINE}.raw.wav"
    ref_m: dict | None = None
    # The hook first: every other line clones its voice.
    order = [ref_line] + [l for l in lines if l["id"] != REF_LINE]
    for line in order:
        lid, spoken = line["id"], line["spoken"]
        raw, final = OUT / f"{lid}.raw.wav", OUT / f"{lid}.wav"
        is_ref = lid == REF_LINE
        prev = old.get(lid)
        keep = (
            not args.force and prev and prev["spoken"] == spoken and raw.exists() and final.exists()
            and prev.get("raw_sha") == sha(raw) and (is_ref or prev.get("ref_sha") == sha(ref_raw))
        )
        tries = list(prev.get("tries", [])) if keep else []
        if keep:
            audio, sr = read_wav(raw)
            m = measure(audio, sr, spoken)
            seed, why = prev["seed"], verdict(m, None if is_ref else ref_m)
        else:
            if ming is None:
                ming = Ming()
            for seed in SEEDS:
                audio = ming.say(spoken, seed, None if is_ref else ref_raw, None if is_ref else ref_line["spoken"])
                m = measure(audio, ming.sr, spoken)
                why = verdict(m, None if is_ref else ref_m)
                tries.append({"seed": seed, **public(m), "rejected": why})
                print(f"{lid} seed {seed}: {m['clip_s']}s {m['rate_syl_s']} syl/s {m['f0_hz']} Hz {why or 'ok'}", flush=True)
                if not why:
                    break
            write_wav(raw, audio, ming.sr)
            to_48k_stereo(raw, final)
        if is_ref:
            ref_m = m
        clips.append({
            "id": lid,
            "scene": line["scene"],
            "spoken": spoken,
            "subtitles": " / ".join(s.replace("*", "") for s in line["subtitles"]),
            "seed": seed,
            "clone_of": None if is_ref else REF_LINE,
            **public(m),
            "flag": why,
            "raw_sha": sha(raw),
            **({} if is_ref else {"ref_sha": sha(ref_raw)}),
            **({"tries": tries} if len(tries) > 1 else {}),
        })

    clips.sort(key=lambda c: c["id"])
    manifest = {
        "_about": "Voice clips rendered by tools/voice.py (Ming-3.0 0.5B, mlx-audio, local). "
                  "Delivery: instruct + use_zero_spk_emb, lang ko; l01 is rendered first and every other "
                  "line clones it (ref_audio + ref_text). clip_s sets the line's beat (tools/retime.py). "
                  "f0_hz is the median pitch of voiced frames; rate_syl_s is Hangul syllables per second "
                  "of speech; timbre_cos is the cosine of the clip's mean MFCC 1-12 against l01's "
                  "(a crude speaker likeness). flag is empty when the clip passed every check.",
        "model": MODEL_ID,
        "instruct": INSTRUCT,
        "clips": clips,
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{'id':4} {'clip s':>6} {'speech s':>8} {'syl':>3} {'syl/s':>6} {'F0 Hz':>6} {'timbre':>6} seed flag")
    for c in clips:
        print(f"{c['id']:4} {c['clip_s']:6.2f} {c['speech_s']:8.2f} {c['syllables']:3} {c['rate_syl_s']:6.2f} "
              f"{c['f0_hz']:6.1f} {c['timbre_cos']:6.3f} {c['seed']:4} {c['flag'] or '-'}")
    bad = [c["id"] for c in clips if c["flag"]]
    if bad:
        print(f"voice: still flagged after every seed: {', '.join(bad)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
