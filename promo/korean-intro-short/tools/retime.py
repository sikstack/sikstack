#!/usr/bin/env python3
"""Set the film's times from the voice clip lengths (voice.json).

One beat per spoken line: the scene starts, its voice and its first subtitle come in
LEAD seconds later (the hook's subtitle is on screen from frame 0: it is the thumbnail),
the subtitles stay until TAIL after the voice ends, and BREATH later the next scene
starts. A few scenes hold longer for their animation (HOLD) and the end card stays up.

Writes lines.json (each line's voice_at, subtitle start/end and still_at) and the scene
hosts' data-start/data-duration in index.html, plus the root, subtitles and mix lengths.
Run from the project folder: python3 tools/retime.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
LEAD = 0.2  # subtitle and voice start this far into the beat (0.1-0.3 s)
TAIL = 0.15  # subtitle stays after the voice ends
BREATH = 0.35  # gap between one line's end and the next beat
HOLD = {"s07": 2.45, "s08": 2.95, "s09": 3.6}  # minimum beat length for the scene's animation
END_HOLD = 1.6  # the end card stays up after the last word
STILL = {"s07": 1.0}  # where in the beat its still is taken (default: 65% in)


def plan(lines: list[dict], clips: dict[str, dict]) -> tuple[list[dict], float]:
    t = 0.0
    beats = []
    for i, line in enumerate(lines):
        clip = clips[line["id"]]["clip_s"]
        last = i == len(lines) - 1
        dur = LEAD + clip + (END_HOLD if last else BREATH)
        dur = round(max(dur, HOLD.get(line["scene"], 0.0)), 2)
        voice_at = round(t + LEAD, 2)
        beats.append({
            "id": line["id"],
            "scene": line["scene"],
            "scene_start": round(t, 2),
            "scene_dur": dur,
            "voice_at": voice_at,
            "start": 0.0 if i == 0 else voice_at,
            "end": round(min(voice_at + clip + TAIL, t + dur - 0.05) if not last else t + dur, 2),
            "still_at": round(t + STILL.get(line["scene"], 0.65 * dur), 1),
        })
        t = round(t + dur, 2)
    return beats, t


def main() -> None:
    lines_path = HERE / "lines.json"
    data = json.loads(lines_path.read_text(encoding="utf-8"))
    clips = {c["id"]: c for c in json.loads((HERE / "voice.json").read_text(encoding="utf-8"))["clips"]}
    beats, total = plan(data["lines"], clips)
    by_id = {b["id"]: b for b in beats}
    for line in data["lines"]:
        b = by_id[line["id"]]
        line.update({k: b[k] for k in ("start", "end", "voice_at", "still_at")})
    data["total"] = total
    data["_about"] = (
        "One entry per spoken line. `spoken` is what the voice reads (Ming-3.0; English names written in "
        "Hangul so it pronounces them); `subtitles` is what the screen shows, one phrase at a time, split over "
        "[start, end] by character count. *word* is an emphasized word (colored). `voice_at`, `start`, `end` "
        "and `still_at` are seconds on the root timeline, set by tools/retime.py from the clip lengths in "
        "voice.json; `total` is the film's length. tools/build_captions.py writes compositions/captions.html "
        "from this file (render.sh runs both)."
    )
    out = json.dumps(data, ensure_ascii=False, indent=1)
    lines_path.write_text(out + "\n", encoding="utf-8")

    index = HERE / "index.html"
    html = index.read_text(encoding="utf-8")
    for b in beats:
        html, n = re.subn(
            rf'(<div id="{b["scene"]}" [^>]*?data-start=")[^"]*(" data-duration=")[^"]*(")',
            rf'\g<1>{b["scene_start"]:g}\g<2>{b["scene_dur"]:g}\g<3>', html)
        assert n == 1, b["scene"]
    for host in ("root", "captions", "mix"):
        html, n = re.subn(rf'(<(?:div|audio) id="{host}" [^>]*?data-duration=")[^"]*(")',
                          rf"\g<1>{total:g}\g<2>", html)
        assert n == 1, host
    index.write_text(html, encoding="utf-8")
    for b in beats:
        print(f"{b['scene']} {b['scene_start']:6.2f} +{b['scene_dur']:.2f}  voice {b['voice_at']:6.2f}  "
              f"subs {b['start']:6.2f}-{b['end']:6.2f}  still {b['still_at']}")
    print(f"total {total:.2f} s")


if __name__ == "__main__":
    main()
