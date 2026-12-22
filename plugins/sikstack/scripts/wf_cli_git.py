"""The engine's parser, part two: close, worktree, repo, pr and section (moved from workflow.py's build_parser,
which calls it after wf_cli_core's add_core_parsers); the pr verbs' parsers are wf_cli_pr's."""
from __future__ import annotations

import argparse
import re

from wf_model import PAGE_BYTES, PHASE_MD_BUDGET
from wf_select import PHASE_ARG_HELP
from wf_section import phase_section
from wf_repos import cmd_nested_convention, cmd_nested_repos
from wf_fast_check import cmd_repo_check
from wf_merge import parallel_gate, parallel_merge_finish, parallel_status
from wf_git import parallel_start
from wf_reopen import parallel_add_repo, parallel_teardown
from wf_close import cmd_close
from wf_cli_pr import add_pr_parsers


def add_git_parsers(sub: argparse._SubParsersAction) -> None:
    """close, worktree, repo, pr and section."""
    def verbs(name: str, help: str):  # a verb's sub-verbs: main() names the command `<verb> <sub-verb>`
        return sub.add_parser(name, help=help).add_subparsers(dest="verb", required=True).add_parser

    close_help = "Walk an accepted phase's close in its fixed order -- gate, reread, pass, ready, ci, land, sync, merge, teardown, check, commit (a worktree phase: commit-pass before merge, committing the pass on its branch): one step=<name> state=done|due|skipped|stop line each, then stop=<name> do=<what> or close=done (a real close=done, not --dry-run, follows one rework= line naming the phase's fix slices, or rework=none, then one feedback=on|send|off line: [feedback] at_close in config.toml, the pr skill's look-back). Reads its PRs read-only (gh pr view, gh pr checks; when a tip reads no checks, gh run list: a tip with no run on a branch whose earlier tips (else the repo's pull_request runs) had runs reads pending, a conflicting PR stops naming pr base-in, and one runless reads pending until 10 min after the latest of its committer date, updated_at as pr record read it and ready_at, naming that minute rounded up, then none: the live updatedAt is never read, and a run is waited on only once GitHub lists it; when a draft flipped Ready reads green or cancelled-only checks, gh run list --commit <tip> with createdAt and, when needed, the ReadyForReviewEvent GraphQL query confirm a run after the flip) and records what it read; runs the engine's own steps (the pass, merge-finish, teardown, check), and in the main checkout makes a worktree phase's merge itself first (dirty generated files restored from HEAD; any other dirty file stops it); never flips a PR Ready. Its land step lands a solo repo's PR whose branch moved a detected release, as pr land does: with every PR queued beside it, as one batch on main's confirmed tip, whose combined tip the last PR's run checks before main moves to it (a stop while it runs; rerun); any other PR lands by the repo's custom. Re-run it after each stop. Refused, nothing written: a required gate not cleared with the operator's words, or a waived or legacy gate's phase with no pass"
    p = sub.add_parser("close", help=close_help, description=close_help)
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--dry-run", action="store_true", dest="dry_run", help="read and print the steps; write nothing and run no engine step")
    p.set_defaults(func=cmd_close)

    worktree = verbs("worktree", "Run a phase in its own worktree set: start, add-repo, status, gate, merge-finish, teardown")
    p = worktree("start", help="Ask for a worktree: move a planned phase out of the default stream into its own -- stamp it, commit the stamp (phase folder + works/ files only; a dirty tree is fine), cut phase/P<N>-<slug> and .claude/worktrees/P<N>-<slug>")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--worktree", default=None, help="worktree path (default: <repo>/.claude/worktrees/P<N>-<slug>, which EnterWorktree can enter in the same session; elsewhere means opening a second session there)")
    p.add_argument("--slug", default=None, help="branch slug override (default: slugified phase name); branch is phase/<phase>-<slug>")
    p.add_argument("--host-branch", default=None, help="nested install only, and required there: the host repo's branch for this phase's product commits, named by the host's convention (no workspace IDs); reused when it exists and no host worktree has it checked out. In nested the pair is <host>/.claude/worktrees/P<N>-<slug> on this branch, with the nested worktree inside it (--worktree overrides the host worktree's path)")
    p.add_argument("--host-base", default=None, help="nested install only: the host ref the host branch starts from (default: origin/HEAD, else init.defaultBranch if it exists locally, else main, then master; never fetched)")
    p.add_argument("--repo", action="append", default=None, metavar="NAME=BRANCH", help="multi-repo host only, repeatable: also cut a worktree for registered repo NAME at <host worktree>/<its path> on BRANCH (required, named by that repo's convention: repo convention --repo NAME); reused when it exists and is checked out nowhere. A registered repo not named here is not in this set: inside it, phase scope skips it")
    p.add_argument("--repo-base", action="append", default=None, dest="repo_base", metavar="NAME=REF", help="multi-repo host only, repeatable: the ref repo NAME's branch starts from (default: its registry default_branch as a local branch; never fetched); NAME must also be given with --repo")
    p.set_defaults(func=parallel_start)

    p = worktree("add-repo", help="Multi-repo host only, run INSIDE a phase's worktree set: add one registered repo mid-phase -- cut its worktree at <host worktree>/<its path> on BRANCH, or with --adopt stamp the worktree of it already there -- and commit the stamp on the phase branch")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--repo", required=True, metavar="NAME=BRANCH", help="the registered repo (in this set's registry) and its branch, named by that repo's convention (repo convention --repo NAME); without --adopt, reused when it exists and is checked out nowhere")
    p.add_argument("--repo-base", default=None, dest="repo_base", metavar="REF", help="the ref the branch starts from (default: the registry default_branch as a local branch; never fetched); with --adopt, what its anchor is the merge-base with")
    p.add_argument("--adopt", action="store_true", help="stamp the existing worktree of NAME at <host worktree>/<its path> (registered in that repo, HEAD on BRANCH) instead of cutting one; its branch stays the operator's (branch_created=false), so teardown keeps it")
    p.set_defaults(func=parallel_add_repo)

    p = worktree("status", help="Read-only cross-stream view: this checkout's pointer plus every parallel phase's branch-side slice state (never writes anything)")
    p.set_defaults(func=parallel_status)

    p = worktree("gate", help="Advice, read-only: is this parallel phase's branch mergeable now (branch done+pass, default stream quiet -- or, v86, exemption=phase-folder-only: its diff since the merge-base touches only its phase folder, the generated works/ files and added works/agenda/ paths: a new item or entry)? Prints GATE OPEN, or GATE CLOSED reason=<reasons>; exits 0 either way")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--branch-ref", default=None, help="git ref holding the phase branch's state (default: the phase's stamped execution.branch; e.g. HEAD or origin/phase/P2-x in CI)")
    p.add_argument("--main-ref", default=None, help="git ref holding the default stream's state (default: this working tree; e.g. origin/main when running from a PR checkout)")
    p.set_defaults(func=parallel_gate)

    p = worktree("merge-finish", help="Run on the default stream right after merging a phase branch: regenerate the generated files and name each merged phase whose branch and worktree are left to tear down")
    p.set_defaults(func=parallel_merge_finish)

    p = worktree("teardown", help="Retire a merged parallel phase's worktree set and branch, and clear its execution block; run from the default stream")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--discard-ignored", action="store_true", help="nested install only: delete the ignored, worktree-only files the paired teardown lists (it refuses without this flag)")
    p.add_argument("--lost", action="store_true", help="a linked checkout only: release a phase leased to another checkout that cannot release it (its machine lost, its worktree gone, its account removed), from any other default checkout of the project; refused in the holder and its parent, which keep the ordinary teardown. Removes nothing: it clears the execution block and its lease in sikstack and records phase_lease_released with this checkout (by); the phase then runs and closes on this checkout's default stream")
    p.set_defaults(func=parallel_teardown)

    repo = sub.add_parser("repo", help="Nested personal install only: the multi-repo host's registry of product repos and their commit customs -- list (bare), add, remove, rules, detect-rules, map-anchors, convention, check; writes .agentic-nested.json, and after add, remove, rules and detect-rules the repo lines of the host's CLAUDE.local.md block (only those lines, only on a difference; check rewrites them too); refuses outside a nested install")
    repo.set_defaults(func=cmd_nested_repos, verb="list", add=None, remove=None, rules=None, detect_rules=None, map_anchors=None)
    repo = repo.add_subparsers(dest="verb").add_parser
    repo("list", help="Show the registry: name, path, the branch checked out now, default branch, convention state, rules count")
    p = repo("add", help="Register the git repo whose work tree root is PATH (relative to the host root), under the host; its rules files are detected and its convention inherits the host's; on a single-repo install only when the host tracks no files")
    p.add_argument("add", metavar="PATH")
    p.add_argument("--name", default=None, help="the repo's name in the registry (default: the path's last segment; [A-Za-z0-9._-]+)")
    p.add_argument("--default-branch", default=None, dest="default_branch", help="the repo's integration branch (default: its origin/HEAD target, else none)")
    repo("remove", help="Drop a repo from the registry (its files are untouched); refused while an active phase holds repo_anchors.NAME").add_argument("remove", metavar="NAME")
    p = repo("rules", help="Set a repo's rules files by hand")
    p.add_argument("rules", metavar="NAME")
    p.add_argument("--set", required=True, metavar="A,B,C", help="the comma-separated repo-relative paths of the repo's own rules files (empty clears them)")
    repo("detect-rules", help="Re-detect a repo's rules files: every tracked AGENTS.md / CLAUDE.md, plus .agents/skills/*/SKILL.md").add_argument("detect_rules", metavar="NAME")
    repo("map-anchors", help="Converted install: move every phase's host_anchors (shas that are commits of repo NAME) to repo_anchors.NAME, and every null pr.branches[].repo to NAME when the marker's converted_from names it, active and archived phases alike; skips phases in flight on their own branch; a re-run maps nothing; writes phase.json files only").add_argument("map_anchors", metavar="NAME")
    p = repo("convention", help="Show the host repo's conventions for commits, branches and pull requests (bare), or record the operator's confirmation of them -- the text and whether Claude Co-Authored-By trailers are allowed in host commits (--confirm --text ... --trailers allowed|forbidden); refuses outside a nested install")
    p.add_argument("--confirm", action="store_true", help="record the operator-confirmed conventions (needs --text and --trailers)")
    p.add_argument("--text", default=None, help="the host's conventions as the operator confirmed them: commit subjects and trailers; branch naming and base (e.g. from fresh main); PR shape (one per ticket or per phase) and who merges")
    p.add_argument("--trailers", default=None, choices=("allowed", "forbidden"), help="may Claude Co-Authored-By trailers appear in host product commits")
    p.add_argument("--repo", default=None, metavar="NAME", help="multi-repo host only: show one registered repo's effective conventions (the host-level ones, the rules for every repo, composed with its own), or with --confirm record its own; without --repo, --confirm records the host-level ones")
    p.add_argument("--inherit", action="store_true", help="with --repo: set that repo's own conventions back to null, so it inherits the host-level ones")
    p.set_defaults(func=cmd_nested_convention)
    p = repo("check", help="Show (bare) or record (--fast, on the operator's word) the repo's fast check, which pr base-in runs in the merged checkout after a real merge (checks=pass|failed; none recorded: checks=due); one per repo, a new one replacing it; writes only .agentic-nested.json")
    p.add_argument("--fast", default=None, metavar="COMMAND", help="the fast check as the repo's rules files state it, run by the shell from the repo's root")
    p.add_argument("--repo", default=None, metavar="NAME", help="multi-repo host only: the registered repo (needed with --fast there)")
    p.set_defaults(func=cmd_repo_check)


    add_pr_parsers(verbs)

    p = sub.add_parser("section", help="Read or write ONE `## ` section of a phase's phase.md, or one entry of it: no name = the index (a line per heading with its bytes; with its budget and over/long flags, then the move commands, when a section is over its budget or holds long entries), a name prints that section (paged: --page N), --list its entries, --entry K one entry; --replace / --append write one section (the text inline, --file or stdin; a heading the notebook lacks is created before ## Now), --entry K --replace / --remove write one entry, --resolve OQ<n> --pointer <ref> collapses an Operator Questions entry, --to-topic <slug> moves entries verbatim to topics/<slug>.md behind one gist line each, --topic <slug> reads that file; `intent` prints the phase's intent.md (read only); every other byte of the notebook stays identical",
                       description="phase.md is an index: read one section or one entry, write one section or one entry, never the whole file. Put the section name BEFORE the flags: section P1 Now --replace --file now.md. The text comes inline (section P1 Decisions --append \"- a line\"; one starting with '-' and no space as --append=-x), else from --file, else stdin; inline text with --file is refused. Names match case-insensitively (Now, Decisions, 'Operator Questions', 'Notes for later slices', Objective, Slices, or any heading); a write to a heading the notebook lacks creates it at the end, before ## Now. Slices is generated and refused. Operator Questions and an older notebook's Doc impact are append-only by custom, and Decisions keeps every decision: a --replace or --remove there is written with one advice: line (--resolve collapses an answered question). "
                                   "Entries are a section's column-0 list items (- , * , + , 1. , 1) ) with their continuation and nested lines: --list numbers them (position, own label, bytes, flags long/nested/pointer, lead), and --entry K names one by position, OQ<n> or a unique case-insensitive piece of its first line. --entry K --replace swaps that entry alone (text without a marker keeps the old one); --entry K --remove deletes a consumed one. "
                                   "--to-topic <slug> [--entry K] [--gist TEXT] [--dry-run] moves the section's entries (or K's, where ranges and lists like 1-8,10 work) to topics/<slug>.md: each is appended there as a `## <Section> <label>` block byte for byte and verified, then replaced in phase.md by one pointer line, `<marker><gist> → [topics/<slug>.md](topics/<slug>.md) § <block>`, its gist a verbatim excerpt of at most 160 characters; Decisions, Notes for later slices, Objective and custom sections only, never the slug breakdown, and a gist under 24 characters of plain text (a bare link) is refused. --topic <slug> [<block>] reads a topic: its index of blocks with bytes, or one block. "
                                   "Budgets: the index prints each section's bytes; when one is over its budget (Decisions 12 KB, Operator Questions 8 KB, Notes for later slices 6 KB, Now 2 KB, Objective 2 KB, any other 6 KB; none for Slices and Doc impact, which still count to the " f"{PHASE_MD_BUDGET:,}" " B total) or holds long entries (over 512 B or nested, named in movable sections only), every line shows bytes, budget, flags (over, long:N) and the heading last, then the total, then one `move: section <P> \"<Section>\" --to-topic <slug> --entry <ranges>` per section. "
                                   "Paging: a section or topic block over 24 KB prints page 1 of it; --page N prints page N. Pages break only between entries (an entry bigger than a page gets its own page) and open with `<!-- page i of n · <Section> · entries a–b of m · next: ... --page i+1 -->` (`last page` on the last); drop those header lines, concatenate the pages, and you have the section byte for byte.")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("name", nargs="*", help="section heading (quote it when it has spaces); omit for the index")
    p.add_argument("--replace", nargs="?", const=True, metavar="TEXT", help="replace the section's body with TEXT given inline, else --file, else stdin (the heading and the rest of the file are kept byte-identical); a heading the notebook lacks is created")
    p.add_argument("--append", nargs="?", const=True, metavar="TEXT", help="add TEXT given inline, else --file, else stdin, at the end of the section; a heading the notebook lacks is created")
    p.add_argument("--resolve", metavar="OQ<n>", help="collapse that Operator Questions entry to one line")
    p.add_argument("--pointer", help="with --resolve: where the answer landed (a Decisions line, an agenda item, a slice)")
    p.add_argument("--file", help="read the new text from this file (default: the text given inline to --replace / --append, else stdin; inline text and --file together are refused)")
    p.add_argument("--list", action="store_true", help="with a section name: one line per entry (position, own label, bytes, flags long/nested/pointer, its lead cut at 80 characters)")
    p.add_argument("--entry", metavar="K", help="one entry of the section: its position (1-based), OQ<n>, or a unique case-insensitive piece of its first line; alone it prints that entry, with --replace / --remove it writes only it, with --to-topic it may also be ranges and lists (1-8,10)")
    p.add_argument("--remove", action="store_true", help="with --entry K: delete that entry and its trailing blank lines (in Decisions, Operator Questions and an older notebook's Doc impact with one advice: line; never in Slices)")
    p.add_argument("--to-topic", metavar="SLUG", dest="to_topic", help="move the section's entries (or --entry K's) verbatim to topics/SLUG.md, verify them there, then leave one pointer line each carrying a verbatim gist; Decisions, Notes for later slices, Objective and custom sections; the slug breakdown is refused")
    p.add_argument("--gist", help="with --to-topic and exactly one entry: the pointer line's gist (default: derived, a verbatim excerpt of at most 160 characters)")
    p.add_argument("--dry-run", action="store_true", dest="dry_run", help="with --to-topic: print the pointer lines and the bytes saved, and write nothing")
    p.add_argument("--topic", metavar="SLUG", help="read topics/SLUG.md beside phase.md instead: no name prints its index (its ## blocks with bytes), a name prints that block (paged like a section)")
    p.add_argument("--page", type=int, metavar="N", help=f"with a section or topic block name: print page N of it ({PAGE_BYTES // 1024} KB pages that break only between entries, each opening with a `<!-- page i of n ... -->` header); a plain read over {PAGE_BYTES // 1024} KB prints page 1; refused with any write flag, --list or --entry")
    p.set_defaults(func=phase_section)
    _section_inline_text(p)


def _section_inline_text(p: argparse.ArgumentParser) -> None:
    """`--replace` / `--append` take an optional inline TEXT, so two token shapes are settled before argparse reads
    them. A flag no section name precedes (`section P1 --append Now`, the name after the flag) stays bare, as when the
    flags took no value: it moves to the end, so the name is read as the name and the text still comes from --file or
    stdin. A TEXT argparse would read as an option (`--append -x`: a leading `-`, no space) is refused in one line
    naming the forms that work, never left to argparse (the bare flag plus `unrecognized arguments`). Any argument that
    is exactly `-`, or `--replace=-` / `--append=-` in any abbreviation, is refused first: the Unix stdin marker, never
    a name, value or text (`--file=-` still reads a file named `-`)."""
    takes_value = {s: a.nargs != 0 for a in p._actions for s in a.option_strings}  # store_true and -h take none
    number = re.compile(r"-\d+|-\d*\.\d+")  # argparse reads these as values, never as options
    parse = p.parse_known_args

    def option(token: str):
        """The option a token names (exactly, or as a unique long prefix as argparse allows), else None."""
        if not token.startswith("-") or " " in token or number.fullmatch(token):
            return None
        head = token.split("=", 1)[0]
        hits = [s for s in takes_value if s == head] or [s for s in takes_value if head.startswith("--") and s.startswith(head)]
        return hits[0] if len(hits) == 1 else None

    def parse_known_args(args=None, namespace=None):
        tokens, positionals, k = list(args or []), 0, 0
        if any(t == "-" or (t.partition("=")[2] == "-" and option(t) in ("--replace", "--append")) for t in tokens):
            raise SystemExit("a lone '-' argument is refused (the stdin marker, never a name, value or text), so nothing "
                             "was written; give text on stdin to the bare --replace or --append, or with --file <path>, "
                             "and a name or value with spaces in quotes ('Risks - open')")
        while k < len(tokens):
            tok = tokens[k]
            opt = option(tok)
            if opt in ("--replace", "--append") and "=" not in tok:
                value = tokens[k + 1] if k + 1 < len(tokens) else None
                if positionals < 2:  # only the phase before it: a name (if any) follows the flag
                    tokens.append(tokens.pop(k))
                elif (value is not None and value.startswith("-") and " " not in value
                        and option(value) is None and not number.fullmatch(value)):
                    raise SystemExit(f"{tok} {value}: a text that starts with '-' and has no space reads as an option, "
                                     f"so nothing was written; give it as {opt}={value}, with --file <path>, or on stdin")
                break
            if tok == "--":
                break
            if tok.startswith("-") and " " not in tok and not number.fullmatch(tok):
                k += 2 if opt and takes_value[opt] and "=" not in tok else 1
                continue
            positionals += 1
            k += 1
        return parse(tokens if args is not None else args, namespace)

    p.parse_known_args = parse_known_args


