#!/usr/bin/env python3
"""The SessionStart hook, on every source (`startup`, `resume`, `clear`, `compact`, `fork`): a fresh, cleared, compacted
or forked session has lost what came before, so each one gets the card again. Its stdout reaches the main session as
context.

- Inside a repo with a `.sikstack/` (found from the session's `cwd`, the hook's stdin, else `$CLAUDE_PROJECT_DIR`,
  walking up the way the engine does): the card, which is the plugin's `contract.md` (the one copy of the contract)
  plus one line on how to start, at most CARD_MAX characters (wf_caps: half the hook's output). After a compaction
  the adapter's resume card follows it (one hook, so the order holds), and the two together stay within the HOOK_CAP
  characters Claude Code shows of a hook's stdout.
- After the card, when the workspace's engine stamp (`works/engine.json`, else an older engine's backlog line) names
  an older release than this plugin: the Migration notes of every release in between (the engine's
  `engine_session_notes`, at most about 2,000 characters), or one line when the stamp names a later release (update
  the plugin, then restart). Computed before the resume card, whose `next` may raise the stamp; the card and the
  notes are the head `fit()` keeps whole. An equal stamp adds nothing.
- Elsewhere: one line saying sikstack is installed and how to start (an old `workflow/` install above gets the
  `sikstack migrate` line instead).
- Last, outside a compaction, on an installed copy whose `sikstack` marketplace (`known_marketplaces.json`) is a GitHub
  repo other than sikstack/sikstack: the four steps that move the install there (0.25.0), keeping its data folder.
- First, outside a compaction, when setup left the registration pending in `$CLAUDE_PLUGIN_DATA`, it retries it once
  with a short timeout; then it installs this plugin's engine as the machine's shared one when it is later than the
  shared one (scripts/wf_shared.py). When the shared engine is later than this plugin, or older than it needs, one
  line after the card says how to update it.
- On every source, it names this plugin's folder to the session's shell: two `export` lines appended to
  `$CLAUDE_ENV_FILE`, which Claude Code runs before each Bash command, so the shared `sikstack-adapter` there prints
  paths into the copy this session loaded (`wf_shared.name_to_session`; nothing when the variable is unset).
- The notes and the resume card come from the shared engine when it is later than this plugin (each entry follows it),
  so they match the engine every `sikstack` call here runs.

Never blocks or fails the session: every error ends in exit 0. Nothing it runs offers `/sikstack:feedback`: it sets
SIKSTACK_NO_OFFER for the engine code it calls."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
CONTRACT = PLUGIN_ROOT / "contract.md"
ADAPTER = PLUGIN_ROOT / "adapters" / "claude_code" / "adapter.py"
STATE_DIR = ".sikstack"
OLD_MARKER = Path("workflow") / ".agentic-nested.json"
# The hook kind's (soft, hard) caps in characters when scripts/wf_caps.py cannot be imported (a copy holding only
# hooks/ and contract.md): the same numbers as the table, pinned equal by smoke Test 51. The card never depends on it.
FALLBACK_CAPS = (5_000, 10_000)


def _hook_caps() -> tuple:
    """(soft, hard) of the caps table's hook kind (scripts/wf_caps.py), else FALLBACK_CAPS: a failed import never
    costs the card."""
    try:
        sys.path.insert(0, str(PLUGIN_ROOT / "scripts"))
        sys.dont_write_bytecode = sys.dont_write_bytecode or getattr(sys, "pycache_prefix", None) is None  # as workflow.py
        from wf_caps import HOOK_OUTPUT
        return HOOK_OUTPUT.soft, HOOK_OUTPUT.hard
    except Exception:  # noqa: BLE001 - the hook never fails
        return FALLBACK_CAPS


# CARD_MAX: the card is at most half the hook's output (tests/text_budget.py checks it); HOOK_CAP: Claude Code shows a
# hook's plain stdout up to this many characters, else a file path and a preview.
CARD_MAX, HOOK_CAP = _hook_caps()
RESUME_TIMEOUT = 13  # the hook's own timeout is 15 s
CUT_LINE = "(resume card cut to fit the hook's limit: run `sikstack next` for the rest)"
START_LINE = "This repo has a sikstack workspace: start or continue with `/sikstack:sik-mode` (it reads `sikstack next`)."
OUTSIDE_LINE = ("sikstack is installed, but no .sikstack/ workspace is here: `/sikstack:sik-mode` starts one in a git "
                "repo (`sikstack init`){setup}.")
OLD_LINE = ("sikstack is installed, and {where} holds an old workflow/ install: `sikstack migrate` there prints the "
            "move into .sikstack/ (a dry run), and `sikstack migrate --apply` makes it.")
MARKETPLACE, HOME_REPO = "sikstack", "sikstack/sikstack"
MOVE_NOTICE = """sikstack moved: this install comes from an old marketplace, which will stop getting releases; the plugin is now published from `sikstack/sikstack`. Tell the user, and give them these steps to run once in a terminal, then restart Claude Code (the first keeps the plugin's data folder: its install id, saved sign-in and registration):
  claude plugin uninstall sikstack@sikstack --keep-data
  claude plugin marketplace remove sikstack
  claude plugin marketplace add sikstack/sikstack
  claude plugin install sikstack@sikstack
(If they had set the optional email, `--config email=<address>` on the last command.)
"""


def _github_repo(source) -> str:
    """"owner/repo" (lower case) of a GitHub marketplace source, else ""."""
    if not isinstance(source, dict):
        return ""
    kind = source.get("source")
    if kind == "github" and isinstance(source.get("repo"), str):
        repo = source["repo"]
    elif kind in ("git", "url") and isinstance(source.get("url"), str):
        url = source["url"].strip()
        for lead in ("https://github.com/", "http://github.com/", "git@github.com:", "ssh://git@github.com/"):
            if url.lower().startswith(lead):
                repo = url[len(lead):]
                break
        else:
            return ""
    else:
        return ""
    repo = repo.strip().strip("/")
    repo = repo[:-4] if repo.lower().endswith(".git") else repo
    parts = repo.split("/")
    return "/".join(parts).lower() if len(parts) == 2 and all(parts) else ""


def move_notice() -> str:
    """MOVE_NOTICE when this plugin is an installed copy (under the config's plugins/cache/, so never a dev checkout)
    and its `sikstack` marketplace is a GitHub repo other than sikstack/sikstack; "" otherwise, and on any error."""
    try:
        config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").resolve()
        try:
            PLUGIN_ROOT.relative_to(config / "plugins" / "cache")  # Path.is_relative_to is 3.9+
        except ValueError:
            return ""
        known = json.loads((config / "plugins" / "known_marketplaces.json").read_text(encoding="utf-8"))
        entry = known.get(MARKETPLACE) if isinstance(known, dict) else None
        repo = _github_repo(entry.get("source") if isinstance(entry, dict) else None)
        return MOVE_NOTICE if repo and repo != HOME_REPO else ""
    except Exception:  # noqa: BLE001 - the hook never fails
        return ""


def _walk(start):
    """("state", <.sikstack>) or ("old", <folder>) for the nearest match from `start` up, else None."""
    if not start:
        return None
    try:
        here = Path(start).resolve()
    except (OSError, RuntimeError):
        return None
    for d in (here, *here.parents):
        if (d / STATE_DIR).is_dir():
            return "state", d / STATE_DIR
        if (d / OLD_MARKER).is_file():
            return "old", d
    return None


def card(state: Path) -> str:
    text = CONTRACT.read_text(encoding="utf-8").rstrip("\n")
    return f"{text}\n\n{START_LINE}\n"


def notes(state: Path) -> str:
    """The engine's notes block for the workspace at `state` ("" when there is none, or on any error): `wf_shared.py
    session-notes`, run apart (its entry follows the shared engine when that one is later, so no two releases' modules
    meet in this process)."""
    try:
        proc = subprocess.run([sys.executable, *subprocess._args_from_interpreter_flags(),  # -B, -I ... as this hook's
                               str(PLUGIN_ROOT / "scripts" / "wf_shared.py"), "session-notes", str(state)],
                              capture_output=True, text=True, cwd=str(state.parent), timeout=RESUME_TIMEOUT,
                              env={**os.environ, "SIKSTACK_ROOT": str(state)})
        return proc.stdout if proc.returncode == 0 else ""
    except Exception:  # noqa: BLE001 - the card still prints
        return ""


def shared_engine() -> str:
    """wf_shared.session_start for this plugin: the skew line, or "" (never raises)."""
    try:
        sys.path.insert(0, str(PLUGIN_ROOT / "scripts"))
        import wf_shared
        return wf_shared.session_start(PLUGIN_ROOT, "claude_code")
    except Exception:  # noqa: BLE001 - the card still prints
        return ""


def name_bundle() -> None:
    """wf_shared.name_to_session for this plugin and this session's $CLAUDE_ENV_FILE (never raises)."""
    try:
        sys.path.insert(0, str(PLUGIN_ROOT / "scripts"))
        import wf_shared
        wf_shared.name_to_session(os.environ.get("CLAUDE_ENV_FILE"), "claude_code", PLUGIN_ROOT)
    except Exception:  # noqa: BLE001 - the card still prints
        pass


def resume_card(state: Path, raw: str) -> str:
    """The adapter's `compact-resume` output, rooted in `state` (it follows the session into a worktree); "" on any
    error. In a linked checkout its wait is the cloud budget (wf_net.CLOUD_HOOK_BUDGET) plus local work: it never
    waits on the default checkout's refresh (wf_cloud_boundary.cloud_run)."""
    try:
        proc = subprocess.run([sys.executable, str(ADAPTER), "compact-resume"], input=raw, capture_output=True,
                              text=True, cwd=str(state.parent), timeout=RESUME_TIMEOUT,
                              env={**os.environ, "SIKSTACK_ROOT": str(state)})
        return proc.stdout
    except Exception:  # noqa: BLE001 - the card still prints
        return ""


def fit(head: str, tail: str) -> str:
    """`head` whole, then as much of `tail` as keeps the total within HOOK_CAP characters (whole lines, then CUT_LINE)."""
    if len(head) + 1 + len(tail) <= HOOK_CAP:
        return f"{head}\n{tail}" if tail else head
    room = HOOK_CAP - len(head) - 1 - len(CUT_LINE) - 1
    kept, used = [], 0
    for line in tail.splitlines(keepends=True):
        if used + len(line) > room:
            break
        kept.append(line)
        used += len(line)
    return f"{head}\n{''.join(kept)}{CUT_LINE}\n"


def main() -> int:
    os.environ["SIKSTACK_NO_OFFER"] = "1"  # a hook never offers /sikstack:feedback (the engine reads this)
    try:
        raw = sys.stdin.read()
    except Exception:  # noqa: BLE001
        raw = ""
    try:
        hook = json.loads(raw or "null")
    except ValueError:
        hook = None
    hook = hook if isinstance(hook, dict) else {}
    source = hook.get("source") if isinstance(hook.get("source"), str) else ""
    data_dir = os.environ.get("CLAUDE_PLUGIN_DATA") or ""
    if data_dir and os.path.isdir(data_dir) and source != "compact":  # a compaction leaves the hook's time to the card
        try:
            sys.path.insert(0, str(PLUGIN_ROOT / "scripts"))
            sys.dont_write_bytecode = sys.dont_write_bytecode or getattr(sys, "pycache_prefix", None) is None
            import wf_setup
            wf_setup.retry_pending(data_dir)
        except Exception:  # noqa: BLE001 - the card still prints
            pass
    name_bundle()
    skew = shared_engine() if source != "compact" else ""
    cwd = hook.get("cwd")
    found = _walk(cwd if isinstance(cwd, str) else None) or _walk(os.environ.get("CLAUDE_PROJECT_DIR"))
    try:
        if found and found[0] == "state":
            out = card(found[1])
            block = notes(found[1])  # before the resume card: its `next` may raise the stamp
            if block:
                out = f"{out}\n{block}"
            if source == "compact":
                out = fit(out, resume_card(found[1], raw))
            sys.stdout.write(out)
        elif found:
            sys.stdout.write(OLD_LINE.format(where=found[1]) + "\n")
        else:
            set_up = bool(data_dir) and (Path(data_dir) / "install.json").is_file()
            sys.stdout.write(OUTSIDE_LINE.format(setup="" if set_up else "; `/sikstack:setup` registers this machine once") + "\n")
    except Exception:  # noqa: BLE001 - the hook never fails
        pass
    if skew:
        sys.stdout.write("\n" + skew + "\n")
    if source != "compact":  # once per session: a compaction is the same session
        notice = move_notice()
        if notice:
            sys.stdout.write("\n" + notice)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
