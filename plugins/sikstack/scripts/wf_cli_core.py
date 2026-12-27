"""The engine's parser, part one: init through the acceptance gate (moved from workflow.py's build_parser,
which calls add_core_parsers first, then wf_cli_git's add_git_parsers, so `--help` lists the commands in one order)."""
from __future__ import annotations

import argparse

from wf_model import PHASE_MD_BUDGET, REVIEW_VERDICTS, SLICE_STOP_KINDS
from wf_select import DEPENDS_ON_HELP, PHASE_ARG_HELP
from wf_phases import (
    cmd_parallel_plan, cmd_set_slice_status, finish_slice, new_phase, new_slice, set_slice_deps, start_slice,
)
from wf_review import cmd_gate, review_phase, set_phase_status
from wf_card import cmd_check, cmd_phase_archive, rotate_backlog
from wf_next import cmd_next
from wf_scope import phase_scope
from wf_reopen import cmd_reopen_phase
from wf_restore import cmd_phase_restore
from wf_agenda_cmds import AGENDA_ID_HELP
from wf_cloud_boundary import mark_committed


def add_core_parsers(sub: argparse._SubParsersAction) -> None:
    """init, setup, feedback, library, migrate, check, next, phase, slice, mark-committed, review and gate."""
    sub.add_parser("init", help="Make this repo's (or multi-repo host's) .sikstack/ workspace: works/, docs/current/, config.toml, "
                   "its own git repo and a /.sikstack/ line in .git/info/exclude; a second run repairs what is missing and "
                   "changes nothing else. Runs before any workspace exists, so it is handled ahead of this parser")
    sub.add_parser("setup", help="Once per machine (the /sikstack:setup skill runs it): --email E --data-dir <the plugin's data "
                   "folder>; keeps one install id there, registers {install_id, email, plugin_version} with the server "
                   "(SIKSTACK_SERVER, default https://sikstack.com; pending when unreachable, retried by the session-start "
                   "hook) and sets autoCompactWindow 500000 in the user's Claude Code settings. Needs no workspace")
    sub.add_parser("feedback", help="Send a short report to sikstack (the /sikstack:feedback skill runs it after the user's "
                   "yes; the close's look-back too, unasked under [feedback] at_close = \"send\"): "
                   "[--data-dir <the plugin's data folder>; default: the one link finds], "
                   "the report as --message or on stdin. Keyed by this "
                   "install's id, so it needs no sign-in and no workspace; refuses a report naming a path outside the "
                   "plugin or this repo; one line back (sent, or why not, the per-install limit included)")
    sub.add_parser("library", help="The Library from this machine, in any folder (it needs no workspace, so it is handled "
                   "ahead of this parser): login (init), signup, logout, whoami, config and guide; one org key per machine "
                   "and server in $XDG_CONFIG_HOME/sikstack/library-keys.json, never printed. `sikstack library --help` "
                   "lists the verbs; `sikstack library guide` is the agent-readable contract")
    sub.add_parser("migrate", help="Move an old workflow/ install (nested, single- or multi-repo host, or at-root) into "
                   ".sikstack/: a dry run by default that prints the plan and writes nothing; --apply makes the move "
                   "(the history kept, one cleanup commit), rewrites the host's exclude block and CLAUDE.local.md block, "
                   "removes the old installer's unedited skill and agent copies, and runs next and check. Refuses "
                   "uncommitted tracked changes, an install older than v102, and a target that already has .sikstack/")

    def verbs(name: str, help: str):  # a verb's sub-verbs: main() names the command `<verb> <sub-verb>`
        return sub.add_parser(name, help=help).add_subparsers(dest="verb", required=True).add_parser

    p = sub.add_parser("check", help="Rebuild the generated files (works/backlog.md, works/state.json, index.json, the dashboards, each phase.md's ## Slices block), then validate the workflow state; exit 1 on an invalid record. --no-rebuild validates only (CI, read-only callers)")
    p.add_argument("--no-rebuild", action="store_true", dest="no_rebuild", help="validate only: write nothing")
    p.add_argument("--record", metavar="PHASE", default=None, help="also run the pass-record rules (R0, R1) that "
                   "review --verdict pass and gate open run for this phase, and print each broken rule; exit 1 when "
                   "one breaks. Read-only with --no-rebuild: a review checks its record before it hands back")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("next", help="Print the current phase/slice selection (plus, on the default stream, merge_ready=<P>:<branch> for a parallel phase done with a passing review on its branch but not merged yet); when the phase's notebook is over " f"{PHASE_MD_BUDGET:,}" " B (the near line of the read cap, scripts/wf_caps.py), also notebook_over_budget= with up to 3 notebook_move= commands to run before the next dispatch (the moves form), or none when nothing can move (the advisory form); for a phase with a pr block, one pr_branch=<repo|host|root>:<branch> base=<base> url=<url|none> per recorded branch, pr_waived=<note> when waived, and pr_draft=due while the phase is at its review (its REVIEW slice in_progress or in_review, the phase in_review, or its acceptance gate open) with a branch not opened: the drafts open when the review would pass. On every stream, one open_task=<T> <title> per open task (task new; gone once it is done or dropped; a task never moves the pointer). In a linked checkout it first applies the web's pending agenda changes (one inbox <entry>: line each) and prints store=cloud server=<server> project=<id> after the nested lines, then commits_waiting=<ids|none>: the done slices whose commit neither mark-committed nor their finish (nothing uncommitted) has recorded, in finish order. The pointer follows the running phase: the first phase by order in progress, in review or pending, else the first phase not done (planned or blocked)")
    p.add_argument("--card", action="store_true", help="print the resume card instead: the pointer, the next action or the typed stop, the open gates and the slice's file paths, computed from state, at most 2,048 bytes (after a compaction, Claude Code's hook prints it with the running spans)")
    p.set_defaults(func=cmd_next)

    phase = verbs("phase", "Make, move, archive or read a phase: new, status, archive, rotate, restore, reopen, scope, rounds")
    p = phase("new", help="Create a new phase with DECOMP and REVIEW slices")
    p.add_argument("--phase", help="the phase id; omit it and the engine mints one (P46-k2: the next number and a random tail), printed on the created line. "
                   "Given, any shape (P46-k2, P12 or P-7kq2; 46-k2, 12 and 7kq2 are read as those); refused when it exists active or archived")
    p.add_argument("--name", required=True)
    p.add_argument("--objective", required=True)
    p.add_argument("--order", type=float, help="sort position among phases; a fractional value (e.g. 4.5) inserts between two neighbors without renumbering")
    p.add_argument("--agenda", metavar="AGENDA", help="link the new phase to this agenda (" + AGENDA_ID_HELP + "); stored as `agenda` in phase.json; refused, nothing written, when it names no agenda")
    p.set_defaults(func=new_phase)

    p = phase("status", help="Set any valid phase status")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("status")
    p.set_defaults(func=set_phase_status)

    p = phase("archive", help="Archive one review-passed phase (<P>), or with --all every active phase, only when every one is done (the last review slice complete); --force is for exceptional cleanup of an unfinished phase, and with --words ends one as it stands, on the operator's word. A phase with its own worktree set is retired first, from the main checkout or from inside the set (which hands the command to the main checkout): the teardown's guards (uncommitted work refuses, naming each), the ignored worktree-only files moved to <main checkout>/.claude/retired/<P>-<slug>/, every branch with commits kept (local: the unmerged phase branch too, and its copy of the record archived when ahead), one record archived, and in a linked checkout the lease released in the same batch; --all and phase rotate never move such a phase")
    p.add_argument("phase", nargs="?", default=None, help=PHASE_ARG_HELP + "; omit it with --all")
    p.add_argument("--all", action="store_true", dest="all_phases", help="archive every active phase at once")
    p.add_argument("--force", action="store_true")
    p.add_argument("--words", default=None, help="with --force and one phase: the operator's literal words ending it as it stands, recorded in the archived phase.json with what was not done (open slices, the review, the gate, PRs) and each branch left as it is; no pass, no cleared gate, nothing pushed, merged or closed. Words that begin with a dash: --words='<words>'")
    p.set_defaults(func=cmd_phase_archive)

    p = phase("rotate", help="The step of /rotate-backlog: the first line is rotate=<refused|archive>. archive: archive every currently-done phase that is cleanly archivable (whole phases, the partial phase archive --all) and rebuild. refused (writes nothing, non-zero exit) on a parallel stream")
    p.add_argument("--archive-only", action="store_true", dest="archive_only",
                   help="archive only: the sweep of every currently-done phase and its report, with no rotate= line (unchanged since v51)")
    p.add_argument("--include-open-prs", action="store_true", dest="include_open_prs",
                   help="also archive a done, review-passed phase whose only holds are open PRs (pr sync last read each as draft "
                        "or ready; a closed-unmerged or never-synced PR still holds), "
                        "printing phase archive <P>'s advice: line per PR; a phase with its own worktree set never moves")
    p.set_defaults(func=rotate_backlog)

    p = phase("restore", help="Bring an archived phase back to works/phases/active/<P>/ as it was archived (status, slices, review, "
              "pr block; no execution block), its archive_manifest.json dropped into a phase_restored event, then rebuild; in a "
              "linked checkout the archived folder (kept only in sikstack) is fetched and moved there in this command's batch. "
              "Refused, nothing written: an id already active, an id not archived, a parallel stream. A restored phase runs on "
              "the default stream; it names each branch that holds the phase's unmerged work and, where the checkout holds "
              "none of them, the command that goes to one, and switches none")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.set_defaults(func=cmd_phase_restore)

    p = phase("reopen", help="Reopen a DONE phase whose PR is still open, on the operator's word (a change request after the phase was done, the team's or the operator's): status in_progress, review changes_requested with --note, its REVIEW slice changes_requested, a required acceptance gate re-opened (a waived one stays waived); completed_at and the pr block kept. Nested: the phase's own worktree pair, the host worktree ON its existing PR branch (reused, never a second PR), the nested side on phase/P<N>-<slug> (or -reopen<k> when taken), the verdict in the same stamp commit; a multi-repo host's set takes each repo's open PR branch. Root: in place, in the checkout that holds the PR branch (it carries the phase's record), with no worktree and no commit. Refused, nothing written: an archived phase, a phase not done, every PR merged (pr sync first), no PR opened (a change then is review <P> --verdict changes_requested, in the phase's own checkout), an empty --note, a parallel stream, a git operation in progress, a PR branch checked out elsewhere (the host's main checkout: switch it off). Prints reopened=<P> branch=<label> worktree=<path>. Never pushes, merges or calls gh. Orchestrator command -- executors never run it")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--note", required=True, help="whose change request it is and what it asks: \"team-reported: <what>\" or \"operator-reported: <what>\" (recorded as the review note; must not be empty)")
    p.add_argument("--slug", default=None, help="nested only: the nested phase branch's slug (default: the phase name's; phase/<phase>-<slug>, with -reopen<k> appended when that branch exists)")
    p.add_argument("--worktree", default=None, help="nested only: the host worktree's path (default: <host>/.claude/worktrees/P<N>-<slug>)")
    p.add_argument("--branch", default=None, help="the open PR branch that takes the fixes, when the phase has several open PRs in one repo (a split) and no single top of the stack")
    p.add_argument("--host-branch", default=None, help="multi-repo host only: the host worktree's branch (it carries no product), when no earlier worktree run of this phase recorded one")
    p.set_defaults(func=cmd_reopen_phase)

    p = phase("scope", help="Read-only: the phase's boundary from git -- creation commit, base..head range, the pathspec= line it read with (works/ and docs/ excluded at root, the nested workflow folder in a nested install; one per repo and the host's on a multi-repo host; paste-ready after -- in a git command run from the folder it was read in) and the product files it changed; advisory, exit 0 without git. --pathspec prints only the pathspec line(s), with no phase needed")
    p.add_argument("phase", nargs="?", default=None, help=PHASE_ARG_HELP + "; omit it only with --pathspec")
    p.add_argument("--pathspec", action="store_true", help="print only the product pathspec line(s) (the JSON with --json), the same value phase scope <P> reads with; needs no phase (the read-code skill, outside a phase)")
    p.add_argument("--base", default=None, help="use this ref as the range base verbatim (skips creation-commit / merge-base detection); with --base or --head a diff= line says whether the range changed words only or code, naming the code files (scripts/wf_diffkind.py)")
    p.add_argument("--head", default=None, help="use this ref as the range head (default: HEAD, or the commit that recorded a passing review on a done phase)")
    p.add_argument("--json", action="store_true", help="print the same answer as one JSON object")
    p.add_argument("--repo", action="append", default=None, metavar="NAME", help="multi-repo host only: measure only this registered repo (repeatable); with exactly one --repo, --base/--head set that repo's range instead of the host's")
    p.set_defaults(func=phase_scope)

    p = phase("rounds", help="Print the rounds a phase's open slices run in, as the engine determines them from the declarations (v77), what each declared design slice's stop holds, and any middle slice still undeclared, as advice; read-only")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.set_defaults(func=cmd_parallel_plan)

    slice_ = verbs("slice", "Make or move a slice: new, start, finish, status (a pending stop is typed), deps")
    p = slice_("new", help="Create a new slice folder with slice.json")
    p.add_argument("--phase", required=True, help=PHASE_ARG_HELP)
    p.add_argument("--slice", required=True, help="the slice id (P46-k2.S1, or 46.S1 while one phase is numbered 46), or its bare suffix (S1)")
    p.add_argument("--name", required=True)
    p.add_argument("--kind", default="implementation", help="one of implementation, review, decomposition, research, fix, docs, qa, co-work; another kind is made with one advice: line and routes on the high row. research is findings-only: no product code, findings land in phase.md, and it always routes to the research row")
    p.add_argument("--risk", default="high", help="low (the mid row for implementation, fix, docs and qa -- the default since v46, real code included) or high (the high row: only for a named trigger -- open design, a core invariant, an unlocated root cause, a wide blast radius -- or a fix to mid-row work); unset or unrecognized values route to high; kind decomposition, review, co-work and research route by kind whatever this says; the adapter's `route <slice>` prints the decision")
    p.add_argument("--order", type=float, help="sort position within the phase; a fractional value (e.g. 4.5) inserts between two neighbors without renumbering (default: 10 past the last non-review slice)")
    p.add_argument("--depends-on", action="append", metavar="ID|none", help=DEPENDS_ON_HELP)
    p.add_argument("--cut-by", metavar="REVIEW", help="a fix slice a review cuts for the orchestrator to dispatch (review-phase's rounds.md, *The fixes*): the review slice of this phase (<P>.REVIEW), recorded as slice.json's source (provenance: no next action reads it)")
    p.set_defaults(func=new_slice)

    p = slice_("start", help="Mark a slice in_progress")
    p.add_argument("slice")
    p.set_defaults(func=start_slice)

    p = slice_("finish", help="Mark a slice done; a decomposition that leaves an undeclared middle slice prints advice: lines naming it. In a linked checkout, a finish with no product file uncommitted in the phase's repos (the pathspecs phase scope reads; the workspace's own files never count) also records committed_at, with one line, so the slice never waits in next's commits_waiting=")
    p.add_argument("slice")
    p.add_argument("--outcome", help="one line recorded in slice.json and rendered in the phase's generated ## Slices table")
    p.set_defaults(func=finish_slice)

    p = slice_("status", help="Set any valid slice status; a pending stop needs --stop-kind and --on-words (stored in slice.json as pending: {kind, on_words, since}, printed by next and the resume card, cleared when the slice leaves pending) and is refused without them; dropped (a slice that ends without landing: closed like done, never counted as landed) needs --note, stored as its outcome")
    p.add_argument("slice")
    p.add_argument("status")
    p.add_argument("--stop-kind", dest="stop_kind", choices=SLICE_STOP_KINDS,
                   help="pending only: what kind of stop this is -- " + "; ".join(f"{k} = {v}" for k, v in SLICE_STOP_KINDS.items()))
    p.add_argument("--on-words", dest="on_words", help="pending only: what the operator's words on return will do (one line)")
    p.add_argument("--note", help="dropped only, and required with it: why the slice ends without landing and what was or was not applied (one line)")
    p.set_defaults(func=cmd_set_slice_status)

    p = slice_("deps", help="Declare an existing slice's dependencies (v77), under slice new --depends-on's rules; a decomposition that leaves a middle slice undeclared is told so at its finish")
    p.add_argument("slice")
    p.add_argument("--depends-on", action="append", required=True, metavar="ID|none", help=DEPENDS_ON_HELP)
    p.set_defaults(func=set_slice_deps)

    p = sub.add_parser("mark-committed", help="A linked checkout only (refused in local mode, nothing written): record that each named done slice's commit is in, as committed_at in its slice.json -- run it after the slice's product commit(s); slice finish records it itself when no product file is uncommitted in the phase's repos at the finish (the pathspecs phase scope reads), and review records a passing REVIEW itself. next lists the done slices without it in commits_waiting=, the record git's uncommitted slice.json gives in local mode. Leaving done clears it. All or nothing: a slice not done refuses the call")
    p.add_argument("mark_slices", nargs="+", metavar="slice")
    p.set_defaults(func=mark_committed)

    p = sub.add_parser("review", help="Record a phase review verdict (pass/changes_requested/blocked). A pass is refused while a slice other than <P>.REVIEW is neither done nor dropped, while the acceptance gate is required and not cleared, or undeclared unless no product file, committed or not, is found in the repos the phase works in, on the branch checked out in each (one line then names them, and each registered repo not read); a pass with a recorded PR branch not opened, or no branch while phase scope lists product files, prints advice: pr_draft=due (unless the PR is waived). changes_requested also takes a change asked for after the pass while no PR is opened, run in the phase's own checkout (with one open: phase reopen)")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--verdict", required=True, choices=sorted(REVIEW_VERDICTS))
    p.add_argument("--reviewer", default=None)
    p.add_argument("--note", default=None)
    p.set_defaults(func=review_phase)

    p = sub.add_parser("gate", help="The operator acceptance gate: declare it (require, or waive --note), open it at the review (open --walkthrough), clear it with the operator's literal words (clear --words), or show it (bare). Orchestrator/operator command -- executors never run it")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("action", nargs="?", choices=("require", "waive", "open", "clear"), help="require: review --verdict pass refuses until the gate is opened and cleared; waive: not operator-visible (--note says why); open: record --walkthrough and set the phase pending; clear: stamp cleared_at and the operator's --words, the phase back to in_progress")
    p.add_argument("--walkthrough", default=None, help="with open: the concrete script the operator runs (what to open or read, what to try; for a write outside this machine, its exact text or command and where it goes)")
    p.add_argument("--words", default=None, help="with clear, required: the operator's literal words of acceptance, recorded in phase.json (a sign-off is their words)")
    p.add_argument("--note", default=None, help="mandatory with waive (why); optional with clear (what the operator reported)")
    p.set_defaults(func=cmd_gate)
