# Korean intro short

A 9:16 (1080×1920) short introducing sikstack to Korean developers, built with [HyperFrames](https://github.com/heygen-com/hyperframes) (HTML rendered to video). The script, its subtitles and where every on-screen line comes from are in `script.md`.

## Render

Needs Node 22.19 or later, ffmpeg and macOS (the Hangul face is the Mac's Apple SD Gothic Neo, which is not redistributable and so not in this folder).

    bash promo/korean-intro-short/render.sh shoot <project-id> <phase-id>   # sikstack.com screenshots (signed in)
    bash promo/korean-intro-short/render.sh check     # build, then lint, layout, the 9:16 safe band
    bash promo/korean-intro-short/render.sh           # build, then renders/korean-intro-short.mp4
    bash promo/korean-intro-short/render.sh stills <dir>   # one still per beat + contact-sheet.png

The build renders the voice with Ming-3.0 0.5B through this folder's own uv project (`pyproject.toml` and `uv.lock`, pinned to mlx-audio 0.6.5; `uv run --frozen --project .` makes its `.venv` here on first use; Apple silicon), from the Hugging Face cache: the model must already be there (`mlx-community/Ming-3.0-tts-0.5B-bf16`). `shoot` uses `playwright-cli` headless with a saved sikstack.com sign-in (`~/.config/sikstack/sikstack-com-signin.json`, or `SIKSTACK_SIGNIN`); the render stops and names it when the screenshots are missing.

`render.sh` runs a pinned `npx --yes hyperframes@0.10.10` (no `node_modules` here, no sign-in) and turns off its telemetry, update check and skill offers for each call. The first render downloads HyperFrames' own Chrome once (about 200 MB, in the user's cache).

## Layout

- `index.html`: the root composition: shared styles and one host per scene, plus the subtitles host.
- `compositions/s01-hook.html` … `s11-end.html`: one scene each.
- `lines.json`: every spoken line with its subtitle phrases and times; `tools/build_captions.py` writes `compositions/captions.html` from it.
- `voice.json`: the voice manifest (`tools/voice.py`); `tools/retime.py` sets the times from it; `tools/mix.py` mixes the voice and effects; `tools/shoot-hide.js` hides personal details and every other phase before each screenshot.
- Outputs (`renders/`, `.hyperframes/`, audio, screenshots, stills) stay out of git (`.gitignore`).
