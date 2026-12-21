"""The pr block's schema and readers (`phase_pr`, `pr_block_problems`), the PR target, base and diff refs, and
`pr branch`."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from wf_store import HOST_ROOT, NESTED, NESTED_REPO_NAME, ROOT, WORKFLOW_CMD
from wf_model import nested_repos, now_iso, read_json
from wf_stamp import write_json
from wf_ids import append_event
from wf_gitio import _git, _git_available, _git_operation_in_progress, _rev_parse
from wf_section import rebuild_index_and_state
from wf_phases import require_phase

from wf_repo_base import _phase_repo_path, _phase_repo_store, _repo_current_branch, _repo_default_branch
from wf_scope import product_pathspec, REPO_PATHSPEC


# ---------------------------------------------------------------------------
# P51 (PR rule v1): one PR per repo branch per phase.
#
# phase.json's `pr` block records each repo branch the phase's product commits ride on, its base
# and, once it opened on the operator's word after its preview (the `pr` skill's *Open on the word*; a
# phase recorded before previews opened a draft at its pass), its URL:
#
#     "pr": {"branches": [{"repo": null | "<repos-key name>", "branch": "<name>", "base": "<ref>",
#                          "url": null | "<url>", "recorded_at": "<iso>", "opened_at": null | "<iso>",
#                          # optional, read from GitHub (gh pr view) by pr sync and close; absent on a P51-era entry:
#                          "state": null | "draft|ready|merged|closed", "synced_at", "ready_at", "merged_at": null | "<iso>",
#                          # the draft's state, read by pr record --url (v102): what close compares the PR against
#                          "head": "<sha>", "updated_at": "<iso>", "comments": <n>, "ci": "green|red|pending|none|unknown",
#                          # the merge commit, read by pr sync and close from a merged PR's mergeCommit (0.40.0)
#                          "merge_sha": "<40 hex>"}],
#            "waived": null | {"note": "<why>", "at": "<iso>"}}
#
# `repo` is null on a single-repo host and at root; on a multi-repo host it names a `repos` entry. A phase created
# before P51 carries no block until `pr branch` records a branch. `pr check` measures a branch (size, body budgets,
# leaks, heading order); a pass with a recorded branch neither opened nor previewed, or an empty block on a phase that
# changed product files, prints `advice: pr_preview=due` (`_pr_preview_advice`). The operator's decided team-rule
# conflicts live in the nested marker's optional `pr_rules` key; the team's rules are read live.
#
# The previews: phase.json's top-level `previews` list, kept outside `pr` (whose keys are strict, so an older
# engine's check would refuse a new one there), holds one entry per recorded branch `pr preview` previewed, replaced
# in place: {"repo": <the branch entry's repo, verbatim>, "branch", "rel_path": null | "<project>/<file>.md" (the
# Library document), "path": null | "topics/pr-preview….md" (the local file), "title" (the PR title it showed),
# "body_sha256", "head", "at"}. close's reread opens a branch only while its body file and tip still match its entry
# (`preview_match`), with that title.
# ---------------------------------------------------------------------------

PR_BLOCK_KEYS = ("branches", "waived")
PR_BRANCH_KEYS = ("repo", "branch", "base", "url", "recorded_at", "opened_at")
# P52: the PR's lifecycle after the draft opened, read from GitHub by `pr sync` (the engine's only network
# read) and by nothing else: an entry without them (P51-era, or never synced) reads `unsynced`. `state=merged`
# alone releases the archive hold (`_phase_blocker_kinds`' kind "pr"); `ready_at` is stamped by the first read
# seeing it Ready (or merged), cleared by one seeing it a draft again.
# P144: `pr carve` writes `carved_from` on each branch it cut from the repo's one working branch: `{"component": <name>,
# "work": <the working head it carved>, "tip": <the branch tip it wrote>}` (a re-carve rebuilds every carved branch from
# scratch, and refuses only a commit on one that the working branch does not hold).
PR_BRANCH_OPTIONAL_KEYS = ("state", "synced_at", "ready_at", "merged_at", "head", "updated_at", "comments", "ci", "merge_sha",
                           "carved_from")
PR_CARVED_KEYS = ("component", "work", "tip")
PR_STATES = ("draft", "ready", "merged", "closed")
PR_CI_STATES = ("green", "red", "pending", "none", "unknown")
PR_WAIVED_KEYS = ("note", "at")
# Size has no default limit (D4 as amended): pr check prints the changed-line count as information, and
# only a team's own limit, read live from their rules and passed as `--limit <n>`, can make it warn.
PR_BODY_BUDGETS = (("first_screen", 1500), ("visible", 3500), ("whole", 6000))
PR_LOCKFILES = frozenset(("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock", "Pipfile.lock",
                          "Cargo.lock", "Gemfile.lock", "composer.lock", "go.sum"))
# A team's PR template, first hit wins: GitHub reads the file name case-insensitively in .github/, docs/
# and the root, then a lone file in .github/PULL_REQUEST_TEMPLATE/.
PR_TEMPLATE_DIRS = (".github", "docs", ".")
PR_TEMPLATE_NAME = "pull_request_template.md"
PR_TEMPLATE_MULTI_DIR = ".github/PULL_REQUEST_TEMPLATE"
PR_DEFAULT_HEADINGS = ("Summary", "Review", "What is changed", "Why", "Related issue")  # D3 as amended
PR_RULE_KEYS = ("rule", "choice", "note", "at")
PR_RULE_OPTIONAL_KEYS = ("repo",)  # a multi-repo host's decision about one repo's rule; absent or null = every repo
PR_RULE_CHOICES = ("team", "ours")
# P52: the record's optional `ownership` list -- one entry per repo, whether its PRs are a solo owner's (the
# close merges) or a team's (the close waits on their merge); written by `pr team --record`, read by pr_team_mode.
PR_OWNERSHIP_KEYS = ("repo", "mode", "evidence", "at")
PR_OWNERSHIP_MODES = ("solo", "team")
PR_PREVIEW_DUE = ("pr_preview=due -- when the review would pass: preview each branch (pr skill: Preview the branches: "
                  "pr preview <P>), then the gate or the pass; nothing is pushed or opened before the operator's word "
                  "(close's reread: Open on the word); whether it will reach the Library, read-only: pr preview <P> --check")
PREVIEW_KEYS = ("repo", "branch", "rel_path", "version", "path", "title", "shots", "body_sha256", "head", "at")
# The Library path form a preview's document has (`<project>/<date>-<slug>.md`): server/workspace_read.py's _REL_PATH,
# with no `.` or `..` segment. The local file is a phase-folder path, topics/pr-preview….md.
PREVIEW_REL_PATH_RE = re.compile(r"[^\s|`/]+(?:/[^\s|`/]+)+\.(?:md|html)")
PREVIEW_LOCAL_RE = re.compile(r"topics/pr-preview[A-Za-z0-9._-]*\.md")
# A screenshot the preview showed: its asset name (server/native/refs.py's ASSET_NAME_RE) and the engine's own copy,
# topics/pr-preview.<branch tag>.<hash of its bytes>.<ext> (wf_pr_preview.preview_copy: never changed once written),
# kept through a Library save so a re-preview shows it again.
ASSET_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
PREVIEW_SHOT_RE = re.compile(r"topics/pr-preview[A-Za-z0-9._-]*\.(?:png|jpg|gif|webp)")


def preview_rel_path_ok(rel) -> bool:
    """A Library document's path in the form a preview records (PREVIEW_REL_PATH_RE, no `.` or `..` segment)."""
    return isinstance(rel, str) and bool(PREVIEW_REL_PATH_RE.fullmatch(rel)) and not any(p in (".", "..") for p in rel.split("/"))


def preview_version_ok(version) -> bool:
    """The Library version a preview's save made: a whole number from 1 (never a bool)."""
    return type(version) is int and version >= 1


def preview_title_ok(title) -> bool:
    """A PR title as gh pr create --title posts it: non-empty text on one line, no control character."""
    return isinstance(title, str) and bool(title.strip()) and not any(ord(ch) < 32 or ord(ch) == 127 for ch in title)


def phase_previews(data) -> list:
    """The readable entries (objects) of phase.json's top-level `previews` list; [] when absent or malformed."""
    found = data.get("previews") if isinstance(data, dict) else None
    return [x for x in found if isinstance(x, dict)] if isinstance(found, list) else []


def latest_preview(data, entry: dict):
    """The last `previews` entry for this branch entry's (repo, branch), compared as stored; None when none."""
    found = [x for x in phase_previews(data) if x.get("repo") == entry.get("repo") and x.get("branch") == entry.get("branch")]
    return found[-1] if found else None


def preview_shots(entry):
    """[(name, path)] of a previews entry's `shots`, in order; None when the field is not that shape."""
    shots = entry.get("shots") if isinstance(entry, dict) else None
    if not isinstance(shots, list):
        return None
    out = []
    for s in shots:
        if not (isinstance(s, dict) and set(s) == {"name", "path"} and isinstance(s["name"], str) and isinstance(s["path"], str)
                and ASSET_NAME_RE.fullmatch(s["name"]) and PREVIEW_SHOT_RE.fullmatch(s["path"])) or s["name"] in dict(out):
            return None
        out.append((s["name"], s["path"]))
    return out


def previews_problems(previews, block) -> list:
    """Every way phase.json's top-level `previews` breaks its shape (empty when well-formed): a list of objects with
    exactly PREVIEW_KEYS, each naming a branch the `pr` block records (repo and branch, as stored), at most one per
    branch, `rel_path` null or in the Library path form with `version` the Library version its save made (null
    without a rel_path: every link opens that version), `path` null or topics/pr-preview….md, one of the two set,
    `title` one line of text, `shots` the screenshots it showed ([{name, path}], each name once, path a topics copy),
    `body_sha256` 64 and `head` 40 to 64 lowercase hex digits, `at` a timestamp string."""
    if not isinstance(previews, list):
        return [f"previews must be a list of preview entries (pr preview writes it), not {type(previews).__name__}"]
    recorded = {(e.get("repo"), e.get("branch")) for e in (block.get("branches") or [])
                if isinstance(e, dict)} if isinstance(block, dict) and isinstance(block.get("branches"), list) else set()
    problems, seen = [], set()
    for i, x in enumerate(previews):
        label = f"previews[{i}]"
        if not isinstance(x, dict):
            problems.append(f"{label} is not an object")
            continue
        gone = [k for k in PREVIEW_KEYS if k not in x]
        extra = sorted(str(k) for k in x if k not in PREVIEW_KEYS)
        if gone:
            problems.append(f"{label}: missing field(s) {', '.join(gone)}")
        if extra:
            problems.append(f"{label}: unknown field(s) {', '.join(extra)} (an entry has exactly {', '.join(PREVIEW_KEYS)})")
        key = (x.get("repo"), x.get("branch"))
        if key not in recorded:
            problems.append(f"{label}: {x.get('repo') or _pr_one_repo()}:{x.get('branch')} names no recorded PR branch "
                            f"(repo and branch as the pr block stores them)")
        elif key in seen:
            problems.append(f"{label}: {x.get('repo') or _pr_one_repo()}:{x.get('branch')} has more than one preview entry")
        seen.add(key)
        rel, path = x.get("rel_path"), x.get("path")
        if rel is not None and not preview_rel_path_ok(rel):
            problems.append(f"{label}.rel_path {rel!r} must be null or a Library path (<project>/<file>.md)")
        if "version" in x and not (preview_version_ok(x["version"]) if rel is not None else x["version"] is None):
            problems.append(f"{label}.version must be the Library version its save made (a whole number from 1) with a "
                            f"rel_path, else null")
        if path is not None and not (isinstance(path, str) and PREVIEW_LOCAL_RE.fullmatch(path)):
            problems.append(f"{label}.path {path!r} must be null or the local file topics/pr-preview….md")
        if rel is None and path is None and "rel_path" in x and "path" in x:
            problems.append(f"{label}: rel_path and path are both null (a preview is saved to the Library or written locally)")
        if not preview_title_ok(x.get("title")):
            problems.append(f"{label}.title must be the PR title it showed: one line of text")
        if "shots" in x and preview_shots(x) is None:
            problems.append(f"{label}.shots must be the screenshots it showed: a list of {{name, path}}, each name once, "
                            f"each path its copy topics/pr-preview….png (or .jpg, .gif, .webp)")
        if not (isinstance(x.get("body_sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", x["body_sha256"])):
            problems.append(f"{label}.body_sha256 must be the body file's sha256 (64 lowercase hex digits)")
        if not (isinstance(x.get("head"), str) and re.fullmatch(r"[0-9a-f]{40,64}", x["head"])):
            problems.append(f"{label}.head must be the previewed tip's full sha")
        if not (isinstance(x.get("at"), str) and x["at"].strip()):
            problems.append(f"{label}.at must be a timestamp string")
    return problems


def new_pr_block() -> dict:
    """A fresh `pr` block: no branch recorded, not waived."""
    return {"branches": [], "waived": None}


def phase_pr(data):
    """The phase's `pr` block when it is readable, else None: absent (a phase from before P51) or
    malformed (validate's error). Read the block only through this helper."""
    if not isinstance(data, dict):
        return None
    block = data.get("pr")
    if not isinstance(block, dict) or not isinstance(block.get("branches"), list):
        return None
    if not all(isinstance(e, dict) for e in block["branches"]):
        return None
    if block.get("waived") is not None and not isinstance(block.get("waived"), dict):
        return None
    return block


def _pr_registry_names():
    """The multi-repo registry's names when the marker's `repos` key holds entries, else None."""
    if NESTED is None or not isinstance(NESTED.get("repos"), list) or not NESTED["repos"]:
        return None
    return [r.get("name") for r in NESTED["repos"] if isinstance(r, dict)]


def pr_block_problems(block, repo_names=None) -> list:
    """Every way a phase.json `pr` block breaks its shape (empty when well-formed): exactly
    PR_BLOCK_KEYS; each branch entry PR_BRANCH_KEYS (plus the optional PR_BRANCH_OPTIONAL_KEYS) with the right types, a unique
    (repo, branch) pair, and a `repo` naming a registry entry whenever the marker has `repos`
    (`repo_names`), null otherwise; `waived` null or exactly PR_WAIVED_KEYS with a note."""
    if not isinstance(block, dict):
        return [f"has a non-object pr block {block!r}; expected {{\"branches\": [...], \"waived\": null}}"]
    problems = []
    missing = [k for k in PR_BLOCK_KEYS if k not in block]
    unknown = sorted(str(k) for k in block if k not in PR_BLOCK_KEYS)
    if missing:
        problems.append(f"pr: missing field(s) {', '.join(missing)}")
    if unknown:
        problems.append(f"pr: unknown field(s) {', '.join(unknown)} (the block has exactly {', '.join(PR_BLOCK_KEYS)})")
    branches = block.get("branches", [])
    if not isinstance(branches, list):
        problems.append("pr.branches must be a list of branch entries")
        branches = []
    seen = set()
    for i, entry in enumerate(branches):
        label = f"pr.branches[{i}]"
        if not isinstance(entry, dict):
            problems.append(f"{label} is not an object")
            continue
        gone = [k for k in PR_BRANCH_KEYS if k not in entry]
        extra = sorted(str(k) for k in entry if k not in PR_BRANCH_KEYS + PR_BRANCH_OPTIONAL_KEYS)
        if gone:
            problems.append(f"{label}: missing field(s) {', '.join(gone)}")
        if extra:
            problems.append(f"{label}: unknown field(s) {', '.join(extra)} (an entry has exactly {', '.join(PR_BRANCH_KEYS)}, "
                            f"and optionally {', '.join(PR_BRANCH_OPTIONAL_KEYS)})")
        state = entry.get("state")
        if state is not None and state not in PR_STATES:
            problems.append(f"{label}.state {state!r} must be null or one of {', '.join(PR_STATES)}")
        for key in ("synced_at", "ready_at", "merged_at", "head", "updated_at"):
            value = entry.get(key)
            if value is not None and not (isinstance(value, str) and value.strip()):
                problems.append(f"{label}.{key} must be null or a non-empty string")
        if entry.get("comments") is not None and not (type(entry["comments"]) is int and entry["comments"] >= 0):
            problems.append(f"{label}.comments must be null or a whole number (the draft's comment count)")
        if "merge_sha" in entry and not (isinstance(entry["merge_sha"], str) and re.fullmatch(r"[0-9a-f]{40}", entry["merge_sha"])):
            problems.append(f"{label}.merge_sha must be a merge commit's full sha (40 lowercase hex digits; only pr sync writes it)")
        if entry.get("ci") is not None and entry["ci"] not in PR_CI_STATES:
            problems.append(f"{label}.ci {entry['ci']!r} must be null or one of {', '.join(PR_CI_STATES)}")
        if state is not None and not entry.get("url"):
            problems.append(f"{label}: state is set but url is not (only pr sync writes state, and it reads the recorded url)")
        carved = entry.get("carved_from", {"component": "c", "work": "0" * 40, "tip": "0" * 40})
        if not (isinstance(carved, dict) and sorted(carved) == sorted(PR_CARVED_KEYS)
                and isinstance(carved["component"], str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", carved["component"])
                and all(isinstance(carved[k], str) and re.fullmatch(r"[0-9a-f]{40}", carved[k]) for k in ("work", "tip"))):
            problems.append(f"{label}.carved_from must be an object with exactly {', '.join(PR_CARVED_KEYS)}: a component's "
                            f"name and two full commit shas (only pr carve writes it)")
        repo = entry.get("repo")
        if repo is not None and not (isinstance(repo, str) and NESTED_REPO_NAME.fullmatch(repo)):
            problems.append(f"{label}.repo {repo!r} must be null or a registered repo's name")
        elif repo_names:
            if repo is None:
                problems.append(f"{label}.repo is null, but this multi-repo host registers repos ({', '.join(map(str, repo_names))}): name one")
            elif repo not in repo_names:
                problems.append(f"{label}.repo {repo!r} names no registered repo (registered: {', '.join(map(str, repo_names))})")
        elif repo is not None:
            problems.append(f"{label}.repo {repo!r}: this install has no repos registry, so repo is null (the host, or the root repo)")
        for key in ("branch", "base", "recorded_at"):
            value = entry.get(key)
            if key in entry and not (isinstance(value, str) and value.strip()):
                problems.append(f"{label}.{key} must be a non-empty string")
        branch = entry.get("branch")
        if isinstance(branch, str) and branch.strip() and re.search(r"\s", branch):
            problems.append(f"{label}.branch {branch!r} has whitespace")
        url = entry.get("url")
        if url is not None and not _pr_url_ok(url):
            problems.append(f"{label}.url {url!r} must be null or an http(s) URL")
        opened = entry.get("opened_at")
        if opened is not None and not (isinstance(opened, str) and opened.strip()):
            problems.append(f"{label}.opened_at must be null or a timestamp string")
        if (url is None) != (opened is None) and "url" in entry and "opened_at" in entry:
            problems.append(f"{label}: url and opened_at are set together (pr record writes both)")
        key = (repo, branch)
        if isinstance(branch, str):
            if key in seen:
                problems.append(f"{label}: {repo or _pr_one_repo()}:{branch} is recorded twice")
            seen.add(key)
    waived = block.get("waived")
    if waived is not None:
        if not isinstance(waived, dict) or sorted(waived) != sorted(PR_WAIVED_KEYS):
            problems.append(f"pr.waived must be null or an object with exactly {', '.join(PR_WAIVED_KEYS)}")
        else:
            if not (isinstance(waived.get("note"), str) and waived["note"].strip()):
                problems.append("pr.waived.note must be a non-empty string (why the phase needs no PR)")
            if not (isinstance(waived.get("at"), str) and waived["at"].strip()):
                problems.append("pr.waived.at must be a timestamp string")
    return problems


def _pr_url_ok(url) -> bool:
    if not isinstance(url, str) or not url.strip() or re.search(r"\s", url):
        return False
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _ensure_pr(data: dict) -> dict:
    """The phase's `pr` block, created on demand (how a phase from before P51 gets one), placed right
    after `acceptance` (else appended). SystemExit on a malformed block: never overwrite it silently."""
    block = phase_pr(data)
    if block is not None:
        return block
    if "pr" in data:
        problems = pr_block_problems(data["pr"], _pr_registry_names())
        raise SystemExit(f"phase {data.get('id')} has a malformed pr block ({'; '.join(problems) or 'unreadable'}); "
                         f"fix phase.json first (run: {WORKFLOW_CMD} check --no-rebuild) -- nothing was written")
    block = new_pr_block()
    ordered = {}
    for key, value in data.items():
        ordered[key] = value
        if key == "acceptance":
            ordered["pr"] = block
    ordered.setdefault("pr", block)
    data.clear()
    data.update(ordered)
    return block


def _pr_one_repo() -> str:
    """The label of the one repo a single-repo install has: `host` in a nested install (the host beside
    its nested workflow repo), `root` at root (one repo, no host/nested split). A multi-repo host labels
    each entry by its registered repo's name instead."""
    return "host" if NESTED is not None else "root"


def _pr_label(entry: dict) -> str:
    return f"{entry.get('repo') or _pr_one_repo()}:{entry.get('branch')}"


def branch_key(data, entry: dict):
    """The branch a recorded entry's topics files are keyed by (P144): its branch once its repo records two or more
    branches, else None (one branch keeps today's names)."""
    block = phase_pr(data) or {}
    mates = [e for e in block.get("branches") or [] if e.get("repo") == entry.get("repo") and isinstance(e.get("branch"), str)]
    return entry.get("branch") if len(mates) >= 2 else None


def branch_slug(branch: str) -> str:
    """The filename slug a branch's topic files use (`topics/pr-body[-<repo>]--<slug>.md`): every character
    other than letters, digits, `.`, `_` and `-` becomes `-`, stripped of leading/trailing `-`."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", branch).strip("-") if branch else ""


def branch_slug_clash(branch: str, others):
    """The first branch in `others` (excluding `branch` itself) whose `branch_slug` collides with `branch`
    case-insensitively (matching case-insensitive filesystems like macOS APFS and Windows), else None."""
    key = branch_slug(branch).lower()
    return next((o for o in others if isinstance(o, str) and o != branch and branch_slug(o).lower() == key), None)


def topic_file(pdir: Path, kind: str, repo, branch=None) -> Path:
    """`topics/<kind>[-<repo>][--<branch slug>].md`: kind pr-body, pr-details or pr-preview (every topic file a branch
    keys, so pr check, pr preview and close read one name); `branch` from branch_key (`branch_slug`)."""
    slug = branch_slug(branch) if branch else ""
    return pdir / "topics" / f"{kind}{'-' + repo if repo else ''}{'--' + slug if slug else ''}.md"


def _pr_target(data: dict, repo_arg, cmd: str, store: bool = False) -> dict:
    """Where a PR command works: `{label, repo, path, default}`. A multi-repo host needs `--repo` (the
    registered repo's checkout, through `_phase_repo_path`, or `_phase_repo_store` when `store=True`
    for ref-only operations that never switch or read HEAD); a single-repo nested host is HOST_ROOT
    and a root install is ROOT, both refusing `--repo`. `default` is the registry's default_branch."""
    repos = nested_repos()
    if repos:
        names = [r["name"] for r in repos]
        if not repo_arg:
            raise SystemExit(f"{cmd}: this multi-repo host needs --repo <name> (registered: {', '.join(names)}) -- nothing was written")
        repo = next((r for r in repos if r["name"] == repo_arg), None)
        if repo is None:
            raise SystemExit(f"{cmd} --repo {repo_arg}: no registered repo has that name (registered: {', '.join(names)}) -- nothing was written")
        path, why = (_phase_repo_store if store else _phase_repo_path)(repo, data)
        if path is None:
            raise SystemExit(f"{cmd} --repo {repo_arg}: cannot be read here: {why} -- nothing was written")
        return {"label": repo_arg, "repo": repo_arg, "path": path, "default": repo.get("default_branch")}
    if repo_arg:
        raise SystemExit(f"{cmd} --repo: refused -- a multi-repo host only; a single-repo host or a root install has one repo: drop --repo")
    path = HOST_ROOT if NESTED is not None else ROOT
    if path is None or not _git_available(cwd=path):
        raise SystemExit(f"{cmd}: {path} is not inside a git work tree -- a PR branch needs one")
    return {"label": _pr_one_repo(), "repo": None, "path": path, "default": None}


def _pr_default_base(path: Path, configured=None):
    """The base a PR branch is recorded against when `--base` is not given: the repo's default branch
    NAME D (the registry's default_branch, else origin/HEAD's target, else main/master), what
    `gh pr create --base` takes, when `origin/D` or the local `D` exists. None when neither exists.
    Never fetched. A diff resolves the ref itself at check time (`_pr_diff_ref`)."""
    name = _repo_default_branch(path, configured) or "main"
    return name if _pr_diff_ref(path, name)[0] else None


def _pr_remotes(path: Path) -> list:
    """`git remote`'s names in `path`, longest first (so `a/b` matches before `a`)."""
    proc = _git(["remote"], cwd=path, check=False)
    names = [r.strip() for r in proc.stdout.splitlines() if r.strip()] if proc.returncode == 0 else []
    return sorted(names, key=len, reverse=True)


def _pr_ref_exists(path: Path, full: str) -> bool:
    return _git(["show-ref", "--verify", "--quiet", full], cwd=path, check=False).returncode == 0


def _pr_remote_branch(path: Path, ref: str):
    """`<x>` when `ref` (`<remote>/<x>` or `refs/remotes/<remote>/<x>`) names a remote-tracking ref of a
    remote `git remote` lists (origin/HEAD read through to its target), else None."""
    rest = ref[len("refs/remotes/"):] if ref.startswith("refs/remotes/") else ref
    for remote in _pr_remotes(path):
        if rest.startswith(remote + "/") and len(rest) > len(remote) + 1 and _pr_ref_exists(path, f"refs/remotes/{rest}"):
            name = rest[len(remote) + 1:]
            if name == "HEAD":
                proc = _git(["symbolic-ref", "-q", "--short", f"refs/remotes/{rest}"], cwd=path, check=False)
                target = proc.stdout.strip() if proc.returncode == 0 else ""
                return target[len(remote) + 1:] if target.startswith(remote + "/") and len(target) > len(remote) + 1 else None
            return name
    return None


def _pr_base_branch(path: Path, ref: str):
    """`(name, None)` or `(None, why)`: an explicit `--base` as the branch NAME `gh pr create --base`
    takes. A local branch stays as given (even one literally named `origin/foo`); a remote-tracking
    ref (`refs/remotes/<remote>/<x>` for a listed remote) records `<x>`; a sha or a tag is refused."""
    ref = ref.strip()
    if ref.startswith("refs/heads/") and _pr_ref_exists(path, ref):
        return ref[len("refs/heads/"):], None
    if _pr_ref_exists(path, f"refs/heads/{ref}"):
        return ref, None
    name = _pr_remote_branch(path, ref)
    if name:
        return name, None
    if _rev_parse(ref, cwd=path):
        return None, f"{ref} is a commit or a tag, not a branch -- a PR base must be a branch"
    return None, f"{ref} is not a branch in {path}"


def _pr_read_base(path, base):
    """A recorded base read as its branch NAME: a record from before P51-b1.S13 may hold a remote-tracking
    ref (`origin/main`), normalized here the way `pr branch` now writes it. Unchanged without a path."""
    if not isinstance(base, str) or path is None:
        return base
    if base.startswith("refs/heads/"):
        return base[len("refs/heads/"):]
    if _pr_ref_exists(path, f"refs/heads/{base}"):
        return base
    return _pr_remote_branch(path, base) or base


def _pr_diff_ref(path: Path, base):
    """`(full_ref, shown)` a diff of `base...branch` uses, resolved at check time: `origin/<base>` when
    that remote-tracking ref exists (what GitHub diffs the PR against), else the local `<base>`; an old
    record's own remote ref last. `(None, None)` when none exists."""
    if not isinstance(base, str) or not base.strip() or path is None:
        return None, None
    name = _pr_read_base(path, base)
    cands = [(f"refs/remotes/origin/{name}", f"origin/{name}"), (f"refs/heads/{name}", name)]
    if name != base:
        full = base if base.startswith("refs/") else f"refs/remotes/{base}"
        cands.append((full, base))
    for full, shown in cands:
        if _pr_ref_exists(path, full):
            return full, shown
    return None, None


def _pr_entry_path(entry: dict, data):
    """The shared git store checkout a recorded branch entry lives in (the host or root, or its
    registered repo via `_phase_repo_store`), or None. Callers use named refs, commits, or common
    git-dir state only (never `HEAD` or working-tree mutations)."""
    repo = entry.get("repo")
    if repo is None:
        return HOST_ROOT if NESTED is not None else ROOT
    reg = next((r for r in nested_repos() if r["name"] == repo), None)
    return _phase_repo_store(reg, data)[0] if reg else None


def _pr_shown_base(entry: dict, data):
    """An entry's base as printed: its branch name, an old record's remote prefix read away."""
    try:
        return _pr_read_base(_pr_entry_path(entry, data), entry.get("base"))
    except (OSError, SystemExit):
        return entry.get("base")


def _pr_branch_tip(path: Path, branch: str):
    """The ref holding `branch` in `path`: the local branch, else its origin copy, else None."""
    if _rev_parse(f"refs/heads/{branch}", cwd=path):
        return branch
    if _rev_parse(f"refs/remotes/origin/{branch}", cwd=path):
        return f"origin/{branch}"
    return None


def _pr_tracked_changes(path: Path, repo) -> list:
    """The tracked, uncommitted changes in `path` a branch switch would carry (untracked files belong to
    no branch). Product paths only: at root the workflow state (works/, docs/) is excluded, and a
    nested host excludes its nested workflow repo."""
    spec = REPO_PATHSPEC if repo is not None else product_pathspec()  # a single-repo host or root here
    proc = _git(["status", "--porcelain", "--untracked-files=no", "--", *spec], cwd=path, check=False)
    return [ln[3:] for ln in proc.stdout.splitlines() if len(ln) > 3]


def cmd_pr_branch(args: argparse.Namespace) -> None:
    """Cut or record the phase's PR branch in one repo's checkout, and record it in phase.json's `pr`
    block. The branch already checked out there is only recorded; `--base` on an already-recorded branch
    re-records its base with no switch (P52 stacking); an unrecorded existing branch that is not checked
    out is refused (switch to it, then re-run); otherwise `git switch --no-track -c <b> <base>`."""
    pdir = require_phase(args.phase)
    data = read_json(pdir / "phase.json")
    branch = (args.name or "").strip()
    held = phase_pr(data)
    rerecord = bool(args.base and held is not None and any(
        e.get("repo") == args.repo and e.get("branch") == branch for e in held["branches"]))
    target = _pr_target(data, args.repo, "pr branch", store=rerecord)
    path, label = target["path"], f"{target['label']}:{branch}"
    if not branch or _git(["check-ref-format", "--branch", branch], cwd=path, check=False).returncode != 0:
        raise SystemExit(f"pr branch --name {args.name!r}: not a valid branch name -- nothing was written")
    if "pr" in data and phase_pr(data) is None:
        _ensure_pr(data)  # raises: a malformed block is never overwritten
    if args.base:
        base, why = _pr_base_branch(path, args.base)
        if base is None:
            raise SystemExit(f"pr branch --base {args.base.strip()}: {why} -- nothing was written")
        cut_from = args.base.strip()
    else:
        base = _pr_default_base(path, target["default"])
        if base is None:
            raise SystemExit(f"pr branch: cannot find the default branch in {path} (no origin/HEAD, no main or master) -- "
                             f"pass --base <branch>; nothing was written")
        cut_from = _pr_diff_ref(path, base)[1]
    default_name = _repo_default_branch(path, target["default"])
    if branch in {base, args.base.strip() if args.base else base, default_name}:
        raise SystemExit(f"pr branch --name {branch}: that is the base or default branch itself; a PR branch carries the phase's "
                         f"product commits on top of it -- name a new one (the host's convention for branches) -- nothing was written")
    held = phase_pr(data)
    recorded = next((e for e in held["branches"] if e.get("repo") == target["repo"] and e.get("branch") == branch), None) if held else None
    if args.base and recorded is not None:
        # P52 stacking: a recorded branch's base is re-recorded in place -- no switch, no dirty-tree check,
        # checked out or not (nothing moves in the checkout); the lifecycle fields describe the same PR and stay.
        old = recorded.get("base")
        old_shown = _pr_read_base(path, old)
        recorded["base"] = base
        write_json(pdir / "phase.json", data)
        append_event("pr_branch_recorded", phase=args.phase, repo=target["repo"], branch=branch, base=base, old_base=old,
                     created=False, rerecorded=True)
        rebuild_index_and_state()
        print(f"pr_branch={label} base={base}")
        print(f"pr branch: {branch} base re-recorded from {old_shown}" + (" (unchanged)" if old_shown == base else "")
              + f" -- no switch; nothing moved in {path}")
        return
    if recorded is None and held is not None:
        clash = branch_slug_clash(branch, (e.get("branch") for e in held["branches"] if e.get("repo") == target["repo"]))
        if clash is not None:
            body = topic_file(pdir, "pr-body", target["repo"], branch).relative_to(pdir).as_posix()
            clash_body = topic_file(pdir, "pr-body", target["repo"], clash).relative_to(pdir).as_posix()
            same = f"both map to {body}" if body == clash_body else f"{body} collides with {clash_body} on case-insensitive filesystems"
            raise SystemExit(f"pr branch --name {branch}: body file key collides with already-recorded branch {clash} "
                             f"({same}); pick another branch name -- nothing was written")
    current = _repo_current_branch(path)
    created = False
    if current != branch:
        if _git_operation_in_progress(cwd=path):
            raise SystemExit(f"pr branch: {path} is mid-{_git_operation_in_progress(cwd=path)}; finish it first -- nothing was written")
        if _rev_parse(f"refs/heads/{branch}", cwd=path):
            raise SystemExit(f"pr branch: branch {branch} already exists in {path} and is not checked out there; switch to it, then re-run "
                             f"to record it:\n  git -C {path} switch {branch}\n  {WORKFLOW_CMD} pr branch {args.phase}"
                             f"{' --repo ' + target['repo'] if target['repo'] else ''} --name {branch}\nnothing was written")
        dirty = _pr_tracked_changes(path, target["repo"])
        if dirty:
            shown_files = ", ".join(dirty[:5]) + (f" (+{len(dirty) - 5} more)" if len(dirty) > 5 else "")
            raise SystemExit(f"pr branch: {path} has uncommitted tracked changes a switch would carry onto {branch}: {shown_files}; "
                             f"commit or stash them first -- nothing was written")
        _git(["switch", "--no-track", "-c", branch, cut_from], cwd=path)
        created = True
    block = _ensure_pr(data)
    entry = next((e for e in block["branches"] if e.get("repo") == target["repo"] and e.get("branch") == branch), None)
    if entry is None:
        entry = {"repo": target["repo"], "branch": branch, "base": base, "url": None, "recorded_at": now_iso(), "opened_at": None}
        block["branches"].append(entry)
        how = "created and recorded" if created else "recorded (already checked out)"
    else:
        if args.base:
            entry["base"] = base
        how = "already recorded" + (" (base updated)" if args.base else "")
    write_json(pdir / "phase.json", data)
    append_event("pr_branch_recorded", phase=args.phase, repo=target["repo"], branch=branch, base=entry["base"], created=created)
    rebuild_index_and_state()
    print(f"pr_branch={label} base={entry['base']}")
    print(f"pr branch: {branch} {how}" + (f" -- cut from {cut_from} with git switch --no-track -c" if created else "") + f" in {path}")
