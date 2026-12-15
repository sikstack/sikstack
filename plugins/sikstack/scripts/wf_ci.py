"""The CI reader (P148): is a tip checked yet? One rule serves the close's `ci` step (a PR's tip) and the landing (its
base's tip): a tip with no run yet, on a ref whose earlier tips had runs, is unconfirmed, never "no CI". Every read is
read-only through gh (`gh pr checks`, `gh run list`); nothing here writes.

- A PR's tip (`pr_ci`): `gh pr checks` is the verdict (a third-party check counts). Only when it reads no checks, one
  `gh run list --branch <head>` read follows: a run on the tip not completed reads pending; a tip with no run, on a
  branch with runs on other shas, reads pending; with no run on the branch, the repo's newest `pull_request` run
  decides; no run anywhere reads none, as before. A PR GitHub reads CONFLICTING (`mergeable` in the reread's view) gets
  no `pull_request` run until its base is taken in: CONFLICT, never a wait. A runless tip's clock is the latest event
  the engine recorded: its committer date, the entry's `updated_at` (what `pr record` read: its push) and its
  `ready_at` (the Ready flip, as the first read seeing it Ready stamped it; wf_pr_sync). Never the reread's live
  `updatedAt`, which a comment, a label or a review also moves, so none of them restarts it; a run a label starts is
  waited on only once GitHub lists it. Within CI_BOUND it reads pending, naming the time it clears; past it, none (`no
  run started in 10 min`). A gh error on either read reads unknown, with gh's why.
- A base's tip (`base_tip`, the landing's read before it settles): the workflows the base's earlier tip ran
  (MAIN_EVENTS only, never a `workflow_dispatch` deploy), plus the tip's own runs of those events, must each be
  completed and green on the tip. One read per event (`--event push`, `--event workflow_run`, filtered by GitHub), so
  no number of `schedule` or `workflow_dispatch` runs fills the window; the earlier tip is the newest other sha among
  them (a landing's roll runs only on its pushed tip). One queued, in progress, failed, or not started yet (the publish
  starts only after CI) is a wait, naming its run and command; one not started yet also says a `paths:` filter or
  `[skip ci]` may skip it and when the stop clears. Every bound counts from the tip's committer date (git's, no extra
  read), not from its push: one not started CI_BOUND after it is not waited on, so a tip pushed long after it was
  committed gets less wait, or none."""
from __future__ import annotations

import math
import time
from datetime import datetime

from wf_gitio import _git
from wf_pr import _pr_entry_path
from wf_pr_sync import _gh, _json_or_none
from wf_land_lock import pr_key

CI_BOUND = 600  # seconds: a tip still runless this long after its clock started is not waited on
RUN_FIELDS = "databaseId,headSha,status,conclusion,event,workflowName"
MAIN_EVENTS = ("push", "workflow_run")
GREEN = ("success", "skipped", "neutral")
CONFLICT = "conflict"  # pr_ci's detail for a CONFLICTING PR: no pull_request run starts on it
BASE_RUNS = 30  # the base's newest runs read, per event: its tip's and its earlier tip's


def repo_args(url) -> list:
    """`--repo [HOST/]OWNER/REPO` for the PR `url` names (pr_key), so the read never guesses from the checkout's
    remotes; [] for a URL naming no PR."""
    key = pr_key(url)
    if key is None:
        return []
    host, owner, repo, _n = key
    return ["--repo", f"{owner}/{repo}" if host == "github.com" else f"{host}/{owner}/{repo}"]


def _runs(argv: list, cwd) -> tuple:
    """`(runs, None)` from one `gh run list <argv> --json RUN_FIELDS` (a list of dicts), else `(None, why)`."""
    out, why = _gh(["run", "list", *argv, "--json", RUN_FIELDS], cwd=cwd)
    runs = _json_or_none(out) if why is None else None
    if why is None and not isinstance(runs, list):
        why = "gh run list answered no list"
    return (None, why) if why is not None else ([r for r in runs if isinstance(r, dict)], None)


def _epoch(iso) -> float | None:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _committed(cwd, sha) -> float | None:
    """The committer date of `sha` in the checkout at `cwd` (epoch seconds), else None (not fetched, no checkout)."""
    if not sha or cwd is None:
        return None
    proc = _git(["log", "-1", "--format=%ct", sha, "--"], cwd=cwd, check=False)
    return float(proc.stdout.strip()) if proc.returncode == 0 and proc.stdout.strip().isdigit() else None


def _past_bound(*starts) -> bool:
    """True when the latest known clock start is CI_BOUND or more ago; False with none known (it waits)."""
    known = [s for s in starts if s is not None]
    return bool(known) and time.time() - max(known) >= CI_BOUND


def pr_ci(entry: dict, data: dict, view=None) -> tuple:
    """`(ci, detail)` for a PR entry (module text): green, red (the failed or cancelled checks), pending (what runs, or
    why its tip has none yet; CONFLICT for a conflicting PR), none (no CI; `no run started in 10 min` past the bound) or
    unknown (gh could not answer: the why). `view` is the reread's `gh pr view` answer (headRefOid, mergeable)."""
    cwd = _pr_entry_path(entry, data)
    out, why = _gh(["pr", "checks", entry["url"], "--json", "name,bucket"], cwd=cwd, ok=(0, 8))
    if why is not None:
        return _fresh(entry, view or {}, cwd) if "no checks reported" in why.lower() else ("unknown", why)
    checks = _json_or_none(out)
    if not isinstance(checks, list):
        return "unknown", "gh pr checks answered no list"
    named = lambda buckets: [str(c.get("name")) for c in checks if isinstance(c, dict) and c.get("bucket") in buckets]
    if named(("fail", "cancel")):
        return "red", ", ".join(named(("fail", "cancel")))
    if named(("pending",)):
        return "pending", ", ".join(named(("pending",)))
    return ("green", "") if checks else _fresh(entry, view or {}, cwd)


def _fresh(entry: dict, view: dict, cwd) -> tuple:
    """pr_ci when gh reads no checks: the branch's run history (one read), else the repo's `pull_request` runs."""
    tip, where = view.get("headRefOid") or entry.get("head"), "its branch's earlier tips had runs"
    runs, why = _runs(["--branch", str(entry.get("branch")), *repo_args(entry.get("url"))], cwd)
    if why is not None:
        return "unknown", why
    own = [r for r in runs if tip and r.get("headSha") == tip]
    running = [r for r in own if r.get("status") != "completed"]
    if running:
        return "pending", ", ".join(f"{r.get('workflowName')} {r.get('status')}" for r in running)
    if own:  # its runs completed and gh still reads no checks: as before
        return "none", ""
    if not runs:
        any_pr, why = _runs(["--event", "pull_request", "--limit", "1", *repo_args(entry.get("url"))], cwd)
        if why is not None:
            return "unknown", why
        if not any_pr:
            return "none", ""
        where = "the repo has pull_request runs"
    if view.get("mergeable") == "CONFLICTING":
        return "pending", CONFLICT
    clock = [s for s in (_committed(cwd, tip), _epoch(entry.get("updated_at")), _epoch(entry.get("ready_at")))
             if s is not None]  # what the engine recorded, never the live view's updatedAt
    if _past_bound(*clock):
        return "none", f"no run started in {CI_BOUND // 60} min"
    runless = f"no run on its tip {str(tip or '?')[:7]} yet ({where})"
    if not clock:
        return "pending", runless
    at = datetime.fromtimestamp(math.ceil((max(clock) + CI_BOUND) / 60) * 60)  # up to the minute: past it when shown
    return "pending", (f"{runless}: this stop clears at {at.astimezone().isoformat(timespec='minutes')} ({CI_BOUND // 60} "
                       f"min after the latest of its commit, its recorded push and its recorded Ready flip)")


def base_tip(path, base: str, tip: str, url) -> tuple:
    """`(waits, notes)` for `base`'s tip `tip` (module text): `waits` each name a run not confirmed green on it (its
    state, id and the command to watch or read it), or gh's failure; empty when the set is green or the repo has no
    runs. `notes` name the workflows past CI_BOUND that never started (not waited on)."""
    runs = []
    for event in MAIN_EVENTS:  # GitHub filters by event: no schedule or dispatch run takes a place in the window
        got, why = _runs(["--branch", base, "--event", event, "--limit", str(BASE_RUNS), *repo_args(url)], path)
        if why is not None:
            return [f"{base}'s runs could not be read ({why}): fix gh"], []
        runs += got
    earlier = next((r.get("headSha") for r in runs if r.get("headSha") != tip), None)
    expected = [r.get("workflowName") for r in runs if earlier and r.get("headSha") == earlier]
    names = list(dict.fromkeys([*expected, *(r.get("workflowName") for r in runs if r.get("headSha") == tip)]))
    waits, missing = [], []
    for name in names:
        run = next((r for r in runs if r.get("headSha") == tip and r.get("workflowName") == name), None)
        rid = run.get("databaseId") if run else None
        if run is None:
            missing.append(name)
        elif run.get("status") != "completed":
            waits.append(f"{name} {run.get('status')} (run {rid}): gh run watch {rid} --exit-status")
        elif run.get("conclusion") not in GREEN:
            waits.append(f"{name} {run.get('conclusion')} (run {rid}): gh run view {rid} --log-failed; land onto "
                         f"{base} only once it is green again (on the operator's word: gh run rerun {rid} --failed "
                         f"when it is flaky; a real failure is fixed on {base} first, landed by the repo's custom)")
    committed = _committed(path, tip)
    if missing and _past_bound(committed):
        return waits, [f"{', '.join(missing)} never started on {base}'s tip {tip[:7]} ({CI_BOUND // 60} min since "
                       f"its commit): not waited on"]
    if missing:
        them, repo = "them" if len(missing) > 1 else "it", "".join(f" {a}" for a in repo_args(url))
        clears = "" if committed is None else \
            f"at {datetime.fromtimestamp(committed + CI_BOUND).astimezone().isoformat(timespec='minutes')} "
        waits.append(f"{', '.join(missing)} not started yet on {tip[:7]} ({base}'s earlier tip ran {them}): read it "
                     f"(gh run list --commit {tip}{repo}); a `paths:` filter or `[skip ci]` may skip {them} on this "
                     f"commit: this stop clears {clears}({CI_BOUND // 60} min after its commit)")
    return waits, []
