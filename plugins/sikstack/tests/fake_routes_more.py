"""The fake sikstack server's own routes beside the workspace API (tests/fake_sikstack.py's request handler, part two).

The install routes (sign-in, its poll, feedback), the design API and the triage API, each answering (status, payload)
under the store's lock; fake_routes.py's dispatch calls them. The methods close over the store, the key and the clock."""
from __future__ import annotations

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
    """The install, design and triage routes, as a mixin class over this store."""
    class Routes:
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
            """The design API (S1's): POST/GET /api/design/<project>/builds, DELETE .../builds/<id>, POST
            .../builds/<id>/sign."""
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
            elif len(parts) == 6 and parts[3] == "builds" and parts[2] == store.project_id and parts[5] == "sign" \
                    and method == "POST" and not store.control.get("design_older"):
                marked = next((b for b in store.builds if b["id"] == parts[4]), None)
                if marked is None:
                    status, payload = 404, {"detail": "build not found"}
                else:
                    marked["signed_at"] = marked["signed_at"] or "2026-11-23T01:00:00.000000Z"
                    status, payload = 200, {"build": marked["id"], "signed_at": marked["signed_at"]}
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
                             "title": title, "changes": changes, "signed_at": None, "share": {"on": False}}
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
            if store.control.get("design_older"):  # a server from before a build could be marked: it names no signed_at
                for row in [*(payload.get("builds") or []), *([payload["build"]] if isinstance(payload.get("build"), dict) else [])]:
                    row.pop("signed_at", None)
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
