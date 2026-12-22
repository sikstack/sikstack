"""The fake sikstack server's own routes beside the workspace API (tests/fake_sikstack.py's request handler, part two).

The install routes (sign-in, its poll, feedback), the design API, the triage API and the Library routes `pr preview`
uses, each answering (status, payload) under the store's lock; fake_routes.py's dispatch calls them. The methods
close over the store, the key and the clock.

The Library routes (a Library key, never the workspace key): `GET /api/usage` -> {totals, daily_counts, projects} and
`POST /api/documents` -> 201 {id, rel_path, title, version, share, format, url}, a `new_version` publish landing as the
next version at the target's rel_path (its `rel_path`, else the newest (project, slug) of the key's org; none: a v1
create), a plain create over a taken path a 409, a body holding a `library_refuse` text the native grammar's 422 (a list
of {line, col, code, message}, as the server answers it); `POST /api/documents/layout` is a 404. The control names the
keys, each org's projects and the refused texts: POST /_fake/control {"library_keys": {<key>: <org id>},
"library_projects": {<org id>: [{"id", "name"}]}, "library_refuse": [[<text>, <code>], ...]}; an unknown key is a 401. GET /_fake/documents lists what was saved (each version's request body, its asset
data dropped, each one's sha256 kept by name in asset_sha256). Each call is logged with route "library", the org its key named and the save's fields."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from urllib.parse import parse_qs

_TITLE_BAD_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_TITLE_WS = re.compile(r"[\s\u2028\u2029]+")


def _norm_title(raw) -> tuple:
    if raw is None:
        return None, None
    if not isinstance(raw, str) or _TITLE_BAD_CTRL.search(raw):
        return None, "title contains a disallowed control character"
    cleaned = _TITLE_WS.sub(" ", raw).strip()
    if len(cleaned) > 120:
        return None, "title must be at most 120 characters"
    return (cleaned or None), None


def _chain_version(builds: list, bid: str) -> dict:
    by_id = {b["id"]: b for b in builds}
    anc, cur, seen = [], bid, set()
    while cur and cur in by_id and cur not in seen:
        seen.add(cur)
        anc.append(cur)
        cur = by_id[cur].get("revises")
    anc.reverse()
    tail, cur = [], bid
    while True:
        child = next((b["id"] for b in builds if b.get("revises") == cur and b["id"] not in seen), None)
        if child is None:
            break
        seen.add(child)
        tail.append(child)
        cur = child
    chain = anc + tail
    return {"n": len(anc), "total": len(chain), "latest_id": chain[-1]}


def routes(store, key: str, log_path: str, TIME_SCALE: float):
    """The install, design, triage and Library routes, as a mixin class over this store."""
    library_docs = []  # the Library routes' documents: {id, rel_path, org, project, slug, versions: [request bodies]}

    class Routes:
        def _library(self, method: str, url) -> tuple:
            """The Library routes pr preview uses (module docstring), under the store's lock: (status, payload)."""
            import datetime
            import re
            auth = self.headers.get("Authorization") or ""
            bearer = auth[7:] if auth.startswith("Bearer ") else ""
            org = (store.control.get("library_keys") or {}).get(bearer)
            entry = {"method": method, "path": url.path, "route": "library", "org": org}
            if url.path == "/api/documents/layout":
                status, payload = 404, {"detail": "Not Found"}
            elif org is None:
                status, payload = 401, {"detail": "invalid or revoked key"}
            elif url.path == "/api/usage" and method == "GET":
                status, payload = 200, {"totals": {"documents_created": 0, "documents_deleted": 0, "searches": 0, "total": 0},
                                        "daily_counts": [],
                                        "projects": list((store.control.get("library_projects") or {}).get(org) or [])}
            elif url.path == "/api/documents" and method == "POST":
                try:
                    body = self._body()
                except ValueError:
                    body = None
                refused = [{"line": 1, "col": 1, "code": code, "message": f"the native grammar does not take {text!r}"}
                           for text, code in store.control.get("library_refuse") or []
                           if isinstance(body, dict) and text in str(body.get("markdown") or "")]
                if not isinstance(body, dict) or not body.get("title") or not body.get("project"):
                    status, payload = 422, {"detail": "title and project are required"}
                elif refused:
                    status, payload = 422, {"detail": refused}
                else:
                    slug = body.get("slug") or re.sub(r"[^a-z0-9]+", "-", body["title"].lower()).strip("-")
                    date = body.get("date") or datetime.date.today().isoformat()
                    mine = [d for d in library_docs if d["org"] == org]
                    target = None
                    if body.get("new_version"):
                        target = next((d for d in mine if d["rel_path"] == body.get("rel_path")), None) if body.get("rel_path") \
                            else next((d for d in reversed(mine) if (d["project"], d["slug"]) == (body["project"], slug)), None)
                    kept = {k: v for k, v in body.items() if k != "assets"}
                    kept["assets"] = [a.get("name") for a in body.get("assets") or [] if isinstance(a, dict)]
                    kept["asset_sha256"] = {a.get("name"): hashlib.sha256(base64.b64decode(a.get("content_base64") or "")).hexdigest()
                                            for a in body.get("assets") or [] if isinstance(a, dict)}
                    rel = target["rel_path"] if target else f"{body['project']}/{date}-{slug}.md"
                    if target is None and any(d["rel_path"] == rel for d in mine) and not body.get("overwrite"):
                        status, payload = 409, {"detail": {"message": f"document already exists at {rel}", "rel_path": rel}}
                    else:
                        if target is None:
                            target = {"id": len(library_docs) + 41, "rel_path": rel, "org": org, "project": body["project"],
                                      "slug": slug, "versions": []}
                            library_docs.append(target)
                        target["versions"].append(kept)
                        host = self.headers.get("Host") or "127.0.0.1"
                        status, payload = 201, {"id": target["id"], "rel_path": rel, "title": body["title"],
                                                "version": len(target["versions"]), "share": body.get("share") or "members",
                                                "format": body.get("format") or "md", "url": f"http://{host}/documents/{target['id']}"}
                        entry["doc"] = {k: kept.get(k) for k in ("project", "slug", "share", "format", "new_version", "rel_path",
                                                                 "assets", "source_repo", "tags")}
            else:
                status, payload = 404, {"detail": "Not Found"}
            entry["status"] = status
            self._log(entry)
            return status, payload

        def _library_saved(self) -> dict:
            return {"documents": library_docs}

        def _install_route(self, path: str, body: dict) -> tuple:
            """The sign-in and feedback routes (under the store's lock): (status, payload)."""
            import secrets
            install = str(body.get("install_id") or "")
            if path.endswith("/sign-in"):
                import uuid
                release = body.get("release", False) if not store.control.get("no_release") else False
                if not isinstance(release, bool):  # like the server: checked with the body, before the install
                    return 400, {"detail": "release is not valid"}
                kind = body.get("kind", "link")
                if kind not in ("link", "design"):
                    return 400, {"detail": "kind is not valid"}
                target = body.get("project_id")
                if target is not None:
                    try:
                        target = str(uuid.UUID(str(target)))
                    except ValueError:
                        return 400, {"detail": "project_id is not valid"}
                if install not in store.installs:  # link registers the install: never a 404
                    store.installs[install] = {"install_id": install, "email": None,
                                               "plugin_version": body.get("plugin_version")}
                released = None
                if release:
                    released = install in store.claimed
                    store.claimed.discard(install)
                    for other in store.sign_ins.values():
                        if other["install_id"] == install and other["state"] == "pending":
                            other["state"] = "expired"
                code = "".join(secrets.choice("ABCDEFGHJKMNPQRSTWXYZ23456789") for _ in range(8))
                code = f"{code[:4]}-{code[4:]}"
                token = secrets.token_urlsafe(24)
                store.sign_ins[code] = {"token": token, "install_id": install, "repo": body.get("repo"), "kind": kind,
                                        "project_id": target, "state": "pending", "delivered": False}
                host = self.headers.get("Host") or "127.0.0.1"
                answer = {"code": code, "url": f"http://{host}/connect?code={code}", "poll_token": token,
                          "expires_in": 900, "interval": 1}
                if released is not None:
                    answer["released"] = released
                return 200, answer
            if path.endswith("/poll"):
                found = next((s for s in store.sign_ins.values() if s["token"] == body.get("poll_token")), None)
                if found is None:
                    return 404, {"status": "expired"}
                if found["state"] != "approved":
                    return 200, {"status": found["state"]}
                project = found.get("project_id") or store.project_id
                answer = {"status": "approved", "org_id": store.org_id, "project_id": project,
                          "project_name": found["repo"], "web_url": f"http://web.test/projects/{project}/workspace"}
                if not found["delivered"]:
                    found["delivered"] = True
                    answer["key"] = key
                    store.minted.append(f"sikstack {'design-link' if found.get('kind') == 'design' else 'link'} "
                                        f"({found['repo']})")
                return 200, answer
            if install not in store.installs:
                return 404, {"detail": "this install is not registered: run /sikstack:setup"}
            sent = sum(1 for r in store.reports if r.get("install_id") == install)
            if sent >= int(store.control.get("feedback_limit") or 0):
                return 429, {"detail": "too many requests — please retry later"}
            store.reports.append(dict(body))
            return 202, {"request_id": f"r{len(store.reports)}", "accepted_at": "now", "status": "accepted"}

        def _design(self, method: str, parts: list, query: str = "") -> tuple:
            """The design API (S1's): POST/GET /api/design/<project>/builds, DELETE .../builds/<id>, GET
            .../builds/<id>/notes."""
            import io
            import secrets
            import tarfile
            auth = self.headers.get("Authorization") or ""
            bearer = auth[7:] if auth.startswith("Bearer ") else None
            revises = (parse_qs(query).get("revises") or [None])[0]
            entry = {"method": method, "path": "/" + "/".join(parts), "route": "design",
                     "checkout": self.headers.get("X-Sikstack-Checkout"), "content_type": self.headers.get("Content-Type"),
                     "auth": "none" if bearer is None else ("ok" if hmac.compare_digest(bearer, key) else "bad"),
                     "revises": revises}
            answer = store.control.get("design_answer")
            if isinstance(answer, dict) and answer.get("method") in (None, method):
                store.control["design_answer"] = None
            else:
                answer = None
            wait = store.control.get("design_wait")
            if isinstance(wait, dict) and wait.get("method") in (None, method):
                store.control["design_wait"] = None
                self.wait = float(wait.get("seconds", 0)) * TIME_SCALE  # slept in _serve, outside the store's lock
            length = int(self.headers.get("Content-Length") or 0)
            stall = store.control.get("design_stall")
            if isinstance(stall, dict) and stall.get("method") in (None, method):  # a body stopped mid-send
                store.control["design_stall"] = None
                entry["bytes"], entry["status"] = len(self.rfile.read(min(int(stall.get("after", 0)), length))), "stalled"
                entry["length"] = length
                self.wait, self.close_connection = float(stall.get("seconds", 0)) * TIME_SCALE, True
                self._log(entry)
                return None  # no answer: the connection closes after the wait, the rest of the body unread
            if entry["auth"] != "ok" and answer is None:  # like the server: a key refused before the body is read
                raw, self.close_connection = b"", True
            else:
                raw = self.rfile.read(length) if length else b""
            entry["bytes"] = len(raw)
            if isinstance(answer, dict):
                status, payload = int(answer.get("status", 400)), {"detail": answer.get("detail")}
            elif entry["auth"] != "ok":
                status, payload = 401, {"detail": "a workspace key is required"}
            elif len(parts) == 6 and parts[3] == "builds" and parts[5] == "notes" and parts[2] == store.project_id:
                if method != "GET":
                    status, payload = 405, {"detail": "Method Not Allowed"}
                elif not any(b["id"] == parts[4] for b in store.builds):
                    status, payload = 404, {"detail": "build not found"}
                else:
                    status, payload = 200, {"build": parts[4], "notes": list(store.design_notes.get(parts[4], []))}
            elif len(parts) not in (4, 5) or parts[3] != "builds" or parts[2] != store.project_id:
                status, payload = 404, {"detail": "Not Found"}
            elif len(parts) == 4 and method == "GET":
                status, payload = 200, {"builds": [{**b, "version": _chain_version(store.builds, b["id"])}
                                                   for b in store.builds]}
            elif len(parts) == 4 and method == "POST":
                try:
                    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
                        members = tar.getmembers()
                        names = [m.name for m in members]
                        found = tar.extractfile("manifest.json") if "manifest.json" in names else None
                        manifest = json.loads(found.read()) if found else None
                except (tarfile.TarError, OSError, ValueError):
                    manifest, members, names = None, [], []
                entry["names"] = sorted(names)
                # the uploaded manifest's round, as packed ("absent" when it has none)
                entry["round"] = manifest.get("round", "absent") if isinstance(manifest, dict) else None
                round_obj = manifest.get("round") if isinstance(manifest, dict) and isinstance(manifest.get("round"), dict) else {}
                raw_title = (parse_qs(query).get("title") or [None])[0]
                if raw_title is None:
                    raw_title = round_obj.get("title")
                title, title_err = _norm_title(raw_title)
                parent = next((b for b in store.builds if b["id"] == revises), None) if revises else None
                raw_changes = round_obj.get("changes") if isinstance(round_obj.get("changes"), dict) else None
                round_pages_list = round_obj.get("pages") if isinstance(round_obj.get("pages"), list) else None
                changes_err = None
                if raw_changes is not None and round_pages_list:
                    allowed_round = {e for e in round_pages_list if isinstance(e, str)}
                    for e in (raw_changes.get("pages") or []):
                        if e not in allowed_round:
                            changes_err = f"round.changes.pages names a page outside this round: {e}"
                            break
                    if changes_err is None and isinstance(raw_changes.get("states"), dict):
                        for e in raw_changes["states"]:
                            if e not in allowed_round:
                                changes_err = f"round.changes.states names a page outside this round: {e}"
                                break
                if not isinstance(manifest, dict) or manifest.get("$design") != "sikstack-design-build":
                    status, payload = 400, {"detail": "the build has no marked manifest.json at its root"}
                elif revises and parent is None:
                    status, payload = 422, {"detail": f"revises={revises} is no build of this project: a build revises "
                                                      "only a build of its own project"}
                elif title_err is not None:
                    status, payload = 422, {"detail": title_err}
                elif changes_err is not None:
                    status, payload = 422, {"detail": changes_err}
                else:
                    if title is None and parent is not None:
                        title = parent.get("title")
                    changes = raw_changes if (revises and raw_changes and (raw_changes.get("pages") or raw_changes.get("states"))) else None
                    bid = "b" + "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz234567") for _ in range(25))
                    source = manifest.get("source") if isinstance(manifest.get("source"), dict) else {}
                    rec = manifest.get("recording") if isinstance(manifest.get("recording"), dict) else {}
                    host = self.headers.get("Host") or "127.0.0.1"
                    build = {"id": bid, "viewer": f"http://{host}/projects/{store.project_id}/design/{bid}",
                             "url": f"http://{bid}.design.fake.localhost/", "commit": source.get("commit"),
                             "branch": source.get("branch"), "dirty": bool(source.get("dirty")),
                             "recording": rec.get("file"), "private": str(rec.get("file") or "").startswith("design/data/local/"),
                             "size": sum(m.size for m in members if m.isreg()), "files": sum(1 for m in members if m.isreg()),
                             "published_at": f"2026-11-23T00:00:{len(store.builds):02d}Z",
                             "published_from": entry["checkout"], "revises": revises or None,
                             "title": title, "changes": changes, "share": {"on": False}}
                    # a revision that names no page keeps its parent's round, then its changed pages (inherit_round)
                    kept_round = list(round_pages_list or [])
                    if not kept_round and parent is not None and store.design_rounds.get(revises):
                        flagged = [*((raw_changes or {}).get("pages") or []), *((raw_changes or {}).get("states") or {})]
                        kept_round = list(dict.fromkeys([*store.design_rounds[revises], *flagged]))
                    store.design_rounds[bid] = kept_round
                    store.builds.insert(0, build)
                    out_build = {**build, "version": _chain_version(store.builds, bid)}
                    status, payload = 201, {"build": out_build, "viewer": build["viewer"], "url": build["url"],
                                            "round": kept_round}
            elif len(parts) == 5 and method == "DELETE":
                deleted = next((b for b in store.builds if b["id"] == parts[4]), None)
                kept = [b for b in store.builds if b["id"] != parts[4]]
                if deleted is None:
                    status, payload = 404, {"detail": "build not found"}
                else:
                    store.builds[:] = kept
                    for b in kept:  # re-parent children to the deleted build's parent
                        if b.get("revises") == parts[4]:
                            b["revises"] = deleted.get("revises")
                            if deleted.get("revises") is None:
                                b["changes"] = None
                    store.design_notes.pop(parts[4], None)
                    status, payload = 200, {"deleted": parts[4]}
            else:
                status, payload = 405, {"detail": "Method Not Allowed"}
            entry["status"] = status
            self._log(entry)
            return status, payload

        def _triage(self, method: str, parts: list, url) -> tuple:
            """The triage API (P82-1g.S5's): GET /api/feedback/<project>/triage[?limit=], GET and POST .../triage/<id>."""
            auth = self.headers.get("Authorization") or ""
            bearer = auth[7:] if auth.startswith("Bearer ") else None
            entry = {"method": method, "path": "/" + "/".join(parts), "route": "triage",
                     "checkout": self.headers.get("X-Sikstack-Checkout"),
                     "auth": "none" if bearer is None else ("ok" if hmac.compare_digest(bearer, key) else "bad")}
            answer = store.control.get("triage_answer")
            if isinstance(answer, dict) and answer.get("method") in (None, method):
                store.control["triage_answer"] = None
            else:
                answer = None
            try:
                body = self._body() if method == "POST" else {}
            except ValueError:
                body = None
            entry["body"] = body
            found = next((f for f in store.feedback if len(parts) == 5 and f["id"] == parts[4]
                          and f["project"]["id"] in store.feedback_readable()), None)
            if isinstance(answer, dict):
                status, payload = int(answer.get("status", 400)), {"detail": answer.get("detail")}
            elif entry["auth"] != "ok":
                status, payload = 401, {"detail": "a workspace key is required"}
            elif parts[2] != store.project_id:
                status, payload = 404, {"detail": "project not found"}
            elif len(parts) == 4 and method == "GET":
                limit = int((parse_qs(url.query).get("limit") or ["50"])[0])
                rows = store.feedback_untriaged()
                projects = [{"id": store.project_id, "name": store.project_name, "source": False}] + [
                    {**s, "source": True} for s in store.sources]
                status, payload = 200, {"project": store.project_id, "projects": projects, "feedback": rows[:limit],
                                        "more": len(rows) > limit}
            elif len(parts) == 5 and found is None:
                status, payload = 404, {"detail": "feedback not found"}
            elif len(parts) == 5 and method == "GET":
                agendas = store.feedback_named().get(found["id"], [])
                own = {"id": store.project_id, "name": store.project_name}
                mark = store.triage.get(found["id"]) or {"state": "filed" if agendas else "untriaged",
                                                         "agenda": agendas[0] if agendas else None,
                                                         "reason": None, "by": None, "at": None,
                                                         "project": own if agendas else None}
                status, payload = 200, {"feedback": {**found, "triage": {**mark, "agendas": agendas}}}
            elif len(parts) == 5 and method == "POST":
                if not isinstance(body, dict) or body.get("state") not in ("filed", "dismissed") or not body.get("by"):
                    status, payload = 400, {"detail": "state must be one of filed, dismissed"}
                elif ((held := store.triage.get(found["id"]) or {}).get("state") == "filed"
                      and (held.get("project") or {}).get("id") not in (None, store.project_id)):
                    on = f" ({held['agenda']})" if held.get("agenda") else ""
                    status, payload = 409, {"detail": f"this feedback is filed on another project's agenda{on}; only "
                                                      "that project's workspace moves it"}
                else:
                    filed = body["state"] == "filed"
                    mark = {"state": body["state"], "agenda": body.get("agenda"), "reason": body.get("reason"),
                            "by": body["by"], "at": f"2026-11-25T00:00:{len(store.triage):02d}Z",
                            "project": {"id": store.project_id, "name": store.project_name} if filed else None}
                    store.triage[found["id"]] = mark
                    status, payload = 200, {"feedback": found["id"], "triage": {**mark, "agendas": []}}
            else:
                status, payload = 405, {"detail": "Method Not Allowed"}
            entry["status"] = status
            self._log(entry)
            return status, payload

    return Routes
