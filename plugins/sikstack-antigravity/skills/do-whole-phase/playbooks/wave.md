# Playbook: wave (read when `plan.md` carries `## Wave`)

Slices run together in one checkout. `## Wave` names your declared set, the slices beside you with their sets, each finished slice whose commit still waits, and the join-rebuilt artifact, if any. On top of your kind's playbook:

- **Write no `phase.md`.** Return the entries you would have written in a `notebook` field of your verdict, by section (Decisions, Notes for later slices, Operator Questions, Now), so also in `result.md`'s verdict block, where a resumed orchestrator finds them. Keep each entry gist-sized; long material goes in a new `topics/<slug>.md` of your own, behind a gist line.
- **Run no engine command that writes**, every carve-out included; `check` and `section` reads are fine.
- **Edit only your declared set, or a file in no set:** no `## <slice id>` block of `topics/breakdown.md` and no slice's `## Wave` set line (in its `plan.md`) holds it. Name such a file in `files_changed`, saying it was outside your set: one you do not name lands in another slice's commit or in none.
- **Return `needs_operator`, the file untouched,** for one on `## Wave`'s `dirty at dispatch:` line or dirty before your edit (it may be the operator's own work), and for one in any other slice's set, started or not (the declaration was wrong): name the file and the slice whose set holds it.
- **Regenerate only the generated files in your own set**, never the join-rebuilt artifact.
- **Run only the checks scoped to your set.** List each whole-tree check you left out (a full suite, a whole-project typecheck or build, a check the repo's rules say must run alone) in `validation` as `deferred: whole-tree`; the review runs them. A failure that traces to a file outside your set is a sibling's work in flight: report it, never fix it.
