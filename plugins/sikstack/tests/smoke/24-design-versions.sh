# tests/smoke/24-design-versions.sh: the design upload's limits, design versions and the stop's batch (on Test 33's
# checkout and fake). Tests 33c 33b.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 33c: the design upload's own idle limit and its failure line, on Test 33's checkout and fake (it runs before Test 33b, which stops the fake) -- a server silent for 30 s after an upload's last byte still publishes, a listing as silent fails at 10 s, and an upload silent past its limit says the build may still have landed; only whether the whole request was handed to the socket picks the line: a body stopped mid-send, a refused connection and a stalled set-up say nothing was published, a server that reads the whole body and closes unanswered (over HTTP and TLS) says it may still have been =="
# (a) the upload's own idle limit (wf_net.CLOUD_UPLOAD_IDLE, 90 s once connected): a server silent for 30 s after a
# 4 MB upload's last byte (busy with it) still publishes; a listing silent as long still fails at the 10 s every other
# request keeps; an upload silent past its limit after the whole body is one line that cannot say whether the build
# landed and names design-builds (in-process, the limit at 2 s, the server silent for 10 s). Each silence sits at least 8 s, on the suite's clock, from every limit
# it is judged against (30 against 90 and 10, 10 against 2), so a loaded machine's scheduling lag cannot cross it: a
# silence of 3 s against the limit of 2 s once published under the parallel runner.
fake_ctl "$DPS" '{"design_wait": {"seconds": 30, "method": "POST"}}'
dp_o24=$(dp "$DPH" design-publish --folder "$DPW/wide"); dp_rc24=$?
fake_ctl "$DPS" '{"design_wait": {"seconds": 30, "method": "GET"}}'
dp_o25=$(dp "$DPH" design-builds); dp_rc25=$?
fake_ctl "$DPS" '{"design_wait": {"seconds": 10, "method": "POST"}}'
dp_o26=$( cd "$DPH" && XDG_CONFIG_HOME="$DPX" python3 - "$DPW/wide" <<'PY2' 2>&1
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("workflow_engine", os.environ["ENG"])
mod = importlib.util.module_from_spec(spec); sys.modules["workflow_engine"] = mod; spec.loader.exec_module(mod)
net = sys.modules["wf_net"]  # the transport the engine imported: the limit design-publish reads at its upload
net.CLOUD_UPLOAD_IDLE = 2 * net.CLOUD_TIME_SCALE
try:
    sys.exit(mod.main(["design-publish", "--folder", sys.argv[1]]))
except SystemExit as exc:
    print(exc.code if isinstance(exc.code, str) else f"exit {exc.code}")
PY2
)
fake_ctl "$DPS" '{"design_wait": null}'
[ "$dp_rc24" = 0 ] && printf '%s\n' "$dp_o24" | grep -q '^published=b' && [ "$(printf '%s\n' "$dp_o24" | grep -c '')" = 1 ] \
  && [ "$dp_rc25" = 1 ] && [ "$dp_o25" = "design-builds: sikstack is not reachable at $DPS (no byte moved for $(sc 10) s): nothing was read" ] \
  && [ "$dp_o26" = "design-publish: sikstack is not reachable at $DPS (no byte moved for $(sc 2) s): the build may still have been published: design-builds lists the project's builds" ] \
  && ok "a server silent for 30 s after an upload's last byte still publishes it (the upload waits up to 90 s); a listing as silent fails at 10 s in one line; an upload silent past its limit says the build may still have landed and names design-builds" \
  || bad "the upload's idle limit is wrong -- rc=$dp_rc24/$dp_rc25 [$dp_o24] [$dp_o25] [$dp_o26]"
# (b) the line is chosen only by whether the whole request was handed to the socket. Not yet: a body stopped mid-send
# (the server reads 1 MB of about 24 MB, then stays silent 10 s: it fails at the upload's own limit, patched to 2 s), a
# refused connection (at once) and a set-up that stalls (a TLS port that never answers: at the connect's 10 s, the
# upload's 2 s notwithstanding) say nothing was published. Handed over: a server that reads the whole body, then closes
# 0, 0.3 or 0.8 s later (on the suite's clock) with no answer says the build may still have been published, over HTTP
# (the fake) and over TLS (a local server, when openssl makes its certificate). In-process, the refused, stalled and
# TLS targets stand in for the server at the upload only (the key check before it reaches the fake).
mkdir -p "$DPW/heavy/out" && cp "$DPW/files/out/manifest.json" "$DPW/heavy/out/" \
  && head -c 24000000 /dev/urandom > "$DPW/heavy/out/noise"
dp_may="the build may still have been published: design-builds lists the project's builds"
dp_o27=""
for dp_d in 0 0.3 0.8; do
  fake_ctl "$DPS" "{\"design_stall\": {\"after\": 100000000, \"seconds\": $dp_d, \"method\": \"POST\"}}"
  dp_o=$(dp "$DPH" design-publish --folder "$DPW/wide"); dp_o27="$dp_o27$dp_o rc=$?
"
done
dp_whole=$(python3 -c 'import json, sys
print(sum(1 for l in open(sys.argv[1]) for e in [json.loads(l)] if e.get("status") == "stalled" and e.get("bytes") and e.get("bytes") == e.get("length")))' "$DPL")
dp_tls=""
if command -v openssl >/dev/null 2>&1 && openssl req -x509 -newkey rsa:2048 -nodes -keyout "$DPW/tls.key" -out "$DPW/tls.crt" -days 2 \
     -subj /CN=localhost -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" > "$DPW/openssl.txt" 2>&1; then
  dp_tls="$DPW/tls"
else
  echo "note: no openssl to make a test certificate: the TLS close rows are skipped ($(tail -1 "$DPW/openssl.txt" 2>/dev/null))"
fi
fake_ctl "$DPS" '{"design_stall": {"after": 1000000, "seconds": 10, "method": "POST"}}'
dp_o28=$( cd "$DPH" && XDG_CONFIG_HOME="$DPX" python3 - "$DPW/heavy" "$DPW/wide" "$dp_tls" <<'PY2' 2>&1
import importlib.util, os, socket, ssl, sys, threading, time
spec = importlib.util.spec_from_file_location("workflow_engine", os.environ["ENG"])
mod = importlib.util.module_from_spec(spec); sys.modules["workflow_engine"] = mod; spec.loader.exec_module(mod)
net, wf_cloud_lease = sys.modules["wf_net"], sys.modules["wf_cloud_lease"]  # the transport and the module the design verbs call
net.CLOUD_UPLOAD_IDLE = 2 * net.CLOUD_TIME_SCALE
real = wf_cloud_lease.api_call
heavy, wide, tls = sys.argv[1:4]
def publish(name, folder, server=None):
    def call(link, prog, nothing, method, path, **kw):
        if method == "POST" and server:
            link.server = server
        return real(link, prog, nothing, method, path, **kw)
    wf_cloud_lease.api_call = call
    try:
        code = mod.main(["design-publish", "--folder", folder])
    except SystemExit as exc:
        code = exc.code
    line = code if isinstance(code, str) else f"exit {code}"
    print(f"{name}: " + (line.replace(server, "<server>") if server else line))
def tls_close(delay, whole):  # reads the whole body over TLS, then closes `delay` s later (the suite's clock), unanswered
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tls + ".crt", tls + ".key")
    ls = socket.socket(); ls.bind(("127.0.0.1", 0)); ls.listen(4)
    def run():
        raw, _ = ls.accept()
        try:
            c = ctx.wrap_socket(raw, server_side=True)
            buf = b""
            while b"\r\n\r\n" not in buf:
                piece = c.recv(65536)
                if not piece:
                    return
                buf += piece
            head, rest = buf.split(b"\r\n\r\n", 1)
            length = int([h for h in head.split(b"\r\n") if h.lower().startswith(b"content-length:")][0].split(b":")[1])
            got = len(rest)
            while got < length:
                piece = c.recv(65536)
                if not piece:
                    break
                got += len(piece)
            whole.append(got == length)
            time.sleep(delay * net.CLOUD_TIME_SCALE)
        except (OSError, ssl.SSLError):
            pass
        finally:
            raw.close(); ls.close()
    threading.Thread(target=run, daemon=True).start()
    return f"https://127.0.0.1:{ls.getsockname()[1]}"
publish("mid-send", heavy)
dead = socket.socket(); dead.bind(("127.0.0.1", 0)); dead_port = dead.getsockname()[1]; dead.close()
publish("refused", wide, f"http://127.0.0.1:{dead_port}")
mute = socket.socket(); mute.bind(("127.0.0.1", 0)); mute.listen(4)  # the kernel accepts; nothing ever answers
publish("set-up", wide, f"https://127.0.0.1:{mute.getsockname()[1]}")
if tls:
    ssl._create_default_https_context = lambda *a, **k: ssl.create_default_context(cafile=tls + ".crt")
    whole = []
    for delay in (0, 0.3, 0.8):
        publish(f"tls-{delay:g}", wide, tls_close(delay, whole))
    print(f"tls-whole: {sum(whole)}")
PY2
)
fake_ctl "$DPS" '{"design_stall": null}'
dp_st28=$(grep '"status": "stalled"' "$DPL" | grep -c '"bytes": 1000000,')
dp_x28='design-publish: sikstack is not reachable at <server> '
dp_tls_ok=1
if [ -n "$dp_tls" ]; then
  [ "$(printf '%s\n' "$dp_o28" | grep -c "^tls-[0-9.]*: $dp_x28(.*): $dp_may\$")" = 3 ] \
    && [ "$(printf '%s\n' "$dp_o28" | sed -n 7p)" = "tls-whole: 3" ] || dp_tls_ok=0
fi
[ "$(printf '%s' "$dp_o27" | grep -c "^design-publish: sikstack is not reachable at $DPS (.*): $dp_may rc=1\$")" = 3 ] \
  && [ "$dp_whole" = 3 ] && [ "$dp_st28" = 1 ] && [ "$dp_tls_ok" = 1 ] \
  && [ "$(printf '%s\n' "$dp_o28" | sed -n 1p)" = "mid-send: design-publish: sikstack is not reachable at $DPS (no byte moved for $(sc 2) s): nothing was published" ] \
  && printf '%s\n' "$dp_o28" | sed -n 2p | grep -q "^refused: $dp_x28(.*[Cc]onnection refused): nothing was published\$" \
  && printf '%s\n' "$dp_o28" | sed -n 3p | grep -Eq "^set-up: $dp_x28\((no byte moved for|fewer than 1024 bytes moved in) $(sc 10) s\): nothing was published\$" \
  && ok "only whether the whole request was handed to the socket picks the line: a body stopped mid-send (at the upload's own limit), a refused connection and a set-up that stalls (at the connect's 10 s) say nothing was published; a server that reads the whole body and closes 0, 0.3 or 0.8 s later says the build may still have been published, over HTTP and over TLS$([ -n "$dp_tls" ] || printf ' (TLS skipped: no openssl)')" \
  || bad "the upload's failure line is wrong -- whole=$dp_whole stalled=$dp_st28 tls=$dp_tls_ok [$dp_o27] [$dp_o28]"

# ---------------------------------------------------------------------------
echo "== Test 33b: the design publish verbs' versions, on Test 33's checkout and fake -- --slice records each publish in the slice's folder (crossing the cloud boundary) and the next one revises its last build, --revises overrides; the retired design-feedback is one line with exit 0 and no request; the key appears nowhere =="
# (j) versions (0.33.0). design-publish --slice records each publish in the slice's
# design-publishes.json (crossing the cloud boundary, so sikstack holds it) and the next publish from that slice sends
# revises=<its last build>; --revises none and --revises <build> override; a --revises the project lacks is refused
# with no upload; a deleted last build is skipped for the one before it.
# No row here judges a wait, so the engine runs on the shipped clock (10 s idle limits), not the suite's (1 s): a
# machine too busy to move a byte for 1 s refused a pull's begin step and failed a row on no fault of its own. Test
# 33's fake keeps the suite's clock; the block puts the variable back at its end.
dp_scale0=$SIKSTACK_TEST_TIME_SCALE; export SIKSTACK_TEST_TIME_SCALE=1
dp_posts() { grep '"route": "design"' "$DPL" | grep -c '"method": "POST"'; }
dp_revs() { python3 - "$DPL" <<'PY2'
import json, sys
print(" ".join(str(json.loads(l).get("revises")) for l in open(sys.argv[1]) if '"route": "design"' in l and '"method": "POST"' in l and '"status": 201' in l))
PY2
}
{ dp "$DPH" phase new --phase P1 --name "Design probe" --objective "probe the design verbs" \
  && dp "$DPH" slice new --phase P1 --slice P1.S1 --name "design" --kind co-work; } > "$DPW/j-setup.txt" 2>&1 \
  || bad "design publish probe: the phase and slice could not be made -- $(tail -3 "$DPW/j-setup.txt")"
DPJ="$DPH/.sikstack/works/phases/active/P1/slices/P1.S1"
dp_r0=$(dp_revs); dp_ws30=$(ws_requests "$DPL")
dp_o30=$(dp "$DPH" design-publish --folder web/design --slice P1.S1 --page /d/); dp_rc30=$?
dp_ws31=$(ws_requests "$DPL")
dp_o31=$(dp "$DPH" design-publish --folder web/design --slice 1.S1); dp_rc31=$?
dp_o32=$(dp "$DPH" design-publish --folder web/design --slice P1.S1 --revises none); dp_rc32=$?
dp_id30=$(printf '%s\n' "$dp_o30" | sed -n 's/^published=\([^ ]*\) .*/\1/p'); dp_id31=$(printf '%s\n' "$dp_o31" | sed -n 's/^published=\([^ ]*\) .*/\1/p')
dp_id32=$(printf '%s\n' "$dp_o32" | sed -n 's/^published=\([^ ]*\) .*/\1/p')
dp_ws33=$(ws_requests "$DPL")
dp_o33=$(dp "$DPH" design-publish --folder web/design --revises "$dp_id30"); dp_rc33=$?
dp_p34=$(dp_posts); dp_o34=$(dp "$DPH" design-publish --folder web/design --revises bzzzzzzzzzzzzzzzzzzzzzzzzz); dp_rc34=$?
dp_o34b=$(dp "$DPH" design-publish --folder web/design --revises nope); dp_rc34=$dp_rc34$?; dp_p34b=$(dp_posts); dp_ws34=$(ws_requests "$DPL")
dp_o35d=$(dp "$DPH" design-delete "$dp_id32"); dp_o35=$(dp "$DPH" design-publish --folder web/design --slice P1.S1); dp_rc35=$?
dp_id35=$(printf '%s\n' "$dp_o35" | sed -n 's/^published=\([^ ]*\) .*/\1/p')
dp_ws36=$(ws_requests "$DPL")
dp_rec=$(python3 - "$DPJ/design-publishes.json" <<'PY2'
import json, sys
r = json.load(open(sys.argv[1]))
print(r["slice"], " ".join(f"{p['build']}<{p['revises']}>{','.join(p['pages'])}" for p in r["publishes"]))
PY2
)
dp_held=$(curl -s "$DPS/_fake/file?path=works/phases/active/P1/slices/P1.S1/design-publishes.json" | python3 -c 'import base64,json,sys; print(len(json.loads(base64.b64decode(json.load(sys.stdin)["content"]))["publishes"]))' 2>/dev/null)
[ "$dp_rc30$dp_rc31$dp_rc32$dp_rc33$dp_rc35" = 00000 ] && [ "$dp_rc34" = 11 ] && [ "$dp_p34b" = "$dp_p34" ] \
  && [ "$(dp_revs)" = "$dp_r0 None $dp_id30 None $dp_id30 $dp_id31" ] \
  && printf '%s\n' "$dp_o30" | sed -n 2p | grep -q "^revises=none slice=P1.S1 publishes=1 record=.*/P1.S1/design-publishes.json\$" \
  && printf '%s\n' "$dp_o31" | sed -n 2p | grep -q "^revises=$dp_id30 slice=P1.S1 publishes=2 " \
  && printf '%s\n' "$dp_o33" | sed -n 2p | grep -q "^revises=$dp_id30\$" \
  && printf '%s\n' "$dp_o34" | grep -q "^design-publish: refused -- --revises bzzzzzzzzzzzzzzzzzzzzzzzzz is no build of this project .*(nothing was published)\$" \
  && printf '%s\n' "$dp_o34b" | grep -q "^design-publish: refused -- --revises 'nope' is not a build id" \
  && printf '%s\n' "$dp_o35" | sed -n 2p | grep -q "^revises=$dp_id31 slice=P1.S1 publishes=4 " \
  && [ "$dp_rec" = "P1.S1 $dp_id30<None>/d/ $dp_id31<$dp_id30>/d/ $dp_id32<None> $dp_id35<$dp_id31>/d/" ] && [ "$dp_held" = 4 ] \
  && [ "$dp_ws31" -gt "$dp_ws30" ] && [ "$dp_ws34" -gt "$dp_ws33" ] && [ "$dp_ws36" -gt "$dp_ws34" ] \
  && ok "design-publish --slice records each publish (build, url, revises, pages) in the slice's design-publishes.json, crossing the cloud boundary (sikstack holds the record), and the next publish from it sends revises=<its last build> (a brief slice id too); --revises none sends none, --revises <build> sends it with no slice (none is in progress, so nothing records it); a --revises the project lacks or not a build id is refused with no upload; with the slice's last build deleted the next publish revises the one before it" \
  || bad "the publish's revises are wrong -- rc=$dp_rc30/$dp_rc31/$dp_rc32/$dp_rc33/$dp_rc34/$dp_rc35 revs=[$(dp_revs)] rec=[$dp_rec] held=$dp_held ws=$dp_ws30/$dp_ws31/$dp_ws33/$dp_ws34/$dp_ws36/$(ws_requests "$DPL") [$dp_o30] [$dp_o31] [$dp_o33] [$dp_o34] [$dp_o35]"
# design-feedback, as an older plugin's stop calls it: one line, exit 0, linked or not, with no request and no file.
dp_n40=$(dp_n)
dp_o40=$(dp "$DPH" design-feedback --slice P1.S1); dp_rc40=$?
dp_o41=$(dp "$DPH" design-feedback "$dp_id31" --slice P1.S1); dp_rc41=$?
dp_o42=$(dp "$DPU" design-feedback --slice P1.S1); dp_rc42=$?
[ "$dp_rc40$dp_rc41$dp_rc42" = 000 ] && [ "$(dp_n)" = "$dp_n40" ] && [ ! -e "$DPJ/feedback.md" ] \
  && [ "$dp_o40" = "design-feedback: design builds take no reviewer notes any more, so there is nothing to pull and nothing is waiting" ] \
  && [ "$dp_o41" = "$dp_o40" ] && [ "$dp_o42" = "$dp_o40" ] \
  && ok "design-feedback, retired, says in one line that builds take no notes, exits 0, sends nothing and writes nothing: by slice, by build and in an unlinked checkout" \
  || bad "design-feedback is not one quiet line -- rc=$dp_rc40/$dp_rc41/$dp_rc42 sent=$dp_n40/$(dp_n) [$dp_o40] [$dp_o41] [$dp_o42]"
if grep -rqF "$DPK" "$DPH" "$DPW"/*.txt "$DPW/fake" 2>/dev/null || printf '%s\n' "$dp_o2$dp_o4$dp_o5$dp_o13$dp_o15" | grep -qF "$DPK"; then
  bad "the workspace key leaked into the tree, the output or the request log"
fi
kill "$DP_PID" 2>/dev/null; wait "$DP_PID" 2>/dev/null
export SIKSTACK_TEST_TIME_SCALE="$dp_scale0"

# ---------------------------------------------------------------------------
echo "== Test 33d: design round titles, per-version change flags, cloud-safe slice inference and cross-slice fallback -- --title validates pre-upload and packs manifest.round.title (v2 inherits, v3 overrides, design-builds prints version= and title=); --changed-page and --changed-state validate pre-upload and pack manifest.round.changes; omitted --slice in cloud mode is silent on 0 matches, infers 1 active co-work slice scoped by stream_phases (syncing design-publishes.json), and notes >1 matches; cross-slice fallback chains overlapping --page with a --revises none note =="
dv_scale0=$SIKSTACK_TEST_TIME_SCALE; export SIKSTACK_TEST_TIME_SCALE=1
newtmp DVW; DVX="$DVW/xdg"; DVH="$DVW/host"
dv() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$DVX" python3 "$ENG" "$@" ) 2>&1; }
{ mkhost "$DVH" && printf 'prod\n' > "$DVH/README.md" && git -C "$DVH" add README.md && git -C "$DVH" commit -qm "chore: product" && git -C "$DVH/.sikstack" add -A && git -C "$DVH/.sikstack" commit -q --allow-empty -m install; } > "$DVW/setup.txt" 2>&1 \
  || bad "design versions probe: setup failed -- $(tail -3 "$DVW/setup.txt")"
dp_build "$DVH/web/design" design/data/sample/recording.json
python3 - "$DVH/web/design/out/manifest.json" <<'PY2'
import json, sys
m = json.load(open(sys.argv[1]))
for p in m["pages"]:
    p["states"] = {"/d/": [{"key": "empty", "label": "Empty", "order": 1}, {"key": "full", "label": "Full", "order": 2}],
                   "/f/1/": [{"key": "a", "label": "A", "order": 1}, {"key": "b", "label": "B", "order": 2}],
                   "/f/2/": [{"key": "a", "label": "A", "order": 1}]}.get(p["entry"], [])
m["pages"].append({"name": "Odd", "entry": "/odd/", "order": 6, "states": ["bare", {"key": "nolabel"}, {"key": "ok", "label": "OK"}]})
m["options"] = {"name": None, "entry": "/options/", "directions": [{"key": "a", "label": "A", "entry": "/options/?direction=a"}]}
json.dump(m, open(sys.argv[1], "w"))
PY2
DVK="dv-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
printf '%s\n' "$DVK" > "$DVW/key"; chmod 600 "$DVW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$DVW/fake" --port-file "$DVW/port" --key-file "$DVW/key" \
  --project proj-dv --org org-dv --lifetime 900 > "$DVW/fake.txt" 2>&1 &
DV_PID=$!
for _ in $(seq 1 100); do [ -s "$DVW/port" ] && break; sleep 0.1; done
DVS="http://127.0.0.1:$(cat "$DVW/port" 2>/dev/null)"; DVL="$DVW/fake/requests.jsonl"
printf '%s\n' "$DVK" | ( cd "$DVH" && XDG_CONFIG_HOME="$DVX" python3 "$ENG" link "$DVS/projects/proj-dv" --paste-key ) > "$DVW/link.txt" 2>&1 \
  || bad "design versions probe: link failed -- $(tail -2 "$DVW/link.txt")"
dv_n() { grep -c '"route": "design"' "$DVL" 2>/dev/null || true; }
dv_all() { grep -c '' "$DVL" 2>/dev/null || true; }
dv_ws_commits() { grep '"path": "/api/workspace/' "$DVL" 2>/dev/null | grep -c '/commit"' || true; }
dv_round() { python3 - "$DVL" "$1" <<'PY2'
import json, sys
posts = [json.loads(l) for l in open(sys.argv[1]) if '"route": "design"' in l and '"method": "POST"' in l]
print(json.dumps(posts[int(sys.argv[2])].get("round", "unlogged"), ensure_ascii=False))
PY2
}
# (a) 0 active co-work slices: omitted --slice, with --revises or without, crosses cloud_run with 0 workspace commits
# and emits 1 line; design-builds makes 0 workspace requests; --title packs round.title while out/manifest.json stays
# untouched; v2 inherits title, v3 overrides; design-builds prints version= and title=.
dv_m0=$(sha_stdin < "$DVH/web/design/out/manifest.json"); dv_ws0=$(ws_requests "$DVL"); dv_wc0=$(dv_ws_commits); dv_hd0=$(fake_head "$DVS")
dv_o1=$(dv "$DVH" design-publish --folder web/design --title "  Round   One  " --page /d/ --state empty --state full); dv_rc1=$?
dv_id1=$(printf '%s\n' "$dv_o1" | sed -n 's/^published=\([^ ]*\) .*/\1/p')
dv_r1=$(dv_round -1); dv_ws1=$(ws_requests "$DVL"); dv_wc1=$(dv_ws_commits); dv_hd1=$(fake_head "$DVS")
dv_o2=$(dv "$DVH" design-publish --folder web/design --revises "$dv_id1" --page /d/ --state empty --state full --changed-page /d/ --changed-state full); dv_rc2=$?
dv_id2=$(printf '%s\n' "$dv_o2" | sed -n 's/^published=\([^ ]*\) .*/\1/p'); dv_r2=$(dv_round -1)
dv_o3=$(dv "$DVH" design-publish --folder web/design --revises "$dv_id2" --title "Round Three" --page /d/ --state empty --state full --changed-state empty); dv_rc3=$?
dv_id3=$(printf '%s\n' "$dv_o3" | sed -n 's/^published=\([^ ]*\) .*/\1/p'); dv_r3=$(dv_round -1)
dv_ws2b=$(ws_requests "$DVL"); dv_ls=$(dv "$DVH" design-builds); dv_lrc=$?
dv_ws2a=$(ws_requests "$DVL"); dv_wc1=$(dv_ws_commits); dv_hd1=$(fake_head "$DVS")
dv_o4=$(dv "$DVH" design-publish --folder web/design --page /options/ --page '/f/[id]' --changed-page /options/ --changed-page '/f/[id]' --changed-state a); dv_rc4=$?
dv_r4=$(dv_round -1)
# a revision with no --page keeps the round of the build it revises (sikstack's answer), and says so; one that names no
# change says what the reviewer will not see marked
dv_o5=$(dv "$DVH" design-publish --folder web/design --revises "$dv_id3" --changed-page /f/1/); dv_rc5=$?; dv_r5=$(dv_round -1)
dv_id5=$(printf '%s\n' "$dv_o5" | sed -n 's/^published=\([^ ]*\) .*/\1/p')
dv_o6=$(dv "$DVH" design-publish --folder web/design --revises "$dv_id5"); dv_rc6=$?
[ "$dv_rc5$dv_rc6" = 00 ] && [ "$dv_r5" = '{"changes": {"pages": ["/f/1/"], "states": {}}}' ] \
  && printf '%s\n' "$dv_o5" | grep -q "^note: no --page: this version keeps the round of $dv_id3 (2 pages)\$" \
  && ! printf '%s\n' "$dv_o5$dv_o2" | grep -q "^note: no --changed-page" \
  && ! printf '%s\n' "$dv_o5$dv_o2$dv_o1" | grep -q "^note: a first version" \
  && printf '%s\n' "$dv_o4" | grep -q "^note: a first version marks nothing as changed: this publish revises no build" \
  && printf '%s\n' "$dv_o6" | grep -q "^note: no --page: this version keeps the round of $dv_id5 (2 pages)\$" \
  && printf '%s\n' "$dv_o6" | grep -q "^note: no --changed-page or --changed-state: this version marks as changed only the pages and states it adds" \
  && ok "a revision with no --page keeps its parent's round plus its changed pages and says so in one note; one naming no change gets one note, a flagged revision none, and flags on a first version one that they mark nothing" \
  || bad "round inheritance or its notes are wrong -- rc=$dv_rc5$dv_rc6 r5=[$dv_r5] o5=[$dv_o5] o6=[$dv_o6]"
[ "$dv_rc1$dv_rc2$dv_rc3$dv_rc4$dv_lrc" = 00000 ] && [ "$(printf '%s\n' "$dv_o1" | grep -c '')" = 1 ] \
  && [ "$dv_ws1" -gt "$dv_ws0" ] && [ "$dv_wc1" = "$dv_wc0" ] && [ "$dv_hd1" = "$dv_hd0" ] && [ "$dv_ws2b" -gt "$dv_ws1" ] && [ "$dv_ws2a" = "$dv_ws2b" ] \
  && [ "$(sha_stdin < "$DVH/web/design/out/manifest.json")" = "$dv_m0" ] \
  && [ "$dv_r1" = '{"pages": ["/d/"], "states": {"/d/": ["empty", "full"]}, "title": "Round One"}' ] \
  && [ "$dv_r2" = '{"pages": ["/d/"], "states": {"/d/": ["empty", "full"]}, "changes": {"pages": ["/d/"], "states": {"/d/": ["full"]}}}' ] \
  && [ "$dv_r3" = '{"pages": ["/d/"], "states": {"/d/": ["empty", "full"]}, "title": "Round Three", "changes": {"pages": ["/d/"], "states": {"/d/": ["empty"]}}}' ] \
  && [ "$dv_r4" = '{"pages": ["/f/1/", "/f/2/", "/options/"], "changes": {"pages": ["/f/1/", "/f/2/", "/options/"], "states": {"/f/1/": ["a"], "/f/2/": ["a"]}}}' ] \
  && printf '%s\n' "$dv_ls" | grep -q "^$dv_id1 .* version=v1/3 title=\"Round One\" " \
  && printf '%s\n' "$dv_ls" | grep -q "^$dv_id2 .* version=v2/3 title=\"Round One\" " \
  && printf '%s\n' "$dv_ls" | grep -q "^$dv_id3 .* version=v3/3 title=\"Round Three\" " \
  && ok "design-publish packs --title and --changed-page/--changed-state into manifest.round (leaving out/manifest.json untouched); v2 inherits v1's title, v3 overrides it; design-builds prints version=v<n>/<total> and title=\"...\"; 0 active co-work slices emits 1 line with 0 workspace commits, with --revises or without" \
  || bad "title/changes publish or design-builds is wrong -- rc=$dv_rc1$dv_rc2$dv_rc3$dv_rc4$dv_lrc ws=$dv_ws0/$dv_ws1/$dv_ws2a wc=$dv_wc0/$dv_wc1 hd=$dv_hd0/$dv_hd1 r1=[$dv_r1] r2=[$dv_r2] r3=[$dv_r3] r4=[$dv_r4] ls=[$dv_ls]"
# (b) pre-upload refusals (zero total HTTP requests, workspace + design, and dirty .sikstack/ truth untouched).
cp "$DVH/.sikstack/docs/current/product.md" "$DVW/product.saved"
printf '\nunrelated dirty truth edit\n' >> "$DVH/.sikstack/docs/current/product.md"
dv_n0=$(dv_n); dv_t0=$(dv_all); dv_ws_b0=$(ws_requests "$DVL"); dv_hd_b0=$(fake_head "$DVS")
dv_long=$(python3 -c 'print("x" * 121)'); dv_ctrl=$(python3 -c 'print("bad\x07title", end="")')
dv_e1=$(dv "$DVH" design-publish --folder web/design --title "   "); dv_erc=$?
dv_e2=$(dv "$DVH" design-publish --folder web/design --title "$dv_ctrl"); dv_erc=$dv_erc$?
dv_e3=$(dv "$DVH" design-publish --folder web/design --title "$dv_long"); dv_erc=$dv_erc$?
dv_e4=$(dv "$DVH" design-publish --folder web/design --changed-page /nope/); dv_erc=$dv_erc$?
dv_e5=$(dv "$DVH" design-publish --folder web/design --changed-state full); dv_erc=$dv_erc$?
dv_e6=$(dv "$DVH" design-publish --folder web/design --changed-page /options/ --changed-state a); dv_erc=$dv_erc$?
dv_e7=$(dv "$DVH" design-publish --folder web/design --changed-page /d/ --changed-state nope); dv_erc=$dv_erc$?
dv_e8=$(dv "$DVH" design-publish --folder web/design --changed-page '/f/[id]' --changed-state b); dv_erc=$dv_erc$?
dv_e9=$(dv "$DVH" design-publish --folder web/design --changed-page /odd/ --changed-state bare); dv_erc=$dv_erc$?
dv_e10=$(dv "$DVH" design-publish --folder web/design --page /d/ --changed-page /f/1/); dv_erc=$dv_erc$?
dv_e11=$(dv "$DVH" design-publish --folder web/design --page /d/ --changed-page /options/); dv_erc=$dv_erc$?
dv_t1=$(dv_all); dv_ws_b1=$(ws_requests "$DVL"); dv_hd_b1=$(fake_head "$DVS")
grep -q 'unrelated dirty truth edit' "$DVH/.sikstack/docs/current/product.md"; dv_dirty=$?
cp "$DVW/product.saved" "$DVH/.sikstack/docs/current/product.md"
[ "$dv_erc" = 11111111111 ] && [ "$(dv_n)" = "$dv_n0" ] && [ "$dv_t1" = "$dv_t0" ] \
  && [ "$dv_ws_b1" = "$dv_ws_b0" ] && [ "$dv_hd_b1" = "$dv_hd_b0" ] && [ "$dv_dirty" = 0 ] \
  && printf '%s\n' "$dv_e1" | grep -q '^design-publish: refused -- --title must not be empty' \
  && printf '%s\n' "$dv_e2" | grep -q '^design-publish: refused -- --title contains a disallowed control character' \
  && printf '%s\n' "$dv_e3" | grep -q '^design-publish: refused -- --title is 121 characters: the cap is 120 characters' \
  && printf '%s\n' "$dv_e4" | grep -q "^design-publish: refused -- --changed-page '/nope/' is no page of the build" \
  && printf '%s\n' "$dv_e5" | grep -q "^design-publish: refused -- --changed-state 'full' comes before any --changed-page or --page" \
  && printf '%s\n' "$dv_e6" | grep -q "^design-publish: refused -- --changed-state 'a' follows --changed-page '/options/'" \
  && printf '%s\n' "$dv_e7" | grep -q "^design-publish: refused -- --changed-state 'nope' is no state of the page '/d/'" \
  && printf '%s\n' "$dv_e8" | grep -q "^design-publish: refused -- --changed-state 'b' is no state of the page '/f/2/'" \
  && printf '%s\n' "$dv_e9" | grep -q "^design-publish: refused -- --changed-state 'bare' is no state of the page '/odd/'" \
  && printf '%s\n' "$dv_e10" | grep -q "^design-publish: refused -- --changed-page '/f/1/' (/f/1/) is outside this round's --page list" \
  && printf '%s\n' "$dv_e11" | grep -q "^design-publish: refused -- --changed-page '/options/' (/options/) is outside this round's --page list" \
  && ok "pre-upload refusals send zero total HTTP requests (workspace + design) and never commit dirty .sikstack/ truth: empty, control-char and >120-char --title, unknown or out-of-round --changed-page, misplaced/options/unknown/route-mismatched/malformed --changed-state" \
  || bad "pre-upload refusals wrong -- rc=$dv_erc sent=$dv_n0/$(dv_n) all=$dv_t0/$dv_t1 ws=$dv_ws_b0/$dv_ws_b1 hd=$dv_hd_b0/$dv_hd_b1 dirty=$dv_dirty [$dv_e1] [$dv_e2] [$dv_e3] [$dv_e4] [$dv_e5] [$dv_e6] [$dv_e7] [$dv_e8] [$dv_e9] [$dv_e10] [$dv_e11]"
# (c) cloud-mode omitted --slice inference (1 match, stream_phases worktree isolation, >1 matches) + cross-slice fallback.
{ dv "$DVH" phase new --phase P1 --name "Main design" --objective "default stream" \
  && dv "$DVH" slice new --phase P1 --slice P1.S1 --name "round 1" --kind co-work \
  && dv "$DVH" slice new --phase P1 --slice P1.S2 --name "round 2" --kind co-work \
  && dv "$DVH" slice new --phase P1 --slice P1.S3 --name "round 3" --kind co-work \
  && dv "$DVH" slice new --phase P1 --slice P1.S4 --name "round 4" --kind co-work \
  && dv "$DVH" slice start P1.S1 \
  && dv "$DVH" phase new --phase P2 --name "Parallel design" --objective "worktree stream" \
  && dv "$DVH" worktree start P2 --host-branch feat/dv-p2 > "$DVW/wt.txt"; } > "$DVW/c-setup.txt" 2>&1 \
  || bad "design versions probe: phases/worktree setup failed -- $(tail -3 "$DVW/c-setup.txt")"
DVT=$(sed -n 's/^host_worktree=//p' "$DVW/wt.txt")
{ dv "$DVT" slice new --phase P2 --slice P2.S1 --name "wt round" --kind co-work \
  && dv "$DVT" slice start P2.S1; } >> "$DVW/c-setup.txt" 2>&1 \
  || bad "design versions probe: worktree slice start failed -- $(tail -3 "$DVW/c-setup.txt")"
dp_build "$DVT/web/design" design/data/sample/recording.json
# 1 active co-work slice on default stream (P2.S1 is in its own worktree stream, excluded by stream_phases)
dv_ws2=$(ws_requests "$DVL")
dv_c1=$(dv "$DVH" design-publish --folder web/design --title "Main Round" --page /d/); dv_crc1=$?
dv_cid1=$(printf '%s\n' "$dv_c1" | sed -n 's/^published=\([^ ]*\) .*/\1/p')
dv_ws3=$(ws_requests "$DVL")
# no --page: the record keeps the inherited round's pages, which the cross-slice fallback below matches on
dv_c2=$(dv "$DVH" design-publish --folder web/design --changed-page /d/ --changed-state full); dv_crc2=$?
dv_cid2=$(printf '%s\n' "$dv_c2" | sed -n 's/^published=\([^ ]*\) .*/\1/p')
dv_held1=$(curl -s "$DVS/_fake/file?path=works/phases/active/P1/slices/P1.S1/design-publishes.json" | python3 -c 'import base64,json,sys; print(len(json.loads(base64.b64decode(json.load(sys.stdin)["content"]))["publishes"]))' 2>/dev/null)
# 1 active co-work slice in P2's worktree stream (P1.S1 on default stream excluded by stream_phases)
dv_wt1=$(dv "$DVT" design-publish --folder web/design --title "WT Round" --page /d/); dv_wtrc=$?
dv_held2=$(curl -s "$DVS/_fake/file?path=works/phases/active/P2/slices/P2.S1/design-publishes.json" | python3 -c 'import base64,json,sys; print(len(json.loads(base64.b64decode(json.load(sys.stdin)["content"]))["publishes"]))' 2>/dev/null)
# Cross-slice fallback: P1.S2 overlaps /d/ -> revises P1.S1's newest build; P1.S3 --revises none -> none; P1.S4 /f/1/ -> none
# (P1.S2 names no --page, as a revise pass does: its changed page finds the sibling)
dv_x1=$(dv "$DVH" design-publish --folder web/design --slice P1.S2 --changed-page /d/); dv_xrc1=$?
dv_x2=$(dv "$DVH" design-publish --folder web/design --slice P1.S3 --page /d/ --revises none); dv_xrc2=$?
dv_x3=$(dv "$DVH" design-publish --folder web/design --slice P1.S4 --page /f/1/); dv_xrc3=$?
# >1 active co-work slices in same stream -> disambiguation note, 0 workspace commits
dv "$DVH" slice start P1.S2 >/dev/null
dv_ws4=$(ws_requests "$DVL"); dv_wc4=$(dv_ws_commits); dv_hd4=$(fake_head "$DVS")
dv_amb=$(dv "$DVH" design-publish --folder web/design --page /d/); dv_ambrc=$?
dv_ws5=$(ws_requests "$DVL"); dv_wc5=$(dv_ws_commits); dv_hd5=$(fake_head "$DVS")
[ "$dv_crc1$dv_crc2$dv_wtrc$dv_xrc1$dv_xrc2$dv_xrc3$dv_ambrc" = 0000000 ] \
  && [ "$dv_ws3" -gt "$dv_ws2" ] && [ "$dv_held1" = 2 ] && [ "$dv_held2" = 1 ] \
  && printf '%s\n' "$dv_c1" | grep -q "^revises=none slice=P1.S1 publishes=1 " \
  && printf '%s\n' "$dv_c2" | grep -q "^revises=$dv_cid1 slice=P1.S1 publishes=2 " \
  && printf '%s\n' "$dv_wt1" | grep -q "^revises=none slice=P2.S1 publishes=1 " \
  && printf '%s\n' "$dv_x1" | grep -q "^revises=$dv_cid2 slice=P1.S2 publishes=1 " \
  && printf '%s\n' "$dv_x1" | grep -q "^note: revising $dv_cid2 from sibling slice P1.S1 (matching pages); pass --revises none to start a new chain\$" \
  && printf '%s\n' "$dv_x2" | grep -q "^revises=none slice=P1.S3 publishes=1 " \
  && ! printf '%s\n' "$dv_x2" | grep -q '^note:' \
  && printf '%s\n' "$dv_x3" | grep -q "^revises=none slice=P1.S4 publishes=1 " \
  && ! printf '%s\n' "$dv_x3" | grep -q '^note:' \
  && [ "$dv_ws5" -gt "$dv_ws4" ] && [ "$dv_wc5" = "$dv_wc4" ] && [ "$dv_hd5" = "$dv_hd4" ] \
  && printf '%s\n' "$dv_amb" | grep -q "^note: multiple active co-work slices (P1.S1, P1.S2): pass --slice <id> to record and chain this publish\$" \
  && ok "cloud-mode omitted --slice infers the single active co-work slice scoped by stream_phases (syncing design-publishes.json and chaining v1->v2 on default and worktree streams independently) and prints one disambiguation note with 0 workspace commits on >1 matches; cross-slice fallback revises sibling P1.S1 on overlapping --page with a --revises none note, while --revises none and non-overlapping --page start new chains" \
  || bad "slice inference or cross-slice fallback wrong -- rc=$dv_crc1$dv_crc2$dv_wtrc$dv_xrc1$dv_xrc2$dv_xrc3$dv_ambrc ws=$dv_ws2/$dv_ws3/$dv_ws4/$dv_ws5 wc=$dv_wc4/$dv_wc5 hd=$dv_hd4/$dv_hd5 held=$dv_held1/$dv_held2 c1=[$dv_c1] c2=[$dv_c2] wt=[$dv_wt1] x1=[$dv_x1] x2=[$dv_x2] x3=[$dv_x3] amb=[$dv_amb]"
# (d) multi-checkout cloud boundary: omitted --slice reads pulled cloud truth (Scenario A: remotely started slice
# inferred & pushed; Scenario B: remotely finished done slice not written with 0 commits; Scenario C: remotely added
# second active slice triggers disambiguation note with 0 commits).
DVH2="$DVW/host2"
{ mkhost "$DVH2" && git -C "$DVH2/.sikstack" add -A && git -C "$DVH2/.sikstack" commit -q --allow-empty -m install \
  && dp_build "$DVH2/web/design" design/data/sample/recording.json \
  && printf '%s\n' "$DVK" | ( cd "$DVH2" && XDG_CONFIG_HOME="$DVX" python3 "$ENG" link "$DVS/projects/proj-dv" --paste-key ) \
  && dv "$DVH" slice finish P1.S1 --outcome done && dv "$DVH" slice finish P1.S2 --outcome done \
  && dv "$DVH" slice new --phase P1 --slice P1.S5 --name "remote round" --kind co-work \
  && dv "$DVH2" sync; } > "$DVW/d-setup.txt" 2>&1 \
  || bad "design versions probe: multi-checkout setup failed -- $(tail -3 "$DVW/d-setup.txt")"
dv "$DVH" slice start P1.S5 >/dev/null
dv_ra=$(dv "$DVH2" design-publish --folder web/design --page /f/2/); dv_rarc=$?
dv_held5a=$(curl -s "$DVS/_fake/file?path=works/phases/active/P1/slices/P1.S5/design-publishes.json" | python3 -c 'import base64,json,sys; print(len(json.loads(base64.b64decode(json.load(sys.stdin)["content"]))["publishes"]))' 2>/dev/null)
dv "$DVH" slice finish P1.S5 --outcome done >/dev/null
dv_wcb0=$(dv_ws_commits); dv_hdb0=$(fake_head "$DVS")
dv_rb=$(dv "$DVH2" design-publish --folder web/design --page /f/2/); dv_rbrc=$?
dv_wcb1=$(dv_ws_commits); dv_hdb1=$(fake_head "$DVS")
dv_held5b=$(curl -s "$DVS/_fake/file?path=works/phases/active/P1/slices/P1.S5/design-publishes.json" | python3 -c 'import base64,json,sys; print(len(json.loads(base64.b64decode(json.load(sys.stdin)["content"]))["publishes"]))' 2>/dev/null)
dv "$DVH" slice start P1.S3 >/dev/null && dv "$DVH2" sync >/dev/null && dv "$DVH" slice start P1.S4 >/dev/null
dv_wcc0=$(dv_ws_commits); dv_hdc0=$(fake_head "$DVS")
dv_rc=$(dv "$DVH2" design-publish --folder web/design --page /f/2/); dv_rcrc=$?
dv_wcc1=$(dv_ws_commits); dv_hdc1=$(fake_head "$DVS")
[ "$dv_rarc$dv_rbrc$dv_rcrc" = 000 ] && [ "$dv_held5a" = 1 ] && [ "$dv_held5b" = 1 ] \
  && printf '%s\n' "$dv_ra" | grep -q "^revises=none slice=P1.S5 publishes=1 " \
  && [ "$(printf '%s\n' "$dv_rb" | grep -c '')" = 1 ] && ! printf '%s\n' "$dv_rb" | grep -q 'slice=' \
  && [ "$dv_wcb1" = "$dv_wcb0" ] && [ "$dv_hdb1" = "$dv_hdb0" ] \
  && [ "$dv_wcc1" = "$dv_wcc0" ] && [ "$dv_hdc1" = "$dv_hdc0" ] \
  && printf '%s\n' "$dv_rc" | grep -q "^note: multiple active co-work slices (P1.S3, P1.S4): pass --slice <id> to record and chain this publish\$" \
  && ok "multi-checkout cloud boundary: omitted --slice pulls cloud truth before inference (remotely started P1.S5 inferred & pushed; remotely finished done P1.S5 left unmodified with 0 commits; remotely started second slice emits disambiguation note with 0 commits)" \
  || bad "multi-checkout slice inference wrong -- rc=$dv_rarc$dv_rbrc$dv_rcrc held5=$dv_held5a/$dv_held5b wcb=$dv_wcb0/$dv_wcb1 hdb=$dv_hdb0/$dv_hdb1 wcc=$dv_wcc0/$dv_wcc1 hdc=$dv_hdc0/$dv_hdc1 ra=[$dv_ra] rb=[$dv_rb] rc=[$dv_rc]"
kill "$DV_PID" 2>/dev/null; wait "$DV_PID" 2>/dev/null
# (e) offline/unreachable cloud server does not mask local flag/manifest refusals on bare design-publish.
dv_off1=$(dv "$DVH" design-publish --folder web/design --page /d/ --changed-page /f/1/); dv_offrc=$?
dv_off2=$(dv "$DVH" design-publish --folder web/design --title "   "); dv_offrc=$dv_offrc$?
dv_off3=$(dv "$DVH" design-publish --folder "$DVW/no-such-folder"); dv_offrc=$dv_offrc$?
[ "$dv_offrc" = 111 ] \
  && printf '%s\n' "$dv_off1" | grep -q "^design-publish: refused -- --changed-page '/f/1/' (/f/1/) is outside this round's --page list" \
  && printf '%s\n' "$dv_off2" | grep -q '^design-publish: refused -- --title must not be empty' \
  && printf '%s\n' "$dv_off3" | grep -q '^design-publish: refused -- no design folder at ' \
  && ok "offline/unreachable cloud server does not mask local flag/manifest refusals on bare design-publish" \
  || bad "offline local refusal wrong -- rc=$dv_offrc [$dv_off1] [$dv_off2] [$dv_off3]"
export SIKSTACK_TEST_TIME_SCALE="$dv_scale0"
