#!/usr/bin/env python3
"""The sikstack engine: `sikstack <command> ...` (the plugin's bin/ runs this file). This file is the entry: the parser
and the dispatch (the parser's commands are wf_cli_core.py's and wf_cli_git.py's, then each named part's own).
`init` runs first, before the state is looked for (wf_init.py, which imports nothing below).

The engine is flat modules beside this file, each importing only the ones listed above it:
- wf_store.py: where the state is (the finder), and above it the store's parts: wf_model, wf_stamp, wf_ids,
  wf_gitio, wf_select, wf_notebook, wf_streams, wf_section, wf_validate, wf_phases, wf_review, wf_card, wf_next
  (paths, ids, events, phases, slices, the notebook, next, review, the acceptance gate, check and archive);
- wf_cold.py: the reads of what a linked checkout keeps only in sikstack (through .sikstack/cache/), and `cold`;
- wf_release.py: where a repo releases and how a version clash with a PR's base settles (it imports none of these);
- wf_git.py and its siblings (wf_repo_base lowest, ..., wf_close): pull requests, the parallel worktrees, the repo
  registry and phase scope;
- wf_design.py (design-sign), wf_agenda.py and its siblings (the agenda, its items and agenda-fold), wf_feedback.py
  (agenda-feedback: the linked project's feedback onto the agenda), wf_task.py (task: standalone work, one file per
  task), wf_find.py (find: past work as record cards), wf_cloud.py and its siblings (cloud mode): the named parts,
  each its own file; wf_mirror.py (mirror: a local, unlinked copy of every record) sits above cloud mode.
- wf_net.py: the transport (the stall-bounded wire) and the connect page's device sign-in, which need no workspace:
  wf_cloud imports them back, and wf_library.py (`library`, run before the finder like `setup`) rides them.
The store's modules import none of the others: they call them through their SEAMS, bound at the end of this file. The Claude
Code side (executor routes, the meter, the compaction hook) is not here: it is the adapter folder,
adapters/claude_code/ (`sikstack-adapter`), which imports this file and calls run(); nothing here imports it."""
from __future__ import annotations

import argparse
import os
import sys
import traceback
from pathlib import Path

# Never leave scripts/__pycache__/ beside the engine: a Python with no pycache_prefix writes one there on the first
# import of the modules below (an install's git status, a plugin's folder), so with none it writes no bytecode. With a
# prefix (PYTHONPYCACHEPREFIX, -X pycache_prefix, or the platform's own) bytecode goes only under it, and each later
# start reads it back (about half a start). -B and PYTHONDONTWRITEBYTECODE still mean none. Set before the imports;
# the adapter and the session-start hook set it with this same expression.
sys.dont_write_bytecode = sys.dont_write_bytecode or getattr(sys, "pycache_prefix", None) is None
_HERE = str(Path(__file__).resolve().parent)
if sys.path[:1] != [_HERE]:
    sys.path.insert(0, _HERE)  # the modules sit beside this file, however it was started (a path, runpy, importlib)
if __name__ == "__main__":  # a harness's bundle runs the machine's shared engine when that one is later (wf_shared.py)
    import wf_shared  # noqa: E402 -- stdlib only, never the finder
    wf_shared.follow_shared(__file__)
    if sys.argv[1:] == ["--version"]:  # in any folder, before the finder: the engine that runs here
        print(f"sikstack {wf_shared.version_of() or 'unknown'}")
        raise SystemExit(0)

# The friction offer: a refused or failed command (exit 1 or 2: a refusal, a usage error, a crash) ends with this one
# line on stderr, so the session can relay it (the contract and sik-mode say: once, and send only on a yes). Never on
# a success, an advice or status exit (0, link's 3, library's LIBRARY_QUIET), a dry run, a check's verdict (pr check,
# library check),
# `feedback` itself, the finder's no-workspace and old-install lines (it exits while importing, before any command),
# or a run under OFFER_ENV: each run sets it, so an engine run inside another (migrate's next and check, init's check)
# stays silent, and the plugin's hooks set it too. The line carries nothing: the report it invites is drafted by
# /sikstack:feedback, shown, and sent only on the user's yes.
OFFER_ENV = "SIKSTACK_NO_OFFER"
OFFER_LINE = "If this looks like sikstack's fault, `/sikstack:feedback` drafts a short report and sends it only on a yes."
OFFER_EXITS = (1, 2)
NO_OFFER_COMMANDS = ("feedback", "pr check")
# `library`'s verdict and status exits, by the exit path: a verb's returned code ("return"), or the one line it exits
# with ("line": a SystemExit with text); never a crash, nor argparse's usage error (a SystemExit with a number). `check`:
# every exit it chooses (1: it would be refused, 2: no verdict). `config`: its returned 1 (no key). `whoami`, and a
# sign-in's: no key, a key the server refuses (401/403), a code declined on the connect page or expired. Any other
# library line (the server not there, a redirect, a 5xx, an unreadable key file) still offers.
_KEY_STATUS = ("no Library key for ", ") does not work (HTTP 401", ") does not work (HTTP 403")
_SIGN_IN_STATUS = ("the code was declined on the connect page", " no longer works: run ", " expired: run ",
                   "sikstack refused this key (HTTP 401", "sikstack refused this key (HTTP 403")
LIBRARY_QUIET = {
    "check": ("return", "line"),
    "config": ("return",),
    "whoami": _KEY_STATUS,
    "login": _SIGN_IN_STATUS, "init": _SIGN_IN_STATUS, "signup": _SIGN_IN_STATUS,
}


def _quiet_library(verb: str, how: str, line: str) -> bool:
    quiet = LIBRARY_QUIET.get(verb, ())
    return how in quiet or (how == "line" and any(s in line for s in quiet))


def _offers(tokens: list, how: str = "return", line: str = "") -> bool:
    words = [t for t in tokens if not t.startswith("-")]
    cmd = " ".join(words[:2]) if words[:1] in (["pr"], ["library"]) else (words[0] if words else "")
    if cmd in NO_OFFER_COMMANDS or "--dry-run" in tokens:
        return False
    if cmd.startswith("library ") and _quiet_library(cmd[len("library "):], how, line):
        return False
    return not (cmd == "migrate" and "--apply" not in tokens)  # migrate is a dry run without --apply


def _flush(stream) -> None:
    try:
        stream.flush()
    except (OSError, ValueError):  # a closed or broken pipe: nothing more reaches it anyway
        pass


# A closed stdout (the reader of a pipe went away: `sikstack agenda | head -1`): no traceback and no offer, the exit
# the shell gives a process SIGPIPE ended (128 + 13), never the interpreter's 120. Python's documented pattern
# (https://docs.python.org/3/library/signal.html#note-on-sigpipe): stdout goes to devnull, so the interpreter's own
# flush at exit, which would raise again, has nowhere to fail.
CLOSED_PIPE_EXIT = 141


def stdout_closed() -> bool:
    """True when a flush of stdout raises BrokenPipeError: its reader is gone and bytes are still buffered (a command
    that ended before the buffer filled). Any other stdout fault is not this."""
    try:
        sys.stdout.flush()
    except BrokenPipeError:
        return True
    except (OSError, ValueError):
        return False
    return False


def _stdout_to_devnull() -> None:
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
    except (OSError, ValueError, AttributeError):  # a stdout with no descriptor (a test's): nothing reaches it anyway
        pass


def _engine_refused() -> bool:
    """True when the engine stamp refused this run (an older engine than the workspace): by design, so no offer."""
    state = getattr(sys.modules.get("wf_stamp"), "_ENGINE", None)
    return bool(state and state.get("refused"))


def with_offer(entry, tokens: list) -> int:
    """Run `entry()` (a command's whole run) and return its exit code, ending a refusal or an error with OFFER_LINE once."""
    nested = bool(os.environ.get(OFFER_ENV))
    os.environ[OFFER_ENV] = "1"
    how, line = "return", ""  # how the command ended: returned, exited with a line, exited with a number, crashed
    try:
        code = entry()
        sys.stdout.flush()  # the command's last output: a closed pipe shows here, inside this try, not at the exit
    except BrokenPipeError:  # stdout's: the transport turns a socket's into its one line, subprocess swallows a child's
        code, how = CLOSED_PIPE_EXIT, "pipe"
    except SystemExit as exc:
        code, how = exc.code, "number"
        if code is not None and not isinstance(code, int):
            _flush(sys.stdout)  # as Python itself does: what the command printed comes first, then its exit line
            print(code, file=sys.stderr)
            how, line, code = "line", str(code), 1
    except KeyboardInterrupt:
        raise
    except BaseException:  # noqa: BLE001 - an engine crash: its traceback, then the offer
        _flush(sys.stdout)
        traceback.print_exc()
        code, how = 1, "crash"
    code = 0 if code is None else code
    if how == "pipe" or stdout_closed():  # the reader went away (`| head -1`, `| true`): end quietly
        _stdout_to_devnull()
        code = CLOSED_PIPE_EXIT if code == 0 else code
    if code in OFFER_EXITS and not nested and _offers(tokens, how, line) and not _engine_refused():
        _flush(sys.stdout)
        print(OFFER_LINE, file=sys.stderr)
    return code


# The retired commands, a verb or a verb and its sub-verb: each refuses in one line naming what to do instead, exit 1,
# in any folder (before the finder) and with no friction offer (the refusal is the design, not a fault).
_DEFERRED = "(deferred jobs are agenda items now, since 0.3.0): "
RETIRED_VERBS = {
    "defer-job": _DEFERRED + "fix it now, drop it with a reason, or (the exception) an item on its agenda that says what would make "
                 "it actionable: sikstack agenda-item add <agenda> --kind issue --author agent:<name> --source slice:<P.S> "
                 "--body \"...\" (a new agenda only when none is closely related: agenda-add --author agent:<name>, which "
                 "waits as Proposed)",
    "deferred": _DEFERRED + "list the agenda: sikstack agenda (an older install's jobs arrive under Proposed after sikstack agenda-fold)",
    "promote-deferred": _DEFERRED + "start the work from its agenda: /create-phase <agenda> (sikstack phase new --agenda <agenda>)",
    "drop-deferred": _DEFERRED + "drop the agenda: sikstack agenda-drop <agenda> --reason \"...\"",
    "pr carve": "(a branch per component is planned, not cut by the engine): cut each branch with git and record it: "
                "sikstack pr branch <P> --name <branch> [--base <the branch it stacks on>]",
    "pr components": "(nothing reads a component record): plan one branch per PR and record each: "
                     "sikstack pr branch <P> --name <branch>",
    "pr preview": "(a draft PR replaces the private preview): when the review would pass, push the branch, open it with "
                  "gh pr create --draft and record it: sikstack pr record <P> --branch <b> --url <url>",
    "pr rules": "(nothing reads a decided rule): follow the team's own PR rules, read live from its repo; whether the "
                "PRs are a team's is sikstack pr team",
    "repo detect-rules": "(repo add detects them once): name the files: sikstack repo rules <name> --set <file>[,<file>...]",
    "repo map-anchors": "(the old installer's conversion step): read an old phase's range in a repo with "
                        "sikstack phase scope <P> --repo <name> --base <sha>",
}
_retired = next((v for v in (" ".join(sys.argv[1:3]), " ".join(sys.argv[1:2])) if v in RETIRED_VERBS), None)
if __name__ == "__main__" and _retired:
    print(f"sikstack {_retired} is retired {RETIRED_VERBS[_retired]}", file=sys.stderr)
    raise SystemExit(1)
# design-feedback pulled the notes reviewers left on a build. Builds take none now, and an older plugin's skill still runs
# it at every design stop: one line, exit 0, nothing read or sent. From 2027-04-15 (90 days on) it may refuse instead.
if __name__ == "__main__" and sys.argv[1:2] == ["design-feedback"]:
    print("design-feedback: design builds take no reviewer notes any more, so there is nothing to pull and nothing is waiting")
    raise SystemExit(0)
# The commands agents guess: an exact argv prefix (verb, then sub-verb) that runs as the real command, or one line naming
# it (exit 2, in place of argparse's bare `invalid choice`). Only the tokens are compared; nothing in argv is run or read.
GUESSED_ALIASES = {("worktree", "list"): ["worktree", "status"], ("agenda-list",): ["agenda"], ("agenda", "list"): ["agenda"]}
GUESSED_POINTERS = {
    ("phase", "list"): lambda rest: "list the phases in works/backlog.md (rebuilt by sikstack check), or find one: sikstack find <word>",
    ("phase", "show"): lambda rest: f"read a phase with sikstack find {rest[0] if rest else '<P>'} (its card and status) "
                                    f"or sikstack section {rest[0] if rest else '<P>'} (its notebook)",
    ("route",): lambda rest: f"route is the adapter's: sikstack-adapter route {rest[0] if rest else '<slice>'}",
}


def guessed(argv: list):
    """`(argv, None)` with a guessed alias rewritten to its command, or `(argv, line)` for a guessed pointer."""
    for prefix, real in GUESSED_ALIASES.items():
        if tuple(argv[:len(prefix)]) == prefix:
            return real + argv[len(prefix):], None
    for prefix, line in GUESSED_POINTERS.items():
        if tuple(argv[:len(prefix)]) == prefix:
            return argv, f"sikstack {' '.join(prefix)}: no such command; {line(argv[len(prefix):])}"
    if argv[:2] == ["phase", "status"] and len(argv) == 3 and not argv[2].startswith("-"):  # a read, guessed as a write
        return argv, (f"sikstack phase status {argv[2]}: phase status sets a status (phase status {argv[2]} <status>); "
                      f"read it with sikstack find {argv[2]}")
    return argv, None


if __name__ == "__main__":
    sys.argv[1:], _guess_line = guessed(sys.argv[1:])
    if _guess_line:
        print(_guess_line, file=sys.stderr)
        raise SystemExit(2)
if __name__ == "__main__" and sys.argv[1:2] == ["init"]:  # before the finder: there is no workspace yet
    import wf_init  # noqa: E402
    raise SystemExit(with_offer(lambda: wf_init.init_main(sys.argv[2:]), sys.argv[1:]))
if __name__ == "__main__" and sys.argv[1:2] == ["setup"]:  # per machine: needs no workspace
    import wf_setup  # noqa: E402
    raise SystemExit(with_offer(lambda: wf_setup.setup_main(sys.argv[2:]), sys.argv[1:]))
if __name__ == "__main__" and sys.argv[1:2] == ["feedback"]:  # per machine: the install id, no workspace
    import wf_setup  # noqa: E402
    raise SystemExit(wf_setup.feedback_main(sys.argv[2:]))
if __name__ == "__main__" and sys.argv[1:2] == ["library"]:  # per machine: the Library key, in any folder
    import wf_library  # noqa: E402 -- imports wf_setup and wf_net only: never the finder
    raise SystemExit(with_offer(lambda: wf_library.library_main(sys.argv[2:]), sys.argv[1:]))
if __name__ == "__main__" and sys.argv[1:2] == ["migrate"]:  # reads an old workflow/ install, which the finder refuses
    import wf_migrate  # noqa: E402
    raise SystemExit(with_offer(lambda: wf_migrate.migrate_main(sys.argv[2:]), sys.argv[1:]))

import wf_store  # noqa: E402 -- first: it finds the workspace, or exits 2 with one line
import wf_model  # noqa: E402
import wf_stamp  # noqa: E402
import wf_ids  # noqa: E402
import wf_gitio  # noqa: E402
import wf_select  # noqa: E402
import wf_notebook  # noqa: E402
import wf_streams  # noqa: E402
import wf_section  # noqa: E402
import wf_validate  # noqa: E402
import wf_phases  # noqa: E402
import wf_review  # noqa: E402
import wf_card  # noqa: E402
import wf_next  # noqa: E402
import wf_cold  # noqa: E402
import wf_repo_base  # noqa: E402
import wf_repos  # noqa: E402
import wf_scope  # noqa: E402
import wf_pr  # noqa: E402
import wf_pr_rules  # noqa: E402
import wf_pr_sync  # noqa: E402
import wf_pr_record  # noqa: E402
import wf_pr_check  # noqa: E402
import wf_merge  # noqa: E402
import wf_teardown  # noqa: E402
import wf_worktree_nested  # noqa: E402
import wf_git  # noqa: E402
import wf_reopen  # noqa: E402
import wf_retire  # noqa: E402
import wf_restore  # noqa: E402
import wf_close  # noqa: E402
import wf_design  # noqa: E402
import wf_design_feedback  # noqa: E402
import wf_agenda  # noqa: E402
import wf_agenda_links  # noqa: E402
import wf_agenda_cmds  # noqa: E402
import wf_agenda_items  # noqa: E402
import wf_agenda_parsers  # noqa: E402
import wf_feedback  # noqa: E402
import wf_task  # noqa: E402
import wf_find  # noqa: E402
import wf_cloud  # noqa: E402
import wf_cloud_lease  # noqa: E402
import wf_cloud_inbox  # noqa: E402
import wf_cloud_push  # noqa: E402
import wf_cloud_session  # noqa: E402
import wf_cloud_checkout  # noqa: E402
import wf_cloud_boundary  # noqa: E402
import wf_cloud_link  # noqa: E402
import wf_cloud_unlink  # noqa: E402
import wf_cloud_sync  # noqa: E402
import wf_mirror  # noqa: E402
import wf_cli_core  # noqa: E402
import wf_cli_git  # noqa: E402
from wf_store import (  # noqa: E402
    NESTED, NESTED_MARKER, NESTED_PROBLEMS, ROOT, shown, WORKFLOW_CMD,
)
from wf_stamp import (  # noqa: E402
    engine_raised_notes, engine_verdict, engine_warn,
)
from wf_select import (  # noqa: E402
    normalize_id_args,
)
from wf_card import (  # noqa: E402
    ONE_LINE_USAGE_COMMANDS,
)
from wf_agenda_parsers import (  # noqa: E402
    add_agenda_parsers,
)
from wf_cold import (  # noqa: E402
    add_cold_parsers,
)
from wf_design import (  # noqa: E402
    design_api_only, design_publish, resolve_design_slice,
)
from wf_design_feedback import (  # noqa: E402
    add_design_parsers,
)
from wf_feedback import (  # noqa: E402
    FEEDBACK_API_COMMANDS, add_feedback_parsers,
)
from wf_task import (  # noqa: E402
    add_task_parsers,
)
from wf_find import (  # noqa: E402
    add_find_parsers,
)
from wf_cloud import (  # noqa: E402
    cloud_linked,
)
from wf_cloud_boundary import (  # noqa: E402
    CLOUD_OWN, cloud_refusal, cloud_run,
)
from wf_cloud_sync import (  # noqa: E402
    add_cloud_parsers,
)
from wf_mirror import (  # noqa: E402
    add_mirror_parsers,
)
from wf_retire import retire_handoff  # noqa: E402
from wf_cli_core import add_core_parsers  # noqa: E402
from wf_cli_git import add_git_parsers  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    """Every command's parser. main() parses its argv with it; the agenda inbox applier (cloud mode) parses each
    entry's command with a fresh one, in-process, without main()'s boundary."""
    parser = argparse.ArgumentParser(prog="sikstack", description="Manage a repo's sikstack workflow state (.sikstack/).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    add_core_parsers(sub)  # init, setup, feedback, library, migrate, check, next, phase, slice, mark-committed, review, gate
    add_git_parsers(sub)  # close, worktree, repo, pr, section

    add_design_parsers(sub)  # design-sign, design-publish, design-builds, design-delete, design-link

    add_agenda_parsers(sub)  # agenda, agenda-*

    add_feedback_parsers(sub)  # agenda-feedback list | file | dismiss

    add_task_parsers(sub)  # task new | done | drop

    add_cloud_parsers(sub)  # link, sign-in, unlink, sync

    add_cold_parsers(sub)  # cold fetch | search | status | clear

    add_find_parsers(sub)  # find: past work as record cards

    add_mirror_parsers(sub)  # mirror: a local, unlinked copy of every record
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    tokens = sys.argv[1:] if argv is None else list(argv)
    one_line_cmd = tokens[0] if tokens and tokens[0] in ONE_LINE_USAGE_COMMANDS else None
    if one_line_cmd:  # leftovers (an unknown option, an extra positional) are the top parser's error: one line too
        parser.error = lambda message: parser.exit(2, f"{parser.prog} {one_line_cmd}: error: {message}\n")
    args = parser.parse_args(argv)
    if getattr(args, "verb", None):  # `phase new`, `slice status`: the name every check below reads
        args.cmd = f"{args.cmd} {args.verb}"
    return run(args, tokens)


def _warned(call, *call_args):
    """`call(*call_args)`, then the engine stamp's warning line when this process is stale and wrote nothing: after a
    return or an exit with a code (check's), never after a refusal's message. In the process that raised the stamp,
    the Migration notes follow on stderr, once, however the command ended."""
    try:
        result = call(*call_args)
    except SystemExit as stop:
        if stop.code is None or isinstance(stop.code, int):
            engine_warn()
        raise
    finally:
        engine_raised_notes()
    engine_warn()
    return result


def run(args: argparse.Namespace, tokens: list) -> int:
    """Run one parsed command (`args.cmd`, `args.func`): the boundary every command crosses, the engine's own
    and the adapter's (adapters/claude_code/adapter.py calls this, in-process). In a linked checkout the cloud
    boundary wraps it; the adapter's hook, `compact-resume`, fails open there (wf_cloud.CLOUD_FAIL_OPEN)."""
    if NESTED is not None and NESTED_PROBLEMS and args.cmd not in ("check", "compact-resume"):  # the hook fails open
        # Never fall back to at-root mode on a broken marker: refuse, and let check list it all.
        raise SystemExit(f"{shown(ROOT / NESTED_MARKER)} is malformed, so this nested install cannot run {args.cmd}: "
                         f"{'; '.join(NESTED_PROBLEMS)} -- fix the file (run: {WORKFLOW_CMD} check --no-rebuild)")
    handed = retire_handoff(args, tokens)  # P130-3g: inside a worktree set, phase archive <P> runs in the main checkout
    if handed is not None:
        return handed
    if not cloud_linked() or args.cmd in CLOUD_OWN or design_api_only(args) or args.cmd in FEEDBACK_API_COMMANDS:
        # local mode: no link, so the command runs exactly as before; link, unlink, sync and mirror each take the lock
        # themselves and never run the begin step; the design API verbs (and design-publish --revises without --slice
        # when its folder needs no cloud repo fold) and agenda-feedback list and dismiss touch no workspace truth, so
        # they need neither (bare design-publish, design-publish --slice, multi-repo relative --folder, and
        # agenda-feedback file cross). Every typed phase / agenda / slice argument becomes its
        # stored id here, once. The engine stamp's verdict is taken here, before the command (sync and an online
        # unlink take it after their pull, before anything is sent: a stamp sikstack holds is judged too).
        if args.cmd not in ("sync", "unlink"):
            engine_verdict()
        normalize_id_args(args)
        resolve_design_slice(args)
        result = _warned(args.func, args)
    else:  # cloud mode: a pull before the command, its batches after it; a merge step is answered first (nothing to merge)
        answered = cloud_refusal(args)
        if answered:
            print(answered)
            return 0
        if args.cmd == "design-publish":
            design_publish(args, prepare_only=True)  # pure CLI checks always; folder/manifest when no cloud repo fold needed
        result = _warned(cloud_run, args, tokens)  # the ids are resolved inside, against the pulled tree
    if callable(result):  # what a command leaves to run outside the boundary, its batch sent and the lock let go: base-in's fast check
        result = result()
    if isinstance(result, tuple):
        return 0
    return 0 if result is None else int(result or 0)



# The seams: each module's SEAMS names what it calls in a module above it; bound here, once every module and the
# parser exist, before any command runs.
for _module in (
        wf_store, wf_model, wf_stamp, wf_ids, wf_gitio, wf_select, wf_notebook, wf_streams, wf_section, wf_validate,
        wf_phases, wf_review, wf_card, wf_next, wf_cold, wf_repo_base, wf_repos, wf_scope, wf_pr, wf_pr_rules,
        wf_pr_sync, wf_pr_record, wf_pr_check, wf_merge, wf_teardown, wf_worktree_nested, wf_git, wf_reopen, wf_retire, wf_restore, wf_close,
        wf_design, wf_design_feedback, wf_agenda, wf_agenda_links, wf_agenda_cmds, wf_agenda_items, wf_agenda_parsers,
        wf_feedback, wf_task, wf_find, wf_cloud, wf_cloud_lease, wf_cloud_inbox, wf_cloud_push, wf_cloud_session,
        wf_cloud_checkout, wf_cloud_boundary, wf_cloud_link, wf_cloud_unlink, wf_cloud_sync, wf_mirror, wf_cli_core, wf_cli_git,
):
    for _owner, _names in getattr(_module, "SEAMS", {}).items():
        for _name in _names:
            setattr(_module, _name, globals()[_name] if _owner == "workflow" else getattr(sys.modules[_owner], _name))

if __name__ == "__main__":
    raise SystemExit(with_offer(main, sys.argv[1:]))
