# tests/smoke/19-plugin-path-layout.sh: the plugin path and the layout check (node, browsers). Tests 27 27b 27c 27d 27e.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 27: the plugin path -- the engine and adapter copied to a folder outside any repo read a host's .sikstack/ from the host and from a nested repo's subfolder, take the workspace SIKSTACK_ROOT names, write nothing into their own folders own folder (no works/, no __pycache__), and with no workspace above exits 2 with one line =="
newtmp PLW; PLE="$PLW/plugin/scripts"; PLH="$PLW/host"; PLA="$PLH/app/sub"
{ mkdir -p "$PLE" "$PLW/plugin/adapters/claude_code" && cp "$PLUGIN"/scripts/*.py "$PLE/" && cp "$PLUGIN"/adapters/claude_code/*.py "$PLW/plugin/adapters/claude_code/" && cp -R "$PLUGIN/templates" "$PLUGIN/hooks" "$PLUGIN/contract.md" "$PLW/plugin/" \
  && mkhost "$PLH" \
  && mkdir -p "$PLA" && git -C "$PLH/app" init -q; } > "$PLW/setup.txt" 2>&1 || bad "plugin path: the fixture failed -- $(tail -3 "$PLW/setup.txt")"
# pl <cwd> <args>: the copied engine under a python that would write bytecode beside it (no opt-out, no prefix).
pl() { _d=$1; shift; ( cd "$_d" && env -u PYTHONDONTWRITEBYTECODE -u SIKSTACK_ROOT -u WORKFLOW_CMD PYTHONPYCACHEPREFIX= python3 -X pycache_prefix= "$PLE/workflow.py" "$@" ) 2>&1; }
plr() { _r=$1; _d=$2; shift 2; ( cd "$_d" && env -u PYTHONDONTWRITEBYTECODE -u WORKFLOW_CMD SIKSTACK_ROOT="$_r" PYTHONPYCACHEPREFIX= python3 -X pycache_prefix= "$PLE/workflow.py" "$@" ) 2>&1; }
pl_sig() { ( cd "$PLW/plugin" && find . | LC_ALL=C sort ); }
pl_s0=$(pl_sig); pl_h=$(cd "$PLH" && pwd -P); pl_w=$(cd "$PLW" && pwd -P)
pl1=$(pl "$PLH" next); pl1_rc=$?
pl2=$(pl "$PLA" phase new --phase P1 --name Plugin --objective "made from a repo subfolder"); pl2_rc=$?
pl3=$(pl "$PLA" next); pl3_rc=$?
pl4=$(plr "$PLH" "$PLW" next); pl4_rc=$?
pl5=$(pl "$PLW" next); pl5_rc=$?
pl6=$( cd "$PLA" && env -u PYTHONDONTWRITEBYTECODE -u SIKSTACK_ROOT -u WORKFLOW_CMD -u ANTHROPIC_BASE_URL PYTHONPYCACHEPREFIX= python3 -X pycache_prefix= "$PLW/plugin/adapters/claude_code/adapter.py" route P1.DECOMP 2>&1 ); pl6_rc=$?
[ "$pl6_rc" = 0 ] && printf '%s\n' "$pl6" | grep -qx 'route=high' && printf '%s\n' "$pl6" | grep -qx 'subagent_type=sikstack:slice-executor' \
  && ok "plugin path: the adapter beside the copied engine routes a slice of the nested host from a repo's subfolder" \
  || bad "plugin path: the adapter did not route from the plugin folder (rc $pl6_rc) -- $pl6"
[ "$pl1_rc$pl2_rc$pl3_rc$pl4_rc" = 0000 ] && [ "$(printf '%s\n' "$pl1" | head -1 | cut -c1-27)" = "commit_style=not agreed yet" ] \
  && [ -f "$PLH/.sikstack/works/phases/active/P1/phase.json" ] && printf '%s\n' "$pl3" | grep -q 'P1' && [ "$pl4" = "$pl3" ] \
  && printf '%s\n' "$pl1" | grep -q ': sikstack repo convention ' \
  && ok "plugin path: the copied engine reads the nested host from the host, writes and reads it from a repo's subfolder (its hints name it sikstack), and SIKSTACK_ROOT names it from outside" \
  || bad "plugin path: the copied engine did not find the host (rc $pl1_rc/$pl2_rc/$pl3_rc/$pl4_rc) -- $(printf '%s\n' "$pl1" | head -2) / $pl2 / $(printf '%s\n' "$pl3" | head -2) / $(printf '%s\n' "$pl4" | head -2)"
[ "$pl5_rc" = 2 ] && [ "$pl5" = "no sikstack workspace found from $pl_w: run \`sikstack init\` in the repo (or set SIKSTACK_ROOT)" ] \
  && ok "plugin path: with no workspace above, the copied engine exits 2 with one line" \
  || bad "plugin path: with no workspace above (rc $pl5_rc) -- $pl5"
[ "$(pl_sig)" = "$pl_s0" ] && ok "plugin path: nothing was written into the engine's own folder (no works/, no __pycache__)" \
  || bad "plugin path: the engine wrote into its own folder -- $(diff <(printf '%s\n' "$pl_s0") <(pl_sig) | tail -5 | tr '\n' ' ')"
# 0.18.0: bytecode only under a pycache prefix. Above, with no prefix and no opt-out, nothing was written. With one,
# each start (the engine, the adapter, the session-start hook) writes its modules' bytecode under it, nothing beside
# itself, and the next start reads it back; PYTHONDONTWRITEBYTECODE or -B with a prefix still write none.
# pb <prefix> <command...>: a start of the copied plugin from the host under that prefix, the opt-out unset.
pb() { _p=$1; shift; ( cd "$PLH" && env -u PYTHONDONTWRITEBYTECODE -u SIKSTACK_ROOT -u WORKFLOW_CMD -u ANTHROPIC_BASE_URL -u CLAUDE_PROJECT_DIR PYTHONPYCACHEPREFIX="$_p" "$@" ) 2>&1; }
pb_hook() { _p=$1; shift; printf '{"source":"startup","cwd":"%s"}' "$PLH" | pb "$_p" "$@" "$PLW/plugin/hooks/session_start.py"; }
pb_n() { find "$1" -name "$2" 2>/dev/null | wc -l | tr -d ' '; }
pb "$PLW/pfx-e" python3 "$PLE/workflow.py" next >/dev/null; pb "$PLW/pfx-a" python3 "$PLW/plugin/adapters/claude_code/adapter.py" route P1.DECOMP >/dev/null
pb_hook "$PLW/pfx-h" python3 >/dev/null
pb_v=$(pb "$PLW/pfx-e" python3 -v "$PLE/workflow.py" next | grep -c "code object from '$PLW/pfx-e/.*/wf_store\.")
pb "$PLW/pfx-d" env PYTHONDONTWRITEBYTECODE=1 python3 "$PLE/workflow.py" next >/dev/null
pb "$PLW/pfx-d" env PYTHONDONTWRITEBYTECODE=1 python3 "$PLW/plugin/adapters/claude_code/adapter.py" route P1.DECOMP >/dev/null
pb_hook "$PLW/pfx-d" env PYTHONDONTWRITEBYTECODE=1 python3 >/dev/null
pb "$PLW/pfx-b" python3 -B "$PLE/workflow.py" next >/dev/null; pb_hook "$PLW/pfx-b" python3 -B >/dev/null
[ "$(pl_sig)" = "$pl_s0" ] && [ "$(pb_n "$PLW/pfx-e" 'wf_store.*.pyc')" = 1 ] && [ "$(pb_n "$PLW/pfx-e" 'wf_cold.*.pyc')" = 1 ] \
  && [ "$(pb_n "$PLW/pfx-a" 'workflow.*.pyc')" = 1 ] && [ "$(pb_n "$PLW/pfx-h" 'wf_store.*.pyc')" = 1 ] && [ "$pb_v" = 1 ] \
  && [ "$(pb_n "$PLW/pfx-d" '*.pyc')" = 0 ] && [ "$(pb_n "$PLW/pfx-b" '*.pyc')" = 0 ] && [ -z "$(find "$PLW" -name __pycache__)" ] \
  && ok "plugin path: under a pycache prefix the engine, adapter and hook write bytecode only there and the next start reads it; PYTHONDONTWRITEBYTECODE or -B still write none" \
  || bad "plugin path: the bytecode rule broke -- beside: $(diff <(printf '%s\n' "$pl_s0") <(pl_sig) | tail -3 | tr '\n' ' '); engine $(pb_n "$PLW/pfx-e" 'wf_*.pyc'), adapter $(pb_n "$PLW/pfx-a" 'workflow.*.pyc'), hook $(pb_n "$PLW/pfx-h" 'wf_store.*.pyc'), read back $pb_v, opt-out $(pb_n "$PLW/pfx-d" '*.pyc'), -B $(pb_n "$PLW/pfx-b" '*.pyc'), __pycache__: $(find "$PLW" -name __pycache__ | head -3 | tr '\n' ' ')"
# 2.0.0: the design agents read the shipped check script's output (no engine harness: static_pins_engine's retired-terms
# list holds that). The script parses as an ES module wherever node runs (CI's runner has it).
if [ -f "$PLUGIN/templates/design/check.mjs" ] && [ -f "$PLUGIN/templates/design/options.html" ] && [ -f "$PLUGIN/templates/design/TASTE.md" ]; then
  if command -v node >/dev/null 2>&1; then
    ck_out=$(node --check "$PLUGIN/templates/design/check.mjs" 2>&1) && ck_help=$(node "$PLUGIN/templates/design/check.mjs" --help 2>&1) \
      && printf '%s\n' "$ck_help" | grep -q 'usage: node check.mjs' && printf '%s\n' "$ck_help" | grep -q 'exit 2: a usage error, or a driver error' \
      && ok "templates/design/ ships check.mjs (it parses and prints its usage), options.html and TASTE.md" \
      || bad "templates/design/check.mjs does not parse or print its usage -- $ck_out $ck_help"
    # The layout check's run plan, without a browser: every page at every width, the default first and expecting the
    # first listed state, then each other state. Pages and states go by their `order` when every one has it; a page may
    # have widths of its own (TASTE.md's); a page with states gets one switch step. Importing the script runs nothing.
    ck_plan=$(CK_FILE="$PLUGIN/templates/design/check.mjs" node --input-type=module -e '
      import { pathToFileURL } from "node:url";
      const m = await import(pathToFileURL(process.env.CK_FILE).href);
      const assert = (c, msg) => { if (!c) { console.log("plan: " + msg); process.exit(1); } };
      const base = "http://127.0.0.1:9";
      const pages = m.pagesFromManifest({ pages: [
        { name: "Agenda", entry: "/ws/", states: ["recorded", { key: "behind" }, "loading"] },
        { name: "Item", entry: "/ws/a/1/", entries: ["/ws/a/1/", "/ws/a/2/"], states: ["open", "deferred"] },
        { name: "System", entry: "/system/" } ] }, false);
      assert(pages.length === 3 && pages[0].states.join() === "recorded,behind,loading" && pages[2].states === null, "pagesFromManifest " + JSON.stringify(pages));
      assert(m.pagesFromManifest({ pages: [{ entry: "/ws/a/1/", entries: ["/ws/a/1/", "/ws/a/2/"] }] }, true).length === 2, "all entries");
      pages[2].states = [];
      // no --widths: desktop 1440, tablet 768, phone 375 (the iPhone 13 mini), each with its window height
      assert(m.DEFAULT_WIDTHS.join() === "1440,768,375" && [1440, 768, 375].map(m.viewportHeight).join() === "900,1024,812", "default widths " + m.DEFAULT_WIDTHS);
      const steps = m.plan(pages, m.DEFAULT_WIDTHS, base);
      const at = (s) => s.page + "@" + s.width + ":" + (s.state ?? "default") + ">" + (s.expect ?? "-");
      assert(steps.map(at).join(" ") === "/ws/@1440:default>recorded /ws/@1440:behind>behind /ws/@1440:loading>loading /ws/@768:default>recorded /ws/@768:behind>behind /ws/@768:loading>loading /ws/@375:default>recorded /ws/@375:behind>behind /ws/@375:loading>loading /ws/a/1/@1440:default>open /ws/a/1/@1440:deferred>deferred /ws/a/1/@768:default>open /ws/a/1/@768:deferred>deferred /ws/a/1/@375:default>open /ws/a/1/@375:deferred>deferred /system/@1440:default>- /system/@768:default>- /system/@375:default>-", "order " + steps.map(at).join(" "));
      assert(steps.every((s) => s.engine === "chromium"), "a step is not Chrome");
      assert(steps[1].url === base + "/ws/?state=behind" && steps[3].url === base + "/ws/" && steps[3].state === null, "urls " + steps[1].url + " " + steps[3].url);
      // with WebKit: the same runs again at the phone width only, on WebKit, after the Chrome runs; its context is the
      // iPhone 13 Mini profile at the width and window of the run
      const wk = m.plan(pages, m.DEFAULT_WIDTHS, base, { webkit: true }), extra = wk.slice(steps.length);
      assert(wk.length === steps.length + 6 && extra.every((s) => s.engine === "webkit" && s.width === 375) && extra.map(at).join(" ") === "/ws/@375:default>recorded /ws/@375:behind>behind /ws/@375:loading>loading /ws/a/1/@375:default>open /ws/a/1/@375:deferred>deferred /system/@375:default>-", "webkit steps " + extra.map(at).join(" "));
      const dev = { "iPhone 13 Mini": { userAgent: "UA", viewport: { width: 375, height: 629 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true, defaultBrowserType: "webkit" } };
      const co = m.contextOptions(375, "webkit", dev);
      assert(JSON.stringify(m.contextOptions(768, "chromium")) === JSON.stringify({ viewport: { width: 768, height: 1024 } }) && co.isMobile === true && co.userAgent === "UA" && co.viewport.height === 812 && !("defaultBrowserType" in co), "context " + JSON.stringify(co));
      const d = m.discoverStep({ name: "x", url: "/x/" }, 1440, base);
      assert(d.discover === true && d.expect === null, "discover step");
      // by `order`: pages and states; a list where one item has none, or no whole number from 1, keeps its place
      const by = (pages) => m.pagesFromManifest({ pages }).map((p) => p.url + ":" + (p.states ?? []).join("")).join(" ");
      const st = (key, order) => ({ key, label: key, order });
      assert(by([{ entry: "/b/", order: 20, states: [st("z", 9), st("y", 1)] }, { entry: "/a/", order: 3, states: [st("z", 2), { key: "y", label: "y" }] }]) === "/a/:zy /b/:yz", "order");
      assert(by([{ entry: "/b/", order: 2 }, { entry: "/a/" }]) === "/b/: /a/:" && by([{ entry: "/b/", order: 2 }, { entry: "/a/", order: "1" }]) === "/b/: /a/:" && by([{ entry: "/b/", order: 2 }, { entry: "/a/", order: 0 }]) === "/b/: /a/:", "no order");
      // the switch: one step a page of two states or more, after the page runs in Chrome, from the second state round
      // to the first, at the first width of the page; none for an address with a query
      const sw = m.plan([{ url: "/a/", states: ["x", "y", "z"], widths: [768, 375] }, { url: "/b/", states: ["x"] }, { url: "/o/?direction=a", states: ["x", "y"] }], [1440], base, { switches: true, webkit: true });
      assert(sw.map((s) => s.engine[0] + s.page + s.width + (s.switches ? "=" + s.switches.join("") : "")).join(" ") === "c/a/768 c/a/768 c/a/768 c/a/375 c/a/375 c/a/375 c/b/1440 c/o/?direction=a1440 c/o/?direction=a1440 c/a/768=yzx w/a/375 w/a/375 w/a/375", "switch steps");
      // the widths TASTE.md rules
      const rule = (body) => { try { return m.ruledWidths("# T\n\n## Widths\n\n" + body + "\n\n## Never\n\n- anything: at all\n", "T.md"); } catch (e) { return e.message; } };
      const ps = ["/ops/", "/ops/x/", "/a.b/", "/aXb/"].map((url) => ({ url, states: [] }));
      const got = m.applyWidths(ps, rule("- /ops/*: 1440 — ruled in a review,\n  over two lines\n- `/ops/x/`: 768, 375\n- /a.b/: 375\n- /gone/*: 1440\n- every page: 1440, 768"), "T.md");
      assert(ps.map((p) => p.widths.join("+")).join(" ") === "1440 768+375 375 1440+768" && got.every.join() === "1440,768", "ruled " + JSON.stringify(ps));
      assert(got.line === "widths by T.md: /ops/ at 1440; /ops/x/ at 768, 375; /a.b/ at 375; every other page at 1440, 768; no page here matches /gone/*", got.line);
      const none = m.applyWidths(ps, m.ruledWidths("# T\n\n- /ops/*: 1440\n"), "T.md");
      assert(none.line === null && ps.every((p) => p.widths.join() === "1440,768,375"), "no section");
      for (const bad of ["- /ops/*: 1440 px", "- /ops/*: 0", "- /ops/*:", "* /ops/*: 1440", "- ops/*: 1440", "- /ops/*: 1440 - ruled", "phones only"]) assert(String(rule(bad)).startsWith("T.md:5: not a width rule") && rule(bad).endsWith(": " + bad), "parsed " + bad);
      let near = ""; try { m.ruledWidths("### Widths\n- /a/: 1440\n", "T.md"); } catch (e) { near = e.message; }
      assert(near.startsWith("T.md:1: "), "a near miss of the heading");
      // emphasis is no wildcard; a line under a sourced rule goes on with the source only right below it, and never when it
      // reads as a rule; a section in a code fence is an example, and a fence in the section stops
      const read = (text) => { try { const r = m.ruledWidths(text, "T.md"); return [r.every, ...r.pages.map((p) => p.pattern + p.widths)].join(" "); } catch (e) { return e.message; } };
      const stops = (text, line, what) => assert(read(text).startsWith("T.md:" + line + ": not a width rule"), what + " is read as: " + read(text));
      const one = "## Widths\n\n- every page: 1440, 768 — ruled in a review\n", ex = "## Widths\n- every page: 1000\n";
      for (const l of ["- **ops**: 1440", "- *ops*: 1440", "- **Desktop**: 1440"]) stops("## Widths\n\n" + l + "\n", 3, l);
      for (const l of ["  /ops/*: 1440", "  1. /ops/*: 1440", "  every page: 1440", "  Desktop: 1440"]) { stops(one + l + "\n", 4, l); stops(one + "\n" + l + "\n", 5, "after a blank line, " + l); }
      stops(one + "\n  over two lines\n", 5, "a source after a blank line");
      assert(read(one + "  on 2026-01-02, 14:30,\n  over three lines\n") === "1440,768", "a source goes on");
      for (const f of ["```", "~~~", "  ```"]) {
        assert(read(f + "\n" + ex + f + "\n") === "" && read(f + "\n" + ex + f + "\n\n" + one) === "1440,768", "an example in " + f);
        stops(one + "\n" + f + "\n- /ops/*: 1440\n" + f + "\n", 5, "in the section, " + f);
      }
      assert(read("# T\n\n```\nx\n\n" + one).startsWith("T.md:3: a code fence that is never closed") && read(one + "\n## Never\n\n~~~\nx\n").startsWith("T.md:7: a code fence"), "a fence never closed");
      assert([1, 2, 4, 12, 64].map(m.defaultJobs).join() === "1,1,3,6,6", "jobs " + [1, 2, 4, 12, 64].map(m.defaultJobs));
      console.log("plan ok");
    ' 2>&1)
    [ "$ck_plan" = "plan ok" ] \
      && ok "the layout check's run plan (no browser): 1440, 768 and 375 by default, pages x widths x states in order, the default first expecting the first listed state at every width, one switch step a page; pages and states by their order; the widths TASTE.md rules, a line that does not parse or a code fence never closed refused by name; with WebKit the phone width's runs again on WebKit with the iPhone 13 Mini profile" \
      || bad "the layout check's run plan is wrong -- $ck_plan"
    # a --widths with a part that is no whole number is a usage error in both scripts, before anything opens
    newtmp CWT
    printf '{"pages":[{"name":"A","entry":"/","states":[]}]}' > "$CWT/manifest.json"
    ck_w=""
    for ck_w_file in check.mjs canvas.mjs; do
      for ck_w_arg in 1440,375px 0 1440,,375 1440, 1440.5 ""; do
        ck_w_out=$(cd "$CWT" && node "$PLUGIN/templates/design/$ck_w_file" --base http://127.0.0.1:9 --manifest manifest.json --out out --widths "$ck_w_arg" 2>&1); ck_w_rc=$?
        [ "$ck_w_rc" = 2 ] && printf '%s\n' "$ck_w_out" | grep -q -- '--widths takes comma-separated widths' || ck_w="$ck_w $ck_w_file '$ck_w_arg' (rc=$ck_w_rc)"
      done
    done
    [ -z "$ck_w" ] \
      && ok "check.mjs and canvas.mjs refuse a --widths with a part that is no whole number from 1 (375px, 0, an empty one) as a usage error, exit 2" \
      || bad "a --widths that does not parse is taken:$ck_w"
    # Nothing served: a driver error, exit 2, never a layout FAIL (playwright-cli absent is a driver error too).
    ck_port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')
    newtmp CKT
    ck_drv=$(cd "$CKT" && node "$PLUGIN/templates/design/check.mjs" --base "http://127.0.0.1:$ck_port" --widths 1440 --out "$CKT/out" / 2>&1); ck_drv_rc=$?
    [ "$ck_drv_rc" = 2 ] && printf '%s\n' "$ck_drv" | grep -q '^driver error: ' && ! printf '%s\n' "$ck_drv" | grep -q '^FAIL ' \
      && ok "the layout check with no server prints a driver error and exits 2, with no FAIL line" \
      || bad "the layout check with no server (rc=$ck_drv_rc) -- $ck_drv"
    # 0.11.0: a phone width runs on WebKit too, and a WebKit driver that cannot be installed is a driver error before
    # anything is measured, never a silent skip (the home here cannot be made, so nothing is downloaded)
    ck_wk=$(cd "$CKT" && SIKSTACK_WEBKIT_HOME=/dev/null/wk node "$PLUGIN/templates/design/check.mjs" --base "http://127.0.0.1:$ck_port" --widths 375 --out "$CKT/out" / 2>&1); ck_wk_rc=$?
    [ "$ck_wk_rc" = 2 ] && printf '%s\n' "$ck_wk" | grep -q '^driver error: WebKit 18.2: ' && printf '%s\n' "$ck_wk" | grep -q -- '--no-webkit' && ! printf '%s\n' "$ck_wk" | grep -q '^FAIL ' \
      && ok "the layout check at a phone width with no WebKit driver to be had stops with a driver error naming WebKit 18.2 and --no-webkit, exit 2, no FAIL line" \
      || bad "the layout check without its WebKit driver (rc=$ck_wk_rc) -- $ck_wk"
    # playwright-cli never inherits the WebKit store this process points PLAYWRIGHT_BROWSERS_PATH at (a playwright-cli
    # on Playwright's Chrome for Testing, as in CI, then finds no browser): it gets the path the check started with,
    # or none. A stand-in playwright-cli on PATH prints what it was given.
    mkdir -p "$CKT/bin"
    printf '#!/bin/sh\nprintf "%%s" "${PLAYWRIGHT_BROWSERS_PATH-unset}"\n' > "$CKT/bin/playwright-cli"; chmod +x "$CKT/bin/playwright-cli"
    ck_env_js='import { mkdtempSync } from "node:fs"; import { tmpdir } from "node:os"; import path from "node:path"; import { pathToFileURL } from "node:url";
      const m = await import(pathToFileURL(process.env.CK_FILE).href);
      process.env.PLAYWRIGHT_BROWSERS_PATH = "/wk-store/browsers";
      const d = m.makeDriver("env-probe", mkdtempSync(path.join(tmpdir(), "ck-env-")));
      const r = await d.cli("probe"); await d.end(); process.stdout.write(r.stdout);'
    ck_env_none=$(env -u PLAYWRIGHT_BROWSERS_PATH PATH="$CKT/bin:$PATH" CK_FILE="$PLUGIN/templates/design/check.mjs" node --input-type=module -e "$ck_env_js" 2>&1)
    ck_env_own=$(PLAYWRIGHT_BROWSERS_PATH=/own PATH="$CKT/bin:$PATH" CK_FILE="$PLUGIN/templates/design/check.mjs" node --input-type=module -e "$ck_env_js" 2>&1)
    [ "$ck_env_none" = unset ] && [ "$ck_env_own" = /own ] \
      && ok "the layout check's playwright-cli gets the PLAYWRIGHT_BROWSERS_PATH the check started with (none: unset), never the WebKit store" \
      || bad "the layout check's playwright-cli environment: started unset it got '$ck_env_none', started /own it got '$ck_env_own'"
    # 0.7.0: the claude.ai canvas copy, without a browser. canvas.mjs --plan-only pairs shots already taken (fake PNG
    # headers here) with a fake manifest's runs and writes plan.json: one artboard per page x state, its widths side by
    # side, the first Main.dc.html, the artboards of a canvas page stacked apart, upload batches; over 40 pages, no
    # canvas pages. A folder written from the plan with /_blob/ urls passes tests/canvas_check.mjs (the orchestrator's
    # check), and the check fails on a placeholder left, a src not /_blob/, a missing file and an overlap.
    newtmp CVT
    cv_plan=$(CV_DIR="$CVT" CV_FILE="$PLUGIN/templates/design/canvas.mjs" CK_FILE="$PLUGIN/templates/design/check.mjs" node --input-type=module -e '
      import { pathToFileURL } from "node:url";
      import { mkdirSync, writeFileSync } from "node:fs";
      const cv = await import(pathToFileURL(process.env.CV_FILE).href), ck = await import(pathToFileURL(process.env.CK_FILE).href);
      const assert = (c, msg) => { if (!c) { console.log("canvas: " + msg); process.exit(1); } };
      assert(cv.SHOT_MAX === 7968 && cv.MAX_H === 8000, "a shot is cut at 8000 less its 32 px caption");
      const D = process.env.CV_DIR, manifest = { pages: [
        { name: "Workspace · Agenda", entry: "/ws/", states: ["recorded", "behind", "loading"] },
        { name: "All pages", entry: "/" },
        { name: "Item", entry: "/ws/a/1/", states: ["open", "deferred"] } ] };
      writeFileSync(D + "/manifest.json", JSON.stringify(manifest));
      const pages = ck.pagesFromManifest(manifest); pages[1].states = [];
      const shots = cv.shotList(ck.plan(pages, ck.DEFAULT_WIDTHS, "http://127.0.0.1:9"));
      assert(shots.length === 18 && new Set(shots.map((s) => s.file)).size === 18, "shots " + shots.length);
      mkdirSync(D + "/shots", { recursive: true });
      shots.forEach((s, i) => {
        const b = Buffer.alloc(24); Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(b, 0);
        b.writeUInt32BE(13, 8); b.write("IHDR", 12, "ascii"); b.writeUInt32BE(s.width, 16); b.writeUInt32BE([0, 3, 6].includes(i) ? 900 : [4, 10, 16].includes(i) ? cv.SHOT_MAX : 2400, 20); // Main (i 0, 3, 6) short; three cut
        writeFileSync(D + "/" + s.file, b);
      });
      // over 40 pages: no canvas pages; the first artboard is still Main.dc.html
      const many = ck.pagesFromManifest({ pages: Array.from({ length: 41 }, (_, i) => ({ name: "P" + i, entry: "/p" + i + "/", states: ["a"] })) });
      const big = cv.planCanvas(cv.shotList(ck.plan(many, [1440], "http://x")).map((s) => Object.assign(s, { w: 1440, h: 900, bytes: 1 })), { title: "Big" });
      assert(big.canvas.pages.length === 0 && big.artboards.length === 41 && big.canvas.order[0] === "Main.dc.html"
        && Object.values(big.canvas.boards).every((b) => b.page === undefined && b.w === 1440 && b.h === 932), "over 40 pages");
      const small = cv.planCanvas(cv.shotList(ck.plan(many.slice(0, 40), [1440], "http://x")).map((s) => Object.assign(s, { w: 1440, h: 900, bytes: 1 })), { title: "Forty" });
      assert(small.canvas.pages.length === 40, "40 pages");
      console.log("fake ok");
    ' 2>&1)
    cv_run=$(node "$PLUGIN/templates/design/canvas.mjs" --plan-only "$CVT/shots" --manifest "$CVT/manifest.json" --out "$CVT" --title Fake 2>&1); cv_run_rc=$?
    cv_shape=$(CV_DIR="$CVT" node --input-type=module -e '
      import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
      const D = process.env.CV_DIR, p = JSON.parse(readFileSync(D + "/plan.json", "utf8"));
      const assert = (c, msg) => { if (!c) { console.log("plan: " + msg); process.exit(1); } };
      const { canvas, artboards, uploads } = p;
      assert(artboards.length === 6 && canvas.order.length === 6 && canvas.order[0] === "Main.dc.html" && artboards[0].file === "Main.dc.html", "order " + canvas.order);
      assert(artboards[0].title === "Workspace · Agenda · recorded" && artboards[3].file === "p02-all-pages--default.dc.html", "names " + artboards.map((a) => a.file + "=" + a.title));
      assert(canvas.pages.length === 3 && canvas.boards["Main.dc.html"].page === canvas.pages[0].id && !("notes" in canvas) && canvas.createdOnFiles.at === null, "index");
      const b0 = canvas.boards["Main.dc.html"], b1 = canvas.boards[canvas.order[1]];
      assert(b0.w === 1440 + 768 + 375 + 2 * 80 && b0.h === 932 && b1.h === 8000 && b1.y === b0.y + b0.h + 120 && b1.x === 0, "frames " + JSON.stringify([b0, b1]));
      assert(artboards.every((a) => (a.html.match(/@@shot:/g) || []).length === 3 && a.shots.every((s) => a.html.includes("@@shot:" + s + "@@"))), "placeholders");
      const cap = (w) => artboards[0].html.indexOf(">" + w + " px</p>");
      assert(cap(1440) > 0 && cap(1440) < cap(768) && cap(768) < cap(375), "captions");
      assert(uploads.length === 1 && uploads[0].length === 18, "uploads");
      // a folder written from the plan, as the orchestrator writes it; then four broken copies
      const write = (dir, mut) => {
        mkdirSync(dir + "/project", { recursive: true });
        const c = JSON.parse(JSON.stringify(canvas)); c.createdOnFiles.at = "2026-11-25T00:00:00Z";
        let n = 0; const html = Object.fromEntries(artboards.map((a) => [a.file, a.html.replace(/@@shot:[^@]+@@/g, () => "/_blob/x" + n++)]));
        if (mut) mut(c, html);
        writeFileSync(dir + "/project/canvas.json", JSON.stringify(c));
        for (const [f, h] of Object.entries(html)) if (h !== null) writeFileSync(dir + "/project/" + f, h);
      };
      write(D + "/ok");
      write(D + "/left", (c, h) => { h[artboards[2].file] = artboards[2].html; });
      write(D + "/src", (c, h) => { h["Main.dc.html"] = h["Main.dc.html"].replace(/\/_blob\/x0/, "shots/a.png"); });
      write(D + "/gone", (c, h) => { h[artboards[4].file] = null; });
      write(D + "/over", (c, h) => { c.boards[c.order[1]].y = 100; });
      console.log("plan ok");
    ' 2>&1)
    cv_ok=$(node "$PLUGIN/tests/canvas_check.mjs" "$CVT/ok" 2>&1); cv_ok_rc=$?
    # each broken copy must fail (exit 1) naming its own problem
    cv_bad=""
    for cv_case in "left:a placeholder is left" "src:is not a /_blob/ url" "gone:missing file: project/" "over:frames overlap: "; do
      cv_o=$(node "$PLUGIN/tests/canvas_check.mjs" "$CVT/${cv_case%%:*}" 2>&1) && cv_bad="$cv_bad ${cv_case%%:*}:passed"
      printf '%s\n' "$cv_o" | grep -qF "${cv_case#*:}" || cv_bad="$cv_bad ${cv_case%%:*}:$(printf '%s' "$cv_o" | head -2 | tr '\n' '|')"
    done
    [ "$cv_plan" = "fake ok" ] && [ "$cv_run_rc" = 0 ] && printf '%s\n' "$cv_run" | grep -q '^artboards=6 shots=18 pages=3 widths=1440,768,375 cut=3 ' \
      && [ "$cv_shape" = "plan ok" ] \
      && ok "canvas.mjs --plan-only (no browser): plan.json holds one artboard per page x state with its three widths (1440, 768, 375) side by side, Main.dc.html first, frames stacked 120 px apart, upload batches; over 40 pages, no canvas pages" \
      || bad "canvas.mjs's plan is wrong -- $cv_plan / rc=$cv_run_rc $cv_run / $cv_shape"
    [ "$cv_ok_rc" = 0 ] && [ "$cv_ok" = "canvas ok 6" ] && [ -z "$cv_bad" ] \
      && ok "canvas_check passes a folder written from the plan with /_blob/ urls, and fails a placeholder left, a src not /_blob/, a missing file and an overlap" \
      || bad "canvas_check -- ok: rc=$cv_ok_rc $cv_ok / broken:$cv_bad"
  else ok "templates/design/ ships check.mjs, options.html and TASTE.md (node absent: parse skipped)"; fi
else bad "templates/design/ is missing a file"; fi

# ---------------------------------------------------------------------------
echo "== Test 27b: the layout check over fixture pages in Chrome (tests/check_fixtures.mjs) and over a small build (tests/check_build.mjs) =="
if command -v node >/dev/null 2>&1 && [ -f "$PLUGIN/templates/design/check.mjs" ]; then
  # 0.11.0: the layout check over fixture pages in a real browser (tests/check_fixtures.mjs serves them). In Chrome at
  # 1440, 768 and 375: two labels on one spot, two spans pulled together in one link and a fixed bar over a page that
  # cannot scroll fail overlap; so does what is painted and in the way at rest and cannot be moved off what it covers
  # (a fixed header over the first link or heading, a sticky one pulled over it, a foot bar over the last link at the
  # end of the scroll, a lifted badge, a stray scrim beside an open disclosure, a 0 x 0 wrapper's text, two disabled
  # labels). A skip link in an opacity-0 band, a fixed bar over text the page scrolls out from under it, a header
  # with its room kept, a sticky header in place and an open menu do not. On WebKit 18.2 at 375 (only when its
  # driver is already installed: nothing is downloaded here), B1's stat strip (an auto-fit grid that is its own size
  # container) fails overlap and Chrome passes it, the same strip fixed passes, and the fixed header fails as in Chrome.
  # What no one can reach is not measured: 20 px checkboxes behind an open showModal() dialog, or under an inert
  # ancestor, pass; a 20 px checkbox beside a button inside the open dialog fails target (Chrome and WebKit).
  if command -v playwright-cli >/dev/null 2>&1; then
    ck_fx=$(node "$PLUGIN/tests/check_fixtures.mjs" chromium 2>&1); ck_fx_rc=$?
    [ "$ck_fx_rc" = 0 ] && [ "$ck_fx" = "chromium ok" ] \
      && ok "the layout check in Chrome (fixtures), at 1440, 768 and 375: overlapping text of different elements fails, and so does an overlap no scroll or close moves off (a fixed header over the first link, a foot bar over the last, a lifted badge, a stray scrim beside an open disclosure); an opacity-0 skip link, a bar the page scrolls out from under, a header with its room kept and an open menu pass; 20 px checkboxes behind an open modal dialog or under inert pass, one beside a button inside the dialog fails target" \
      || bad "the layout check's fixtures in Chrome (rc=$ck_fx_rc) -- $(printf '%s' "$ck_fx" | head -4 | tr '\n' '|')"
    # a whole small build (tests/check_build.mjs): its pages and states out of their order, widths ruled in TASTE.md, and
    # widgets the review frame can and cannot switch in place; then what a driver may answer, by stand-ins for both
    ck_bd=$(node "$PLUGIN/tests/check_build.mjs" 2>&1); ck_bd_rc=$?
    [ "$ck_bd_rc" = 0 ] && [ "$ck_bd" = "build ok" ] \
      && ok "the layout check over a small build: --jobs 3 prints the same bytes as --jobs 1, by the pages' order; a page TASTE.md rules at 1440 runs there alone, --widths wins, a width line that does not parse is exit 2 naming it; a page whose widget reloads or does nothing fails switch in each state, one that pushes or has no pill does not; a page that opens on another state than its first fails state; a driver answer of any other shape than one result a run is a driver error naming the page and width, exit 2, after what came before it, with every session closed, on both engines, for one job and three" \
      || bad "the layout check over a small build (rc=$ck_bd_rc) -- $(printf '%s' "$ck_bd" | head -12 | tr '\n' '|')"
  else ok "the layout check's fixtures in a browser (playwright-cli absent: skipped)"; fi
fi

# ---------------------------------------------------------------------------
echo "== Test 27c: canvas.mjs's shots in a real browser (tests/canvas_shoot.mjs) =="
if command -v node >/dev/null 2>&1 && [ -f "$PLUGIN/templates/design/check.mjs" ]; then
  # 0.7.0: the shoot in a real browser, over a fixture build tests/canvas_shoot.mjs serves itself: a lazy image and
  # iframe 6000 px down are drawn, a fixed tint covers a tall page's shot to its bottom row, a page that grows with
  # the window keeps its first measured height, a 100vh page keeps its own, and a cut shot fits its artboard whole.
  if command -v playwright-cli >/dev/null 2>&1; then
    cv_shoot=$(node "$PLUGIN/tests/canvas_shoot.mjs" 2>&1); cv_shoot_rc=$?
    [ "$cv_shoot_rc" = 0 ] && [ "$cv_shoot" = "shoot ok" ] \
      && ok "canvas.mjs's shots (a browser over a fixture): lazy images and iframes drawn, a fixed overlay over the whole shot, a page that tracks the window not grown, a cut shot whole in its artboard" \
      || bad "canvas.mjs's shots (rc=$cv_shoot_rc) -- $(printf '%s' "$cv_shoot" | head -4 | tr '\n' '|')"
  else ok "canvas.mjs's shots in a browser (playwright-cli absent: skipped)"; fi
fi

# ---------------------------------------------------------------------------
echo "== Test 27d: the layout check over fixture pages on WebKit 18.2 (tests/check_fixtures.mjs webkit) =="
if command -v node >/dev/null 2>&1 && [ -f "$PLUGIN/templates/design/check.mjs" ]; then
  # the WebKit half of Test 27b's fixtures: B1's stat strip and the fixed header at 375, only when its driver is installed
  if command -v playwright-cli >/dev/null 2>&1; then
    if CK_FILE="$PLUGIN/templates/design/check.mjs" node --input-type=module -e 'import { pathToFileURL } from "node:url"; const m = await import(pathToFileURL(process.env.CK_FILE).href); process.exit(m.webkitReady() ? 0 : 1);' 2>/dev/null; then
      ck_wkf=$(node "$PLUGIN/tests/check_fixtures.mjs" webkit 2>&1); ck_wkf_rc=$?
      [ "$ck_wkf_rc" = 0 ] && [ "$ck_wkf" = "webkit ok" ] \
        && ok "the layout check on WebKit 18.2 (fixtures): B1's stat strip fails overlap at w=375 webkit only; the fixed strip passes; a fixed header over the first link fails there too" \
        || bad "the layout check's fixtures on WebKit (rc=$ck_wkf_rc) -- $(printf '%s' "$ck_wkf" | head -4 | tr '\n' '|')"
    else ok "the layout check on WebKit 18.2 (its driver not installed here: skipped)"; fi
  fi
fi

# ---------------------------------------------------------------------------
echo "== Test 27e: a killed layout check leaves nothing (tests/check_kill.mjs) =="
if command -v node >/dev/null 2>&1 && [ -f "$PLUGIN/templates/design/check.mjs" ]; then
  # the shared driver's signal handler: check.mjs with three jobs (SIGTERM, SIGINT, and as its sessions open) and
  # canvas.mjs (SIGTERM), signalled while each run-code waits on a page that never answers, exit 128 + the signal within
  # seconds, every playwright-cli session closed, no process of theirs left and their scratch folder gone; the session's open passes --idle-timeout, the backstop for a SIGKILL
  if command -v playwright-cli >/dev/null 2>&1; then
    ck_kill=$(node "$PLUGIN/tests/check_kill.mjs" 2>&1); ck_kill_rc=$?
    grep -q -- '"open", "about:blank", `--idle-timeout=${IDLE_TIMEOUT_MS}`' "$PLUGIN/templates/design/check.mjs" && ck_idle=yes || ck_idle=no
    [ "$ck_kill_rc" = 0 ] && [ "$ck_kill" = "kill ok" ] && [ "$ck_idle" = yes ] \
      && ok "a layout check of three jobs or a canvas shoot killed mid-run (SIGTERM, SIGINT) exits 128 + the signal with every playwright-cli session closed, no browser left and its scratch folder gone; its sessions open with --idle-timeout" \
      || bad "a killed layout check (rc=$ck_kill_rc, idle-timeout=$ck_idle) -- $(printf '%s' "$ck_kill" | head -4 | tr '\n' '|')"
  else ok "a killed layout check leaves nothing (playwright-cli absent: skipped)"; fi
fi
