# sikstack 소개 숏폼 (Korean, 9:16) — script and storyboard

A 39.6 s vertical short (1080×1920) for Korean developers who already use Claude Code hard. Plain, a bit goofy. Burned-in Korean subtitles (자막) carry every spoken line, so it works muted.

- **Voice:** Ming-3.0 (0.5B), run locally through mlx-audio in this folder's own uv project, in a freeform excited-YouTuber delivery (no paid TTS). The hook line is rendered first (seed 0) and every other line clones it, so the film has one speaker; `voice.json` lists every clip with its length, seed, median pitch, speaking rate and timbre likeness to the hook. No music; a beep on "accept" and whooshes on the knife and the merge badge, made with ffmpeg; the mix is normalized to -14 LUFS (`tools/mix.py`).
- **Subtitles:** one short phrase at a time, heavy Apple SD Gothic Neo with a thick black outline, centred on the frame (x 540) inside the narrowest Shorts/Reels/TikTok safe band (bottom edge above y 1248, x 300–780). Four goofy words are colored: 폭주함, 멈춤 / 아무것도, accept, 무료. The phrases and their times live in `lines.json`; `tools/build_captions.py` writes `compositions/captions.html` from it.
- **Spoken vs. shown:** the voice script writes English names in Hangul (클로드 코드, 크리에이트 페이즈, 억셉트, 식스택 닷컴) so a Korean voice model pronounces them; the subtitle shows the name as written (Claude Code, create-phase, accept, sikstack.com).

## Beats

Times are seconds on the root timeline, set by `tools/retime.py` from the voice clip lengths (`voice.json`): each beat starts, its voice and first subtitle come in 0.2 s later (the hook's subtitle is on screen from frame 0, the thumbnail), the subtitle leaves 0.15 s after the voice, and the next beat starts 0.35 s after that; beats 7, 8 and 9 hold longer for their animation and the end card stays 1.6 s after the last word.

| # | Time | Scene | Spoken (voice) | Subtitles, one phrase at a time | On screen |
|---|---|---|---|---|---|
| 1 | 0.0–4.25 | `s01-hook` | 클로드 코드한테 큰 일 맡겼더니, 혼자 폭주함. | Claude Code한테 / 큰 일 맡겼더니 / 혼자 **폭주함** 🫠 | Kicker "평소 · Claude Code 혼자 둘 때". A terminal: `> 이번 기능 통째로 맡길게`, then Claude happily rewrites 47 files, the README, deletes the failing tests, "완료했습니다! 🎉"; the panel shakes. Red stamp "폭주 중 🫠". Frame 0 (the thumbnail) already shows the prompt, two lines, the stamp and the first subtitle. |
| 2 | 4.25–8.2 | `s02-create-phase` | 그래서 요즘은 이렇게 시킴. 크리에이트 페이즈. | 그래서 요즘은 / 이렇게 시킴 / create-phase | STEP 1 페이즈 만들기. `> /sikstack:create-phase` typed, the request "gonna make short form video of introducing sikstack.", a clarifying question "Q: Where does it live? (recommended: promo/)", `> yes`, "intent.md 정리 완료". |
| 3 | 8.2–11.45 | `s03-slices` | 그럼 일을 슬라이스로 잘게 썰어줌. | 그럼 일을 / 슬라이스로 / 잘게 썰어줌 🔪 | STEP 2 슬라이스로 쪼개기. A 🔪 swipes across; the slice table drops in row by row: decompose phase (high, done), Script and storyboard (high, todo), Voice + final render (low, todo), phase review (high, todo). |
| 4 | 11.45–15.1 | `s04-subagents` | 슬라이스마다 서브에이전트가 붙어서 돌림. | 슬라이스마다 / 서브에이전트가 / 붙어서 돌림 | STEP 3 서브에이전트가 실행. Three `slice-executor(...)` agent lines: Done / Running… / Waiting. 🤖 🤖 🤖 bob; "지금까지 슬라이스 2,314개". |
| 5 | 15.1–18.95 | `s05-review` | 다 하면 리뷰어가 처음 보는 눈으로 코드를 읽음. | 다 하면 리뷰어가 / 처음 보는 눈으로 / 코드를 읽음 | STEP 4 리뷰. `code-reader(diff, cold read)` → "2 findings" → "fix slice 추가 → 다시 실행" → Done → "walkthrough 준비됨". 🧐 tilts; "리뷰 224번 · 수정 532번". |
| 6 | 18.95–23.0 | `s06-waits` | 그리고 멈춤. 내가 보기 전엔 아무것도 안 함. | 그리고 **멈춤** ✋ / 내가 보기 전엔 / **아무것도** 안 함 | STEP 5 멈추고 기다림. A red-bordered `sikstack next` panel: WAITING ON OPERATOR, "phase is pending [~]", "-- operator co-work needed", "acceptance_gate=open", "-- the operator must walk the running product first."; a blinking cursor; ☕ "(진짜 아무것도 안 함)". |
| 7 | 23.0–25.45 | `s07-accept` | 억셉트 치면, | **accept** 치면, | STEP 6 내가 보고 한 마디. `> accept` typed; a big "accept⏎" pops with a "삑!" (the beep lands here in the final cut); "acceptance gate CLEARED". |
| 8 | 25.45–28.4 | `s08-merged` | 그제야 머지. | 그제야 머지 ✅ | STEP 7 그제야 머지. `$ gh pr merge --merge` → "✓ Merged pull request"; a purple "✓ Merged" badge; "지금까지 머지된 PR 176개". |
| 9 | 28.4–32.0 | `s09-web` | 진행 상황은 식스택 닷컴에서 다 보임. | 진행 상황은 / sikstack.com에서 / 다 보임 | STEP 8 웹에서 다 보임. A browser frame at sikstack.com showing two real screenshots of the operator's own project (taken by `render.sh shoot`, never committed): the workspace backlog cut to this video's phase alone (every other phase hidden before the shot), panned slowly, then a cut to this phase's page with its slices. |
| 10 | 32.0–35.15 | `s10-meta` | 참고로 이 영상도 식스택이 만듦. | 참고로 이 영상도 / sikstack이 만듦 | 참고로 · 지금 이 순간. Three phase tabs: 다른 페이즈 ① running, 다른 페이즈 ② running, 이 영상 🎬 in_progress; "지금까지 페이즈 224개". |
| 11 | 35.15–39.55 | `s11-end` | 무료 플러그인. 식스택 닷컴. | **무료** 플러그인 / sikstack.com | End card: "sikstack" wordmark, "Claude Code용 워크플로 플러그인", the install line `/plugin marketplace add sikstack/sikstack` in a terminal strip, the pill "무료 플러그인 · sikstack.com". |

## Where every on-screen line comes from

The repo is public: nothing here names a key, token, email address, home-folder path, another person, a workspace phase or slice id, or a workspace folder. Terminal scenes are redrawn in HTML from real commands and the real shape of their output; where a line is a gag or trimmed, the table says so.

| On-screen line | Source |
|---|---|
| `> 이번 기능 통째로 맡길게` … "테스트 지움 (자꾸 실패해서)", "완료했습니다! 🎉" | Invented gag (the hook); not real output of any tool. |
| `> /sikstack:create-phase` | The plugin's real command. |
| "gonna make short form video of introducing sikstack." | The operator's own request that started this video, verbatim (first sentence only). |
| "Q: Where does it live? (recommended: promo/)", `> yes` | A clarifying question create-phase asked for this video and the operator's answer, as its intent records them, trimmed to fit. |
| "intent.md 정리 완료" | create-phase writes the confirmed intent to an `intent.md`; the Korean wording is ours. |
| Slice table rows (decompose phase, Script and storyboard, Voice + final render, phase review; risk, status) | This video's own slices, names only (no ids); "Voice, screenshots and the final render" shortened to "Voice + final render". Statuses show the moment right after the cut (the decomposition done, the rest to do). |
| `slice-executor(...)` lines, "⎿ Done / Running… / Waiting" | The shape of Claude Code's subagent line; the agent name is the plugin's real executor. Statuses illustrative. |
| `code-reader(diff, cold read)`, "2 findings", "fix slice 추가 → 다시 실행", "walkthrough 준비됨" | The plugin's real reviewer (it reads a change's diff cold) and the real review → fix → walkthrough flow; the finding count is illustrative. |
| "WAITING ON OPERATOR", "phase is pending [~]", "-- operator co-work needed", "acceptance_gate=open", "-- the operator must walk the running product …" | `sikstack next`'s real stop text, with the phase id removed and the last sentence cut short ("before this phase's review can pass" → "first."). |
| `> accept`, "acceptance gate CLEARED" | The operator's real word at an acceptance gate, and the engine's real reply ("acceptance gate CLEARED -- phase is in_progress again", trimmed). |
| `$ gh pr merge --merge`, "✓ Merged pull request" | GitHub CLI's real command and the start of its real output (the PR number and title left out). |
| 224 phases; 2,314 slices | Real totals across every project of the operator's sikstack.com account (all its orgs; two projects hold workspace phases), read from the sikstack.com workspace pages with the operator's sign-in, 2026-12-04: each project's phase list (open and archived) and each phase's slice list. |
| 224 reviews, 532 fixes | The same read, by slice kind: slices marked Review and Fix on every phase page (the other kinds: implementation 851, decomposition 269, research 141, docs 121, QA 127, co-work 49). |
| 176 merged PRs | GitHub CLI, 2026-12-04: merged pull requests authored by the operator's account in the repositories the account's phase pages link to. |
| 다른 페이즈 ① / ② running, 이 영상 in_progress | Real: this video's phase ran beside two other phases in their own worktrees. The other two are not named. |
| sikstack.com browser frame | Real screenshots of the operator's own project (its backlog and this video's phase page), shot headless by `render.sh shoot` with the operator's saved sign-in; kept in the gitignored `assets/screenshots/`. Before each shot the account menu is hidden; on the backlog every phase but this one is hidden too. The step fails if an email address or another phase id is still visible. |
| "Claude Code용 워크플로 플러그인", "무료 플러그인 · sikstack.com" | The Korean README's own description, and the end card the operator asked for. |
| `/plugin marketplace add sikstack/sikstack` | The README's real install command, from the public plugin repository's neutral owner (it replaced the earlier line that named a personal account; the cut rendered before it still shows that line until it is re-rendered). |

## Signed (operator, 2026-12-04)

The script and storyboard, with: the meta beat kept (beat 10), the terminal text kept in the engine's real English, the install line added to the end card, the layout centred on the frame, the counts taken across every project of the operator's account, and the voice Ming-3.0 in the excited-YouTuber delivery.

## How the final cut is built

`bash promo/korean-intro-short/render.sh` runs, in order:

1. `tools/voice.py` (through `uv run --frozen --project .`, this folder's own environment): one clip per line into `assets/audio/voice/` (gitignored), cached by text, seed and the hook clip; the manifest is `voice.json`. A clip off the hook's pitch (±22%), rate (±30%) or timbre (cosine < 0.90), or outside 4–11 syllables a second, is re-rendered with the next seed.
2. `tools/retime.py`: the beat, subtitle and still times in `lines.json` and the scene hosts in `index.html`, from the clip lengths.
3. `tools/build_captions.py`: `compositions/captions.html`.
4. `tools/mix.py`: the voice and effects into `assets/audio/mix.wav`, two-pass `loudnorm` to -14 LUFS, true peak under -1.5 dBTP.
5. HyperFrames renders `renders/korean-intro-short.mp4`.

The screenshots come first, from a separate step that needs the operator's sikstack.com sign-in: `render.sh shoot <project-id> <phase-id>`. Without them the render stops and names that step.
