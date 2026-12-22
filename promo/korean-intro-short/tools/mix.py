#!/usr/bin/env python3
"""Mix the film's sound: the voice clips at their beats plus three effects, made with ffmpeg only.

- a beep ("삑!") when "accept⏎" pops in s07;
- a whoosh on the knife swipe in s03 and on the merge badge in s08;
- no music.

The mix is loudness-normalized in two passes to about -14 LUFS integrated, true peak
-1.5 dBTP, and written to assets/audio/mix.wav (48 kHz stereo, gitignored), which
index.html's <audio id="mix"> plays. Run after tools/retime.py, from the project folder:
python3 tools/mix.py
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VOICE = HERE / "assets" / "audio" / "voice"
SFX = HERE / "assets" / "audio" / "sfx"
OUT = HERE / "assets" / "audio" / "mix.wav"
TARGET = "I=-14:TP=-1.5:LRA=11"

# Each effect: the ffmpeg lavfi source and filters that make it.
EFFECTS = {
    # A short two-tone beep: 1760 Hz then 2349 Hz, clicks faded off.
    "beep": "sine=f=1760:d=0.09[a];sine=f=2349:d=0.11[b];[a][b]concat=n=2:v=0:a=1,"
            "afade=t=in:d=0.004,afade=t=out:st=0.16:d=0.04,volume=0.5",
    # A whoosh: seeded pink noise, band-limited, swelling in and falling away, swept by a phaser.
    "whoosh": "anoisesrc=d=0.55:c=pink:a=0.6:seed=7,highpass=f=350,lowpass=f=4200,"
              "aphaser=type=t:speed=2:decay=0.6,afade=t=in:d=0.28:curve=exp,"
              "afade=t=out:st=0.28:d=0.27:curve=exp",
}
# Where each effect lands: (effect, scene, seconds into the scene), matching the scene's animation.
CUES = [
    ("whoosh", "s03", 0.25),  # the knife swipes 0.2-1.1 s
    ("beep", "s07", 0.8),  # "accept⏎" pops at 0.8 s
    ("whoosh", "s08", 0.35),  # the badge pops at 0.5 s
]


def ff(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *args],
                          check=True, capture_output=True, text=True)


def scene_starts() -> dict[str, float]:
    html = (HERE / "index.html").read_text(encoding="utf-8")
    return {m.group(1): float(m.group(2))
            for m in re.finditer(r'<div id="(s\d\d)" [^>]*?data-start="([\d.]+)"', html)}


def main() -> None:
    data = json.loads((HERE / "lines.json").read_text(encoding="utf-8"))
    total = float(data["total"])
    SFX.mkdir(parents=True, exist_ok=True)
    for name, graph in EFFECTS.items():
        ff("-filter_complex", f"{graph},aresample=48000,aformat=channel_layouts=stereo[o]",
           "-map", "[o]", "-c:a", "pcm_s16le", str(SFX / f"{name}.wav"))

    starts = scene_starts()
    inputs, legs = [], []
    events = [(VOICE / f"{l['id']}.wav", float(l["voice_at"])) for l in data["lines"]]
    events += [(SFX / f"{fx}.wav", starts[scene] + at) for fx, scene, at in CUES]
    for i, (path, at) in enumerate(events):
        inputs += ["-i", str(path)]
        ms = int(round(at * 1000))
        legs.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[e{i}]")
    n = len(events)
    mixed = "".join(f"[e{i}]" for i in range(n))
    graph = ";".join(legs) + f";{mixed}amix=inputs={n}:normalize=0:duration=longest,apad,atrim=0:{total}"

    raw = OUT.with_suffix(".raw.wav")
    ff(*inputs, "-filter_complex", graph, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(raw))
    # Two-pass loudnorm: measure, then apply linearly.
    p = ff("-i", str(raw), "-af", f"loudnorm={TARGET}:print_format=json", "-f", "null", "-")
    m = json.loads(p.stderr[p.stderr.rindex("{"):p.stderr.rindex("}") + 1])
    apply = (f"loudnorm={TARGET}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
             f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:"
             f"offset={m['target_offset']}:linear=true")
    ff("-i", str(raw), "-af", f"{apply},aresample=48000", "-ar", "48000", "-ac", "2",
       "-c:a", "pcm_s16le", str(OUT))
    raw.unlink()
    print(f"wrote {OUT.relative_to(HERE)} ({total:.2f} s, {len(data['lines'])} voice clips, {len(CUES)} effects)")


if __name__ == "__main__":
    main()
