"""`add_agenda_parsers`: the agenda verbs' parsers."""
from __future__ import annotations

from wf_select import PHASE_ARG_HELP
from wf_card import _one_line_usage_errors

from wf_agenda import ENTRY_AUTHOR_FORM, ENTRY_KINDS, ENTRY_SOURCE_FORM, ITEM_REF_FORM
from wf_agenda_links import agenda_delete, agenda_link, agenda_unlink
from wf_agenda_cmds import (
    agenda_accept, agenda_add, agenda_drop, agenda_edit, AGENDA_ID_HELP, agenda_list, agenda_move, agenda_propose,
    agenda_reopen, agenda_solve,
)
from wf_agenda_items import (
    agenda_entry, agenda_fold, agenda_item_add, agenda_item_change, agenda_merge, agenda_show, agenda_split,
)


def add_agenda_parsers(sub) -> None:
    """agenda, agenda-*: this part's commands, registered by the entry's build_parser in their place."""
    # The agenda (P66): works/agenda/<AID>/agenda.json, one folder per agenda, never moved, and its items in
    # entries/ (P72; items since 0.6.0). Every agenda command applies and prints one line per agenda or item changed,
    # or exits non-zero with one line and writes nothing.
    p = sub.add_parser("agenda", help="List the agendas: every agenda in the listing order (Proposed first, then the open part in its order, then Solved and Dropped, newest first), one line each: id, status (Proposed: an agent opened it, or someone proposed it back, and no one accepted it yet; In progress derived: an Open agenda with a linked active phase not done; an archived one, finished or not, no longer counts), title, then its counts when it has any (1 of 4 phases done, 3 items, 2 open). Writes nothing")
    p.add_argument("--json", action="store_true", help="print the same list as JSON: each agenda's stored fields plus phases (ids), phases_done, entries (its item count), items_open, latest_entry and shown_status")
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_list)

    p = sub.add_parser("agenda-add", help="Add an agenda; prints its id. A person's agenda (--author person:<name>) is Open at once, first in the open order; an agent's (--author agent:<name>) is Proposed, outside the open order, until agenda-accept or agenda-drop")
    p.add_argument("--title", help="one line of 1 to 200 characters (required)")
    p.add_argument("--author", required=True, help="who opens it: " + ENTRY_AUTHOR_FORM)
    p.add_argument("--note", help="an optional note")
    p.add_argument("--id", help="the agenda's id, minted elsewhere (A13-n1; 13-n1 is read as it); omit it and the engine mints one (the next A number and a random tail). Refused when malformed or when that agenda exists")
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_add)

    p = sub.add_parser("agenda-accept", help="Accept Proposed agendas: each becomes Open, first in the open order (the first typed first); all or none")
    p.add_argument("agenda_ids", nargs="+", metavar="AGENDA", help=AGENDA_ID_HELP)
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_accept)

    p = sub.add_parser("agenda-propose", help="Propose Open agendas back (Open or In progress -> Proposed): each leaves the open order and waits, as an agent's new agenda does, until agenda-accept puts it back first in the open order or agenda-drop drops it; refused on a Proposed agenda and on a Solved or Dropped one (reopen it first); all or none")
    p.add_argument("agenda_ids", nargs="+", metavar="AGENDA", help=AGENDA_ID_HELP)
    p.add_argument("--author", required=True, help="who proposes it back: " + ENTRY_AUTHOR_FORM)
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_propose)

    def item_add_args(p) -> None:
        p.add_argument("agenda_ids", nargs=1, metavar="AGENDA", help=AGENDA_ID_HELP)
        p.add_argument("--kind", required=True, choices=ENTRY_KINDS)
        p.add_argument("--author", required=True, help=ENTRY_AUTHOR_FORM)
        p.add_argument("--source", required=True, help="where it comes from: " + ENTRY_SOURCE_FORM)
        p.add_argument("--body", required=True, help="the item's text (several lines are kept); send one starting with - as --body=<text>")

    p = sub.add_parser("agenda-item", help="Work an agenda's items: add one (open), or mark items done, dismiss, reopen or delete them by reference (<agenda>/<tail>, as agenda-show prints it); an agenda that held items and is left with none open closes itself: Solved when any item is done, else Dropped")
    _one_line_usage_errors(p)
    verbs = p.add_subparsers(dest="item_verb", required=True, metavar="{add,done,dismiss,reopen,delete}")
    q = verbs.add_parser("add", help="Add one open item to an agenda, in any status: writes exactly one new file under works/agenda/<agenda>/entries/ and never rewrites agenda.json (a closed agenda stays closed)")
    item_add_args(q)
    _one_line_usage_errors(q)
    q.set_defaults(func=agenda_item_add)
    for verb, what in (("done", "Mark open items done"), ("dismiss", "Dismiss open items"),
                       ("reopen", "Reopen done or dismissed items (their agenda stays as it is)"),
                       ("delete", "Delete items for good (their files are removed; the agenda_item_deleted event is the record)")):
        q = verbs.add_parser(verb, help=f"{what}: rewrites only each named item's file (state, state_by, state_at){' -- or removes it' if verb == 'delete' else ''}, one event each; all or none")
        q.add_argument("item_refs", nargs="+", metavar="ITEM", help="an item: " + ITEM_REF_FORM)
        q.add_argument("--author", required=True, help="who deals with it: " + ENTRY_AUTHOR_FORM)
        _one_line_usage_errors(q)
        q.set_defaults(func=agenda_item_change)

    p = sub.add_parser("agenda-entry", help="The older name of agenda-item add: add one open item to an agenda")
    item_add_args(p)
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_entry)

    p = sub.add_parser("agenda-show", help="Print one agenda and its items: status, note, links, then every item oldest first with its reference (<agenda>/<tail>), state (open, done or dismissed), kind, author, date and source. Writes nothing")
    p.add_argument("agenda_ids", nargs=1, metavar="AGENDA", help=AGENDA_ID_HELP)
    p.add_argument("--json", action="store_true", help="the agenda's stored fields, shown_status, phases and its items (entries: each with its file name, ref and state)")
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_show)

    p = sub.add_parser("agenda-split", help="Split an agenda: a new agenda (Open for a person, Proposed for an agent, as agenda-add) holding the named items, their files moved whole with their state; the rest stay; all or none")
    p.add_argument("agenda_ids", nargs=1, metavar="AGENDA", help="the agenda to split; " + AGENDA_ID_HELP)
    p.add_argument("item_refs", nargs="+", metavar="ITEM", help="its items to move: each a 4-symbol tail as agenda-show prints it, or the item's full file name")
    p.add_argument("--title", required=True, help="the new agenda's title: one line of 1 to 200 characters")
    p.add_argument("--author", required=True, help="who splits it: " + ENTRY_AUTHOR_FORM)
    p.add_argument("--id", help="the new agenda's id, minted elsewhere (A13-n1); omit it and the engine mints one")
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_split)

    p = sub.add_parser("agenda-merge", help="Merge agendas into the first one named: every item and phase link of each later agenda moves onto it, and each later agenda is Dropped with the reason 'merged into <first>'; all or none")
    p.add_argument("agenda_ids", nargs="+", metavar="AGENDA", help="the agenda to merge into, then the agendas to merge from; " + AGENDA_ID_HELP)
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_merge)

    p = sub.add_parser("agenda-fold", help="Carry an older install's deferred jobs onto the agenda, once: each open job becomes a Proposed agenda (or an item on the Open or Proposed agenda it was linked to; a job linked to a Solved or Dropped agenda is its own Proposed agenda naming that link) whose first item carries the job, each job leaves a deferred_folded event, then works/deferred/ and works/deferred.md are removed; all or none; a second run has nothing to fold; runs only on the default checkout")
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_fold)

    p = sub.add_parser("agenda-edit", help="Change an agenda's title, note or both, in any status")
    p.add_argument("agenda_ids", nargs=1, metavar="AGENDA", help=AGENDA_ID_HELP)
    p.add_argument("--title", help="the new title: one line of 1 to 200 characters")
    p.add_argument("--note", help="the new note; --note \"\" clears it")
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_edit)

    p = sub.add_parser("agenda-move", help="Reorder an Open agenda within the open part: exactly one of --first, --last, --before AGENDA, --after AGENDA (beside an Open agenda). Rewrites only the moved agenda, unless no room is left between two orders: then the open part is renumbered 1, 2, 3... and the output says so")
    p.add_argument("agenda_ids", nargs=1, metavar="AGENDA", help=AGENDA_ID_HELP)
    p.add_argument("--first", action="store_true")
    p.add_argument("--last", action="store_true")
    p.add_argument("--before", dest="before_id", metavar="AGENDA")
    p.add_argument("--after", dest="after_id", metavar="AGENDA")
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_move)

    p = sub.add_parser("agenda-solve", help="Solve agendas (Open, Proposed or In progress -> Solved), with an optional outcome; all or none")
    p.add_argument("agenda_ids", nargs="+", metavar="AGENDA", help=AGENDA_ID_HELP)
    p.add_argument("--outcome", help="one optional line: what came of it")
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_solve)

    p = sub.add_parser("agenda-drop", help="Drop agendas (Open, Proposed or In progress -> Dropped), with an optional reason; all or none")
    p.add_argument("agenda_ids", nargs="+", metavar="AGENDA", help=AGENDA_ID_HELP)
    p.add_argument("--reason", help="one optional line: why")
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_drop)

    p = sub.add_parser("agenda-reopen", help="Reopen agendas (Solved or Dropped -> Open), last in the open order, their outcome and reason cleared; all or none")
    p.add_argument("agenda_ids", nargs="+", metavar="AGENDA", help=AGENDA_ID_HELP)
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_reopen)

    p = sub.add_parser("agenda-delete", help="Delete agendas for good: first every link to them is cleared (the `agenda` key leaves each phase, active or archived; those stay), except on an active phase of another stream (in a phase worktree or a clone of its branch: one there at the cut, or that arrived by a merge commit; a rebase, a fast-forward or a squash of another branch makes no merge commit, so a phase it brings reads as created on the branch; a phase created on the branch is also the default checkout's own once a landing has carried it there while the branch's worktree lives on, as a loop's checkpoint does, so link or unlink it from one side only), whose link is left and named in the output; then their folders, items included, are removed (the agenda_deleted event is the record); all or none, and none when this checkout cannot tell whose a linked phase is (a shallow clone whose history stops before the worktree's cut)")
    p.add_argument("agenda_ids", nargs="+", metavar="AGENDA", help=AGENDA_ID_HELP)
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_delete)

    p = sub.add_parser("agenda-link", help="Link one active phase (--phase) to an agenda, in any status: writes `agenda` into its phase.json. An agenda takes many phases; a phase holds one agenda: refused when it is linked to another (unlink it first); a no-op when linked to this one")
    p.add_argument("agenda_ids", nargs=1, metavar="AGENDA", help=AGENDA_ID_HELP)
    p.add_argument("--phase", help=PHASE_ARG_HELP)
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_link)

    p = sub.add_parser("agenda-unlink", help="Remove the agenda link of one active phase (--phase): the `agenda` key leaves its phase.json. An archived phase keeps its link")
    p.add_argument("--phase", help=PHASE_ARG_HELP)
    _one_line_usage_errors(p)
    p.set_defaults(func=agenda_unlink)
