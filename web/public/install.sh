#!/usr/bin/env bash
#
# sikstack installer — served live at https://sikstack.com/install.sh
#
#   curl -fsSL https://sikstack.com/install.sh | bash
#
# The Library's terminal command is `sikstack library`, which comes with the sikstack
# Claude Code plugin (the old `knowledge` CLI is retired). With `claude` on
# PATH this adds the plugin's marketplace and installs the plugin; both commands run
# without a prompt and are safe to re-run. With no `claude` it says what to do instead.
# No sudo and no system files touched. Every step is echoed before it runs, and all
# logic lives inside main() with `main "$@"` as the last line, so a
# partially-downloaded `curl | bash` can never execute a half-written script.
set -euo pipefail

MARKETPLACE="sikstack/sikstack"
PLUGIN="sikstack@sikstack"
KEYS_PAGE="https://sikstack.com/dashboard"
MCP_URL="https://sikstack.com/mcp"

say() { printf '==> %s\n' "$1"; }
# stdin is /dev/null: under `curl | bash` it is the script itself, and neither command needs it.
run() { say "$*"; "$@" </dev/null; }

no_claude() {
  cat <<EOF
Claude Code (\`claude\`) is not on PATH. The \`sikstack library\` command comes with
the sikstack Claude Code plugin. Install Claude Code, then re-run this script, or run:

  claude plugin marketplace add $MARKETPLACE
  claude plugin install $PLUGIN

Without Claude Code, use the Library through its HTTP API with a full key from the
web's Keys page ($KEYS_PAGE, Org API keys), or connect an MCP client to $MCP_URL.
EOF
}

main() {
  if ! command -v claude >/dev/null 2>&1; then
    no_claude
    exit 1
  fi
  say "claude: $(command -v claude)"

  run claude plugin marketplace add "$MARKETPLACE"
  run claude plugin install "$PLUGIN"

  cat <<EOF
==> Installed. Next:
  1. In Claude Code, run /sikstack:setup (it also puts \`sikstack\` in ~/.local/bin).
  2. In a new shell, run: sikstack library login
Update later with: claude plugin update $PLUGIN
EOF
}

main "$@"
