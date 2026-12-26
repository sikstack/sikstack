# Account delete (`/account`'s Delete account, and the operator command)

**Reach it:** `/account` (the account menu's Account), its last panel, Delete account. The account deleted is the second one (`run.sh signin other`, `other-verify@example.com`): its own `Personal` org gets a project `atlas` with a published document, a reading position and a design build, seeded through the API by one login (no key or password is printed). The operator path deletes a third account, signed up here and suspended first (`python -m server.suspend`, on this stack's database), with `python -m server.account_deletion` pointed at this stack's API. Run it on its own `up`, or last: the second account is gone afterwards, so no later `signin other` works on that `up`.

**Drive it:** the panel and its dialog shot at 1440 and 375; the test account joins the second account's org by its invite, so the second account's delete is the `only_owner` refusal, shown in the dialog (nothing deleted, still signed in); the edge's 504 and an `incomplete` answer, mocked in the browser, each shown as its notice with the button off; its owner removes the member and deletes again, landing on `/login` with the session cookie gone; then the database and the scratch content root hold nothing of it. The operator's dry run lists the suspended third account's org, names the hold and changes nothing; the delete removes it.

```bash drive
OTHER="$SESSION-other"
HOME_DIR="$(dirname "$CLAUDE_PLUGIN_DATA")"
. "$HOME_DIR/state.env" # API_PORT, CONTAINER_ID, KB_ROOT_DIR, ENV_FILE of this up
API="http://127.0.0.1:$API_PORT"
REPO="$(cd "$(dirname "$RUN")/../../.." && pwd)"
js() { playwright-cli -s="${2:-$OTHER}" --raw eval "$1"; }
pw() { playwright-cli -s="$OTHER" "$@" >>"$EV/drive.log" 2>&1; }
q() { printf '%s' "$1" | python3 -c 'import json,sys;print(json.dumps(sys.stdin.read()))'; }
see() { # texts: wait up to 15 s for the second account's page to show each
  local t i
  for t in "$@"; do
    i=0
    until [ "$(js "() => document.body.innerText.includes($(q "$t"))")" = "true" ]; do
      i=$((i + 1)); [ "$i" -gt 15 ] && { echo "not seen: $t (at $(js '() => location.href'))"; return 1; }; sleep 1
    done
    echo "seen: $t"
  done
}
must() { [ "$2" = "$3" ] && echo "ok   $1" || { echo "FAIL $1: got '$2', want '$3'"; return 1; }; }
sql() { docker exec "$CONTAINER_ID" psql -U kb -d kb -tAc "$1" | tr -d '[:space:]'; }
shots() { # name: 1440 and 375, each checked for sideways overflow, then back to 1440
  local w
  for w in 1440 375; do
    pw resize "$w" 900
    sleep 1
    must "$1 at $w has no sideways overflow" "$(js '() => document.documentElement.scrollWidth <= document.documentElement.clientWidth')" true
    pw screenshot --filename="$EV/account-delete-$1-$w.png"
  done
  pw resize 1440 900
}
# Seeds and checks through the API, by the accounts' own logins (the env file is 0600; nothing secret is printed).
apy() { env -i PATH="$PATH" API="$API" ENV_FILE="$ENV_FILE" APILOG="$EV/api.log" python3 - "$@"; }

"$RUN" signin other
apy seed >"$EV/account-delete-seed.json" <<'PY'
import io, json, os, sys, tarfile, time, urllib.error, urllib.request
api, env = os.environ["API"], {}
for line in open(os.environ["ENV_FILE"]):
    k, _, v = line.strip().partition("=")
    env[k] = v.strip('"')
def call(method, path, body=None, token=None, raw=None, ctype="application/json"):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    req = urllib.request.Request(api + path, method=method, data=data,
                                 headers={"Content-Type": ctype, **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} {path} answered {e.code}")
login = lambda who: call("POST", "/auth/login", {"email": env[f"SIKSTACK_DEV_{who}_EMAIL"], "password": env[f"SIKSTACK_DEV_{who}_PASSWORD"]})["token"]
other = login("OTHER")
me = call("GET", "/auth/me", token=other)
org = me["active_tenant_id"]
pid = next((p["id"] for p in call("GET", "/app/projects", token=other)["projects"] if p["name"] == "atlas"), None) \
    or call("POST", "/app/projects", {"name": "atlas"}, token=other)["project"]["id"]
full = call("POST", "/app/credentials", token=other)["key"]
doc = call("POST", "/api/documents", {"title": "Field notes", "markdown": "# Field notes\n\nA page to delete.\n",
            "project": "atlas", "tags": ["notes", "verify"], "source_repo": "atlas", "date": "2026-12-01", "slug": "field-notes"}, token=full)
call("PUT", "/app/reader/positions", {"org": org, "project": "atlas", "doc": "2026-12-01-field-notes", "fraction": 0.5}, token=other)
ws = call("POST", f"/app/projects/{pid}/credentials", {"name": "ws", "scope": "workspace"}, token=other)["key"]
files = {"index.html": b"<!doctype html><title>home</title>", "manifest.json": json.dumps({
    "$design": "sikstack-design-build", "source": {"repo": "atlas", "commit": "c0ffee1", "branch": "main", "dirty": False},
    "recording": {"file": "design/data/sample/recording.json", "name": "sample"}, "pages": [{"order": 1, "name": "Home", "entry": "/"}]}).encode()}
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w:gz") as tar:
    for name, data in files.items():
        info = tarfile.TarInfo(name); info.size = len(data); tar.addfile(info, io.BytesIO(data))
build = call("POST", f"/api/design/{pid}/builds", raw=buf.getvalue(), token=ws, ctype="application/gzip")["build"]["id"]
test_email = env["SIKSTACK_DEV_TEST_EMAIL"]
call("POST", "/app/invites", {"email": test_email}, token=other)
code = ""
for _ in range(10):
    marker = f"no invite mail to {test_email}. The invite link: "
    lines = [l for l in open(os.environ["APILOG"], encoding="utf-8", errors="replace") if marker in l]
    if lines:
        code = lines[-1].split("invite?code=")[1].split()[0]
        break
    time.sleep(1)
if not code:
    raise SystemExit("no invite link in api.log")
call("POST", f"/app/invite/{code}/accept", token=login("TEST"))
print(json.dumps({"user": me["user"]["id"], "email": me["user"]["email"], "org": org, "project": pid,
                  "doc": doc["id"], "build": build}))
PY
seed() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$EV/account-delete-seed.json" "$1"; }
USER_ID=$(seed user); EMAIL=$(seed email); ORG=$(seed org); PROJECT=$(seed project); BUILD=$(seed build)
must "the seed: the account's org holds atlas" "$(sql "SELECT count(*) FROM projects WHERE id = '$PROJECT' AND tenant_id = '$ORG'")" 1
must "the seed: a reading position" "$(sql "SELECT count(*) FROM reader_positions WHERE user_id = '$USER_ID'")" 1
must "the seed: the build's files" "$([ -d "$KB_ROOT_DIR/data/design-builds/$BUILD" ] && echo yes)" yes
must "the seed: the org's content folder" "$([ -d "$KB_ROOT_DIR/tenants/$ORG/atlas" ] && echo yes)" yes
must "the seed: the test account is a member" "$(sql "SELECT count(*) FROM tenant_members WHERE tenant_id = '$ORG'")" 2
must "the seed: its sign-up's verification code" "$([ "$(sql "SELECT count(*) FROM email_verifications WHERE user_id = '$USER_ID'")" -gt 0 ] && echo yes)" yes

# The panel, then the dialog filled (the password is the session's secret, never typed here).
pw goto "$WEB/account"
see "Delete account" "Your account goes for good"
shots panel
pw click 'section[aria-label="Delete account"] button'
see "Delete your account?"
pw fill 'dialog[open] input[name="confirm-email"]' "$(printf '%s' "$EMAIL" | tr '[:lower:]' '[:upper:]')"
pw fill 'dialog[open] input[name="current-password"]' SIKSTACK_SIGNIN_PASSWORD
shots dialog

# The only owner of an org with another member: refused, nothing deleted, still signed in.
pw click 'dialog[open] button[type="submit"]'
see "You are the only owner of an org that has other members"
shots refused
must "refused: the account is still there" "$(sql "SELECT count(*) FROM users WHERE id = '$USER_ID'")" 1
must "refused: its project is still there" "$(sql "SELECT count(*) FROM projects WHERE id = '$PROJECT'")" 1
pw click 'dialog[open] button[type="button"]'
pw goto "$WEB/account"
see "Delete account"
must "refused: still signed in" "$(js '() => location.pathname')" '"/account"'

# A failure past the fence, as the browser meets it (mocked in the browser, so nothing reaches the stack): the edge's
# own 504 (its 60 s read timeout on /api/auth/, an HTML page, no reason) and the BFF's `incomplete`. Each is its
# notice, naming info@sikstack.com and never only "try again", with the button off.
failure() { # name status content-type body text
  pw route '**/api/auth/account' --status "$2" --content-type "$3" --body "$4"
  pw click 'section[aria-label="Delete account"] button'
  see "Delete your account?"
  pw fill 'dialog[open] input[name="confirm-email"]' "$EMAIL"
  pw fill 'dialog[open] input[name="current-password"]' SIKSTACK_SIGNIN_PASSWORD
  pw click 'dialog[open] button[type="submit"]'
  see "$5" "info@sikstack.com"
  must "$1: the button is off" "$(js '() => document.querySelector("dialog[open] button[type=submit]").disabled')" true
  shots "$1"
  pw unroute '**/api/auth/account'
  pw click 'dialog[open] button[type="button"]'
  pw goto "$WEB/account"
  see "Delete account"
}
failure unconfirmed 504 text/html '<html><body><h1>504 Gateway Time-out</h1></body></html>' "it may have finished. Try signing in"
failure incomplete 503 application/json '{"ok":false,"reason":"incomplete"}' "Your account could not be fully deleted"
must "the failures moved nothing: the account is still there" "$(sql "SELECT count(*) FROM users WHERE id = '$USER_ID'")" 1

# Its owner removes the member; the delete then goes through and lands signed out.
apy <<'PY'
import json, os, urllib.request
api, env = os.environ["API"], {}
for line in open(os.environ["ENV_FILE"]):
    k, _, v = line.strip().partition("=")
    env[k] = v.strip('"')
def call(method, path, body=None, token=None):
    req = urllib.request.Request(api + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")
token = call("POST", "/auth/login", {"email": env["SIKSTACK_DEV_OTHER_EMAIL"], "password": env["SIKSTACK_DEV_OTHER_PASSWORD"]})["token"]
member = next(m for m in call("GET", "/app/members", token=token)["members"] if m["email"] == env["SIKSTACK_DEV_TEST_EMAIL"])
call("DELETE", f"/app/members/{member['id']}", token=token)
print("removed the test account from the org")
PY
pw click 'section[aria-label="Delete account"] button'
see "Delete your account?"
pw fill 'dialog[open] input[name="confirm-email"]' "$EMAIL"
pw fill 'dialog[open] input[name="current-password"]' SIKSTACK_SIGNIN_PASSWORD
pw click 'dialog[open] button[type="submit"]'
i=0; until [ "$(js '() => location.pathname')" = '"/login"' ] || [ "$i" -gt 20 ]; do i=$((i + 1)); sleep 1; done
must "deleted: landed on /login" "$(js '() => location.pathname')" '"/login"'
pw screenshot --filename="$EV/account-delete-signed-out-1440.png"
playwright-cli -s="$OTHER" cookie-get __Host-knowledge_session >"$EV/account-delete-cookie.txt" 2>&1 || true
must "deleted: no session cookie" "$(grep -c 'value' "$EV/account-delete-cookie.txt" || true)" 0
pw goto "$WEB/account"
i=0; until [ "$(js '() => location.pathname')" = '"/login"' ] || [ "$i" -gt 15 ]; do i=$((i + 1)); sleep 1; done
must "deleted: /account sends to sign-in" "$(js '() => location.pathname')" '"/login"'
must "deleted: its sign-in is refused" "$(apy <<'PY'
import json, os, urllib.error, urllib.request
env = {}
for line in open(os.environ["ENV_FILE"]):
    k, _, v = line.strip().partition("=")
    env[k] = v.strip('"')
req = urllib.request.Request(os.environ["API"] + "/auth/login", method="POST", headers={"Content-Type": "application/json"},
                             data=json.dumps({"email": env["SIKSTACK_DEV_OTHER_EMAIL"], "password": env["SIKSTACK_DEV_OTHER_PASSWORD"]}).encode())
try:
    print(urllib.request.urlopen(req).status)
except urllib.error.HTTPError as e:
    print(e.code)
PY
)" 401
for t in users:id tenant_members:user_id auth_tokens:user_id reader_positions:user_id password_resets:user_id email_verifications:user_id; do
  must "deleted: no ${t%%:*} row" "$(sql "SELECT count(*) FROM ${t%%:*} WHERE ${t#*:} = '$USER_ID'")" 0
done
must "deleted: its org" "$(sql "SELECT count(*) FROM tenants WHERE id = '$ORG'")" 0
must "deleted: its project" "$(sql "SELECT count(*) FROM projects WHERE id = '$PROJECT'")" 0
must "deleted: its build row" "$(sql "SELECT count(*) FROM design_builds WHERE id = '$BUILD'")" 0
must "deleted: the org's content folder" "$([ -e "$KB_ROOT_DIR/tenants/$ORG" ] && echo there || echo gone)" gone
must "deleted: the build's files" "$([ -e "$KB_ROOT_DIR/data/design-builds/$BUILD" ] && echo there || echo gone)" gone
must "no memberless org" "$(sql "SELECT count(*) FROM tenants t WHERE NOT EXISTS (SELECT 1 FROM tenant_members m WHERE m.tenant_id = t.id)")" 0
must "the test account still signs in" "$("$RUN" api GET /auth/me | sed -n 's/^status=//p')" 200

# The operator path, on this stack's database: a third account, its dry run, then the delete.
THIRD="operator-delete-$(date +%s)@example.com"
apy "$THIRD" <<'PY'
import json, os, secrets, sys, urllib.request
api = os.environ["API"]
def call(method, path, body=None, token=None):
    req = urllib.request.Request(api + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")
token = call("POST", "/auth/signup", {"email": sys.argv[1], "password": secrets.token_urlsafe(18)})["token"]
call("POST", "/app/projects", {"name": "mailbox"}, token=token)
print("third account ready")
PY
THIRD_ID=$(sql "SELECT id FROM users WHERE email = '$THIRD'")
THIRD_ORG=$(sql "SELECT tenant_id FROM tenant_members WHERE user_id = '$THIRD_ID'")
# The third account is suspended first (the stop button, server.suspend): a held account is deleted only this way.
(cd "$REPO" && env -i PATH="$PATH" HOME="$HOME" DATABASE_URL="postgresql+psycopg://kb:kb@127.0.0.1:$PG_PORT/kb" \
  uv run --quiet python -m server.suspend suspend "$THIRD") | tee "$EV/account-delete-suspend.txt"
must "suspended: the third account" "$(sql "SELECT status FROM users WHERE id = '$THIRD_ID'")" suspended
operator() { (cd "$REPO" && env -i PATH="$PATH" HOME="$HOME" uv run --quiet python -m server.account_deletion delete "$THIRD" --api "$API" "$@"); }
operator --dry-run | tee "$EV/account-delete-operator-dry-run.txt"
must "dry run: lists the org, its project, no refusal" "$(grep -c -e 'would delete 1 org(s)' -e 'mailbox' -e 'no refusal' "$EV/account-delete-operator-dry-run.txt")" 3
must "dry run: names the hold" "$(grep -c 'suspended: the account is on hold' "$EV/account-delete-operator-dry-run.txt")" 1
must "dry run: nothing changed" "$(sql "SELECT count(*) FROM users WHERE id = '$THIRD_ID'")$(sql "SELECT count(*) FROM projects WHERE tenant_id = '$THIRD_ORG'")" 11
operator | tee "$EV/account-delete-operator.txt"
must "operator: the delete answered" "$(grep -c "deleted account $THIRD" "$EV/account-delete-operator.txt")" 1
must "operator: no users row" "$(sql "SELECT count(*) FROM users WHERE id = '$THIRD_ID'")" 0
must "operator: no verification row" "$(sql "SELECT count(*) FROM email_verifications WHERE user_id = '$THIRD_ID'")" 0
must "operator: no org" "$(sql "SELECT count(*) FROM tenants WHERE id = '$THIRD_ORG'")" 0
must "no memberless org" "$(sql "SELECT count(*) FROM tenants t WHERE NOT EXISTS (SELECT 1 FROM tenant_members m WHERE m.tenant_id = t.id)")" 0
pw goto "$WEB/login"
see "Sign in"
pw screenshot --filename="$EV/account-delete.png"
```

**Proof:** `account-delete-panel-{1440,375}.png`, `account-delete-dialog-{1440,375}.png` (the email upper-cased still matches; the password field shows dots), `account-delete-refused-{1440,375}.png` (the `only_owner` notice, the button off); `account-delete-unconfirmed-{1440,375}.png` (the edge's 504, mocked in the browser: "it may have finished", try signing in, info@sikstack.com, the button off) and `account-delete-incomplete-{1440,375}.png` (the `incomplete` notice naming info@sikstack.com, the button off); `account-delete-signed-out-1440.png` on `/login`; the log's `ok` lines: the refusal changed nothing, the delete left no `users`, `tenant_members`, `auth_tokens`, `reader_positions`, `password_resets` or `email_verifications` row, no org, project or build row, no `tenants/<org>/` or build folder, no memberless org, the sign-in refused; `account-delete-suspend.txt` (the third account suspended), `account-delete-operator-dry-run.txt` (its org and project, the hold named, no refusal, nothing changed) and `account-delete-operator.txt` (deleted). The test account still signs in.
