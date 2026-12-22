#!/usr/bin/env bash
# The one command for this short. Run from anywhere:
#   bash promo/korean-intro-short/render.sh [render|check|stills <dir>|shoot <project-id> <phase-id>]
#   render  voice, timing, subtitles, sound, then renders/korean-intro-short.mp4 (default)
#   check   the same build, then lint, layout and the 9:16 safe band (hyperframes check)
#   stills  one still per beat plus contact-sheet.png into <dir> (default renders/stills)
#   shoot   the sikstack.com screenshots for beat 9 (signed in, headless; never committed)
# HyperFrames is pinned and run through npx: no node_modules in this tree, no sign-in.
# The voice runs Ming-3.0 0.5B in this folder's own uv project (pyproject.toml, uv.lock),
# from the Hugging Face cache (the model must already be there: nothing is downloaded).
set -euo pipefail

HF_VERSION="0.10.10"
# Opt out of telemetry, the update check and skill offers for every call (never the user's config).
export HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 HYPERFRAMES_NO_UPDATE_CHECK=1 HYPERFRAMES_SKIP_SKILLS=1

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"
hf() { npx --yes "hyperframes@${HF_VERSION}" "$@"; }

SCENES=(s01 s02 s03 s04 s05 s06 s07 s08 s09 s10 s11)
SHOTS=(assets/screenshots/backlog.png assets/screenshots/phase.png)
SIGNIN="${SIKSTACK_SIGNIN:-$HOME/.config/sikstack/sikstack-com-signin.json}"

need_shots() {
  for f in "${SHOTS[@]}"; do
    if [[ ! -s "$f" ]]; then
      echo "missing $f: take the sikstack.com screenshots first:" >&2
      echo "  bash promo/korean-intro-short/render.sh shoot <project-id> <phase-id>" >&2
      exit 1
    fi
  done
}

# Voice clips (cached per line in assets/audio/voice), beat times, subtitles, sound mix.
build() {
  need_shots
  HF_HUB_OFFLINE=1 uv run --quiet --frozen --project . python tools/voice.py
  python3 tools/retime.py
  python3 tools/build_captions.py
  python3 tools/mix.py
}

shoot() {
  local project="${1:?usage: render.sh shoot <project-id> <phase-id>}" phase="${2:?usage: render.sh shoot <project-id> <phase-id> (every other phase is hidden)}"
  [[ -s "$SIGNIN" ]] || { echo "no sikstack.com sign-in at $SIGNIN (SIKSTACK_SIGNIN overrides)" >&2; exit 1; }
  local base="https://sikstack.com/projects/$project/workspace" out="$HERE/assets/screenshots"
  local work s="korean-intro-short-shoot"
  work="$(mktemp -d)"  # playwright-cli writes .playwright-cli/ here, not in the repo
  mkdir -p "$out"
  (
    cd "$work"
    trap 'playwright-cli -s="$s" close >/dev/null 2>&1 || true' EXIT
    pw() { playwright-cli -s="$s" "$@" >/dev/null; }
    pw open
    pw state-load "$SIGNIN"
    # The backlog, cut to this one phase: every other phase is hidden before the shot.
    pw resize 696 900
    pw goto "$base/backlog#keep=$phase"
    pw run-code --filename "$HERE/tools/shoot-hide.js"
    pw screenshot --filename "$out/backlog.png"
    # The phase page: its slices and their states (the top of the page).
    pw resize 696 1000
    pw goto "$base/phases/$phase"
    pw run-code --filename "$HERE/tools/shoot-hide.js"
    pw screenshot --filename "$out/phase.png"
  )
  rm -rf "$work"
  echo "screenshots in ${out#"$HERE"/} (gitignored): look at them before rendering"
}

cmd="${1:-render}"
case "$cmd" in
  shoot)
    shift
    shoot "$@"
    ;;
  check)
    build
    hf check
    ;;
  render)
    build
    mkdir -p renders
    hf render -o renders/korean-intro-short.mp4
    ffprobe -v error -show_entries stream=codec_type,codec_name,width,height:format=duration \
      -of compact renders/korean-intro-short.mp4
    ;;
  stills)
    out="${2:-renders/stills}"
    mkdir -p "$out"
    build
    # One still per beat, at each line's still_at (set by tools/retime.py).
    read -r -a STILL_AT <<<"$(python3 -c 'import json; print(" ".join("%g" % l["still_at"] for l in json.load(open("lines.json"))["lines"]))')"
    at="$(IFS=,; echo "${STILL_AT[*]}")"
    hf snapshot --at "$at" --no-end --keep -o "$out"
    # Name each still by its scene, then tile them 6x2 at third size.
    inputs=()
    for i in "${!SCENES[@]}"; do
      t="${STILL_AT[$i]}"
      mv -f "$out/at-${t}s.png" "$out/${SCENES[$i]}.png"
      inputs+=(-i "$out/${SCENES[$i]}.png")
    done
    n="${#SCENES[@]}"
    layout=""
    for ((i = 0; i < n; i++)); do
      layout+="$(( (i % 6) * 360 ))_$(( (i / 6) * 640 ))|"
    done
    filter=""
    for ((i = 0; i < n; i++)); do filter+="[$i:v]scale=360:640[v$i];"; done
    for ((i = 0; i < n; i++)); do filter+="[v$i]"; done
    filter+="xstack=inputs=$n:layout=${layout%|}:fill=black"
    ffmpeg -v error -y "${inputs[@]}" -filter_complex "$filter" "$out/contact-sheet.png"
    echo "stills and contact sheet in $out"
    ;;
  *)
    echo "usage: render.sh [render|check|stills <dir>|shoot <project-id> <phase-id>]" >&2
    exit 2
    ;;
esac
