"""The engine's parser, part two: close, worktree, repo, pr and section (moved from workflow.py's build_parser,
which calls it after wf_cli_core's add_core_parsers)."""
from __future__ import annotations

import argparse

from wf_model import PAGE_BYTES
from wf_select import PHASE_ARG_HELP
from wf_section import phase_section
from wf_repos import cmd_nested_convention, cmd_nested_repos
from wf_pr import cmd_pr_branch, PR_OWNERSHIP_MODES, PR_RULE_CHOICES
from wf_pr_rules import cmd_pr_rules_decide
from wf_pr_sync import cmd_pr_sync, cmd_pr_team
from wf_pr_record import cmd_pr_base_in, cmd_pr_record
from wf_pr_check import cmd_pr_check
from wf_merge import parallel_gate, parallel_merge_finish, parallel_status
from wf_git import parallel_start
from wf_reopen import parallel_add_repo, parallel_teardown
from wf_close import cmd_close
from wf_land import cmd_pr_land


def add_git_parsers(sub: argparse._SubParsersAction) -> None:
    """close, worktree, repo, pr and section."""
    def verbs(name: str, help: str):  # a verb's sub-verbs: main() names the command `<verb> <sub-verb>`
        return sub.add_parser(name, help=help).add_subparsers(dest="verb", required=True).add_parser

    p = sub.add_parser("close", help="Walk an accepted phase's close in its fixed order -- gate, reread, pass, ready, ci, land, sync, merge, teardown, check, commit (a worktree phase: commit-pass before merge, committing the pass on its branch): one step=<name> state=done|due|skipped|stop line each, then stop=<name> do=<what> or close=done (a real close=done, not --dry-run, follows one feedback=on|off line: [feedback] at_close in config.toml, the pr skill's look-back). Reads its PRs read-only (gh pr view, gh pr checks) and records what it read; runs the engine's own steps (the pass, merge-finish, teardown, check); never flips a PR Ready. Its land step lands a solo repo's PR whose branch moved a detected release itself, as pr land does; any other PR lands by the repo's custom. Re-run it after each stop. Refused, nothing written: a required gate not cleared with the operator's words, or a waived or legacy gate's phase with no pass")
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

    repo = sub.add_parser("repo", help="Nested personal install only: the multi-repo host's registry of product repos and their commit customs -- list (bare), add, remove, rules, detect-rules, map-anchors, convention; writes only .agentic-nested.json; refuses outside a nested install")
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


    pr = verbs("pr", "Branch, record, track and land a phase's pull requests: branch, base-in, record, sync, team, check, rules, land")
    p = pr("branch", help="Cut or record the phase's PR branch in one repo's checkout (the host for a single-repo host or a root install; the registered repo's for a multi-repo host) and record it in phase.json's pr block (added to a phase from before P51): the branch already checked out there is only recorded; --base on an already-recorded branch re-records its base with no switch, checked out or not (a stacked PR retargeted after its lower PR merged); an unrecorded existing branch that is not checked out is refused (git switch to it, then re-run); otherwise git switch --no-track -c <branch> <base>, refused while tracked changes would ride along. Prints pr_branch=<repo|host|root>:<branch> base=<base>. Never pushes. Orchestrator command -- executors never run it")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--repo", default=None, metavar="NAME", help="multi-repo host only, and required there: the registered repo whose checkout holds the branch")
    p.add_argument("--name", required=True, help="the branch, named by the host's convention for branches (repo convention), with no workspace IDs; never the base or default branch itself")
    p.add_argument("--base", default=None, help="the PR's base branch: recorded as the branch NAME gh pr create --base takes (a remote-tracking ref such as origin/main records main; a sha or a tag is refused); default: the repo's default branch -- the registry's default_branch, else origin/HEAD's target, else main. The branch is cut from it, and pr check diffs against origin/<base> when that exists, else the local <base> (diff_base=); never fetched")
    p.set_defaults(func=cmd_pr_branch)

    p = pr("base-in", help="Take a recorded PR branch's base in, in the checkout holding it (checked out there): git fetch origin <base> (unless --no-fetch), then git merge --no-ff of origin/<base> (else the local <base>) into the branch -- never a rebase, never a push; refused before anything with uncommitted tracked changes or mid-operation. One release folder (a UTF-8 CHANGELOG.md of ## <semver> entries paired with the one JSON file in its folder or one below with a top-level semver version, lock files never: detected, or named with --release) whose version the branch moved is numbered against the base when its files are UTF-8 with LF endings: the version file's top-level version becomes the branch's bump level (major, minor or patch, measured from the merge-base) applied to the base's version, every time (a version not a step above the merge-base's: result=refused, raised by hand; a pre-release, or a branch not adding exactly one changelog entry at its version, is taken in as before 0.51.0: kept above the base, else the next minor); a branch already holding its base gets one chore(release): <new> commit when that number differs (result=renumbered), the branch's changelog entries move above the base's newest, a renamed one in its heading alone (## <old> becomes ## <new>), every other line of both sides is kept by git's three-way merge; no other file or line is rewritten (a version mention elsewhere, a lock file's or the entry's own text included, is the author's); then the merge is committed with git's own merge line. Every check runs before the first write. Two or more folders to settle (named), any other conflict (one in the changelog's older entries, a release file that is not UTF-8 with LF endings, a changelog detection paired with nothing, said why) or any error once the merge started: git merge --abort with the tree as it was, one conflict=<file> line each, result=aborted, exit 1. Prints base_in=<repo|host|root>:<branch> base=<ref>, a release= line per release the branch moved, then result=merged|up-to-date|fast-forward. It never moves releases into the changelog/ archive (the landing does): a changelog it leaves above 40,960 B beside a changelog/ folder numbered 01..N gets one warning: line. Orchestrator command -- executors never run it")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--repo", default=None, metavar="NAME", help="multi-repo host only, and required there: the registered repo whose checkout holds the branch")
    p.add_argument("--branch", default=None, help="the recorded branch (default: the recorded one checked out there)")
    p.add_argument("--no-fetch", action="store_true", dest="no_fetch", help="merge the base as last fetched (offline)")
    p.add_argument("--release", action="append", default=[], metavar="VERSION_FILE:CHANGELOG", help="repeatable: name the repo's release pairs (repo-relative) instead of detecting them")
    p.set_defaults(func=cmd_pr_base_in)

    p = pr("record", help="Record the draft PR opened when the review passed (pr skill: Open the drafts) on a recorded PR branch (--url: sets url and opened_at, and reads the draft's state -- head, updated_at, the comment count -- with gh pr view, read-only; re-run on the same URL after a fix round's push re-records it), or waive the phase's PR (--waive --note: a phase with no product change worth a PR); refuses an unrecorded branch. review --verdict pass prints advice: pr_draft=due until one of the two. Orchestrator command -- executors never run it")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--repo", default=None, metavar="NAME", help="multi-repo host only: the registered repo of the branch")
    p.add_argument("--branch", default=None, help="the recorded branch (may be omitted when exactly one recorded branch matches)")
    p.add_argument("--url", default=None, help="the draft PR's http(s) URL, as gh pr create printed it")
    p.add_argument("--waive", action="store_true", help="waive the phase's PR as a whole instead; needs --note")
    p.add_argument("--note", default=None, help="mandatory with --waive: why this phase needs no PR")
    p.set_defaults(func=cmd_pr_record)

    p = pr("sync", help="Read each recorded draft PR's lifecycle from GitHub and record it on its branch entry -- the engine's only network read besides pr team, read-only: gh pr view <url> --json state,isDraft,mergedAt,baseRefName,headRefOid,reviewDecision,updatedAt,comments. Records state (draft|ready|merged|closed), synced_at, merged_at, and ready_at the first time it reads ready or merged (never cleared). Prints pr_sync=<label> state=<s> base=<b> head=<sha7> review=<decision|none> merged_at=<ts|none> per URL, then unchanged_since_draft=yes|no|unknown pr=<label> against the state pr record --url read (pr_sync=<label> state=unopened for a branch with no URL), plus an advisory pr_sync_base= line when GitHub's base differs from the record (never re-recorded here). All or nothing: gh missing, unauthenticated, offline or answering oddly writes nothing and exits non-zero naming the fix. Only state=merged takes the PR out of next's pr_open= lines. Orchestrator command -- executors never run it")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("--repo", default=None, metavar="NAME", help="multi-repo host only: read only this registered repo's PR(s)")
    p.add_argument("--branch", default=None, help="read only this recorded branch's PR")
    p.set_defaults(func=cmd_pr_sync)

    p = pr("team", help="Bare, read-only: detect whether a repo's PRs are a solo owner's or a team's -- the collaborators API where it answers (gh api, a GET needing write access; a refusal or no gh reads unavailable) and the distinct non-bot commit authors on the default branch; prints pr_team=<label> recorded=<solo|team|none> detected=<solo|team|unknown> evidence=\"<collaborators: N (logins)|unavailable>; authors: M\" (team when either shows more than one person). --record solo|team --evidence \"...\": record it (after the operator's word) in the PR rules record's ownership list -- the nested marker's pr_rules key, or at root works/pr-rules.json -- replacing that repo's earlier record. --record is an orchestrator command -- executors never run it")
    p.add_argument("--repo", default=None, metavar="NAME", help="multi-repo host only, and required there: the registered repo")
    p.add_argument("--record", default=None, choices=PR_OWNERSHIP_MODES, help="record the repo as solo (the close merges) or team (the close waits on the team's merge)")
    p.add_argument("--evidence", default=None, help="mandatory with --record: what showed it (the detection's evidence, the operator's word)")
    p.set_defaults(func=cmd_pr_team)

    p = pr("check", help="Read-only: measure each recorded PR branch and its body, one key=value per line -- diff_base= (origin/<base> when that remote-tracking ref exists, else the local <base>), size= (git diff --numstat <diff_base>...<branch> minus linguist-generated paths, lockfiles and whole-file deletions; binary rows excluded and counted), size_status=info (no default limit: the count is information) or, with a team's --limit <n>, size_status=ok|over plus size_over= (a warning), body= and the budgets first_screen=/1500, visible=/3500, whole=/6000 (topics/pr-body[-<repo>].md, or --body), leak= (phase or slice IDs, .sikstack/ or old workflow/ paths, workspace file names: a fail) and leak_warn= (orchestrator, executor, phase notebook, slice), headings= against the repo's PR template's H2s in order, else Summary, Review, What is changed, Why, Related issue (template=), pr_rules=<n> decided, and pr_check=pass|warn|fail: a missing body is never a pass (body=missing is a warning; a missing --body file a fail). Exit 1 on a fail, else 0. With no recorded branch, measures the checked-out branch against the default base. By hand, outside a phase: pr check --body <file> [--base <branch>] [--branch <b>] measures the checked-out branch (or --branch) against --base, else the default branch, and checks that body. On a multi-repo host each line starts repo=<name>")
    p.add_argument("phase", nargs="?", default=None, help=PHASE_ARG_HELP + "; omit it only with --body, for the by-hand route outside a phase")
    p.add_argument("--repo", default=None, metavar="NAME", help="multi-repo host only: check only this registered repo's branch(es); without it every recorded branch is checked in turn (by hand: the repo whose branch is measured, required there)")
    p.add_argument("--branch", default=None, help="check only this recorded branch (a stack records several per repo); by hand, the branch to measure instead of the checked-out one")
    p.add_argument("--body", default=None, help="check this body file instead of the phase's topics/pr-body[-<repo>].md; a missing --body file is a fail, a missing default body is a warning (body=missing): a missing body is never a pass")
    p.add_argument("--base", default=None, help="by hand only (no phase): the branch to measure against, as its name (origin/main reads as main; a sha or a tag is refused); default: the repo's default branch, resolved as pr branch does")
    p.add_argument("--limit", default=None, metavar="N", help="the team's own PR size limit in changed lines, when their rules state one (read live by the pr skill); either route. Over it: size_status=over, a size_over= line and a warning, answered by a split or a named exception in ## Review. Without it there is no limit: size_status=info. A positive whole number; 0 or a non-integer is refused")
    p.set_defaults(func=cmd_pr_check)

    p = pr("rules", help="Show (bare) or record (--rule --choice) one team PR rule conflict the operator decided -- whether the team's rule or ours applies -- in the nested marker's pr_rules key, or at root in works/pr-rules.json; a decision on the same rule (and repo) replaces the earlier one. The team's rules themselves are read live by the pr skill, never recorded. Orchestrator (update-workspace) command -- executors never run it")
    p.add_argument("--rule", default=None, help="what the team rule says, in one line (e.g. \"PR template headings: Summary, What is changed, Why, Related issue\")")
    p.add_argument("--choice", default=None, choices=PR_RULE_CHOICES, help="team: the team's rule wins; ours: the workspace's rule applies")
    p.add_argument("--note", default=None, help="optional: the operator's reason")
    p.add_argument("--repo", default=None, metavar="NAME", help="multi-repo host only: the decision concerns this registered repo's rule (default: every repo)")
    p.set_defaults(func=cmd_pr_rules_decide)

    p = pr("land", help="Land a solo repo's PR whose branch moved a detected release the rule numbers (a pre-release or a branch not adding exactly one changelog entry lands by the repo's custom), with no phase (a task's landing; the close's land step runs the same). It reads no checks (the close's ci step does, before land): read gh pr checks <url> first. The PR is the one gh pr view names: its url (its /pull/<n> gh's number, else a stop), whatever URL was typed; URLs are compared by the PR they name (host, owner, repo and number, case-folded: http or https, a leading www. dropped, any tail after /pull/<n>, the query and the fragment ignored, percent-escapes not decoded; a number of 1 to 9 digits, leading zeros counted (a longer one names no PR)). Refuses a PR an active phase stamped pass_record records before its review passed; takes the repo's landing lock (an O_EXCL file in its shared git dir: a live holder on this host is waited on, at most 90 s; a dead one taken over); in the worktree holding the PR's branch, at the PR's head, runs pr base-in's settle against a fresh origin/<base> and pushes the branch; then pushes a `Merge pull request #<n> from <owner>/<branch>` commit (git commit-tree, the PR's title) to the base without --force -- when the landed changelog is above 32,768 B beside a changelog/ folder numbered 01..N, with one more commit on top that moves its oldest releases, cut at a release heading, byte for byte, into the next changelog/NN.md until it is at most 20,480 B (the only writer of changelog/; a heading that is not a release, or one held twice, stops it; a link reference definition or a fenced ## line in the text that would move moves nothing: one land: note line, and the landing goes on): refused because the base moved, it drops both, re-fetches, re-numbers, moves again from the fresh base and re-pushes, at most 3 tries; refused otherwise, it falls back to gh pr merge --merge --match-head-commit. Then verifies the base holds the merge, its version is above the first parent's, the changelog set holds that heading once, and gh pr view reads MERGED; a PR already merged is checked only when this engine landed it and has not seen it verified (its pending record, a file per PR number beside the lock in the shared git dir naming gh's url, so any of those spellings of its URL finds it and a record naming another PR reads as none, kept, written before each push to the base, dropped when that push is refused because the base moved, and removed once verified): its recorded base fetched (a failed fetch stops), origin/<base> holds the merge, each recorded number is held once in its changelog set, and while main still has the recorded version file its version is held once and no heading of the pair's own changelog file is above it (landed= when it holds, the record removed); every such stop ends naming the record and its rm, the one exit once the base holds the release as it should or no push of this landing reached it; with no record it prints merged=<label>:<branch> url=<url> -- merged on GitHub; no engine landing of it is left unverified here (exit 0). Prints land: lines, then landed=<label>:<branch> version=<v> merge=<sha7 of the merge it verified> url=<url> (exit 0) or stop=land do=<the fix> (exit 1). Never --delete-branch, --admin or a force-push. Orchestrator command -- executors never run it")
    p.add_argument("url", help="the PR's http(s) URL")
    p.add_argument("--repo", default=None, metavar="NAME", help="multi-repo host only, and required there: the registered repo the PR belongs to")
    p.add_argument("--release", action="append", default=[], metavar="VERSION_FILE:CHANGELOG", help="repeatable: name the repo's release pairs (repo-relative) instead of detecting them")
    p.set_defaults(func=cmd_pr_land)

    p = sub.add_parser("section", help="Read or write ONE `## ` section of a phase's phase.md, or one entry of it: no name = the index (a line per heading with its bytes; with its budget and over/long flags, then the move commands, when a section is over its budget or holds long entries), a name prints that section (paged: --page N), --list its entries, --entry K one entry; --replace / --append write one section (stdin or --file; a heading the notebook lacks is created before ## Now), --entry K --replace / --remove write one entry, --resolve OQ<n> --pointer <ref> collapses an Operator Questions entry, --to-topic <slug> moves entries verbatim to topics/<slug>.md behind one gist line each, --topic <slug> reads that file; `intent` prints the phase's intent.md (read only); every other byte of the notebook stays identical",
                       description="phase.md is an index: read one section or one entry, write one section or one entry, never the whole file. Put the section name BEFORE the flags: section P1 Now --replace --file now.md. Names match case-insensitively (Now, Decisions, 'Operator Questions', 'Notes for later slices', Objective, Slices, or any heading); a write to a heading the notebook lacks creates it at the end, before ## Now. Slices is generated and refused. Operator Questions and an older notebook's Doc impact are append-only by custom, and Decisions keeps every decision: a --replace or --remove there is written with one advice: line (--resolve collapses an answered question). "
                                   "Entries are a section's column-0 list items (- , * , + , 1. , 1) ) with their continuation and nested lines: --list numbers them (position, own label, bytes, flags long/nested/pointer, lead), and --entry K names one by position, OQ<n> or a unique case-insensitive piece of its first line. --entry K --replace swaps that entry alone (text without a marker keeps the old one); --entry K --remove deletes a consumed one. "
                                   "--to-topic <slug> [--entry K] [--gist TEXT] [--dry-run] moves the section's entries (or K's, where ranges and lists like 1-8,10 work) to topics/<slug>.md: each is appended there as a `## <Section> <label>` block byte for byte and verified, then replaced in phase.md by one pointer line, `<marker><gist> → [topics/<slug>.md](topics/<slug>.md) § <block>`, its gist a verbatim excerpt of at most 160 characters; Decisions, Notes for later slices, Objective and custom sections only, never the slug breakdown, and a gist under 24 characters of plain text (a bare link) is refused. --topic <slug> [<block>] reads a topic: its index of blocks with bytes, or one block. "
                                   "Budgets: the index prints each section's bytes; when one is over its budget (Decisions 12 KB, Operator Questions 8 KB, Notes for later slices 6 KB, Now 2 KB, Objective 2 KB, any other 6 KB; none for Slices and Doc impact, which still count to the 40 KB total) or holds long entries (over 512 B or nested, named in movable sections only), every line shows bytes, budget, flags (over, long:N) and the heading last, then the total, then one `move: section <P> \"<Section>\" --to-topic <slug> --entry <ranges>` per section. "
                                   "Paging: a section or topic block over 24 KB prints page 1 of it; --page N prints page N. Pages break only between entries (an entry bigger than a page gets its own page) and open with `<!-- page i of n · <Section> · entries a–b of m · next: ... --page i+1 -->` (`last page` on the last); drop those header lines, concatenate the pages, and you have the section byte for byte.")
    p.add_argument("phase", help=PHASE_ARG_HELP)
    p.add_argument("name", nargs="*", help="section heading (quote it when it has spaces); omit for the index")
    p.add_argument("--replace", action="store_true", help="replace the section's body (the heading and the rest of the file are kept byte-identical); a heading the notebook lacks is created")
    p.add_argument("--append", action="store_true", help="add text at the end of the section; a heading the notebook lacks is created")
    p.add_argument("--resolve", metavar="OQ<n>", help="collapse that Operator Questions entry to one line")
    p.add_argument("--pointer", help="with --resolve: where the answer landed (a Decisions line, an agenda item, a slice)")
    p.add_argument("--file", help="read the new text from this file (default: stdin)")
    p.add_argument("--list", action="store_true", help="with a section name: one line per entry (position, own label, bytes, flags long/nested/pointer, its lead cut at 80 characters)")
    p.add_argument("--entry", metavar="K", help="one entry of the section: its position (1-based), OQ<n>, or a unique case-insensitive piece of its first line; alone it prints that entry, with --replace / --remove it writes only it, with --to-topic it may also be ranges and lists (1-8,10)")
    p.add_argument("--remove", action="store_true", help="with --entry K: delete that entry and its trailing blank lines (in Decisions, Operator Questions and an older notebook's Doc impact with one advice: line; never in Slices)")
    p.add_argument("--to-topic", metavar="SLUG", dest="to_topic", help="move the section's entries (or --entry K's) verbatim to topics/SLUG.md, verify them there, then leave one pointer line each carrying a verbatim gist; Decisions, Notes for later slices, Objective and custom sections; the slug breakdown is refused")
    p.add_argument("--gist", help="with --to-topic and exactly one entry: the pointer line's gist (default: derived, a verbatim excerpt of at most 160 characters)")
    p.add_argument("--dry-run", action="store_true", dest="dry_run", help="with --to-topic: print the pointer lines and the bytes saved, and write nothing")
    p.add_argument("--topic", metavar="SLUG", help="read topics/SLUG.md beside phase.md instead: no name prints its index (its ## blocks with bytes), a name prints that block (paged like a section)")
    p.add_argument("--page", type=int, metavar="N", help=f"with a section or topic block name: print page N of it ({PAGE_BYTES // 1024} KB pages that break only between entries, each opening with a `<!-- page i of n ... -->` header); a plain read over {PAGE_BYTES // 1024} KB prints page 1; refused with any write flag, --list or --entry")
    p.set_defaults(func=phase_section)
