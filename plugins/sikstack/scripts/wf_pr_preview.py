"""`pr preview <P>`: each recorded branch's private, read-only preview, before anything reaches GitHub; and the
match close's reread opens a branch on (`preview_match`).

Per recorded branch (or the one --repo / --branch names) it composes one native Library document, the signed frame:
the title `PR preview: <PR title>`, the summary `<repo>, <branch> into <base>. Not pushed; nothing is on GitHub yet.`,
`## Pull request` (the title, the branch into its base, the counts, and the sentence that bounds the body), the branch's
body file verbatim (the one `pr check` reads: wf_pr.topic_file, topics/pr-body[-<repo>][--<branch>].md), `## Files
changed` (git diff --numstat <base>...<tip>) and `## Screenshots` (each --asset). It saves it Members-only (`--format
native --share members`) with the linked org's own Library key only (never another org's, never the newest saved), into
the workspace's own Library project (its name read from GET /api/usage, whose `projects[].id` is the link's
project_id), under a slug only this phase's branch has, so a re-preview is the next version of the same document and
never of another phase's or branch's; the entry records the version the save made and the printed URL opens exactly
that version (pinned_url), as the phase page's link does. With no link, no key for the linked org, or a project
/api/usage does not list, it writes the local file (preview_copy's name) and prints how to sign in,
with each branch's own re-preview line; a Library save that fails (a grammar refusal, a refused request, an answer
with no Library path or version) writes the same local file and names the save's own line, and an earlier Library document of the branch is no longer its
preview. (A linked workspace whose server is down is refused before this runs: nothing changes.) A re-preview keeps
every value the branch's preview recorded unless a flag replaces it: the title (--title, else the last previewed one,
else the phase name) and the screenshots (--asset replaces the set, --no-assets empties it, else the last previewed
ones), whose copies stay through a Library save. Every file an entry names (preview_copy: the branch's tag and a hash
of the bytes) never changes: a run adds files, records one top-level `previews` entry per branch, replaced in place
(wf_pr's schema), and only then removes the files the entry no longer names. It never pushes, opens a PR or runs gh: a branch opens on the operator's word, at close's reread, while its
body file and tip still match its preview.

`--check` (P157) answers, read-only, where a preview would go, from the same `_library_target` the save uses: one
`preview_target=library server=<s> org=<o> project=<name>` or `preview_target=local why=<why>` line, exit 0. It reads
no branch or body, writes nothing in the workspace and saves no document (its one Library request is GET /api/usage;
as with every Library verb, a knowledge CLI key not yet imported is copied into the machine's key file once)."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import shlex
import tempfile
import urllib.parse
from pathlib import Path

from wf_store import ROOT, ROOT_ENV, shown, WORKFLOW_CMD
from wf_model import _one_line, nested_repos, now_iso, read_json
from wf_stamp import engine_mutation, write_json
from wf_ids import append_event
from wf_gitio import _git, _rev_parse
from wf_section import rebuild_index_and_state
from wf_phases import require_phase
from wf_pr import (
    branch_key, latest_preview, phase_pr, preview_title_ok, _pr_branch_tip, _pr_diff_ref, _pr_entry_path, _pr_label,
    _pr_one_repo, _pr_shown_base, ASSET_NAME_RE, PREVIEW_LOCAL_RE, preview_rel_path_ok, preview_shots, preview_version_ok,
    previews_problems, topic_file,
)

PREVIEW_TAGS = ("pr-preview", "review")
SLUG_MAX = 80  # server/documents.py: slugify's cap
FILES_HEADING = "## Files changed {#files}"
SCREENSHOTS_HEADING = "## Screenshots {#screenshots}"
FIRST_COMMENT_HEADING = "## First comment {#first-comment}"
MEDIA_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}
LOGIN = "sikstack library login"

SEAMS = {
    "wf_cloud_boundary": (
        "cloud_has_capability",
    ),
}


def pr_body_file(pdir: Path, data: dict, entry: dict) -> Path:
    """The body file `pr check` reads for this branch (wf_pr_check), by the one rule: topics/pr-body[-<repo>].md, with
    `--<branch>` once its repo records two or more branches (wf_pr.branch_key, topic_file)."""
    return topic_file(pdir, "pr-body", entry.get("repo"), branch_key(data, entry))


def pr_details_file(pdir: Path, data: dict, entry: dict) -> Path:
    """The details file `pr check` scans and `close` posts as the PR's first comment: topics/pr-details[-<repo>].md,
    with `--<branch>` once its repo records two or more branches (wf_pr.branch_key, topic_file)."""
    return topic_file(pdir, "pr-details", entry.get("repo"), branch_key(data, entry))


def preview_line(P: str, entry: dict) -> str:
    """The command that previews this one branch, shell-quoted: a printed (re-)preview names its branch, so running it
    never re-saves another branch's preview."""
    repo = f" --repo {shlex.quote(entry['repo'])}" if entry.get("repo") else ""
    return f"{WORKFLOW_CMD} pr preview {P}{repo} --branch {shlex.quote(str(entry.get('branch')))}"


def _sha256(path: Path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def branch_tip(entry: dict, data: dict):
    """(the checkout, the branch's tip sha) -- the local branch, else its origin copy; the sha None when neither."""
    at = _pr_entry_path(entry, data)
    ref = _pr_branch_tip(at, entry.get("branch")) if at is not None and entry.get("branch") else None
    return at, (_rev_parse(ref, cwd=at) if ref else None)


def _preview_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-")


def _branch_tag(entry: dict) -> str:
    """8 hex digits of the exact (repo, branch): the part of a preview's names no alike repo or branch name shares."""
    return hashlib.sha256(f"{entry.get('repo') or ''}\0{entry.get('branch')}".encode()).hexdigest()[:8]


def _library_slug(phase: str, repo_label: str, entry: dict) -> str:
    """The document's slug: the phase, the repo and the branch, read, plus the branch's tag, so no other phase's or
    branch's preview (a reused or alike branch name, a long one cut) is ever its next version."""
    return _preview_slug(f"pr-preview-{phase}-{repo_label}-{entry['branch']}")[:SLUG_MAX - 9].rstrip("-") + "-" + _branch_tag(entry)


def preview_copy(topics: Path, entry: dict, blob: bytes, ext: str) -> Path:
    """The name of a file a preview records, a screenshot's copy or the local preview: topics/pr-preview.<tag>.<16 hex
    of the bytes' sha256><ext>. The name is the bytes, so a file an entry names never changes: a run only adds files
    and removes the earlier ones after its entry is written, and a run stopped anywhere leaves the earlier preview
    whole. The tag keeps two branches apart (the same image too), and no name the older rules made (`pr-preview.md`,
    `pr-preview-…`) is ever one."""
    return topics / f"pr-preview.{_branch_tag(entry)}.{hashlib.sha256(blob).hexdigest()[:16]}{ext}"


def _add(dest: Path, blob: bytes) -> None:
    """Write a preview_copy file whole (a temporary file, then a rename), unless it already holds these bytes."""
    if not dest.is_symlink() and dest.is_file() and dest.read_bytes() == blob:
        return
    engine_mutation(dest)
    fd, tmp = tempfile.mkstemp(dir=str(dest.parent), prefix=f"{dest.name.rsplit('.', 2)[0]}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(blob)
        os.replace(tmp, dest)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def preview_files(pdir: Path, earlier) -> list:
    """The files a previews entry holds in topics: its local file (a local entry), its screenshots' copies and any
    other file with its branch's tag (a stopped run's additions), which the caller removes, after writing the entry
    that no longer names them (a re-preview's replaced ones, a carve dropping the branch). Nothing else is named."""
    if not isinstance(earlier, dict):
        return []
    rel = earlier.get("path")
    local = [pdir / rel] if isinstance(rel, str) and PREVIEW_LOCAL_RE.fullmatch(rel) else []
    tagged = sorted((pdir / "topics").glob(f"pr-preview.{_branch_tag(earlier)}.*"))
    return list(dict.fromkeys(local + [pdir / path for _name, path in preview_shots(earlier) or []] + tagged))


# --- the reread's match (close) ------------------------------------------------------------------------------------

_BOUND_RE = re.compile(r"^(?:From .+ to .+|Everything up to Files changed) is the body, posted as written\.\n\n", re.M)
_SHOT_BLOCK_RE = r"```figure #shot-\d+\nsrc: [^\n]+\nalt: [^\n]+\ncaption: [^\n]+\nwidth: wide\n```"
_TAIL_FRAME_RE = re.compile(
    r"\n" + re.escape(FILES_HEADING) + r"\n\n"
    r"(?:No file changed\.|\| File \| Added \| Removed \|\n\|:--\|--:\|--:\|(?:\n\| [^\n]+ \|)+)"
    r"\n\n" + re.escape(SCREENSHOTS_HEADING) + r"\n\n"
    r"(?:None for this branch\.|" + _SHOT_BLOCK_RE + r"(?:\n\n" + _SHOT_BLOCK_RE + r")*)\n"
    r"(?=\Z|\n" + re.escape(FIRST_COMMENT_HEADING) + r"\n\n)"
)


def _local_holds_body(shown_doc: str, text: str) -> bool:
    """True when `shown_doc` holds `text` verbatim right after a matching body-bound line and immediately before a
    well-formed `## Files changed {#files}` + `## Screenshots {#screenshots}` tail frame (ending at EOF or followed by
    a non-empty `## First comment {#first-comment}` section)."""
    start = _BOUND_RE.search(shown_doc)
    if start is None or _bound_line(text) != start.group(0).rstrip("\n"):
        return False
    body_norm = text if text.endswith("\n") else text + "\n"
    if not shown_doc.startswith(body_norm, start.end()):
        return False
    pos = start.end() + len(body_norm)
    m = _TAIL_FRAME_RE.match(shown_doc, pos)
    if m is None:
        return False
    if m.end() == len(shown_doc):
        return True
    fc_prefix = f"\n{FIRST_COMMENT_HEADING}\n\n"
    return shown_doc.startswith(fc_prefix, m.end()) and bool(shown_doc[m.end() + len(fc_prefix):].strip())


def preview_match(pdir: Path, data: dict, entry: dict) -> tuple:
    """`(state, changed, latest)` for one unopened branch at close's reread: `none` (no well-formed preview entry),
    `match` (the body file's sha256 and the branch's tip equal its latest entry's), or `changed` (`changed` names what
    moved: its body file, its title, its tip). A local preview is read back too: the body its file holds must be the
    body file's bytes and its title the entry's, so an entry edited by hand opens nothing its file did not show."""
    latest = latest_preview(data, entry)
    if latest is None or previews_problems([latest], phase_pr(data)):
        return "none", [], None
    sha = _sha256(pr_body_file(pdir, data, entry))
    _at, tip = branch_tip(entry, data)
    changed = []
    body_same = sha is not None and sha == latest.get("body_sha256")
    if latest.get("rel_path") is None:
        try:
            shown_doc = (pdir / latest["path"]).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            shown_doc = ""
        if f"\ntitle: {json.dumps('PR preview: ' + latest['title'], ensure_ascii=False)}\n" not in shown_doc.split("\n---\n", 1)[0]:
            changed.append("its title")
        if body_same:
            try:
                text = pr_body_file(pdir, data, entry).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                text = None
            body_same = text is not None and _local_holds_body(shown_doc, text)
    if not body_same:
        changed.append("its body file")
    if not (tip is not None and tip == latest.get("head")):
        changed.append("its tip")
    changed = [c for c in ("its body file", "its title", "its tip") if c in changed]
    return ("changed" if changed else "match"), changed, latest


# --- composing the preview -----------------------------------------------------------------------------------------

def _h2s(body: str) -> list:
    """The body's level-2 headings outside fences, their `{#id}` dropped."""
    out, fence = [], None
    for line in body.splitlines():
        m = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if m:
            if fence is None:
                fence = m.group(1)
            elif m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        if fence is None:
            h = re.match(r"^## +(.+?)\s*(?:\{#[^}]*\})?\s*$", line)
            if h:
                out.append(h.group(1))
    return out


def _bound_line(body: str) -> str:
    heads = _h2s(body)
    return (f"From {heads[0]} to {heads[-1]} is the body, posted as written." if heads
            else "Everything up to Files changed is the body, posted as written.")


def _numstat(at: Path, diff_ref: str, tip: str) -> list:
    """[(path, added, removed)] of `git diff --numstat --no-renames <base>...<tip>` (a binary file: `-`)."""
    proc = _git(["diff", "--numstat", "--no-renames", "-z", f"{diff_ref}...{tip}"], cwd=at, check=False)
    rows = []
    for tok in (proc.stdout.split("\0") if proc.returncode == 0 else []):
        parts = tok.split("\t", 2)
        if len(parts) == 3 and parts[2]:
            rows.append((parts[2], parts[0], parts[1]))
    return rows


def _cell(path: str) -> str:
    safe = path.replace("|", "\\|")
    return f"`{safe}`" if "`" not in safe else safe


def compose(*, title: str, repo_label: str, branch: str, base: str, commits: int, rows: list, body: str,
            shots: list, details: str = "") -> str:
    """The signed native frame around the body, which is kept byte for byte; when `details` is non-empty, appends it
    under `## First comment {#first-comment}` after `## Screenshots {#screenshots}`."""
    added = sum(int(a) for _p, a, _r in rows if a.isdigit())
    removed = sum(int(r) for _p, _a, r in rows if r.isdigit())
    bound = _bound_line(body)
    summary = f"{repo_label}, {branch} into {base}. Not pushed; nothing is on GitHub yet."
    head = ["---", f"title: {json.dumps('PR preview: ' + title, ensure_ascii=False)}", "format: native", "syntax: 1",
            "lang: en", f"summary: {json.dumps(summary, ensure_ascii=False)}", "---"]
    pr = ["## Pull request {#pull-request}", "",
          f"- Title: **{title}**",
          f"- Branch: `{branch}` into `{base}`, in {repo_label}",
          f"- {commits} commit{'' if commits == 1 else 's'}, {len(rows)} file{'' if len(rows) == 1 else 's'}, "
          f"+{added} −{removed}", "", bound, ""]
    files = [FILES_HEADING, ""]
    if rows:
        files += ["| File | Added | Removed |", "|:--|--:|--:|"]
        files += [f"| {_cell(p)} | {'binary' if a == '-' else a} | {'' if r == '-' else r} |" for p, a, r in rows]
    else:
        files.append("No file changed.")
    out = "\n".join(head) + "\n" + "\n".join(pr) + "\n" + body + ("" if body.endswith("\n") else "\n")
    out += "\n" + "\n".join(files) + f"\n\n{SCREENSHOTS_HEADING}\n\n"
    if not shots:
        out += "None for this branch.\n"
    else:
        blocks = [f"```figure #shot-{i}\nsrc: {name}\nalt: {json.dumps('Screenshot: ' + name.replace('-', ' '))}\n"
                  f"caption: {json.dumps(name)}\nwidth: wide\n```" for i, (name, _path, _media) in enumerate(shots, 1)]
        out += "\n\n".join(blocks) + "\n"
    if details and details.strip():
        out += f"\n{FIRST_COMMENT_HEADING}\n\n{details}" + ("" if details.endswith("\n") else "\n")
    return out


def _shots(values: list) -> list:
    """[(name, bytes, media type)] for each `--asset NAME=PATH` (a png, jpeg, webp or gif by its first bytes), read
    whole before anything is written, so a path that is the preview's own copy is read, never copied onto itself."""
    from wf_library_native import sniff_media_type
    out, seen = [], set()
    for value in values or []:
        name, sep, raw = value.partition("=")
        name = name.strip()
        if not sep or not ASSET_NAME_RE.fullmatch(name) or not raw.strip():
            raise SystemExit(f"pr preview --asset {value!r}: write NAME=PATH (NAME: letters, digits, '.', '_' and '-') "
                             f"-- nothing was written")
        if name.lower() in seen:  # case-blind: close copies each to <name><ext>, one file on a case-blind disk
            raise SystemExit(f"pr preview --asset {name!r} is given twice (names compare case-blind) -- nothing was written")
        seen.add(name.lower())
        path = Path(raw.strip()).expanduser()
        try:
            blob = path.read_bytes()
        except OSError as exc:
            raise SystemExit(f"pr preview --asset {name}: cannot read {raw.strip()} ({exc.strerror or exc}) -- nothing was written")
        media = sniff_media_type(blob[:16])
        if media is None:
            raise SystemExit(f"pr preview --asset {name}: {raw.strip()} is not a png, jpeg, webp or gif -- nothing was written")
        out.append((name, blob, media))
    return out


def _kept_shots(pdir: Path, P: str, entry: dict, earlier) -> list:
    """The screenshots the branch's last preview showed, as _shots gives them, read from their topics copies: a
    re-preview with neither --asset nor --no-assets shows them again. One that is gone refuses the run (nothing written)."""
    from wf_library_native import sniff_media_type
    out = []
    for name, rel in preview_shots(earlier) or []:
        try:
            blob = (pdir / rel).read_bytes()
        except OSError:
            blob = b""
        media = sniff_media_type(blob[:16])
        if media is None:
            raise SystemExit(f"pr preview {P}: {_pr_label(entry)}'s screenshot {name} ({rel}) is gone: pass the branch's "
                             f"screenshots with --asset NAME=PATH, or --no-assets for none -- nothing was written")
        out.append((name, blob, media))
    return out


# --- where it is saved ---------------------------------------------------------------------------------------------

def _link() -> dict:
    """This checkout's [cloud] table (config.toml beside the workspace this command runs in), {} when unlinked."""
    from wf_library_core import checkout_link
    saved = os.environ.get(ROOT_ENV)
    os.environ[ROOT_ENV] = str(ROOT)
    try:
        return checkout_link() or {}
    finally:
        if saved is None:
            os.environ.pop(ROOT_ENV, None)
        else:
            os.environ[ROOT_ENV] = saved


def _library_target() -> tuple:
    """(server, the linked org, the project's Library name, None, Credential) when the preview can be saved in this
    workspace's own Library project, else (None, None, None, why, None) -- the why says what is missing. Prefers the
    linked org's saved key in library-keys.json (ignoring SIKSTACK_LIBRARY_KEY / KB_API_TOKEN when the saved key works
    and lists project_id); if no saved key exists for the org (or it fails and a different env key is set), tries the
    env key against GET /api/usage?days=1 and accepts it only when `projects[].id` holds the link's project_id
    (retaining the saved key's failure reason if both fail)."""
    import wf_library
    from wf_library_core import (
        apex, checked_server, Credential, import_knowledge, KEY_ENV, key_file, LibraryUnreachable,
        OLD_KEY_ENV, pick_entry, read_keys, server_entries,
    )
    link = _link()
    org, project_id = link.get("org_id"), link.get("project_id")
    if not (link.get("server") and org and project_id):
        return None, None, None, "this workspace is not linked to sikstack (sikstack link), so it has no Library project", None
    server, refused = checked_server(apex(str(link["server"]).rstrip("/")), "the link's server")
    if refused:
        return None, None, None, refused, None
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            keys = read_keys()
            if import_knowledge(server, keys) is not None:
                keys = read_keys()
    except SystemExit as exc:
        return None, None, None, f"no Library key for this workspace's org ({org}) here ({_one_line(str(exc.code))})", None

    def _probe(cred):
        try:
            answer = wf_library.library_call(cred, "GET", "/api/usage", params={"days": 1})
        except LibraryUnreachable as exc:
            return None, f"the Library could not be reached to find this workspace's project ({exc})"
        if not 200 <= answer.status < 300 or not isinstance(answer.payload, dict):
            return None, f"the Library key for this workspace's org was refused ({wf_library.refusal(cred, answer)})"
        projects = answer.payload.get("projects")
        name = next((p.get("name") for p in (projects if isinstance(projects, list) else [])
                     if isinstance(p, dict) and str(p.get("id")) == str(project_id) and isinstance(p.get("name"), str)), None)
        if not name:
            return None, (f"the Library key here does not list this workspace's project ({project_id}): it is "
                          f"another org's, or the project is gone")
        return name, None

    saved_cred, saved_why = None, None
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            entry, _why = pick_entry(keys, server, str(org))
    except SystemExit as exc:
        saved_why = f"no Library key for this workspace's org ({org}) here ({_one_line(str(exc.code))})"
    else:
        if entry is not None:
            how = "the knowledge CLI's config, imported" if entry.get("imported_from") else "file"
            saved_cred = Credential(server, "the link's server", entry["key"].strip(), f"{how} ({key_file()})", entry)
        else:
            saved_why = f"no Library key for this workspace's org ({org}) is saved on this machine"
    if saved_cred is not None:
        name, saved_why = _probe(saved_cred)
        if name is not None:
            return server, str(org), name, None, saved_cred
    env = (os.environ.get(KEY_ENV) or "").strip()
    old = (os.environ.get(OLD_KEY_ENV) or "").strip()
    env_name, env_val = (KEY_ENV, env) if env else ((OLD_KEY_ENV, old) if old else (None, ""))
    if env_val and (saved_cred is None or env_val != saved_cred.key):
        holder = next((e for e in server_entries(keys, server) if e["key"].strip() == env_val), None)
        env_cred = Credential(server, "the link's server", env_val, env_name, holder)
        name, env_why = _probe(env_cred)
        if name is not None:
            return server, str(org), name, None, env_cred
        if saved_cred is None:
            return None, None, None, env_why, None
    return None, None, None, saved_why, None


def phase_previews_note(server=None):
    """One non-blocking advisory line when the linked server's /head response omitted `phase_previews` (an older server
    that cannot render phase-page preview links yet), else None."""
    if cloud_has_capability("phase_previews") is not False:
        return None
    host = server or _link().get("server") or "the linked server"
    return (f"note: {host} does not advertise phase-page preview links yet (the direct Library URL still works; "
            f"redeploy the server to see previews on the phase page)")


def _save(server: str, org: str, project: str, doc: Path, slug: str, rel_path, shots: list, source_repo: str,
          cred=None) -> dict:
    """One `sikstack library save` of the composed document, in-process (wf_library_verbs.cmd_save, --json): its
    payload, or SystemExit with the save's own line."""
    import wf_library
    import wf_library_verbs
    argv = ["save", str(doc), "--server", server, "--org", org, "--format", "native", "--share", "members",
            "--project", project, "--slug", slug, "--new-version", "--source-repo", source_repo, "--json"]
    for tag in PREVIEW_TAGS:
        argv += ["--tag", tag]
    if rel_path:
        argv += ["--rel-path", rel_path]
    for name, path, _media in shots:
        argv += ["--asset", f"{name}={path}"]
    args = wf_library.build_library_parser().parse_args(argv)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = wf_library_verbs.cmd_save(args, cred=cred)
    if code:
        raise SystemExit(f"the save exited {code}")
    try:
        payload = json.loads(out.getvalue())
    except ValueError:
        raise SystemExit("the save answered no JSON")
    if not isinstance(payload, dict) or not payload.get("rel_path"):
        raise SystemExit("the save answered no rel_path")
    return payload


def _saved(payload: dict) -> tuple:
    """(rel_path, version) the save answered, what the entry records; SystemExit (a failed save, so the branch stays
    local) for a path that is no Library path or no version number: an answer the entry cannot pin."""
    rel, version = payload.get("rel_path"), payload.get("version")
    if not preview_rel_path_ok(rel):
        raise SystemExit(f"the save answered a path that is no Library path ({_one_line(str(rel))[:120]})")
    if not preview_version_ok(version):
        raise SystemExit(f"the save answered no version number ({_one_line(str(version))[:40]})")
    return rel, version


def pinned_url(url: str, version: int) -> str:
    """The save's URL opening exactly the version it made: `?v=<n>`, the reader's version form (the newest reads as
    itself, an older one in its older-version state), so a later save never changes what the printed link shows."""
    parts = urllib.parse.urlsplit(str(url))
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k != "v"]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query + [("v", str(version))])))


# --- the command ---------------------------------------------------------------------------------------------------

def _record(data: dict, entry: dict, fields: dict) -> None:
    """Replace this branch's `previews` entry in place (or append it), dropping any other entry for the branch."""
    found = data.get("previews") if isinstance(data.get("previews"), list) else []
    key = (entry.get("repo"), entry.get("branch"))
    new = {"repo": entry.get("repo"), "branch": entry.get("branch"), **fields}
    out, placed = [], False
    for x in found:
        if isinstance(x, dict) and (x.get("repo"), x.get("branch")) == key:
            if not placed:
                out.append(new)
                placed = True
            continue
        out.append(x)
    if not placed:
        out.append(new)
    data["previews"] = out


def preview_target_line() -> str:
    """`pr preview --check`'s one line: where a preview would be saved now, and why not the Library."""
    server, org, project, why, _cred = _library_target()
    if server is not None:
        return f"preview_target=library server={server} org={org} project={project}"
    return f"preview_target=local why={why}"


def cmd_pr_preview(args: argparse.Namespace) -> int:
    """`pr preview <P> [--repo <name>] [--branch <b>] [--title "<PR title>"] [--asset NAME=PNG ...]`: see the module."""
    pdir = require_phase(args.phase)
    if getattr(args, "check", False):  # read-only: the target only, nothing composed, written or saved
        if args.repo and not nested_repos():
            raise SystemExit("pr preview --repo: refused -- a multi-repo host only; a single-repo host or a root install has one repo: drop --repo")
        server, org, project, why, _cred = _library_target()
        print(f"preview_target=library server={server} org={org} project={project}" if server is not None
              else f"preview_target=local why={why}")
        if server is not None:
            cap_note = phase_previews_note(server)
            if cap_note:
                print(cap_note)
        return 0
    path = pdir / "phase.json"
    data = read_json(path)
    block = phase_pr(data)
    if block is None or isinstance(block.get("waived"), dict) or not block["branches"]:
        why = "its PR is waived" if block is not None and isinstance(block.get("waived"), dict) else "it records no PR branch"
        raise SystemExit(f"pr preview {args.phase}: refused -- {why}; record one first: {WORKFLOW_CMD} pr branch {args.phase}"
                         f"{' --repo <name>' if nested_repos() else ''} --name <branch> -- nothing was written")
    if args.repo and not nested_repos():
        raise SystemExit("pr preview --repo: refused -- a multi-repo host only; a single-repo host or a root install has one repo: drop --repo")
    hits = [e for e in block["branches"] if (args.repo is None or e.get("repo") == args.repo)
            and (args.branch is None or e.get("branch") == args.branch)]
    if not hits:
        raise SystemExit(f"pr preview: no recorded PR branch matches {args.repo or _pr_one_repo()}:{args.branch or '*'} (recorded: "
                         f"{', '.join(map(_pr_label, block['branches']))}) -- nothing was written")
    if len(hits) > 1 and (args.title or args.asset or args.no_assets):
        raise SystemExit(f"pr preview: --title, --asset and --no-assets belong to one PR, and {len(hits)} recorded branches match "
                         f"({', '.join(map(_pr_label, hits))}): name one with {'--repo and ' if nested_repos() else ''}--branch "
                         f"-- nothing was written")
    if args.title is not None and not preview_title_ok(args.title):
        raise SystemExit("pr preview --title: one line of text, as gh pr create --title posts it -- nothing was written")
    asked = _shots(args.asset)
    opened = [e for e in hits if e.get("url")]
    hits = [e for e in hits if not e.get("url")]
    for e in opened:
        print(f"pr_preview={_pr_label(e)} skipped -- its PR is already open ({e['url']}): nothing to preview")
    if not hits:
        return 0
    # Every branch is read before anything is written: a branch that cannot be previewed refuses the whole run.
    plans = []
    for e in hits:
        body = pr_body_file(pdir, data, e)
        if not body.is_file():
            raise SystemExit(f"pr preview {args.phase}: {_pr_label(e)} has no body file ({shown(body)}): write it by the pr skill "
                             f"(pr check {args.phase} measures it), then preview -- nothing was written")
        at, tip = branch_tip(e, data)
        if at is None or tip is None:
            raise SystemExit(f"pr preview {args.phase}: {_pr_label(e)}'s branch is not in its checkout (no local branch, no origin "
                             f"copy) -- nothing was written")
        base = _pr_shown_base(e, data)
        diff_ref, _shown_ref = _pr_diff_ref(at, e.get("base"))
        if diff_ref is None:
            raise SystemExit(f"pr preview {args.phase}: {_pr_label(e)}'s base {base} is neither origin/{base} nor a local branch "
                             f"in {at} -- nothing was written")
        count = _git(["rev-list", "--count", f"{diff_ref}..{tip}"], cwd=at, check=False)
        raw = body.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise SystemExit(f"pr preview {args.phase}: {shown(body)} is not UTF-8 -- nothing was written")
        details_path = pr_details_file(pdir, data, e)
        details_text = ""
        if details_path.is_file():
            try:
                raw_details = details_path.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                raise SystemExit(f"pr preview {args.phase}: {shown(details_path)} is not UTF-8 -- nothing was written")
            if raw_details.strip():
                details_text = raw_details
        earlier = latest_preview(data, e)  # a re-preview keeps the title and screenshots shown, unless a flag replaces them
        kept = (earlier or {}).get("title")
        shots = asked if args.asset or args.no_assets else _kept_shots(pdir, args.phase, e, earlier)
        title = (args.title or "").strip() or (kept if preview_title_ok(kept) else "") or str(data.get("name") or e.get("branch")).strip()
        if not preview_title_ok(title):
            raise SystemExit(f"pr preview {args.phase}: the phase's name is no one-line PR title: give one with --title "
                             f"-- nothing was written")
        repo_label = e.get("repo") or Path(at).name
        doc = compose(title=title, repo_label=repo_label, branch=e["branch"], base=str(base),
                      commits=int(count.stdout.strip() or 0) if count.returncode == 0 else 0,
                      rows=_numstat(at, diff_ref, tip), body=text, shots=shots, details=details_text)
        plans.append((e, doc, hashlib.sha256(raw).hexdigest(), tip, repo_label, title, shots))
    engine_mutation(path)  # before the save and the local files: an engine older than the workspace's stamp writes nothing
    server, org, project, why, cred = _library_target()
    topics = pdir / "topics"
    refused = []
    saved_library = False
    # Each write only adds (preview_copy: a name is its bytes): the copies, the Library's next version or the local
    # file, then the entry, and only then the removal of what the entry no longer names. A run stopped before the
    # entry leaves the earlier entry naming its own unchanged files and Library version: every link the engine prints
    # or the page draws opens the recorded version, and a version a stopped run saved is a newer one the reader offers
    # ("Read v2"), never the preview.
    for e, doc, body_sha, tip, repo_label, title, shots in plans:
        local = preview_copy(topics, e, doc.encode("utf-8"), ".md")
        earlier = latest_preview(data, e)
        topics.mkdir(parents=True, exist_ok=True)
        placed = []  # the screenshots' copies first, then the preview that names them
        for name, blob, media in shots:
            dest = preview_copy(topics, e, blob, MEDIA_EXT[media])
            _add(dest, blob)
            placed.append((name, dest, media))
        recorded = [{"name": name, "path": f"topics/{dest.name}"} for name, dest, _media in placed]
        fields = None
        if server is not None:
            try:
                with tempfile.TemporaryDirectory(prefix="sikstack-preview-") as scratch:
                    draft = Path(scratch) / local.name
                    draft.write_text(doc, encoding="utf-8")
                    payload = _save(server, org, project, draft, _library_slug(args.phase, repo_label, e),
                                    earlier.get("rel_path") if earlier else None, placed, repo_label, cred=cred)
                    rel, version = _saved(payload)
            except SystemExit as exc:  # a failed save (a grammar refusal, a refused request, an answer it cannot pin): local
                refused.append(f"{_pr_label(e)} stayed local -- the Library save failed ({_one_line(str(exc.code))[:600]})")
            else:
                saved_library = True
                fields = {"rel_path": rel, "version": version, "path": None}
                where = (f"url={pinned_url(payload['url'], version) if payload.get('url') else rel} rel_path={rel} "
                         f"version={version} share={payload.get('share') or 'members'}")
        if fields is None:
            _add(local, doc.encode("utf-8"))
            fields = {"rel_path": None, "version": None, "path": f"topics/{local.name}"}
            where = f"path={shown(local)} (local)"
        keep = {dest for _name, dest, _media in placed} | ({local} if fields["path"] else set())
        fields.update({"title": title, "shots": recorded, "body_sha256": body_sha, "head": tip, "at": now_iso()})
        _record(data, e, fields)
        write_json(path, data)
        gone = preview_files(pdir, earlier or {"repo": e.get("repo"), "branch": e.get("branch")})
        for old in gone:  # what the entry no longer names: an earlier local file or screenshot, a stopped run's addition
            if old not in keep:
                with contextlib.suppress(OSError):
                    old.unlink()
        append_event("pr_previewed", phase=args.phase, repo=e.get("repo"), branch=e.get("branch"),
                     rel_path=fields["rel_path"], local=fields["rel_path"] is None)
        print(f"pr_preview={_pr_label(e)} {where} head={tip[:7]} body_sha256={body_sha[:12]}")
    rebuild_index_and_state()
    for line in refused:
        print(f"pr preview: {line}; its local file above is the preview to show the operator, and any earlier Library "
              f"document of the branch is no longer its preview (the body is posted as written)")
    if saved_library:
        cap_note = phase_previews_note(server)
        if cap_note:
            print(cap_note)
    if server is None:
        again = ", then ".join(preview_line(args.phase, e) for e, *_rest in plans)
        print(f"pr preview: saved locally -- {why}; to save it Members-only in the workspace's Library project, sign in: "
              f"{LOGIN} (pick this workspace's org), then {again}")
    print(f"pr preview: show the operator each preview; nothing was pushed or opened. On their word, close {args.phase}'s "
          f"reread says how to open each branch (pr skill: Open on the word)")
    return 0

