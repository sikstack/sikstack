# listen-runner

The Mac voice runner for Listen. It polls the knowledge server for queued Listen jobs, reads each part aloud with
**Libra-TTS 0.3B** (MLX) in the job's voice, **`libra-maya`** (Libra's `maya`) or **`libra-sam`** (`sam`), encodes it
to the server's pinned packaging (fragmented MP4, AAC-LC mono 48 kbps, ffmpeg `aac_at`, profile
`libra-0.3b/aac-lc-48k-mono`), uploads it, and reports the job finished or failed. Nothing is rendered on the server; a
Listen queued while this Mac is off waits until the runner is next up.

Needs: Apple silicon, `uv`, Homebrew `ffmpeg` (with `aac_at`), about 2.4 GB of unified memory while rendering (the
measured peak footprint), and the Libra-TTS weights (`Ekam/Libra-TTS` at revision
`a29b9e64155bffd08966f180502ca412cb358c92`, 981 MB; fetched into the Hugging Face cache on the first job if missing,
and read offline after that). If the first download stalls, run it once with `HF_HUB_DISABLE_XET=1`.

## Setup

```sh
cd tools/listen-runner
uv sync                          # its own .venv, pinned to libra-tts 0.1.1 (code commit 2642632)
cp env.example .env              # gitignored; fill KB_LISTEN_URL and KB_LISTEN_KEY (an org-level vk_ key an owner made)
uv run python -m listen_runner --once   # optional: handle one job (or none) and exit
./install.sh                     # install and start the LaunchAgent (starts at login, restarts on a crash)
```

## Settings (`.env`)

| Setting | Default | |
|---|---|---|
| `KB_LISTEN_URL` | (required) | the server origin |
| `KB_LISTEN_KEY` | (required) | an org-level `vk_` key made by an owner of the org (a member's key is refused); never printed or logged |
| `KB_LISTEN_POLL_S` | 30 | the claim poll and the heartbeat interval |
| `KB_LISTEN_PAUSE_S` | 0.35 | silence added after a segment |
| `KB_LISTEN_SECTION_PAUSE_S` | 0.9 | silence added before a heading |
| `KB_LISTEN_SENTENCE_PAUSE_S` | 0.3 | silence between the utterances Libra splits a segment into (its `gap`) |
| `KB_LISTEN_IDLE_UNLOAD_S` | 1800 | unload the model after this long without a job |
| `KB_LISTEN_SEED` | 0 | the seed passed to every voice call (the same seed gives the same audio) |
| `KB_LISTEN_MODEL` | `Ekam/Libra-TTS@a29b9e64155bffd08966f180502ca412cb358c92` | a Hugging Face `repo@revision`, or a local model folder |
| `KB_LISTEN_FFMPEG` | `ffmpeg` on PATH, else `/opt/homebrew/bin/ffmpeg` | |

Libra ends each call with about 0.15 s of silence (0.14 to 0.22 s measured) and starts with none, so the heard gaps
are about 0.45 s between the utterances inside a segment, 0.5 s between segments and 1.05 s before a heading.

## What it does

Each poll claims one job. It renders the job's segments in order, one Libra call per segment (Libra splits the text
into sentences and utterances of at most about 20 s itself, reading each sentence of a Korean or English document by
its script, so English terms in Korean text are read as English), keeps the lease alive with a heartbeat thread,
holds idle sleep off with `caffeinate -i` only while rendering, encodes, uploads, and finishes with one duration per
segment. A render or encode error calls `fail` (the server retries up to three claims); a lost lease drops the job.

## Logs

One line per event (`claimed`, `model-loaded`, `rendered` with seconds and RTF, `uploaded`, `finished`, `failed`,
`dropped`) to `~/Library/Logs/kb-listen-runner.log`. No text of the document is ever logged.

```sh
tail -f ~/Library/Logs/kb-listen-runner.log
```

## Stop it

```sh
launchctl bootout gui/$(id -u)/com.knowledge.listen-runner   # stop until the next install or login
./uninstall.sh                                               # stop and remove the LaunchAgent
```

Tests: `cd tools/listen-runner && uv run pytest -q`.
