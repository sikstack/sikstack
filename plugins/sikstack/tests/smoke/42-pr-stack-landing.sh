# tests/smoke/42-pr-stack-landing.sh: the close lands a stack bottom-up and never moves the phase's checkout (P144). Test 76.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 76: a stack's landing (P144) -- scratch monorepo hosts (api/ and web/ release folders, a local bare origin, a stub gh answering from it, pr team solo, the gate waived and the pass faked), the phase's PR branches checked out nowhere while the working checkout sits on its own branch with a dirty tree: with web stacked on api a real close lands api onto main first and stops on web with its pr_stack= retarget as one command a line (a temporary worktree added and removed, never a switch), and after those lines a second close lands web onto main; with a release moved only on web nothing lands web onto api's branch (api is the hand's, web waits); pr base-in on the not-checked-out web merges in a temporary worktree and leaves none behind, its conflict abort too; two independent entries land in recorded order; the working checkout's branch, HEAD and status never change and git worktree list ends as it began =="
newtmp SLT; SLT=$(cd "$SLT" && pwd -P)
sl_bad=""
# The stub gh: logs every call; answers pr view / checks / edit --base / run list (none) from prs.json and the origin (a PR reads MERGED once its
# head is in its base on the origin); refuses the rest (pr merge among them: no landing here goes through GitHub).
cat > "$SLT/gh.py" <<'STUB'
#!/usr/bin/env python3
import json, os, subprocess, sys
D, args = os.path.dirname(os.path.abspath(__file__)), sys.argv[1:]
open(os.path.join(D, "gh.log"), "a").write(" ".join(args) + "\n")
cfg_path = os.path.join(D, "prs.json")
cfg = json.load(open(cfg_path))
def g(*a):
    return subprocess.run(["git", "--git-dir", cfg["origin"], *a], capture_output=True, text=True)
def sha(ref):
    p = g("rev-parse", "-q", "--verify", ref + "^{commit}")
    return p.stdout.strip() if p.returncode == 0 else None
key = args[2] if len(args) > 2 else ""
pr = next((p for u, p in cfg["prs"].items() if key in (u, str(p["number"]))), None)
if args[:2] == ["pr", "checks"] and pr:
    print(json.dumps([{"name": "ci", "bucket": "pass"}]))
elif args[:2] == ["run", "list"]:  # no runs: main's tip reads as a repo with no CI (wf_ci)
    print("[]")
elif args[:2] == ["pr", "edit"] and pr and "--base" in args:
    pr["base"] = args[args.index("--base") + 1]
    json.dump(cfg, open(cfg_path, "w"))
    print(pr["url"])
elif args[:2] == ["pr", "view"] and pr:
    head, tip = sha("refs/heads/" + pr["branch"]), sha("refs/heads/" + pr["base"])
    merged = bool(head and tip and g("merge-base", "--is-ancestor", head, tip).returncode == 0)
    mc = next((ln.split()[0] for ln in g("rev-list", "--first-parent", "--parents", tip).stdout.splitlines()
               if head in ln.split()[2:]), None) if merged else None
    view = {"state": "MERGED" if merged else "OPEN", "isDraft": False, "number": pr["number"], "url": pr["url"],
            "title": pr["title"], "headRefName": pr["branch"], "headRefOid": head,
            "headRepositoryOwner": {"id": "O_x", "login": "acme"}, "baseRefName": pr["base"],
            "mergeCommit": {"oid": mc} if mc else None, "mergedAt": "2026-12-14T10:00:00Z" if merged else None,
            "updatedAt": "2026-12-14T09:00:00Z", "comments": [], "reviewDecision": None, "mergeable": "MERGEABLE"}
    fields = args[args.index("--json") + 1].split(",") if "--json" in args else list(view)
    print(json.dumps({k: view.get(k) for k in fields}))
else:
    print("stub: refused " + " ".join(args), file=sys.stderr); sys.exit(9)
STUB
# slrel <dir> <folder> <version> <text>: a release of <folder> (its package.json's version, a changelog entry on top)
slrel() { python3 - "$1/$2" "$3" "$4" <<'PY'
import json, sys
d, v, text = sys.argv[1:]
p = json.load(open(f"{d}/package.json")); p["version"] = v
open(f"{d}/package.json", "w").write(json.dumps(p, indent=2) + "\n")
cl = open(f"{d}/CHANGELOG.md").read(); at = cl.index("\n## ") + 1
open(f"{d}/CHANGELOG.md", "w").write(cl[:at] + f"## {v} — 2026-12-14\n\n- {text}\n\n" + cl[at:])
PY
}
# slmono <name>: $SLT/<name>/{origin.git, mono (the host: api/ and web/ release folders, its workspace), gh (the stub)}
slmono() {
  local b="$SLT/$1" h="$SLT/$1/mono"
  mkdir -p "$h/api" "$h/web" "$b/gh" && cp "$SLT/gh.py" "$b/gh/gh" && chmod +x "$b/gh/gh" && git init -q --bare -b main "$b/origin.git" \
    && git -C "$h" init -q -b main && printf 'a\nb\nc\n' > "$h/README.md" \
    && for c in api web; do printf '{\n  "name": "%s",\n  "version": "%s"\n}\n' "$c" "$([ $c = api ] && echo 1.0.0 || echo 2.0.0)" > "$h/$c/package.json" \
         && printf '# Changelog\n\n## %s — 2026-12-01\n\n- First.\n' "$([ $c = api ] && echo 1.0.0 || echo 2.0.0)" > "$h/$c/CHANGELOG.md" && echo "$c" > "$h/$c/app.txt"; done \
    && git -C "$h" add -A && git -C "$h" commit -qm "chore: start" && git -C "$h" remote add origin "$b/origin.git" && git -C "$h" push -q -u origin main \
    && git -C "$h" remote set-head origin main && ( cd "$h" && python3 "$ENG" init >/dev/null ) \
    && printf '{"origin": "%s", "prs": {}}\n' "$b/origin.git" > "$b/gh/prs.json"
}
slw() { local b="$SLT/$1"; shift; ( cd "$b/mono" && PATH="$b/gh:$PATH" python3 "$ENG" "$@" ); }
# slpr <name> <n> <branch> <base>: the stub's PR n (title feat: <branch>)
slpr() { python3 - "$SLT/$1/gh/prs.json" "$2" "$3" "$4" <<'PY'
import json, sys
p, n, b, base = sys.argv[1:]
d = json.load(open(p))
d["prs"][f"https://github.com/acme/mono/pull/{n}"] = {"number": int(n), "url": f"https://github.com/acme/mono/pull/{n}", "branch": b, "base": base, "title": f"feat: {b}"}
json.dump(d, open(p, "w"))
PY
}
# slcut <name> <P> <branch> <base> <folder> <version|-> <n>: pr branch (a switch: the setup's, before the work starts), one commit
# in <folder> (a release moved when a version is given), pushed with -u, the stub's PR n
slcut() {
  local h="$SLT/$1/mono"
  slw "$1" pr branch "$2" --name "$3" $([ "$4" = main ] || echo "--base $4") >/dev/null && echo "$3" >> "$h/$5/app.txt" \
    && { [ "$6" = - ] || slrel "$h" "$5" "$6" "$3 change."; } && git -C "$h" add -A && git -C "$h" commit -qm "feat($5): $3" \
    && git -C "$h" push -q -u origin "$3" && slpr "$1" "$7" "$3" "$4"
}
# slready <name> <P> <n>...: the gate waived, the pass faked (status done, review pass), pr team solo, each PR recorded
slready() {
  local n="$1" p="$2"; shift 2
  slw "$n" gate "$p" waive --note toy >/dev/null && slw "$n" pr team --record solo --evidence "one owner" >/dev/null \
    && python3 -c 'import json,sys; f=sys.argv[1]; d=json.load(open(f)); d.update(status="done", review=dict(d.get("review") or {}, status="pass")); open(f,"w").write(json.dumps(d, indent=2)+"\n")' "$SLT/$n/mono/.sikstack/works/phases/active/$p/phase.json" \
    && for k in "$@"; do slw "$n" pr record "$p" --branch "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["prs"]["https://github.com/acme/mono/pull/"+sys.argv[2]]["branch"])' "$SLT/$n/gh/prs.json" "$k")" --url "https://github.com/acme/mono/pull/$k" >/dev/null || return 1; done
}
# slsig <name>: the working checkout as the operator sees it (branch, HEAD, status) and git's worktree list
slsig() { local h="$SLT/$1/mono"; printf '%s|%s|%s|%s' "$(git -C "$h" branch --show-current)" "$(git -C "$h" rev-parse HEAD)" "$(git -C "$h" status --porcelain)" "$(git -C "$h" worktree list --porcelain)"; }
slwork() { local h="$SLT/$1/mono"; git -C "$h" switch -q -c work/p1 && echo local >> "$h/README.md" && echo mine > "$h/notes.local"; }
sltop() { git --git-dir "$SLT/$1/origin.git" log --first-parent --format=%s main | head -"$2" | tr '\n' '|'; }
slver() { git --git-dir "$SLT/$1/origin.git" show "main:$2/package.json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])'; }

# (1) C1: web stacked on api, both moving their own release; neither checked out. A real close lands api, stops on web's retarget.
{ slmono s1 && slw s1 phase new --phase P1 --name stack --objective toy >/dev/null && slcut s1 P1 feat/p1-api main api 1.1.0 1 \
  && slcut s1 P1 feat/p1-web feat/p1-api web 2.1.0 2 && slwork s1 && slready s1 P1 1 2; } > "$SLT/s1.txt" 2>&1 || sl_bad="$sl_bad [s1 setup: $(tail -3 "$SLT/s1.txt")]"
s1_0=$(slsig s1); s1_main0=$(git --git-dir "$SLT/s1/origin.git" rev-parse main)
s1_dry=$(slw s1 close P1 --dry-run 2>&1)
s1_drysame=$([ "$s1_main0" = "$(git --git-dir "$SLT/s1/origin.git" rev-parse main)" ] && [ "$s1_0" = "$(slsig s1)" ] && echo y)
s1_a=$(slw s1 close P1 2>&1)
s1_1=$(slsig s1); s1_top=$(sltop s1 1); s1_api=$(slver s1 api); s1_web=$(slver s1 web)
s1_steps=$(printf '%s\n' "$s1_a" | sed -n '/^stop=land do=/,$p' | sed '1d;$d')
s1_T=$(printf '%s\n' "$s1_steps" | sed -n 's/^git -C [^ ]* worktree add \([^ ]*\) feat\/p1-web$/\1/p')
s1_exp="git -C $SLT/s1/mono fetch origin
git -C $SLT/s1/mono worktree add $s1_T feat/p1-web
git -C $s1_T merge --no-ff origin/main
git -C $s1_T push
git -C $SLT/s1/mono worktree remove $s1_T
gh pr edit 2 --base main
sikstack pr branch P1 --name feat/p1-web --base main
sikstack pr record P1 --branch feat/p1-web --url https://github.com/acme/mono/pull/2"
if printf '%s\n' "$s1_dry" | grep -qx 'stop=land do=would land host:feat/p1-api (its branch moved a release), numbered above its base; host:feat/p1-web is stacked on host:feat/p1-api: it waits until that one lands; then sikstack close P1' \
    && [ "$s1_drysame" = y ] && printf '%s\n' "$s1_a" | grep -qx 'step=land state=stop' && [ "$s1_top" = "Merge pull request #1 from acme/feat/p1-api|" ] \
    && [ "$s1_api" = 1.1.0 ] && [ "$s1_web" = 2.0.0 ] && [ "$(phase_field "$SLT/s1/mono" P1 pr.branches.0.state)" = '"merged"' ] \
    && printf '%s\n' "$s1_a" | grep -q '^stop=land do=landed host:feat/p1-api as 1.1.0 (merge [0-9a-f]\{7\} on main); host:feat/p1-web is stacked on host:feat/p1-api, now merged: retarget it onto the default branch, then re-record it once pushed; run each line below alone, as its own command:$' \
    && [ "$(printf '%s\n' "$s1_a" | tail -1)" = "then sikstack close P1" ] && [ "$s1_steps" = "$s1_exp" ] \
    && case "$s1_T" in "$SLT"/*|"") false ;; */sikstack-stack-feat-p1-web-*) true ;; *) false ;; esac \
    && ! printf '%s\n' "$s1_a" | grep -q ' switch ' && [ "$s1_0" = "$s1_1" ]; then
  ok "stack (C1, C6): --dry-run lands nothing and says web waits until api lands; the real close lands api onto main first (Merge pull request #1, api 1.1.0, web still 2.0.0 there), records it merged and stops on web with its pr_stack= retarget, one command a line: fetch, a temporary worktree added outside the repo, the merge of origin/main and the push there, the worktree removed, gh pr edit --base main, pr branch --base main and the re-record; no switch, the working checkout (branch, HEAD, dirty status) and the worktree list unchanged"
else sl_bad="$sl_bad [C1 first close: dry same=$s1_drysame top=$s1_top api=$s1_api web=$s1_web T=$s1_T same=$([ "$s1_0" = "$s1_1" ] && echo y) -- $(printf '%s\n' "$s1_dry" | tail -2) // $(printf '%s\n' "$s1_a" | sed -n '/^step=land/,$p')]"; fi
s1_rc=0
while IFS= read -r line; do [ -n "$line" ] || continue; ( cd "$SLT/s1/mono" && PATH="$SLT/s1/gh:$PATH" eval "$line" ) >> "$SLT/s1-steps.txt" 2>&1 || s1_rc=1; done <<< "$s1_steps"
s1_2=$(slsig s1)
s1_b=$(slw s1 close P1 2>&1)
s1_3=$(slsig s1); s1_top2=$(sltop s1 2)
s1_writes=$(grep -v -E '^(pr (view|checks) https://github\.com/acme/mono/pull/[0-9]+( |$)|run list --branch main )' "$SLT/s1/gh/gh.log")
if [ "$s1_rc" = 0 ] && [ -n "$s1_T" ] && [ ! -e "$s1_T" ] && printf '%s\n' "$s1_b" | grep -q '^step=land state=done -- landed host:feat/p1-web as 2.1.0 (merge [0-9a-f]\{7\} on main)$' \
    && [ "$s1_top2" = "Merge pull request #2 from acme/feat/p1-web|Merge pull request #1 from acme/feat/p1-api|" ] && [ "$(slver s1 web)" = 2.1.0 ] && [ "$(slver s1 api)" = 1.1.0 ] \
    && [ "$(phase_field "$SLT/s1/mono" P1 pr.branches.1.state)" = '"merged"' ] && [ "$(phase_field "$SLT/s1/mono" P1 pr.branches.1.base)" = '"main"' ] \
    && [ "$s1_writes" = "pr edit 2 --base main" ] && [ "$s1_0" = "$s1_2" ] && [ "$s1_0" = "$s1_3" ]; then
  ok "stack (C1, C3, C4): the printed lines run as printed (their temporary worktree gone after), and a second close lands web onto main by the engine in its own temporary worktree (Merge pull request #2 above #1, web 2.1.0, its entry merged on base main); the stub gh saw reads only but the printed gh pr edit; the working checkout and the worktree list never changed"
else sl_bad="$sl_bad [C1 second close: steps rc $s1_rc T gone $([ ! -e "$s1_T" ] && echo y) top=$s1_top2 writes=[$s1_writes] same=$([ "$s1_0" = "$s1_2" ] && echo y)/$([ "$s1_0" = "$s1_3" ] && echo y) -- $(tail -3 "$SLT/s1-steps.txt") // $(printf '%s\n' "$s1_b" | sed -n '/^step=land/,$p' | head -3)]"; fi

# (2) C2 and C3: api moves no release (the hand's), web moves one. Nothing lands web onto feat/p2-api. Then pr base-in on web.
{ slmono s2 && slw s2 phase new --phase P2 --name hand --objective toy >/dev/null && slcut s2 P2 feat/p2-api main api - 1 \
  && slcut s2 P2 feat/p2-web feat/p2-api web 2.1.0 2 && slwork s2 && slready s2 P2 1 2; } > "$SLT/s2.txt" 2>&1 || sl_bad="$sl_bad [s2 setup: $(tail -3 "$SLT/s2.txt")]"
s2_0=$(slsig s2); s2_refs0=$(git --git-dir "$SLT/s2/origin.git" for-each-ref --format='%(refname) %(objectname)')
s2_a=$(slw s2 close P2 2>&1)
s2_refs1=$(git --git-dir "$SLT/s2/origin.git" for-each-ref --format='%(refname) %(objectname)')
if [ "$(printf '%s\n' "$s2_a" | tail -1)" = "stop=land do=land host:feat/p2-api by its repo's custom (its CLAUDE.md, AGENTS.md or CONTRIBUTING; none stated: gh pr merge https://github.com/acme/mono/pull/1 with the repo's one allowed method); host:feat/p2-web is stacked on host:feat/p2-api: it waits until that one lands; then sikstack close P2" ] \
    && [ "$s2_refs0" = "$s2_refs1" ] && ! grep -q -E '^pr (merge|edit)' "$SLT/s2/gh/gh.log" && ! printf '%s\n' "$s2_a" | grep -q '^land: ' \
    && [ "$(phase_field "$SLT/s2/mono" P2 pr.branches.1.state)" = '"ready"' ] && [ "$s2_0" = "$(slsig s2)" ]; then
  ok "stack (C2): with a release moved only on web, the close lands nothing: api is the hand's (its custom), web waits until api lands; every origin ref unmoved (feat/p2-api untouched), no gh merge or edit, the working checkout unchanged"
else sl_bad="$sl_bad [C2: refs same $([ "$s2_refs0" = "$s2_refs1" ] && echo y) -- $(printf '%s\n' "$s2_a" | sed -n '/^step=land/,$p')]"; fi
newtmp SLO; git clone -q -b feat/p2-api "$SLT/s2/origin.git" "$SLO/o" >/dev/null 2>&1
{ echo api2 >> "$SLO/o/api/app.txt" && git -C "$SLO/o" commit -qam "fix(api): more" && git -C "$SLO/o" push -q origin feat/p2-api; } >/dev/null 2>&1 || sl_bad="$sl_bad [s2: the lower's push]"
s2_w0=$(git -C "$SLT/s2/mono" worktree list --porcelain); s2_web0=$(git -C "$SLT/s2/mono" rev-parse feat/p2-web)
s2_b=$(slw s2 pr base-in P2 --branch feat/p2-web 2>&1); s2_brc=$?
s2_bT=$(printf '%s\n' "$s2_b" | sed -n 's/^base_in_checkout=\([^ ]*\) -- a temporary worktree, removed after$/\1/p')
s2_w1=$(git -C "$SLT/s2/mono" worktree list --porcelain); s2_web1=$(git -C "$SLT/s2/mono" rev-parse feat/p2-web)
s2_has=$(git -C "$SLT/s2/mono" merge-base --is-ancestor origin/feat/p2-api feat/p2-web && echo y)
# a conflict: the lower and the upper each change README.md's first line
{ git -C "$SLT/s2/mono" push -q origin feat/p2-web && sed -i.bak '1s/.*/api side/' "$SLO/o/README.md" && git -C "$SLO/o" commit -qam "docs: api side" && git -C "$SLO/o" push -q origin feat/p2-api \
  && git -C "$SLO/o" fetch -q origin feat/p2-web && git -C "$SLO/o" switch -q -c w origin/feat/p2-web && sed -i.bak '1s/.*/web side/' "$SLO/o/README.md" \
  && git -C "$SLO/o" commit -qam "docs: web side" && git -C "$SLO/o" push -q origin w:feat/p2-web && git -C "$SLT/s2/mono" fetch -q origin feat/p2-web:feat/p2-web; } >/dev/null 2>&1 \
  || sl_bad="$sl_bad [s2: the conflict setup]"
s2_web2=$(git -C "$SLT/s2/mono" rev-parse feat/p2-web)
s2_c=$(slw s2 pr base-in P2 --branch feat/p2-web 2>&1); s2_crc=$?
s2_cT=$(printf '%s\n' "$s2_c" | sed -n 's/^base_in_checkout=\([^ ]*\) -- a temporary worktree, removed after$/\1/p')
s2_w2=$(git -C "$SLT/s2/mono" worktree list --porcelain)
if [ "$s2_brc" = 0 ] && [ -n "$s2_bT" ] && [ ! -e "$s2_bT" ] && printf '%s\n' "$s2_b" | grep -q '^result=merged head=[0-9a-f]\{7\} -- origin/feat/p2-api merged into feat/p2-web; never pushed$' \
    && [ "$s2_w0" = "$s2_w1" ] && [ "$s2_web0" != "$s2_web1" ] && [ "$s2_has" = y ] \
    && [ "$s2_crc" = 1 ] && [ -n "$s2_cT" ] && [ ! -e "$s2_cT" ] && printf '%s\n' "$s2_c" | grep -qx 'conflict=README.md' && printf '%s\n' "$s2_c" | grep -q '^result=aborted -- ' \
    && printf '%s\n' "$s2_c" | grep -qx "base_in_checkout=$s2_cT was removed: to resolve it by hand, git -C $SLT/s2/mono worktree add <a folder> feat/p2-web, then the merge there" \
    && [ "$s2_w0" = "$s2_w2" ] && [ "$s2_web2" = "$(git -C "$SLT/s2/mono" rev-parse feat/p2-web)" ] && [ "$s2_0" = "$(slsig s2)" ]; then
  ok "base-in (C3, C4): pr base-in on the not-checked-out web merges its lower's new commit in a temporary worktree (base_in_checkout= named, gone after), and a README conflict aborts there with conflict= and the hand route (that worktree removed, web's tip unmoved); git worktree list before equals after both, the working checkout unchanged"
else sl_bad="$sl_bad [C3: rc $s2_brc/$s2_crc T=$s2_bT/$s2_cT lists $([ "$s2_w0" = "$s2_w1" ] && echo y)/$([ "$s2_w0" = "$s2_w2" ] && echo y) has=$s2_has -- $s2_b // $s2_c]"; fi

# (3) C5: two independent entries, both on main, recorded web first: they land in recorded order.
{ slmono s3 && slw s3 phase new --phase P3 --name pair --objective toy >/dev/null && slcut s3 P3 feat/p3-web main web 2.1.0 1 \
  && git -C "$SLT/s3/mono" switch -q main && slcut s3 P3 feat/p3-api main api 1.1.0 2 && git -C "$SLT/s3/mono" switch -q main \
  && slwork s3 && slready s3 P3 1 2; } > "$SLT/s3.txt" 2>&1 || sl_bad="$sl_bad [s3 setup: $(tail -3 "$SLT/s3.txt")]"
s3_0=$(slsig s3)
s3_a=$(slw s3 close P3 2>&1)
if printf '%s\n' "$s3_a" | grep -q '^step=land state=done -- landed host:feat/p3-web as 2.1.0 (merge [0-9a-f]\{7\} on main); landed host:feat/p3-api as 1.1.0 (merge [0-9a-f]\{7\} on main)$' \
    && [ "$(sltop s3 2)" = "Merge pull request #2 from acme/feat/p3-api|Merge pull request #1 from acme/feat/p3-web|" ] && [ "$s3_0" = "$(slsig s3)" ]; then
  ok "independent (C5): two entries based on main land in their recorded order (web, then api, each in its own temporary worktree), the working checkout and the worktree list unchanged"
else sl_bad="$sl_bad [C5: top=$(sltop s3 2) same=$([ "$s3_0" = "$(slsig s3)" ] && echo y) -- $(printf '%s\n' "$s3_a" | sed -n '/^step=land/,$p' | head -3)]"; fi
[ -z "$sl_bad" ] || bad "a stack's landing --$sl_bad"
