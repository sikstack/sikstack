"""The CI reader (P148): is a tip checked yet? One rule serves the close's `ci` step (a PR's tip) and the landing (its
base's tip): a tip with no run yet, on a ref whose earlier tips had runs, is unconfirmed, never "no CI". Every read is
read-only through gh (`gh pr checks`, `gh run list`, `gh api graphql` for a Ready flip's `ReadyForReviewEvent` and for
the workflow files, and a GET of the base's rules); nothing here writes.

- A PR's tip (`pr_ci`): `gh pr checks` is the verdict (a third-party check counts). Only when it reads no checks, one
  `gh run list --branch <head>` read follows: a run on the tip not completed reads pending; a tip with no run, on a
  branch with runs on other shas, reads pending; with no run on the branch, the repo's newest `pull_request` run
  decides; no run anywhere reads none, as before. A PR GitHub reads CONFLICTING (`mergeable` in the reread's view) gets
  no `pull_request` run until its base is taken in: CONFLICT, never a wait. A runless tip's clock is the latest of
  three recorded fields: its committer date, the entry's `updated_at` (as `pr record` read it) and its `ready_at` (as
  the first read seeing it Ready stamped it; wf_pr_sync). The reread's live `updatedAt` never moves it (it only ends
  the poll below sooner); a run is waited on only once GitHub lists it. Within CI_BOUND it reads pending, naming the
  time it clears, rounded up to the minute; past it, none (`no run started in 10 min`). Before that wait, and only
  there, `_starts` reads the workflow files: none when no workflow can start a run on the tip, and `ready_at` leaves
  the clock when none names `ready_for_review`; whatever it cannot tell waits. When a PR recorded a draft was later read Ready (`ready_at` after
  `opened_at`) and its checks read green, or red from cancelled checks only, `_since_flip` checks the tip's runs with
  one `gh run list --commit <tip>` (with `createdAt`) and, when needed, GitHub's `ReadyForReviewEvent` GraphQL query
  (`gh api graphql`) so a draft run's checks never mask a missing or in-progress Ready run. A gh error on any read
  reads unknown, with gh's why.
- A run GitHub has not listed yet (it takes seconds) is looked for again for at most a minute after the flip or the
  push, by one bounded poll (`Look`), which the landing's read of a pushed head shares; its end is the same stop.
- A base's tip (`base_tip`, the landing's read before it settles): the workflows the base's earlier tip ran
  (MAIN_EVENTS only, never a `workflow_dispatch` deploy), plus the tip's own runs of those events, must each be
  completed and green on the tip. One read per event (`--event push`, `--event workflow_run`, filtered by GitHub), so
  no number of `schedule` or `workflow_dispatch` runs fills the window; the earlier tip is the newest other sha among
  them (a landing's roll runs only on its pushed tip). One queued, in progress, failed, or not started yet (a
  `workflow_run` one starts only after CI) is a wait, naming its run and command; one not started yet also says a `paths:` filter or
  `[skip ci]` may skip it and when the stop clears (rounded up to the minute, as a PR tip's). Every bound counts from
  the tip's committer date (git's, no extra read), not from its push: one not started CI_BOUND after it is not waited
  on, so a tip pushed long after it was committed gets less wait, or none."""
from __future__ import annotations

import json
import math
import re
import time
from datetime import datetime
from urllib.parse import quote

from wf_gitio import _git
from wf_net import _cloud_wait
from wf_pr import _pr_entry_path
from wf_pr_sync import _gh, _json_or_none
from wf_land_lock import pr_key

CI_BOUND = 600  # seconds: a tip still runless this long after its clock started is not waited on
RUN_FIELDS = "databaseId,headSha,status,conclusion,event,workflowName"
MAIN_EVENTS = ("push", "workflow_run")
GREEN = ("success", "skipped", "neutral")
CONFLICT = "conflict"  # pr_ci's detail for a CONFLICTING PR: no pull_request run starts on it
BASE_RUNS = 30  # the base's newest runs read, per event: its tip's and its earlier tip's
TIP_RUN_FIELDS = RUN_FIELDS + ",createdAt"  # _since_flip's read: when each run on a Ready PR's tip was created
FLIP_QUERY = ("query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest("
              "number:$number){timelineItems(last:1,itemTypes:[READY_FOR_REVIEW_EVENT]){nodes{... on "
              "ReadyForReviewEvent{createdAt}}}}}}")  # the PR's latest Ready flip, as GitHub recorded it
LOOK_FOR, LOOK_STEP = _cloud_wait(60), _cloud_wait(5)  # seconds: Look's whole poll, and one sleep of it
# Every workflow file's text at the PR's tip, its base and the default branch, and whether each commit resolved: GitHub
# runs pull_request workflows from the merge of head and base, pull_request_target ones from the default branch.
WORKFLOWS_QUERY = (
    "query($owner:String!,$name:String!,$tip:String!,$base:String!,$tipw:String!,$basew:String!){"
    "repository(owner:$owner,name:$name){tip:object(expression:$tip){oid} base:object(expression:$base){oid} "
    "head:object(expression:\"HEAD\"){oid} tipw:object(expression:$tipw){...w} basew:object(expression:$basew){...w} "
    "headw:object(expression:\"HEAD:.github/workflows\"){...w}}} "
    "fragment w on Tree{entries{name object{... on Blob{text isTruncated}}}}")
ON_KEY = re.compile(r"""(['"]?)on\1[ \t]*:(?=[ \t]|$)""", re.I)  # matched at a line's start: the top-level `on:`
TOP_KEY = re.compile(r"[^\s#,\[\]{}-].*?:(?:\s|$)")  # matched at a line's start: the next top-level key
TIP_EVENTS = re.compile(r"\b(?:push|create|pull_request\w*|deployment\w*)\b", re.I)  # a run of these is on the tip's sha
# What _events cannot follow: a flow map, an escape, a merge key, an alias (never cron's `*`).
UNTOLD = re.compile(r"""[{\\]|<<|(?:^|[\s,\[:])\*(?!/\d)[^\s*,'"\]]""", re.M)


def repo_args(url) -> list:
    """`--repo [HOST/]OWNER/REPO` for the PR `url` names (pr_key), so the read never guesses from the checkout's
    remotes; [] for a URL naming no PR."""
    key = pr_key(url)
    if key is None:
        return []
    host, owner, repo, _n = key
    return ["--repo", f"{owner}/{repo}" if host == "github.com" else f"{host}/{owner}/{repo}"]


def _runs(argv: list, cwd, fields=RUN_FIELDS) -> tuple:
    """`(runs, None)` from one `gh run list <argv> --json <fields>` (a list of dicts), else `(None, why)`."""
    out, why = _gh(["run", "list", *argv, "--json", fields], cwd=cwd)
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


def _clears(start: float) -> str:
    """The minute a stop clears, CI_BOUND after `start`, rounded up: a rerun at the minute shown is past the bound."""
    return datetime.fromtimestamp(math.ceil((start + CI_BOUND) / 60) * 60).astimezone().isoformat(timespec="minutes")


class Look:
    """The one bounded poll of a stop on something GitHub shows within seconds (a run after a Ready flip or a push, a
    PR's pushed head): `again(start, what)` prints once that it is looking again, sleeps LOOK_STEP and is True, until
    LOOK_FOR after `start` (the flip or the push, epoch seconds) or after its own first call; then, and with no `start`
    known, False. So a rerun minutes later polls no more, and one Look shared by several PRs waits a minute in all."""

    def __init__(self, step: str):
        self.step, self.began = step, None

    def again(self, start, what: str) -> bool:
        if start is None:
            return False
        now = time.monotonic()
        left = LOOK_FOR - max(time.time() - start, 0 if self.began is None else now - self.began)
        if left <= 0:
            return False
        if self.began is None:
            self.began = now
            print(f"{self.step}: {what}: looking again, for at most a minute", flush=True)
        time.sleep(min(LOOK_STEP, left))
        return True


def _past_bound(*starts) -> bool:
    """True when the latest known clock start is CI_BOUND or more ago; False with none known (it waits)."""
    known = [s for s in starts if s is not None]
    return bool(known) and time.time() - max(known) >= CI_BOUND


def pr_ci(entry: dict, data: dict, view=None, look=None) -> tuple:
    """`(ci, detail)` for a PR entry (module text): green, red (the failed or cancelled checks), pending (what runs, or
    why its tip has none yet; CONFLICT for a conflicting PR), none (no CI; `no run started in 10 min` past the bound) or
    unknown (gh could not answer: the why). `view` is the reread's `gh pr view` answer (headRefOid, mergeable,
    updatedAt). A PR the engine read as Ready after recording it a draft (_flipped) whose checks read green, or red
    from cancelled checks only, is read once more against the runs on its tip (_since_flip): `gh pr checks` lists the
    newest check per name, so right after the flip it still lists the draft run's, which may have run only the units
    its diff selected. Any other PR (no `ready_at`, or recorded Ready: no draft run on it) reads as before. With `look`
    (a Look; none on a dry run) a tip with no run yet is read again until one is listed or the poll ends."""
    cwd, memo = _pr_entry_path(entry, data), {}
    while True:
        memo.pop("since", None)  # set by the read when it found no run yet: when the flip or the push was
        ci, detail = _pr_ci_read(entry, view or {}, cwd, memo)
        tip = str((view or {}).get("headRefOid") or entry.get("head") or "?")[:7]
        if look is None or not look.again(memo.get("since"), f"GitHub lists no run yet on {entry['url']}'s tip {tip}"):
            return ci, detail


def _pr_ci_read(entry: dict, view: dict, cwd, memo: dict) -> tuple:
    """One read of pr_ci's; `memo` keeps what a second one need not read again (_fresh) and says when to look again."""
    out, why = _gh(["pr", "checks", entry["url"], "--json", "name,bucket"], cwd=cwd, ok=(0, 8))
    if why is not None:
        return _fresh(entry, view, cwd, memo) if "no checks reported" in why.lower() else ("unknown", why)
    checks = _json_or_none(out)
    if not isinstance(checks, list):
        return "unknown", "gh pr checks answered no list"
    named = lambda buckets: [str(c.get("name")) for c in checks if isinstance(c, dict) and c.get("bucket") in buckets]
    flipped = _flipped(entry)
    if named(("fail", "cancel")):
        red = ("red", ", ".join(named(("fail", "cancel"))))
        return _since_flip(entry, view, cwd, red, memo) if flipped and not named(("fail",)) else red
    if named(("pending",)):
        return "pending", ", ".join(named(("pending",)))
    if checks and flipped:
        return _since_flip(entry, view, cwd, ("green", ""), memo)
    return ("green", "") if checks else _fresh(entry, view, cwd, memo)


def _flipped(entry: dict) -> bool:
    """True when the engine read the PR Ready after it recorded the PR (`ready_at` later than `opened_at`): it was a
    draft when `pr record --url` read it, so a draft run may be on its tip. A PR recorded Ready gets both stamps in that
    one `pr record`, at most a second apart; a draft flipped before it was recorded had its Ready run started by then.
    No `opened_at` (not a valid recorded entry): read as flipped."""
    ready, opened = _epoch(entry.get("ready_at")), _epoch(entry.get("opened_at"))
    return ready is not None and (opened is None or ready - opened > 1)


def _running(runs: list, tip) -> str:
    """The runs of `runs` not completed, each with its watch command; empty when none is."""
    return "; ".join(f"{r.get('workflowName')} {r.get('status')} on its tip {str(tip)[:7]} (run {r.get('databaseId')}): "
                     f"gh run watch {r.get('databaseId')} --exit-status" for r in runs if r.get("status") != "completed")


def _since_flip(entry: dict, view: dict, cwd, read: tuple, memo: dict) -> tuple:
    """pr_ci's `read` (green, or red from cancelled checks only) for a PR whose Ready flip is recorded, checked against
    the runs on its tip (one `gh run list --commit <tip>` read):
    - a run on the tip not completed reads pending, naming it: the Ready run registered while the newest check per
      name is still the draft run's (its later jobs not queued yet), or the run that cancelled the draft run on the
      same sha (a PR's concurrency group), whose `cancel` checks are never red while it runs;
    - red from cancelled checks with every run on the tip completed, or no run on the tip at all (a check from outside
      Actions), reads `read`, as before;
    - a run on the tip created at or after the flip reads `read`. The flip is GitHub's time: the view's `updatedAt`
      first (at or after the flip, so a run created at or after it was too; no extra read), else the PR's latest
      ReadyForReviewEvent (one `gh api graphql` read; none: the PR opened Ready, every run on a Ready head: `read`);
    - a tip none of whose workflows that ran on it names `ready_for_review` (_runs_on_ready) reads `read` at once: no
      run comes on the flip;
    - none: pending, naming the flip and the time the wait ends, CI_BOUND after the flip; past it `read`, with a
      detail saying no run started after the flip, so a run that never comes is never waited on without end. A gh
      error, or an answer that is not a run list or a timeline, reads unknown."""
    tip = view.get("headRefOid") or entry.get("head")
    if not tip:
        return read
    runs, why = _runs(["--commit", str(tip), *repo_args(entry.get("url"))], cwd, TIP_RUN_FIELDS)
    if why is not None:
        return "unknown", why
    own = [r for r in runs if r.get("headSha") == tip]
    running = _running(own, tip)
    if running:
        return "pending", running
    if read[0] == "red" or not own:
        return read
    created = [t for t in (_epoch(r.get("createdAt")) for r in own) if t is not None]
    seen = _epoch(view.get("updatedAt"))
    if seen is not None and any(t >= seen for t in created) \
            or not _runs_on_ready(cwd, str(tip), {r.get("workflowName") for r in own}):
        return read
    flip, why = _flip(entry, cwd)
    if why is not None:
        return "unknown", why
    if flip is None or any(t >= flip for t in created):
        return read
    if time.time() - flip >= CI_BOUND:
        return read[0], (f"no run started on its tip {str(tip)[:7]} in {CI_BOUND // 60} min after its Ready flip: its "
                         f"checks are from runs created before it")
    memo["since"] = flip
    at = datetime.fromtimestamp(math.ceil((flip + CI_BOUND) / 60) * 60).astimezone().isoformat(timespec="minutes")
    shown = datetime.fromtimestamp(flip).astimezone().isoformat(timespec="seconds")
    return "pending", (f"no run on its tip {str(tip)[:7]} since its Ready flip at {shown} yet (the checks listed are "
                       f"from runs created before it, a draft's, which may have run only some units): this stop clears "
                       f"at {at} ({CI_BOUND // 60} min after the Ready flip GitHub recorded)")


def _runs_on_ready(cwd, tip: str, ran) -> bool:
    """False when the tip's tree is in the checkout at `cwd` and no workflow file of it that names `ready_for_review`
    is one that ran on the tip (`ran`: the runs' workflow names, each file's top-level `name:`, else its path, as GitHub
    names it): no run starts on the Ready flip, so none is waited for. A workflow that did not run on the draft tip (a
    `paths:` filter) does not run on the flip either: the PR's diff is the same. Local reads only (`git grep`, `git
    show`). True when one ran and names it, or the tree cannot be read here: then the flip's run is waited for, bounded."""
    if cwd is None:
        return True
    proc = _git(["grep", "-l", "-F", "ready_for_review", tip, "--", ".github/workflows"], cwd=cwd, check=False)
    if proc.returncode != 0:
        return proc.returncode != 1
    for line in proc.stdout.splitlines():
        path = line[len(tip) + 1:] if line.startswith(f"{tip}:") else line
        text = _git(["show", f"{tip}:{path}"], cwd=cwd, check=False).stdout
        named = re.search(r"^name:[ \t]*(['\"]?)(.*?)\1[ \t]*(?:#.*)?$", text, re.M)
        if (named.group(2) if named else path) in ran or path in ran:
            return True
    return False


def _flip(entry: dict, cwd) -> tuple:
    """`(epoch, None)`: the PR's latest Ready flip as GitHub recorded it (its last ReadyForReviewEvent, one read-only
    `gh api graphql` query); `(None, None)`: it has none (opened Ready); `(None, why)`: gh could not answer."""
    key = pr_key(entry.get("url"))
    if key is None:
        return None, "its URL names no PR, so its Ready flip cannot be read"
    host, owner, repo, number = key
    out, why = _gh(["api", "graphql", *([] if host == "github.com" else ["--hostname", host]), "-f",
                    f"query={FLIP_QUERY}", "-f", f"owner={owner}", "-f", f"name={repo}", "-F", f"number={number}"],
                   cwd=cwd)
    if why is not None:
        return None, why
    try:
        nodes = json.loads(out)["data"]["repository"]["pullRequest"]["timelineItems"]["nodes"]
    except (ValueError, KeyError, TypeError):
        nodes = None
    if not isinstance(nodes, list):
        return None, "gh api graphql answered no Ready-flip timeline"
    if not nodes:
        return None, None
    at = _epoch(nodes[-1].get("createdAt") if isinstance(nodes[-1], dict) else None)
    return (at, None) if at is not None else (None, "gh api graphql answered a Ready flip with no time")


def _events(text):
    """Whether a workflow file's `on:` names an event that can start a run on a PR's tip (TIP_EVENTS; its `paths` and
    `branches` filters not matched: a filtered workflow may run). None: cannot tell without a YAML parser."""
    lines = text.splitlines() if isinstance(text, str) else []
    at = [i for i, line in enumerate(lines) if ON_KEY.match(line)]
    if len(at) != 1:
        return None
    block = [lines[at[0]][ON_KEY.match(lines[at[0]]).end():]]
    for line in lines[at[0] + 1:]:
        if TOP_KEY.match(line):
            break
        block.append(line)
    body = "\n".join(re.sub(r"(^|[ \t])#.*", "", line) for line in block)
    if not re.search(r"\w", body) or body.count("[") != body.count("]") or UNTOLD.search(body):
        return None
    return bool(TIP_EVENTS.search(body))


def _workflow_texts(key, base: str, tip: str, cwd):
    """The text of every workflow file at `tip`, at `base` and on the default branch (one `gh api graphql` read; None
    for a text GitHub cut or does not give), else None: gh failed, or a commit or a folder of the three did not read."""
    host, owner, repo, _n = key
    names = {"owner": owner, "name": repo, "tip": tip, "base": f"refs/heads/{base}",
             "tipw": f"{tip}:.github/workflows", "basew": f"refs/heads/{base}:.github/workflows"}
    out, why = _gh(["api", "graphql", *([] if host == "github.com" else ["--hostname", host]), "-f",
                    f"query={WORKFLOWS_QUERY}", *(a for k, v in names.items() for a in ("-f", f"{k}={v}"))], cwd=cwd)
    try:
        got, texts = json.loads(out)["data"]["repository"] if why is None else None, []
        if got is None:
            return None
        for ref in ("tip", "base", "head"):
            if not got[ref]["oid"]:
                return None
            for e in got[f"{ref}w"]["entries"] if got[f"{ref}w"] is not None else []:  # none: no workflows folder there
                if e["name"].lower().endswith((".yml", ".yaml")):
                    blob = e["object"] or {}
                    texts.append(blob.get("text") if blob.get("isTruncated") is False else None)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return texts


def _starts(entry: dict, view: dict, cwd, tip, runs: list):
    """`(a run can start on the tip, one can start on a Ready flip)`, both True for whatever cannot be told; None when
    a read failed. Read from the three trees' workflow files (_workflow_texts), plus what no file shows: a `dynamic`
    run of GitHub's own among the branch's `runs`, and a ruleset's required workflow (its rule type is `workflows`;
    the 403 of a private repo on a free plan is an answer: no ruleset is in force there)."""
    key, base = pr_key(entry.get("url")), view.get("baseRefName") or entry.get("base")
    if key is None or not tip or not isinstance(base, str) or not base:
        return None
    if any(r.get("event") == "dynamic" for r in runs):
        return True, True
    texts = _workflow_texts(key, base, str(tip), cwd)
    if texts is None:
        return None
    told = [_events(t) for t in texts]
    starts = any(t is not False for t in told)
    flips = any(t is None for t in told) or any("ready_for_review" in t.lower() for t in texts)
    if starts and flips:
        return True, True
    host, owner, repo, _n = key
    out, why = _gh(["api", *([] if host == "github.com" else ["--hostname", host]),
                    f"repos/{owner}/{repo}/rules/branches/{quote(base, safe='')}?per_page=100"], cwd=cwd)
    if why is not None:
        return (starts, flips) if "http 403" in why.lower() and "upgrade to github" in why.lower() else None
    rules = _json_or_none(out)
    if not isinstance(rules, list) or not all(isinstance(r, dict) for r in rules):
        return None
    if len(rules) >= 100 or any(r.get("type") == "workflows" for r in rules):  # 100: a page may follow, unread
        return True, True
    return starts, flips


def _fresh(entry: dict, view: dict, cwd, memo=None) -> tuple:
    """pr_ci when gh reads no checks: the branch's run history (one read), else the repo's `pull_request` runs; where
    that would wait, the workflow files too (_starts, kept in `memo` once read)."""
    memo = {} if memo is None else memo
    tip, where = view.get("headRefOid") or entry.get("head"), "its branch's earlier tips had runs"
    runs, why = _runs(["--branch", str(entry.get("branch")), *repo_args(entry.get("url"))], cwd)
    if why is not None:
        return "unknown", why
    own = [r for r in runs if tip and r.get("headSha") == tip]
    running = _running(own, tip)
    if running:
        return "pending", running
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
    pushed = [s for s in (_committed(cwd, tip), _epoch(entry.get("updated_at"))) if s is not None]
    ready = _epoch(entry.get("ready_at"))  # what the engine recorded, never the live view's updatedAt
    past = ("none", f"no run started in {CI_BOUND // 60} min")
    if _past_bound(*pushed, ready):
        return past
    if memo.get("starts") is None:
        memo["starts"] = _starts(entry, view, cwd, tip, runs)
    starts, flips = memo["starts"] or (True, True)
    if not starts:
        return "none", (f"no workflow starts on a pull request: no file at its tip, its base or the default branch names "
                        f"an event that runs on it")
    counts = "its committer date, updated_at as pr record read it and ready_at"
    if ready is not None and not flips and _epoch(entry.get("updated_at")) is not None:
        ready, counts = None, ("its committer date and updated_at as pr record read it; its Ready flip starts no run: no "
                               "workflow names ready_for_review")
        if _past_bound(*pushed):
            return past
    runless = f"no run on its tip {str(tip or '?')[:7]} yet ({where})"
    clock = pushed + ([] if ready is None else [ready])
    if not clock:
        return "pending", runless
    # The poll counts from the flip itself: at or before the view's updatedAt; ready_at is when the engine first saw it.
    flip = [] if ready is None else [min(s for s in (ready, _epoch(view.get("updatedAt"))) if s is not None)]
    memo["since"] = max(pushed + flip)
    return "pending", (f"{runless}: this stop clears at {_clears(max(clock))} ({CI_BOUND // 60} min after the latest of "
                       f"{counts})")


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
        clears = "" if committed is None else f"at {_clears(committed)} "
        waits.append(f"{', '.join(missing)} not started yet on {tip[:7]} ({base}'s earlier tip ran {them}): read it "
                     f"(gh run list --commit {tip}{repo}); a `paths:` filter or `[skip ci]` may skip {them} on this "
                     f"commit: this stop clears {clears}({CI_BOUND // 60} min after its commit)")
    return waits, []
