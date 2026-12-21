"""A repo's confirmed components (P144): the nested marker's optional `components` key, its validator, the
proposal `pr components` prints, its `--record`, `component_of`, and the two `pr check` warnings read from it
(a branch crossing components, a title whose scope misses what the diff touches).

    "components": [{"repo": "<name>" | null,            # null on a single-repo host
                    "root": "shared" | "component",     # component: the root holds a build file and is one itself
                    "components": [{"name": "api", "paths": ["api/", "deploy/api/"]}, ...],
                    "evidence": "<what showed it>", "at": "<iso>",
                    "strict": true,                      # optional (P150), only `true`: the team allows one component per PR
                    "shared": ["api/migrations/", ...]}] # optional (P157), non-empty: shared paths inside a component

Under `strict`, `pr check` fails a branch touching two or more components and `pr carve` stops on a commit that does
(unless `--split`); a record without the key is the 0.57.0 shape, read as not strict.
Shared paths: with `root: shared` a file in no component's `paths` is shared and rides with any branch; with `root:
component` it is the root component's, named ROOT_NAME. `shared` names more: paths inside a component (every service's
migrations in one service's folder) that ride with any branch too. A path ending in `/` is a folder, any other a file;
the longest matching path, component or shared, wins (a deeper component path inside a shared folder wins it back),
and a winning shared path is shared before the root fallback. A record without `shared` reads as before it existed. A
malformed record (an empty components list among them) is a `check` error, never a marker problem: it only reads as no
record, so `pr check` falls back to `component_folders`, the one definition the proposal uses too. An engine older than
`shared` reads every record of a marker holding one as malformed, so as no record (as one older than `strict` does)."""
from __future__ import annotations

import posixpath
import re

from wf_store import NESTED, NESTED_MARKER, nested_marker_problems, NESTED_REPO_NAME, ROOT, shown, WORKFLOW_CMD
from wf_model import _one_line, now_iso, read_json
from wf_stamp import project_facts_mirror, write_json
from wf_ids import append_event
from wf_gitio import _git
from wf_pr import _pr_registry_names, _pr_target

COMPONENT_RECORD_KEYS = ("repo", "root", "components", "evidence", "at")
COMPONENT_RECORD_OPTIONAL_KEYS = ("strict", "shared")  # each written only when on / non-empty: a record without them
# stays readable by the engine before them
COMPONENT_ROOTS = ("shared", "component")
COMPONENT_BUILD_FILES = ("pyproject.toml", "go.mod", "package.json")  # a top-level folder holding one is a component
COMPONENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
ROOT_NAME = "root"  # the root component's name under `root: component`
TITLE_RE = re.compile(r"([A-Za-z]+)(?:\(([^()]*)\))?!?: \S")  # a conventional title's `type(scope): `


def component_folders(files) -> list:
    """The one definition of a component (the proposal's and `pr check`'s with no record): the sorted top-level
    folders of `files` (repo-relative paths) holding one of COMPONENT_BUILD_FILES, named as plain identifiers."""
    names = {f.split("/", 1)[0] for f in files if f.count("/") == 1 and posixpath.basename(f) in COMPONENT_BUILD_FILES}
    return sorted(n for n in names if COMPONENT_NAME.fullmatch(n))


def _path_problem(p) -> str | None:
    if not isinstance(p, str) or not p.strip("/").strip():
        return "is empty"
    if p.startswith("/") or "\\" in p or re.match(r"[A-Za-z]:", p):
        return "is absolute (paths are repo-relative)"
    bare = p.rstrip("/")
    if any(part in ("", ".", "..") for part in bare.split("/")):
        return "holds an empty, . or .. segment"
    return None


def components_problems(raw, label: str = "components") -> list:
    """Every way the marker's `components` value breaks its shape (empty when well-formed)."""
    if not isinstance(raw, list):
        return [f"{label} must be a list of per-repo component records"]
    problems, seen = [], set()
    names = _pr_registry_names()
    for i, entry in enumerate(raw):
        lab = f"{label}[{i}]"
        if not isinstance(entry, dict):
            problems.append(f"{lab} is not an object")
            continue
        gone = [k for k in COMPONENT_RECORD_KEYS if k not in entry]
        extra = sorted(str(k) for k in entry if k not in COMPONENT_RECORD_KEYS + COMPONENT_RECORD_OPTIONAL_KEYS)
        if gone:
            problems.append(f"{lab}: missing field(s) {', '.join(gone)}")
        if extra:
            problems.append(f"{lab}: unknown field(s) {', '.join(extra)} (a record has exactly {', '.join(COMPONENT_RECORD_KEYS)}, "
                            f"and optionally {', '.join(COMPONENT_RECORD_OPTIONAL_KEYS)})")
        if "strict" in entry and entry["strict"] is not True:
            problems.append(f"{lab}.strict {entry['strict']!r} must be true (a record that is not strict has no strict key: "
                            f"pr components --record --no-strict removes it)")
        repo = entry.get("repo")
        if repo is not None and not (isinstance(repo, str) and NESTED_REPO_NAME.fullmatch(repo)):
            problems.append(f"{lab}.repo {repo!r} must be null or a registered repo's name")
        elif repo is not None and names is None:
            problems.append(f"{lab}.repo {repo!r}: this install has no repos registry, so repo is null")
        elif repo is None and names is not None:
            problems.append(f"{lab}.repo is null, but this multi-repo host names each repo (registered: {', '.join(map(str, names))})")
        elif repo is not None and repo not in names:
            problems.append(f"{lab}.repo {repo!r} names no registered repo (registered: {', '.join(map(str, names))})")
        if repo in seen:
            problems.append(f"{lab}: {repo or 'the repo'} is recorded twice (one record per repo; a re-record replaces it)")
        seen.add(repo)
        if "root" in entry and entry["root"] not in COMPONENT_ROOTS:
            problems.append(f"{lab}.root {entry['root']!r} is not one of {', '.join(COMPONENT_ROOTS)}")
        for key in ("evidence", "at"):
            if key in entry and not (isinstance(entry[key], str) and entry[key].strip()):
                problems.append(f"{lab}.{key} must be a non-empty string")
        comps = entry.get("components")
        shared = entry.get("shared")
        if "shared" in entry and not (isinstance(shared, list) and shared):
            problems.append(f"{lab}.shared must be a non-empty list of repo-relative paths (a record with no shared path has no "
                            f"shared key: pr components --record --no-shared removes it)")
            shared = None
        if "components" in entry and not isinstance(comps, list):
            problems.append(f"{lab}.components must be a list of {{name, paths}}")
            continue
        if "components" in entry and not comps:
            problems.append(f"{lab}.components is empty (a repo with no component folder is one component: it needs no record, "
                            f"or name them with --component NAME=PATH)")
        cnames, cpaths = set(), set()
        for j, comp in enumerate(comps or []):
            clab = f"{lab}.components[{j}]"
            if not isinstance(comp, dict) or sorted(comp) != ["name", "paths"]:
                problems.append(f"{clab} must be an object with exactly name and paths")
                continue
            name = comp["name"]
            if not (isinstance(name, str) and COMPONENT_NAME.fullmatch(name)):
                problems.append(f"{clab}.name {name!r} is not a plain identifier (letters, digits, - and _)")
            elif name in cnames or (name == ROOT_NAME and entry.get("root") == "component"):
                problems.append(f"{clab}.name {name!r} is used twice" + (" (the root component is root)" if name == ROOT_NAME else ""))
            cnames.add(name)
            if not isinstance(comp["paths"], list) or not comp["paths"]:
                problems.append(f"{clab}.paths must be a non-empty list of repo-relative paths")
                continue
            for p in comp["paths"]:
                why = _path_problem(p)
                if why:
                    problems.append(f"{clab}.paths: {p!r} {why}")
                elif p.rstrip("/") in cpaths:
                    problems.append(f"{clab}.paths: {p!r} repeats another component's path")
                else:
                    cpaths.add(p.rstrip("/"))
        spaths = set()
        for p in shared or []:
            why = _path_problem(p)
            if why:
                problems.append(f"{lab}.shared: {p!r} {why}")
            elif p.rstrip("/") in spaths:
                problems.append(f"{lab}.shared: {p!r} is repeated")
            elif p.rstrip("/") in cpaths:
                problems.append(f"{lab}.shared: {p!r} repeats a component's path (a shared path lies inside one, or outside all)")
            else:
                spaths.add(p.rstrip("/"))
    return problems


def load_components() -> list:
    """The marker's `components` records; [] at root, when absent, or when malformed (validate reports it)."""
    raw = NESTED.get("components") if isinstance(NESTED, dict) else None
    if raw is None or components_problems(raw):
        return []
    return list(raw)


def component_record(repo):
    """The confirmed record for `repo` (None: a single-repo host's one repo), else None."""
    return next((r for r in load_components() if r.get("repo") == repo), None)


def is_strict(record) -> bool:
    """The team allows one component per PR (the record's `strict: true`)."""
    return isinstance(record, dict) and record.get("strict") is True


def _hit(p: str, path: str) -> bool:
    return path.startswith(p) if p.endswith("/") else (path == p or path.startswith(p + "/"))


def component_of(record: dict, path: str):
    """The component a repo-relative file belongs to under `record`: the component path or `shared` path prefixing it
    (the longest wins), a component's its name and a shared one's None; with neither, ROOT_NAME under `root:
    component`, else None (shared)."""
    best, best_len, found = None, -1, False
    for comp in record.get("components") or []:
        for p in comp["paths"]:
            if _hit(p, path) and len(p) > best_len:
                best, best_len, found = comp["name"], len(p), True
    for p in record.get("shared") or []:
        if _hit(p, path) and len(p) > best_len:
            best, best_len, found = None, len(p), True
    if not found and record.get("root") == "component":
        return ROOT_NAME
    return best


def components_validate(errors: list) -> None:
    """validate's rows for the record, where one exists: errors, never marker problems."""
    if isinstance(NESTED, dict) and "components" in NESTED:
        where = shown(ROOT / NESTED_MARKER)
        errors.extend(f"{where}: {p}" for p in components_problems(NESTED["components"]))


# --- pr check: the crossing and the title scope ---------------------------------------------------

def touched(record: dict, path, base: str, tip: str) -> list:
    """The record's components the changes `<base>...<tip>` touch, in record order (ROOT_NAME last)."""
    names = _git(["diff", "--name-only", "-z", "--no-renames", f"{base}...{tip}"], cwd=path, check=False)
    if names.returncode != 0:
        return []
    found = {component_of(record, n) for n in names.stdout.split("\0") if n} - {None}
    order = [c["name"] for c in record.get("components") or []] + [ROOT_NAME]
    return [n for n in order if n in found]


def title_scopes(title):
    """The scopes a conventional title names (`feat(api,web): ...` -> ["api", "web"], `feat: ...` -> []), or None
    when the title has no `type(scope): ` prefix (no scope line is drawn then)."""
    m = TITLE_RE.match((title or "").strip())
    if not m:
        return None
    return [s.strip() for s in (m.group(2) or "").split(",") if s.strip()]


def record_check_lines(record: dict, path, base: str, tip: str, title=None, title_from=None, phase=None) -> tuple:
    """`(lines, warn, fail)` for `pr check` on a repo with a record: `components=`, at two or more `component_warn=`
    (a strict record: `component_fail=`, a fail), and the title scope (`scope=ok` / `scope_warn=`) when a title is
    known and the diff touches a folder component."""
    comps = touched(record, path, base, tip)
    strict = is_strict(record)
    lines = [f"components={len(comps)}" + (f" {', '.join(comps)}" if comps else ""),
             f"component_record=confirmed at {str(record.get('at'))[:10]} root={record.get('root')}" + (" strict" if strict else "")]
    fail = strict and len(comps) >= 2
    warn = len(comps) >= 2 and not fail
    if fail:
        repo = record.get("repo")
        lines.append(f"component_fail={len(comps)} components in one branch ({', '.join(comps)}), and this repo's record is strict "
                     f"(one component per PR): carve it into one branch per component ({WORKFLOW_CMD} pr carve {phase or '<P>'}"
                     f"{' --repo ' + repo if repo else ''}; pr skill: reference/stack.md)")
    elif warn:
        lines.append(f"component_warn={len(comps)} components in one branch: consider one branch per component "
                     "(DECOMP can plan them)")
    folders = [c for c in comps if c != ROOT_NAME]
    scopes = title_scopes(title)
    if folders and scopes is not None:
        known = {c["name"] for c in record.get("components") or []}
        extra = [s for s in scopes if s in known and s not in folders]
        missing = [c for c in folders if c not in scopes]
        src = f" (the title from {title_from})" if title_from else ""
        if extra or missing:
            said = f"names {', '.join(extra)}, which the diff does not touch" if extra else ""
            left = f"leaves out {', '.join(missing)}, which it touches" if missing else ""
            lines.append(f"scope_warn=the title's scope {'; '.join(x for x in (said, left) if x)}{src}")
            warn = True
        else:
            lines.append(f"scope=ok{src}")
    return lines, warn, fail


# --- the proposal and the verb ---------------------------------------------------------------------

def tracked_files(path) -> list:
    proc = _git(["ls-files", "-z"], cwd=path, check=False)
    return [f for f in proc.stdout.split("\0") if f] if proc.returncode == 0 else []


def propose(path) -> dict:
    """Read-only: `{root, components, shared, evidence}` from the repo's tracked files (`git ls-files`): each top-level
    folder holding a build file is a component, a shared folder's same-named subfolder (`deploy/api/`) joins it, and the
    root is a component when it holds a build file itself."""
    files = tracked_files(path)
    builds = sorted(f for f in files if f.count("/") == 1 and posixpath.basename(f) in COMPONENT_BUILD_FILES)
    comps = {n: [f"{n}/"] for n in component_folders(files)}
    tops = sorted({f.split("/", 1)[0] + ("/" if "/" in f else "") for f in files})
    for top in (t for t in tops if t.endswith("/") and t[:-1] not in comps):
        for n in comps:
            if any(f.startswith(f"{top}{n}/") for f in files):
                comps[n].append(f"{top}{n}/")
    root_builds = [f for f in files if "/" not in f and f in COMPONENT_BUILD_FILES]
    shared = [t for t in tops if t.rstrip("/") not in comps]
    return {"root": "component" if root_builds else "shared",
            "components": [{"name": n, "paths": p} for n, p in comps.items()],
            "shared": shared, "evidence": ", ".join(root_builds + builds) or "no build file in a top-level folder"}


def _same(a: dict, b: dict) -> bool:
    def shape(r):  # `api` and `api/` read the same (a record written before bare folders gained their `/`)
        return r.get("root"), sorted((c["name"], sorted(p.rstrip("/") for p in c["paths"])) for c in r.get("components") or [])
    return shape(a) == shape(b)


def _print_record(prefix: str, rec: dict) -> None:
    for c in rec.get("components") or []:
        print(f"{prefix}component={c['name']} paths={', '.join(c['paths'])}")


def _print_shared(rec) -> None:
    """The record's own `shared` paths (inside a component), never the proposal's `shared=` (the complement)."""
    if isinstance(rec, dict) and rec.get("shared"):
        print(f"recorded_shared={', '.join(rec['shared'])}")


def _folder_slash(paths: list, files: list) -> list:
    """A path naming a tracked folder of `files` gains its `/`."""
    return [p + "/" if not p.endswith("/") and any(f.startswith(p + "/") for f in files) else p for p in paths]


def _parse_components(raw: list, files: list) -> list:
    """`--component NAME=PATH[,PATH...]` values into `[{"name", "paths"}]`; a path naming a tracked folder of
    `files` gains its `/`."""
    out = []
    for item in raw:
        name, sep, paths = item.partition("=")
        if not sep:
            raise SystemExit(f"pr components --component {item!r}: write NAME=PATH[,PATH...] (e.g. api=api/,deploy/api/) -- nothing was written")
        got = [p.strip() for p in paths.split(",") if p.strip()]
        out.append({"name": name.strip(), "paths": _folder_slash(got, files)})
    return out


def cmd_pr_components(args) -> None:
    """Bare, read-only: propose a repo's components and compare the proposal with the record. `--record` (the
    orchestrator's, after the operator's word): write the proposal, or the operator's `--component`s, as that repo's
    record, replacing its earlier one; `strict` and `shared` are kept unless `--strict` / `--no-strict`, `--shared` /
    `--no-shared` say otherwise, and any of those on an existing record without `--component` / `--root` is a toggle:
    the components and root are kept, only `strict`, `shared`, `at` and (with `--evidence`) `evidence` change."""
    target = _pr_target({}, args.repo, "pr components")
    found = propose(target["path"])
    rec = component_record(target["repo"])
    strict = args.strict  # None: keep the record's
    shared_arg = [p.strip() for item in (getattr(args, "shared", None) or []) for p in item.split(",") if p.strip()]
    no_shared = bool(getattr(args, "no_shared", False))
    on = " strict" if is_strict(rec) else ""
    if not args.record:
        if args.component or args.root or strict is not None or getattr(args, "shared", None) or no_shared:
            raise SystemExit("pr components: --component, --root, --strict / --no-strict and --shared / --no-shared belong to --record")
        print(f"pr_components={target['label']} components={len(found['components'])}"
              + (f" {', '.join(c['name'] for c in found['components'])}" if found["components"] else "") + f" root={found['root']}")
        _print_record("", found)
        print(f"shared={', '.join(found['shared']) or 'none'}")
        print(f"evidence=\"{found['evidence']}\"")
        if rec is None:
            print(f"recorded=none -- after the operator's word: {WORKFLOW_CMD} pr components"
                  f"{' --repo ' + target['repo'] if target['repo'] else ''} --record [--component NAME=PATH,...]")
        elif _same(rec, found):
            print(f"recorded=confirmed at {rec['at'][:10]}{on} (the same as this proposal)")
        else:
            print(f"recorded=confirmed at {rec['at'][:10]}{on}, differs from this proposal: the record stands (root={rec['root']})")
            _print_record("recorded_", rec)
        _print_shared(rec)
        return
    if getattr(args, "shared", None) and not shared_arg:
        raise SystemExit("pr components --record --shared: name at least one repo-relative path (--shared PATH[,PATH...]) "
                         "-- nothing was written")
    if NESTED is None:
        raise SystemExit("pr components --record: refused -- the record lives in the nested marker, and this install has none -- nothing was written")
    path = ROOT / NESTED_MARKER
    marker = read_json(path)
    old = marker.get("components")
    if old is not None and components_problems(old):
        raise SystemExit(f"pr components --record: {shown(path)}'s components are malformed; fix them first "
                         f"(run: {WORKFLOW_CMD} check --no-rebuild) -- nothing was written")
    prev = next((r for r in (old or []) if r.get("repo") == target["repo"]), None)
    toggle = (strict is not None or shared_arg or no_shared) and prev is not None and not (args.component or args.root)
    if toggle:  # only --component / --root re-record the components
        entry = {k: v for k, v in prev.items() if k not in ("strict", "shared")}
        entry["at"] = now_iso()
        entry["evidence"] = _one_line(args.evidence or "") or entry["evidence"]
        comps = entry["components"]
    else:
        comps = _parse_components(args.component, tracked_files(target["path"])) if args.component else found["components"]
        entry = {"repo": target["repo"], "root": args.root or found["root"], "components": comps,
                 "evidence": _one_line(args.evidence or "") or (found["evidence"] if not args.component else "the operator's components"),
                 "at": now_iso()}
    if is_strict(prev) if strict is None else strict:  # a re-record keeps it; --no-strict removes the key
        entry["strict"] = True
    shared = (_folder_slash(shared_arg, tracked_files(target["path"])) if shared_arg
              else None if no_shared else (prev or {}).get("shared"))  # a re-record keeps it; --no-shared removes the key
    if shared:
        entry["shared"] = shared
    kept = [r for r in (old or []) if r.get("repo") != entry["repo"]]
    marker["components"] = kept + [entry]
    problems = nested_marker_problems(marker) + components_problems(marker["components"])
    if problems:
        raise SystemExit(f"pr components --record: refused -- {'; '.join(problems)} -- nothing was written")
    write_json(path, marker)
    project_facts_mirror(marker)
    append_event("pr_components_recorded", repo=entry["repo"], components=[c["name"] for c in comps],
                 **({"strict": True} if is_strict(entry) else {}), **({"shared": entry["shared"]} if entry.get("shared") else {}))
    changed = ([f"strict {'on' if strict else 'off'}"] if strict is not None else []) + (
        ["shared set"] if shared_arg else ["shared removed"] if no_shared else [])
    did = ", ".join(changed) if toggle else "replaced" if len(kept) < len(old or []) else "recorded"
    kept_note = (", its components and root kept" + (", evidence replaced" if _one_line(args.evidence or "") else "")) if toggle else ""
    print(f"pr components: {did} -- {target['label']} root={entry['root']}{' strict' if is_strict(entry) else ''}{kept_note} ({shown(path)})")
    _print_record("", entry)
    _print_shared(entry)
