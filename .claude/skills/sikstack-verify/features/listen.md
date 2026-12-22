# Listen

**Reach it:** a native document's head has a **Listen** button (Listen reads only `format: native`); a book chapter's page has one too. Listen opens the dock (`region "Listen"`); its **Open the player** opens the player sheet, whose **Voice** row (`group "Voice"`, under Speed) holds Maya and Sam, the voice in effect `aria-pressed`. Nothing is read aloud on the server: the Mac runner (`tools/listen-runner`) claims each job, renders it with Libra-TTS and uploads it. This feature runs that runner from the checkout the skill runs in, `--once` at a time, against this stack only, with an org-level key an owner made on this stack (`POST /app/credentials`), written to `$EV/runner.env` (mode 600, removed when the drive ends) and never printed. It needs Apple silicon, `ffmpeg` with `aac_at` and the Libra-TTS weights in the Hugging Face cache (fetched on the first job if missing, 981 MB); each render takes about 10 s. It never touches an installed runner (the LaunchAgent and its `.env`).

**Drive it:** two short native documents in project `sikstack`, one English and one Korean (a heading, two or three paragraphs, a summary in the document's own language), published with the runner's key. Listen on the English one, the runner until it is idle, then the dock reads Playing. The player sheet's Voice row has Maya pressed (shot at 1440 and 375). From the top again, once the voice reads the first paragraph (spoken segment 3: the title, the summary and the heading come first), press Sam; the runner makes Sam's unit, and the player plays on from the same segment on Sam's timeline (shot at 1440 and 375). The segment index is read in the page: the audio element's `currentTime` placed on the newest timeline the page fetched (`/api/listen/play/timeline`, the voice in effect's), before the press on Maya's and after it on Sam's. A reload, then the Korean document: Listen there starts in Sam, pressed on its Voice row, and the API's state says `voice: "libra-sam"`. A one-chapter book: Listen from the chapter page makes its unit in `libra-sam` and plays. Last, line 4 of the voices' walkthrough (nothing truncated): every made paragraph segment's seconds (less the 0.35 s the runner adds after it) against its characters, within a loose band around the measured pace (ko 6.4–7.3 chars/s, en 14–16.3, each widened to 0.7x–1.3x); a cut-off reading speaks fewer seconds than its characters need and leaps above the band. The runner's log (`$EV/runner.log`) has `claimed`, `rendered` and `finished` for every job and no `failed`.

```bash drive
REPO=$(cd "$(dirname "$RUN")/../../.." && pwd)
API=$("$RUN" status | sed -n 's/^.*api *\(http[^ ]*\) .*$/\1/p' | head -1)
PG=$("$RUN" status | sed -n 's/^.*postgres *\(sikstack-verify-pg-[^ ]*\) .*$/\1/p' | head -1)
[ -n "$API" ] && [ -n "$PG" ] || { echo "FAIL no api or postgres in run.sh status"; exit 1; }
trap 'rm -f "$EV/runner.env"' EXIT
pw() { playwright-cli -s="$SESSION" "$@" >>"$EV/drive.log" 2>&1; }
must() { [ "$2" = "$3" ] && echo "ok   $1" || { echo "FAIL $1: got '$2', want '$3'"; return 1; }; }
field() { python3 -c 'import json,sys; v=json.loads(sys.stdin.read()); v=json.loads(v) if isinstance(v,str) else v; print(v[sys.argv[1]])' "$1"; }
psql_() { docker exec "$PG" psql -U kb -d kb -At -c "$1"; }
runner() { # the runner from this checkout, --once until it reports idle; every line to $EV/runner.log
  local i out
  for i in $(seq 1 10); do
    out=$(env -u KB_LISTEN_URL -u KB_LISTEN_KEY uv run --project "$REPO/tools/listen-runner" \
      python -m listen_runner --once --env-file "$EV/runner.env" 2>&1) || { echo "$out" >>"$EV/runner.log"; echo "FAIL runner exited non-zero"; return 1; }
    echo "$out" >>"$EV/runner.log"
    echo "$out" | grep -q ' idle ' && return 0
  done
  echo "FAIL runner never went idle"; return 1
}
pressed() { # the Voice row's pressed button, as the page shows it
  playwright-cli -s="$SESSION" --raw eval '() => [...document.querySelectorAll("[role=group]")].find(g => g.getAttribute("aria-labelledby") && document.getElementById(g.getAttribute("aria-labelledby"))?.textContent.trim() === "Voice")?.querySelector("button[aria-pressed=true]")?.textContent.trim() ?? "none"' | tr -d '"'
}
shots() { # name: the open player at 1440 and 375
  pw resize 1440 900; sleep 1; pw screenshot --filename="$EV/listen-$1-1440.png"
  pw resize 375 812; sleep 1; pw screenshot --filename="$EV/listen-$1-375.png"
  pw resize 1440 900
}

# Where the Listen is: the audio's time, the spoken segment on the newest timeline the page fetched, its list.
cat >"$EV/listen-where.js" <<'JS'
async (page) => JSON.stringify(await page.evaluate(async () => {
  const m = document.querySelector("audio, video");
  const urls = performance.getEntriesByType("resource").map((e) => e.name)
    .filter((u) => u.includes("/api/listen/play/timeline?list="));
  if (!m || !urls.length) return { t: null, paused: true, list: null, seg: -1, segs: 0 };
  const url = urls[urls.length - 1];
  const tl = await (await fetch(url, { cache: "no-store" })).json();
  const all = tl.entries.flatMap((e) => e.segments);
  const t = m.currentTime;
  return { t, paused: m.paused, list: new URL(url).searchParams.get("list"), segs: all.length,
           seg: all.findIndex((s) => t >= s.start && t < s.start + s.dur) };
}))
JS
# From the top, wait until spoken segment 3 sounds, then press Sam at once: where it was at the press.
cat >"$EV/listen-switch.js" <<'JS'
async (page) => {
  const where = () => page.evaluate(async () => {
    const m = document.querySelector("audio, video");
    const urls = performance.getEntriesByType("resource").map((e) => e.name)
      .filter((u) => u.includes("/api/listen/play/timeline?list="));
    if (!m || !urls.length) return { t: null, paused: true, seg: -1 };
    const url = urls[urls.length - 1];
    const all = (await (await fetch(url, { cache: "no-store" })).json()).entries.flatMap((e) => e.segments);
    const t = m.currentTime;
    return { t, paused: m.paused, list: new URL(url).searchParams.get("list"),
             seg: all.findIndex((s) => t >= s.start && t < s.start + s.dur) };
  });
  const over = page.getByRole("button", { name: "Start over" }).first();
  if (await over.isVisible().catch(() => false)) await over.click();
  let w = await where();
  for (let i = 0; i < 80 && !(w.seg === 3 && !w.paused); i++) { await page.waitForTimeout(250); w = await where(); }
  if (!(w.seg === 3 && !w.paused)) throw new Error("never playing at segment 3: " + JSON.stringify(w));
  await page.getByRole("group", { name: "Voice" }).getByRole("button", { name: "Sam" }).click();
  return JSON.stringify(w);
}
JS

# 1. Sign in; the runner's key; two native documents (English, Korean).
"$RUN" signin
ORG=$("$RUN" api GET /app/projects | sed -n '2,$p' | python3 -c 'import json,sys; print(next(p["tenant_id"] for p in json.load(sys.stdin)["projects"] if p["name"] == "sikstack"))')
"$RUN" api POST /app/credentials '{"name": "verify listen runner"}' | API="$API" python3 -c '
import json, os, sys
status, _, body = sys.stdin.read().partition("\n")
assert status == "status=201", status
p = os.path.join(os.environ["EV"], "runner.env")
fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(fd, ("KB_LISTEN_URL=%s\nKB_LISTEN_KEY=%s\nKB_LISTEN_POLL_S=5\n" % (os.environ["API"], json.loads(body)["key"])).encode())
os.close(fd)
print("runner key minted (org-level, by the owner); written to runner.env, not shown")
'
python3 - <<'PY'
import json, os, urllib.error, urllib.request
ev = os.environ["EV"]
env = dict(l.split("=", 1) for l in open(os.path.join(ev, "runner.env")).read().split())
def publish(body):
    req = urllib.request.Request(env["KB_LISTEN_URL"] + "/api/documents", method="POST", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + env["KB_LISTEN_KEY"]})
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"publish answered {e.code}: {e.read().decode()[:400]}")
base = {"project": "sikstack", "tags": ["verify", "listen"], "source_repo": "local", "commit": False, "format": "native"}
docs = {
    "en": publish({**base, "lang": "en", "title": "Listen verify English",
                   "summary": "A short English document the verify skill reads aloud.",
                   "markdown": "## How the river moved {#river}\n\n"
                   "The river began in the hills above the town, where snow melted slowly through the spring and fed a dozen small streams.\n\n"
                   "By the time it reached the old mill it was wide and calm, and children skipped flat stones across it every summer evening.\n\n"
                   "## What the town kept {#town}\n\n"
                   "The town kept a record of every flood on a painted post beside the bridge, so that nobody would forget how high the water could rise.\n"}),
    "ko": publish({**base, "lang": "ko", "title": "강과 마을", "slug": "listen-verify-korean",
                   "summary": "확인 스킬이 소리 내어 읽는 짧은 한국어 문서입니다.",
                   "markdown": "## 강이 흐르던 길 {#river}\n\n"
                   "강은 마을 위 언덕에서 시작되었고, 봄마다 천천히 녹는 눈이 작은 개울 여러 줄기를 채웠습니다.\n\n"
                   "오래된 방앗간에 이를 즈음 강은 넓고 잔잔해져서, 아이들은 여름 저녁마다 납작한 돌을 물 위로 튀겼습니다.\n\n"
                   "## 마을이 남긴 것 {#town}\n\n"
                   "마을은 다리 옆 칠한 기둥에 홍수가 날 때마다 물높이를 적어 두어, 물이 얼마나 높이 오를 수 있는지 아무도 잊지 않게 했습니다.\n"}),
    "book": publish({**base, "lang": "en", "title": "The bridge post",
                     "summary": "One chapter of a book the verify skill reads aloud.",
                     "markdown": "## The post {#post}\n\nA painted post stood beside the bridge, and every flood left a new line on it for the town to read.\n",
                     "book": {"slug": "listen-verify-book", "title": "Listen verify book", "kind": "subject", "subject": "verify"},
                     "chapter": {"key": "post", "title": "The bridge post"}}),
}
out = {k: {"id": d["id"], "stem": os.path.basename(d["rel_path"])[:-3]} for k, d in docs.items()}
json.dump(out, open(os.path.join(ev, "listen-docs.json"), "w"))
print("published", json.dumps(out))
PY
doc() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]][sys.argv[3]])' "$EV/listen-docs.json" "$1" "$2"; }

# 2. Listen on the English document; the runner makes it in Maya.
pw goto "$WEB/documents/$(doc en id)"
"$RUN" expect "Listen verify English" "How the river moved"
pw click 'role=button[name="Listen"]'
"$RUN" expect "Waiting for the Mac"
runner

# 3. It plays; the player's Voice row has Maya pressed.
"$RUN" expect "Playing"
pw click 'role=button[name="Open the player"]'
"$RUN" expect "Voice" "Maya" "Sam"
must "the Voice row presses Maya by default" "$(pressed)" Maya
must "the audio element advances" "$(sleep 2; playwright-cli -s="$SESSION" --raw run-code --filename="$EV/listen-where.js" | field paused)" False
shots voice-maya

# 4. Press Sam mid-listen at segment 3; the runner makes Sam's unit; it plays on from the same segment.
BEFORE=$(playwright-cli -s="$SESSION" --raw run-code --filename="$EV/listen-switch.js")
echo "before the switch (Maya's timeline): $BEFORE"
must "Sam is pressed at once" "$(pressed)" Sam
runner
i=0
until AFTER=$(playwright-cli -s="$SESSION" --raw run-code --filename="$EV/listen-where.js") \
  && [ "$(echo "$AFTER" | field paused)" = False ] && [ "$(echo "$AFTER" | field list)" != "$(echo "$BEFORE" | field list)" ] \
  && [ "$(echo "$AFTER" | field segs)" -gt 0 ]; do
  i=$((i + 1)); [ "$i" -gt 60 ] && { echo "FAIL Sam never played: $AFTER"; exit 1; }; sleep 0.5
done
echo "after the switch (Sam's timeline): $AFTER"
must "the switch keeps the spoken segment" "$(echo "$AFTER" | field seg)" "$(echo "$BEFORE" | field seg)"
must "Sam stays pressed" "$(pressed)" Sam
shots voice-sam
must "the English units are Maya's then Sam's" "$(psql_ "select string_agg(voice || ':' || state, ',' order by created_at) from listen_units where doc = '$(doc en stem)'")" "libra-maya:made,libra-sam:made"

# 5. A reload, then the Korean document: the pick carries; its unit is made in Sam.
pw reload
pw goto "$WEB/documents/$(doc ko id)"
"$RUN" expect "강이 흐르던 길"
pw click 'role=button[name="Listen"]'
pw click 'role=button[name="Open the player"]'
"$RUN" expect "Voice"
must "the Korean Listen starts in Sam" "$(pressed)" Sam
must "the API's state says libra-sam" "$("$RUN" api GET "/app/listen/state?org=$ORG&project=sikstack&doc=$(doc ko stem)" | sed -n '2,$p' | field voice)" libra-sam
runner
"$RUN" expect "Playing"
must "the Korean unit is Sam's, made" "$(psql_ "select string_agg(voice || ':' || state, ',') from listen_units where doc = '$(doc ko stem)'")" "libra-sam:made"
pw screenshot --filename="$EV/listen-korean-sam-1440.png"

# 6. A book from a chapter, in the chosen voice.
pw goto "$WEB/@$ORG/sikstack/books/listen-verify-book/post"
"$RUN" expect "The bridge post" "Chapter 1 of 1"
pw click 'role=button[name="Listen"]'
runner
"$RUN" expect "Playing"
must "the chapter's unit is Sam's, made" "$(psql_ "select string_agg(voice || ':' || state, ',') from listen_units where doc = '$(doc book stem)'")" "libra-sam:made"

# 7. Nothing truncated: each made paragraph segment's pace sits in the band.
psql_ "select coalesce(json_agg(json_build_object('voice', u.voice, 'lang', u.lang, 'segments', p.segments, 'segment_seconds', p.segment_seconds)), '[]') from listen_parts p join listen_units u on u.id = p.unit_id where p.made_at is not null" | python3 -c '
import json, sys
band = {"ko": (6.4 * 0.7, 7.3 * 1.3), "en": (14.0 * 0.7, 16.3 * 1.3)}
bad = n = 0
for r in json.load(sys.stdin):
    lo, hi = band[r["lang"]]
    for seg, secs in zip(r["segments"], r["segment_seconds"]):
        text = seg.get("text") or ""
        if len(text) < 40:  # titles and headings: the pause outweighs the speech
            continue
        cps = len(text) / max(secs - 0.35, 0.01)
        ok = lo <= cps <= hi
        n += 1; bad += not ok
        print("pace %s %s chars=%d seconds=%.2f cps=%.1f band=%.1f-%.1f %s" % (r["voice"], r["lang"], len(text), secs, cps, lo, hi, "ok" if ok else "OUT"))
print("pace: %d paragraph segments, %d out of band" % (n, bad))
sys.exit(1 if bad or n < 8 else 0)
'

# 8. The runner's log: every job claimed, rendered and finished; none failed.
must "jobs claimed = finished" "$(grep -c ' claimed ' "$EV/runner.log")" "$(grep -c ' finished ' "$EV/runner.log")"
must "jobs rendered = finished" "$(grep -c ' rendered ' "$EV/runner.log")" "$(grep -c ' finished ' "$EV/runner.log")"
must "no job failed" "$(grep -c ' failed ' "$EV/runner.log" || true)" 0
grep -E ' (claimed|rendered|finished) ' "$EV/runner.log"
pw screenshot --filename="$EV/listen.png"
```

**Proof:** the dock reads Playing after each render (the audio element's `currentTime` advances; nothing here hears it: the sound itself is the operator's ear). `listen-voice-maya-1440.png` / `-375.png`: the open player, Maya pressed. `listen-voice-sam-1440.png` / `-375.png`: Sam pressed, playing on; the log's `before` and `after` lines show the same `seg` on two different timelines (`list`). `listen_units` holds the English document in `libra-maya` then `libra-sam`, and the Korean one and the chapter in `libra-sam`, every one `made`, and the API's state for the Korean document says `voice: "libra-sam"`. Every `pace` line is `ok`. `runner.log` has as many `claimed`, `rendered` and `finished` lines as jobs, and no `failed`. Then `run.sh down`.

The `run.sh api` calls here share the test account's cached session (`SKILL.md`), plus `signin`.
