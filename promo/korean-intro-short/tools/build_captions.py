#!/usr/bin/env python3
"""Build compositions/captions.html (the Korean subtitles) from lines.json.

Each spoken line's subtitle phrases share its [start, end] window by character count,
one phrase on screen at a time. `*word*` marks an emphasized word; emoji are drawn
without the outline. Run from the project folder: python3 tools/build_captions.py
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
EMOJI = re.compile(r"([☀-➿\U0001F000-\U0001FFFF]️?)")
EMPH = re.compile(r"\*([^*]+)\*")
ACCENTS = ["#ffd400", "#ff7eb6", "#ffd400", "#5cf2a8"]  # one per emphasized line, in turn: the hook, the stop, accept, free


def phrase_html(text: str, accent: str) -> str:
    out = html.escape(text)
    out = EMPH.sub(lambda m: f'<b style="color:{accent}">{m.group(1)}</b>', out)
    return EMOJI.sub(r'<span class="emo">\1</span>', out)


def weight(text: str) -> int:
    return max(1, len(re.sub(r"[\s*]", "", text)))


def build(lines: list[dict]) -> tuple[str, str, float]:
    groups, tweens = [], []
    accent_i = 0
    end_all = 0.0
    for line in lines:
        subs = line["subtitles"]
        start, end = float(line["start"]), float(line["end"])
        end_all = max(end_all, end)
        accent = ACCENTS[accent_i % len(ACCENTS)]
        if any("*" in s for s in subs):
            accent_i += 1
        total = sum(weight(s) for s in subs)
        t = start
        for n, sub in enumerate(subs, 1):
            dur = (end - start) * weight(sub) / total
            gid = f"cap-{line['id']}-{n}"
            groups.append(
                f'    <div id="{gid}" class="clip cap" data-start="{t:.2f}" data-duration="{dur:.2f}" '
                f'data-track-index="0"><span class="cap-in" id="{gid}-in">{phrase_html(sub, accent)}</span></div>'
            )
            if t > 0:  # the hook's first phrase is on screen at frame 0 (the thumbnail)
                tweens.append(
                    f'      tl.fromTo("#{gid}-in", {{ scale: 0.82, opacity: 0 }}, '
                    f'{{ scale: 1, opacity: 1, duration: 0.14, ease: "back.out(2.5)" }}, {t:.2f});'
                )
            t += dur
    return "\n".join(groups), "\n".join(tweens), end_all


TEMPLATE = """<template>
  <style>
    @font-face {{ font-family: "Apple SD Gothic Neo"; src: local("Apple SD Gothic Neo Heavy"); font-weight: 900; }}
    #root {{ position: absolute; inset: 0; }}
    /* Shorts-style Korean subtitles: heavy Hangul, thick outline, centred on x 540 in the
       narrowest safe band (x 300-780 below y 840; bottom edge at y 1248 less a margin for
       the outline). The pop scales from the bottom edge, so it never crosses the band. */
    .cap {{
      position: absolute; left: 300px; width: 480px; bottom: 688px;
      text-align: center; overflow: visible;
    }}
    .cap-in {{
      display: inline-block; transform-origin: 50% 100%;
      font-family: "Apple SD Gothic Neo", sans-serif; font-weight: 900;
      font-size: 62px; line-height: 1.16; letter-spacing: -0.02em; color: #ffffff;
      -webkit-text-stroke: 12px #000000; paint-order: stroke fill;
      text-shadow: 0 6px 0 rgba(0, 0, 0, 0.55);
      word-break: keep-all;
    }}
    .cap-in b {{ font-weight: 900; }}
    .cap-in .emo {{ -webkit-text-stroke: 0; text-shadow: none; }}
  </style>
  <div id="root" data-composition-id="captions" data-width="1080" data-height="1920">
{groups}
  </div>
  <script>
    (function () {{
      const tl = gsap.timeline({{ paused: true }});
{tweens}
      window.__timelines["captions"] = tl;
    }})();
  </script>
</template>
"""


def main() -> None:
    data = json.loads((HERE / "lines.json").read_text(encoding="utf-8"))
    groups, tweens, _ = build(data["lines"])
    out = HERE / "compositions" / "captions.html"
    out.write_text(TEMPLATE.format(groups=groups, tweens=tweens), encoding="utf-8")
    print(f"wrote {out.relative_to(HERE)}")


if __name__ == "__main__":
    main()
