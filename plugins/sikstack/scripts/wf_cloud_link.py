"""The key (read, save, probe, rekey) and `link` (`cloud_link`, `cloud_link_with`, the adopted phases' join)."""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

from wf_store import HOST_ROOT, ROOT, ROOT_ENV, shown
from wf_model import now_iso, read_json
from wf_stamp import engine_judge_held, engine_judge_linking, engine_refuse_stale, ENGINE_STAMP_REL, write_text
from wf_gitio import _git
from wf_net import cloud_device_sign_in, SIGNIN_DIR

from wf_cloud import (
    cloud_cold, cloud_config_file, CLOUD_DIR, cloud_drop_link_lines, CLOUD_EMPTY_SHA, cloud_key_file,
    cloud_key_problem, cloud_key_was_refused, cloud_kind, cloud_linked, cloud_old_key_file, cloud_read_link,
    _cloud_remove, cloud_scan, CLOUD_SCHEMA, cloud_server_check, cloud_stop_line, CLOUD_TABLE, _cloud_table_span,
    cloud_truth_rel, cloud_write_link, CloudError, CloudKeyRefused, CloudLink, CloudLock, CloudUnreachable,
    config_read_table, MIRROR_MARKER, _sha,
)
from wf_cloud_lease import cloud_checkout_id
from wf_cloud_session import CloudSession
from wf_cloud_checkout import cloud_phase_checkout_join, cloud_phase_join
from wf_cloud_boundary import (
    cloud_adopt_plan, cloud_adopt_write, cloud_commit_hint, cloud_exclude, CLOUD_KEY_PROMPT, cloud_link_default,
    cloud_link_from_default, cloud_link_refusal, cloud_parse_address, CLOUD_SEED_RE, CLOUD_SHOWN_ROWS,
    cloud_store_line,
)


def cloud_read_key() -> str:
    """The key, never echoed and never on argv: getpass at a terminal, else one line of stdin."""
    if sys.stdin is not None and sys.stdin.isatty():
        import getpass
        key = getpass.getpass(CLOUD_KEY_PROMPT)
    else:
        sys.stderr.write(CLOUD_KEY_PROMPT + "\n")
        sys.stderr.flush()
        key = sys.stdin.readline() if sys.stdin is not None else ""
    key = key.strip()
    if not key:
        raise CloudError("no workspace key was given: nothing was written")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in key):
        raise CloudError("that is not a workspace key (it holds spaces or control characters): nothing was written")
    return key


def cloud_save_key(server: str, project: str, org, key: str) -> None:
    """Keep the key in the user's config, `$XDG_CONFIG_HOME/sikstack/workspace-keys.json`: the folder 0700, the
    file 0600 from its first byte (a temp file made owner-only, then renamed over)."""
    path = cloud_key_file()
    path.parent.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.mkdir(str(path.parent), 0o700)
    except FileExistsError:
        pass
    problem = cloud_key_problem(path)
    if problem:
        raise CloudError(problem)
    data = {}
    if path.exists():
        try:
            data = read_json(path)
        except (OSError, ValueError) as exc:
            raise CloudError(f"{path} is unreadable ({exc.__class__.__name__}): fix or remove it, then link again")
        data = data if isinstance(data, dict) else {}
    projects = data.get(server) if isinstance(data.get(server), dict) else {}
    projects[project] = {"key": key, "org_id": org, "saved_at": now_iso()}
    data[server] = projects
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=path.name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def cloud_probe(link: CloudLink, route: str) -> dict:
    """One of link's requests before anything is written; any answer but a 200 refuses with one line."""
    try:
        status, payload = link.call("GET", route)
    except CloudUnreachable as exc:
        raise CloudError(f"sikstack is not reachable at {link.server} ({exc}): nothing was written")
    if status == 200:
        return payload
    if link.blocked:
        raise CloudError(f"the request to {link.server} was {link.blocked}, by something in front of it: "
                         "nothing was written")
    why = {401: "sikstack refused this key (HTTP 401): make a workspace key under Keys on the project's page",
           403: "this key cannot reach a workspace (HTTP 403: it is not a workspace key); make one under Keys on the "
                "project's page",
           404: f"sikstack has no project {link.project} for this key (HTTP 404)"}.get(status, f"sikstack answered HTTP {status}")
    if status in (401, 403):
        raise CloudKeyRefused(f"{why}: nothing was written", status)
    raise CloudError(f"{why}: nothing was written")


def cloud_probe_file(link: CloudLink, rel: str):
    """One file's bytes as sikstack holds it, by a P3 fetch before anything is written (None when it holds none); an
    answer that does not decode or match its sha256 refuses with one line."""
    import base64
    try:
        status, payload = link.call("POST", "fetch", {"paths": [rel]})
    except CloudUnreachable as exc:
        raise CloudError(f"sikstack is not reachable at {link.server} ({exc}): nothing was written")
    if status != 200 or not isinstance(payload, dict):
        raise CloudError(f"sikstack answered HTTP {status} on fetch: nothing was written")
    for item in payload.get("files") or []:
        if isinstance(item, dict) and item.get("path") == rel:
            try:
                raw = item.get("content") or ""
                data = base64.b64decode(raw) if item.get("encoding") == "base64" else str(raw).encode("utf-8")
            except ValueError:
                data = None
            if data is None or _sha(data) != item.get("sha256"):
                raise CloudError(f"sikstack's {rel} did not decode or match its sha256: nothing was written")
            return data
    return None


def cloud_saved_key(server: str, project: str):
    """The workspace key saved for `server`'s `project` (the key file, else the pre-plugin engine's), or None: a
    missing, unreadable or malformed entry is none. Never printed."""
    for candidate in (cloud_key_file(), cloud_old_key_file()):
        try:
            data = read_json(candidate)
        except (OSError, ValueError):
            continue
        servers = data if isinstance(data, dict) else {}
        projects = servers.get(server) or servers.get(server.rstrip("/"))
        entry = projects.get(project) if isinstance(projects, dict) else None
        key = entry.get("key") if isinstance(entry, dict) else None
        if isinstance(key, str) and key.strip() and \
                not any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in key.strip()):
            return key.strip()
    return None


def cloud_rekey_target(server, project):
    """A linked checkout's (server, project) when its key is gone, so link re-keys that project through the connect
    page; None when this checkout is not linked. A linked checkout whose key is here, or an address naming another
    link, refuses in one line (nothing was written)."""
    if not cloud_linked():
        return None
    already = f"this checkout is already linked ({cloud_store_line()}): run unlink first (nothing was written)"
    try:
        link = cloud_read_link() or {}
    except (OSError, ValueError):
        raise CloudError(already)
    found, held = str(link.get("server") or "").rstrip("/"), str(link.get("project_id") or "")
    saved = cloud_saved_key(found, held) if found and held else None
    refused = cloud_key_was_refused(saved) if saved else None
    if not found or not held or (saved and not refused):
        raise CloudError(already)
    found = cloud_server_check(found)
    if server is not None and (server, project) != (found, held):
        raise CloudError(f"this checkout is linked to {found} project {held}, not {server}/projects/{project}: run "
                         "unlink first to link another project (nothing was written)")
    if refused:
        print(f"the key saved for this checkout's project {held} was refused (HTTP {refused}): a new key for it")
        sys.stdout.flush()
    return found, held


def cloud_refuse_mirror() -> None:
    """link's first step: a copy `sikstack mirror` wrote is never linked. Its marker file's existence decides, before
    any read of it or of config.toml, and before any request."""
    if os.path.lexists(str(ROOT / MIRROR_MARKER)):
        raise SystemExit(f"link refused: this workspace is a copy `sikstack mirror` wrote ({shown(ROOT / MIRROR_MARKER)} "
                         "marks it), so it never links; link the source checkout instead -- nothing was sent")


def cloud_link(args: argparse.Namespace) -> int:
    """link [<address>]: make sikstack the truth for this checkout (see its parser's help). With an address, a key saved
    for that project is tried first; with none, or one sikstack refuses, and with no address, the connect page (in a
    linked checkout whose key is gone, for its own project). --paste-key reads the key at a prompt instead."""
    import wf_setup
    prog = "sikstack link"
    cloud_refuse_mirror()
    engine_judge_linking()  # the disk's stamp, the one a link would send, by the linked checkout's rule
    engine_refuse_stale()  # before a key is read or asked for, and before any request
    if getattr(args, "phase_join", False):  # worktree start's own step in a worktree phase's new checkout
        return cloud_phase_join()
    default = cloud_link_default()
    if default is not None:  # a phase's worktree links through its default checkout
        return cloud_link_from_default(default)
    address = (getattr(args, "address", None) or "").strip() or None
    release, paste = bool(getattr(args, "release", False)), bool(getattr(args, "paste_key", False))
    key = None
    try:
        if paste and not address:
            raise CloudError("link --paste-key needs the project's page address, <server>/projects/<project-id>: "
                             "nothing was written")
        server, project = cloud_parse_address(address) if address else (None, None)
        rekey = cloud_rekey_target(server, project)
        problem = (None if rekey else cloud_link_refusal()) or cloud_key_problem(cloud_key_file())
        if problem:
            raise CloudError(problem)
        if rekey:
            server, project = rekey
        if paste:
            key = cloud_read_key()
    except CloudError as exc:
        raise SystemExit(str(exc))
    if key is not None:
        return cloud_rekey_with(server, project, None, key) if rekey else cloud_link_with(server, project, key)
    if address and not rekey and not release:
        saved = cloud_saved_key(server, project)
        if saved:
            try:
                return cloud_link_with(server, project, saved, fallback=True)
            except CloudKeyRefused as exc:
                print(f"the key saved for {server} project {project} was refused (HTTP {exc.status}); linking through "
                      "the connect page")
                sys.stdout.flush()
    data_dir = wf_setup.data_folder(getattr(args, "data_dir", None), prog)
    offered = None
    if server is None:  # no address: an old [design] table's project is the one the connect page offers
        server, offered = _link_design_offer()
    if server is None:
        try:
            server = cloud_server_check(wf_setup.machine_server(data_dir))
        except (CloudError, ValueError) as exc:
            raise SystemExit(f"{prog}: {exc}")

    def approved(answer: dict, got: str, new_key: str) -> int:
        if project is not None and got != project:
            raise SystemExit(f"{prog}: the connect page answered for project {got}, not {project}: nothing was written")
        try:  # first, before any probe: a probe that fails below leaves the key for the rerun it names
            cloud_save_key(server, got, answer.get("org_id"), new_key)
        except CloudError as exc:
            raise SystemExit(f"{prog}: {exc}")
        name = answer.get("project_name") or got
        print("connected: the install now belongs to your account; "
              + (f"a new key for this checkout's project {name}" if rekey else f"linking this checkout to {name}"))
        sys.stdout.flush()
        if rekey:
            code = cloud_rekey_with(server, got, answer.get("org_id"), new_key, saved=True)
        else:
            code = cloud_link_with(server, got, new_key, rerun=f"sikstack link {server}/projects/{got}")
        if answer.get("web_url"):
            print(f"on the web: {answer['web_url']}")
        return code

    named = f" {server}/projects/{project}" if address else ""
    return cloud_device_sign_in(args, prog, server, data_dir, _signin_file(data_dir), (HOST_ROOT or ROOT.parent).name,
                                f"`sikstack link{named}`", f"/sikstack:link{named}", "link this checkout", approved,
                                project_id=project or offered)


def _link_design_offer() -> tuple:
    """(server, project id) of an old [design] table (the retired design-link's: the main checkout's config.toml first,
    wf_design.design_read_link), for link with no address to offer on the connect page, through the sign-in start's
    `project_id` (the field an address already fills: the page then offers that one project); else (None, None). A
    table that cannot be read, or names no server or no project id in a project's id form, offers nothing."""
    import uuid
    import wf_design
    try:
        table, _path = wf_design.design_read_link()
    except (OSError, ValueError):
        return None, None
    if not isinstance(table, dict) or not isinstance(table.get("server"), str):
        return None, None
    try:
        project = str(uuid.UUID(str(table.get("project_id"))))
        server = cloud_server_check(table["server"].rstrip("/"))
    except (ValueError, CloudError):
        return None, None
    print(f"offering project {project}, the old [{wf_design.DESIGN_TABLE}] table's, on the connect page: linking drops "
          "that table")
    sys.stdout.flush()
    return server, project


def _link_drop_design(project: str) -> None:
    """Drop an old [design] table from this checkout's config.toml (link runs only in the default checkout, the main
    one, where the retired design-link wrote it), with one line; a table naming another project says the link wins.
    Every other line stays; the link's own config commit takes the change."""
    path = cloud_config_file()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return
    if _cloud_table_span(lines, "design") is None:
        return
    try:
        held = (config_read_table(path, "design") or {}).get("project_id")
    except ValueError:
        held = None  # an unreadable table goes too: the link replaces it either way
    lines = cloud_drop_link_lines(lines, "design")
    write_text(path, "\n".join(lines) + ("\n" if lines else ""))
    if held is not None and str(held) != project:
        print(f"the old [design] table named project {held}; this link to project {project} wins, and the table is dropped")
    else:
        print("the old [design] table is dropped: this link publishes design builds now")


def cloud_rekey_with(server: str, project: str, org, key: str, saved: bool = False) -> int:
    """A linked checkout's new key for its own project, the [cloud] table kept as it is: one head request with it,
    then it is kept. `saved`: the connect page's key, kept already, so a failed check says the next command uses it."""
    engine_refuse_stale()
    try:
        info = cloud_probe(CloudLink({"server": server, "project_id": project}, key=key), "head")
        if str(info.get("project_id")) != project:
            raise CloudError(f"sikstack answered for project {info.get('project_id')}, not {project}: nothing was written")
        cloud_save_key(server, project, info.get("org_id") or org, key)
    except CloudError as exc:
        raise SystemExit(f"{exc}; the new key is kept, so the next command tries it" if saved else str(exc))
    print(f"linked: a new key for project {project} is kept; this checkout's [{CLOUD_TABLE}] table is unchanged")
    print(f"store=cloud server={server} project={project} head=r{info.get('head')}")
    return 0


def cloud_link_with(server: str, project: str, key: str, command: str = "link", fallback: bool = False,
                    rerun=None) -> int:
    """The link's every step past its refusals and the key: probe the project, keep the key (cloud_save_key), write
    the [cloud] table (cloud_write_link), commit it alone, then the first sync (an empty project gets this checkout's
    files). The key is a pasted one, one saved for the project (`fallback`: sikstack's own 401 or 403 on the first
    probe raises CloudKeyRefused, for the connect page), or the one the connect page handed over, kept already
    (`rerun`: the command a failed probe names, which links with it and no page). A stale process refuses before
    anything is kept or written; joining, the stamp sikstack holds is judged too."""
    engine_refuse_stale()
    try:
        probe = CloudLink({"server": server, "project_id": project}, key=key)
        info = cloud_probe(probe, "head")
        if str(info.get("project_id")) != project:
            raise CloudError(f"sikstack answered for project {info.get('project_id')}, not {project}: nothing was written")
        manifest = cloud_probe(probe, "manifest?since=0")
        if not isinstance(manifest.get("head"), int) or not isinstance(manifest.get("changes"), list):
            raise CloudError("sikstack answered a malformed manifest: nothing was written")
    except CloudError as exc:
        if fallback and isinstance(exc, CloudKeyRefused):
            raise
        raise SystemExit(str(exc) + (f"; the key is saved, so run {rerun} to link without the connect page"
                                     if rerun else ""))
    live = {c["path"]: c for c in manifest["changes"]
            if isinstance(c, dict) and not c.get("deleted") and cloud_truth_rel(c.get("path"))}
    disk = cloud_scan({})
    mode = "upload"
    adopt, problem = cloud_adopt_plan()  # again, past the connect page's wait: the phases in flight as they are now
    if problem:
        raise SystemExit(problem)
    if live and adopt:
        raise SystemExit(f"link refuses: sikstack already holds this project's workspace (r{manifest['head']}), and "
                         f"{len(adopt)} phase(s) are in flight here on their own stream "
                         f"({', '.join(item['id'] for item in adopt)}); a link adopts a phase in flight only when it "
                         "uploads to an empty project: merge it and tear its worktree down first, or link to an empty "
                         "project (nothing was written)")
    if live:
        rows = cloud_join_rows(disk, live)
        if not rows:
            mode = "equal"
        elif all(CLOUD_SEED_RE.fullmatch(rel) for rel in disk):
            mode = "unused"
        else:
            print(f"link refuses: sikstack already holds this project's workspace (r{manifest['head']}), and {len(rows)} "
                  "path(s) here differ from it; a second checkout joins only from an unused install or an equal set "
                  "(nothing was written)")
            for row in rows[:CLOUD_SHOWN_ROWS]:
                print(row)
            if len(rows) > CLOUD_SHOWN_ROWS:
                print(f"... and {len(rows) - CLOUD_SHOWN_ROWS} more")
            return 1
    held = live.get(ENGINE_STAMP_REL)
    if held is not None and held.get("sha256") != disk.get(ENGINE_STAMP_REL):  # joining: sikstack's stamp, judged now
        try:
            engine_judge_held(cloud_probe_file(probe, ENGINE_STAMP_REL), f"{ENGINE_STAMP_REL} in sikstack")
        except CloudError as exc:
            raise SystemExit(str(exc))
    engine_refuse_stale()
    # Past every refusal: the key, the exclude, the link file, then the first sync under the lock.
    try:
        cloud_save_key(server, project, info.get("org_id"), key)
    except CloudError as exc:
        raise SystemExit(str(exc))
    cloud_exclude()
    checkout = cloud_checkout_id()
    if adopt:  # the phases in flight: their branch copies, event lines and leases, before the first sync's scan
        try:
            cloud_adopt_write(adopt, checkout)
        except Exception as exc:  # noqa: BLE001 - one line; what it wrote is put back from HEAD
            raise SystemExit(f"link stopped while it took the phases in flight from their branches "
                             f"({exc.__class__.__name__}: {exc}): what it wrote was put back, and no link was made")
    shutil.rmtree(str(ROOT / CLOUD_DIR), ignore_errors=True)  # bookkeeping left with no link names nothing
    (ROOT / CLOUD_DIR).mkdir()
    cloud_write_link({"schema": CLOUD_SCHEMA, "server": server, "org_id": info.get("org_id"),
                      "project_id": project, "linked_at": now_iso(), "checkout": checkout})
    _link_drop_design(project)  # the retired design-link's table goes in the same config commit: the link publishes now
    # The workflow repo was clean (link refuses otherwise), so the link's config.toml line is its one change: commit it
    # alone (the cold set's eviction then shows in its status: the workflow repo is inert while linked, and unlink
    # brings every cold path back before its one commit). No git identity there: say so, and leave it to the user.
    if _git(["add", "--", "config.toml"], check=False).returncode != 0 or \
            _git(["commit", "-q", "-m", f"chore(sikstack): link this checkout to {server}"], check=False).returncode != 0:
        print(f"note: config.toml's [{CLOUD_TABLE}] table is not committed in the workflow repo; commit it ({cloud_commit_hint()})")
    try:
        with CloudLock():
            session = CloudSession([command, f"{server}/projects/{project}"])
            session.lease_exempt.update(item["id"] for item in adopt)  # the adopt sends each phase with its new lease
            if mode == "unused":  # an unused install's seed files give way to sikstack's copy
                for rel, sha in disk.items():
                    if (live.get(rel) or {}).get("sha256") != sha:
                        _cloud_remove(rel)
            elif mode == "upload":
                session.base["head"] = manifest["head"]  # nothing live in sikstack: every file goes up as new
            session.begin()
            sent = session.commit()
    except Exception as exc:  # noqa: BLE001 - one line, whatever stopped the first sync
        flying = (f"; the phases in flight ({', '.join(item['id'] for item in adopt)}) are on this disk with their leases, "
                  "and their worktrees have not joined" if adopt else "")
        raise SystemExit(f"{cloud_stop_line(exc, command)} (the link is made: [{CLOUD_TABLE}] in {shown(cloud_config_file())}"
                         f"{flying})")
    if mode == "upload":
        print(f"linked: {sent} file(s) sent to sikstack")
    else:
        pulled = sum(1 for rel, c in live.items() if disk.get(rel) != c.get("sha256") and not cloud_cold(rel))
        print(f"linked: joined sikstack's workspace ({pulled} file(s) taken from sikstack"
              + (", this unused install's seed files replaced)" if mode == "unused" else ")"))
    cold = sum(1 for rel, b in session.base["files"].items()
               if cloud_cold(rel) and cloud_kind(rel) == "file" and not (ROOT / rel).is_file())
    if cold:
        print(f"cold: {cold} file(s) (archived phases, doc versions, docs/reference, docs/index.json) are kept in "
              "sikstack only, off this disk; sent event lines too")
    code = cloud_adopt_join(adopt, checkout)
    print(f"store=cloud server={server} project={project} head=r{session.base['head']}")
    return code


def cloud_adopt_join(adopt: list, checkout: str) -> int:
    """The adopt's last step, once the first sync landed the leases: each adopted phase's worktree joins as its own
    linked checkout (worktree start's own join: its [cloud] table with `<checkout>.<phase id>`, then link --phase-join
    there). Returns 0, or 1 when a join failed (named, with the way to finish by hand)."""
    code = 0
    for item in adopt:
        child = f"{checkout}.{item['id']}"
        host_wt = item.get("host_worktree") or str(Path(item["worktree"]).parent)
        rc, out = cloud_phase_checkout_join(item["worktree"], host_wt, child)
        if rc != 0:
            code = 1
            print(f"{out}\nphase {item['id']} is adopted and leased to {child} in sikstack, but its worktree did not join; "
                  f"fix the cause and finish by hand: cd {shlex.quote(str(host_wt))} && {ROOT_ENV}="
                  f"{shlex.quote(str(item['worktree']))} sikstack link --phase-join (or give the phase back: sikstack "
                  f"worktree teardown {item['id']}, from this checkout)")
            continue
        lines = item["events"].count(b"\n")
        print(f"adopted: phase {item['id']} from {item['branch']} ({len(item['files'])} file(s) and {lines} event "
              f"line(s) changed there since the merge-base), leased to {child}; {(out.splitlines() or [''])[-1]}")
    return code


def cloud_join_rows(disk: dict, live: dict) -> list:
    """The paths that keep a checkout from joining sikstack's workspace as an equal set, as link lists them. A thin
    checkout is equal too: a cold path absent here is held in sikstack, and an empty event log holds no line."""
    rows = []
    for rel in sorted(set(disk) | set(live)):
        here, c = disk.get(rel), live.get(rel)
        if c is not None and here == c.get("sha256"):
            continue
        if c is not None and cloud_cold(rel) and here in (None, CLOUD_EMPTY_SHA if cloud_kind(rel) == "append" else None):
            continue
        rows.append(f"here only  {rel}" if c is None else f"cloud only  {rel}" if here is None else f"differs  {rel}")
    return rows


def _signin_file(data_dir: Path, root=None) -> Path:
    """A started sign-in's file, per checkout (`root`, ROOT by default). An older engine's design-link kept its own at
    `<digest>-design.json`; nothing reads that one now."""
    digest = hashlib.sha256(str((root or ROOT).resolve()).encode("utf-8")).hexdigest()[:16]
    return data_dir / SIGNIN_DIR / (digest + ".json")
