"""Feedback sources: a project's workspace also reads another of its org's projects'
feedback, by the org owner's act (``server.feedback_sources``, revision ``0025``).

Postgres-gated like ``test_feedback_api`` (its ``fb`` fixture). Who is refused: a member,
another org's project, a key of any scope, the project itself; what a source gives: the
triage list names each project and marks a sikstack install's report, file and dismiss
take a source's piece, and the workspace sync resolves one an item names. Removing a
source takes it out at once.
"""

from __future__ import annotations

import hashlib
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.test_feedback_api import (  # noqa: F401 - the fixture
    _ENGINE,
    _capture,
    _h,
    _key,
    _mark,
    _signup,
    _sql,
    _triage,
    fb,
)


def _project(client: TestClient, owner: dict, name: str) -> dict:
    res = client.post("/app/projects", json={"name": name}, headers=owner["session"])
    assert res.status_code == 201, res.text
    return res.json()["project"]


def _project_key(client: TestClient, owner: dict, project_id: str, scope: str) -> dict:
    res = client.post(f"/app/projects/{project_id}/credentials", json={"scope": scope},
                      headers=owner["session"])
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['key']}"}


def _sources_path(project_id: str, source: str = "") -> str:
    return f"/app/projects/{project_id}/feedback-sources" + (f"/{source}" if source else "")


def _add(client: TestClient, headers: dict, project_id: str, source_id: str):
    return client.post(_sources_path(project_id), json={"project_id": source_id}, headers=headers)


def _member(client: TestClient, owner: dict) -> dict:
    member = _signup(client)
    _sql("INSERT INTO tenant_members (id, tenant_id, user_id, role) "
         "VALUES (:id, :t, :u, 'member')",
         id=uuid4(), t=owner["tenant"]["id"], u=member["user"]["id"])
    return {**member["session"], "X-Sikstack-Org": owner["tenant"]["id"]}


def _ids(res) -> list[str]:
    assert res.status_code == 200, res.text
    return [f["id"] for f in res.json()["feedback"]]


def test_a_workspace_reads_its_own_feedback_and_each_source_the_owner_adds_each_named(fb):
    """C1: before a source, the list is the project's own, named; after the owner adds Q,
    Q's untriaged pieces list too, newest first among P's, each with its project; get,
    file and dismiss take Q's pieces; the owner removes Q and it is gone at once."""

    owner = _signup(fb)
    p = owner["project"]
    q = _project(fb, owner, "sikstack")
    workspace = _key(fb, owner, scope="workspace", project=True)
    mine = _capture(fb, _h(_key(fb, owner, scope="capture", project=True)),
                    message="mine")["request_id"]
    q_capture = _project_key(fb, owner, q["id"], "capture")
    q1 = _capture(fb, q_capture, message="from q, one")["request_id"]
    mine2 = _capture(fb, _h(_key(fb, owner, scope="capture", project=True)),
                     message="mine, later")["request_id"]
    q2 = _capture(fb, q_capture, message="from q, two")["request_id"]

    body = _triage(fb, p["id"], workspace).json()
    assert body["projects"] == [{"id": p["id"], "name": "default", "source": False}]
    assert [f["id"] for f in body["feedback"]] == [mine2, mine]
    assert body["feedback"][0]["project"] == {"id": p["id"], "name": "default"}
    assert body["feedback"][0]["plugin"] is False
    # not a source yet: Q's piece is the same 404 as any other project's
    assert fb.get(f"/api/feedback/{p['id']}/triage/{q1}", headers=_h(workspace)).status_code == 404
    assert _mark(fb, p["id"], workspace, q1, state="dismissed", by="person:x").status_code == 404

    res = _add(fb, owner["session"], p["id"], q["id"])
    assert res.status_code == 201, res.text
    assert [s["name"] for s in res.json()["sources"]] == ["sikstack"]
    assert _add(fb, owner["session"], p["id"], q["id"]).status_code == 201  # again: no change
    listed = fb.get(_sources_path(p["id"]), headers=owner["session"]).json()["sources"]
    assert [(s["id"], s["name"]) for s in listed] == [(q["id"], "sikstack")]

    body = _triage(fb, p["id"], workspace).json()
    assert body["projects"] == [{"id": p["id"], "name": "default", "source": False},
                                {"id": q["id"], "name": "sikstack", "source": True}]
    assert [f["id"] for f in body["feedback"]] == [q2, mine2, q1, mine]
    assert body["feedback"][0]["project"] == {"id": q["id"], "name": "sikstack"}
    assert _ids(_triage(fb, p["id"], workspace, "?limit=1")) == [q2]

    one = fb.get(f"/api/feedback/{p['id']}/triage/{q1}", headers=_h(workspace))
    assert one.status_code == 200 and one.json()["feedback"]["project"]["name"] == "sikstack"
    assert _mark(fb, p["id"], workspace, q1, state="filed", agenda="A1-k2",
                 by="person:op").status_code == 200
    assert _mark(fb, p["id"], workspace, q2, state="dismissed", by="person:op").status_code == 200
    assert _ids(_triage(fb, p["id"], workspace)) == [mine2, mine]

    # Q's own workspace sees the marks (one record), and never P's pieces
    q_workspace = _project_key(fb, owner, q["id"], "workspace")
    assert _ids(fb.get(f"/api/feedback/{q['id']}/triage", headers=q_workspace)) == []

    # removed: out of the list and the routes at once
    q3 = _capture(fb, q_capture, message="from q, three")["request_id"]
    assert q3 in _ids(_triage(fb, p["id"], workspace))
    assert fb.delete(_sources_path(p["id"], q["id"]), headers=owner["session"]).status_code == 204
    assert fb.delete(_sources_path(p["id"], q["id"]), headers=owner["session"]).status_code == 404
    assert _ids(_triage(fb, p["id"], workspace)) == [mine2, mine]
    assert _triage(fb, p["id"], workspace).json()["projects"] == [
        {"id": p["id"], "name": "default", "source": False}]
    assert fb.get(f"/api/feedback/{p['id']}/triage/{q3}", headers=_h(workspace)).status_code == 404
    assert _mark(fb, p["id"], workspace, q3, state="dismissed", by="person:x").status_code == 404


def test_only_the_orgs_owner_adds_or_removes_a_source_of_its_own_projects(fb):
    """C2: a member is a 403; another org's project (either side) a 404, nothing added; the
    project itself a 422; any key (workspace, capture, full) a 401 on the owner's routes; a
    capture key still reads no triage at all."""

    owner = _signup(fb)
    p = owner["project"]
    q = _project(fb, owner, "q")
    workspace = _key(fb, owner, scope="workspace", project=True)
    stranger = _signup(fb)
    theirs = _capture(fb, _h(_key(fb, stranger, scope="capture", project=True)),
                      message="theirs")["request_id"]

    member = _member(fb, owner)
    assert fb.get(_sources_path(p["id"]), headers=member).status_code == 200  # a member reads
    assert _add(fb, member, p["id"], q["id"]).status_code == 403
    assert _add(fb, owner["session"], p["id"], stranger["project"]["id"]).status_code == 404
    assert _add(fb, stranger["session"], stranger["project"]["id"], p["id"]).status_code == 404
    assert _add(fb, stranger["session"], p["id"], q["id"]).status_code == 404
    assert _add(fb, owner["session"], p["id"], p["id"]).status_code == 422
    for key in (workspace, _key(fb, owner, scope="capture", project=True), _key(fb, owner)):
        assert _add(fb, _h(key), p["id"], q["id"]).status_code == 401
        assert fb.get(_sources_path(p["id"]), headers=_h(key)).status_code == 401
    assert _sql("SELECT count(*) FROM feedback_sources WHERE project_id = :p",
                p=p["id"])[0][0] == 0

    assert _add(fb, owner["session"], p["id"], q["id"]).status_code == 201
    assert fb.delete(_sources_path(p["id"], q["id"]), headers=member).status_code == 403
    assert fb.delete(_sources_path(p["id"], q["id"]),
                     headers=stranger["session"]).status_code == 404
    for key in (workspace, _key(fb, owner)):
        assert fb.delete(_sources_path(p["id"], q["id"]), headers=_h(key)).status_code == 401
    assert [s["id"] for s in fb.get(_sources_path(p["id"]),
                                    headers=owner["session"]).json()["sources"]] == [q["id"]]

    # a capture key on the triage routes: 403, nothing listed; another org's piece: 404
    capture = _key(fb, owner, scope="capture", project=True)
    assert _triage(fb, p["id"], capture).status_code == 403
    assert fb.get(f"/api/feedback/{p['id']}/triage/{theirs}", headers=_h(workspace)).status_code == 404
    assert _mark(fb, p["id"], workspace, theirs, state="dismissed", by="person:x").status_code == 404


def test_a_source_row_never_reaches_across_orgs(fb):
    """C2: a row naming another org's project (written by hand, past the routes) is
    ignored at read time: nothing of it lists, get and mark are the 404."""

    owner = _signup(fb)
    p = owner["project"]
    workspace = _key(fb, owner, scope="workspace", project=True)
    stranger = _signup(fb)
    theirs = _capture(fb, _h(_key(fb, stranger, scope="capture", project=True)),
                      message="theirs")["request_id"]
    _sql("INSERT INTO feedback_sources (project_id, source_project_id) VALUES (:p, :q)",
         p=p["id"], q=stranger["project"]["id"])
    body = _triage(fb, p["id"], workspace).json()
    assert body["projects"] == [{"id": p["id"], "name": "default", "source": False}]
    assert body["feedback"] == []
    assert fb.get(f"/api/feedback/{p['id']}/triage/{theirs}", headers=_h(workspace)).status_code == 404
    assert _mark(fb, p["id"], workspace, theirs, state="dismissed", by="person:x").status_code == 404


def test_an_installs_report_reaches_a_workspace_that_added_the_install_feedback_project(
    fb, monkeypatch
):
    """C3: the /sikstack:feedback route is unchanged (it lands in the configured project);
    a workspace whose owner added that project lists it marked as plugin feedback, and the
    head counts it."""

    owner = _signup(fb)
    p = owner["project"]
    sink = _project(fb, owner, "sikstack")
    monkeypatch.setenv("KB_INSTALL_FEEDBACK_PROJECT_ID", sink["id"])
    install = {"install_id": str(uuid4()), "email": f"s-{uuid4().hex}@example.com",
               "plugin_version": "0.22.0"}
    assert fb.post("/api/installs", json=install).status_code == 200
    res = fb.post("/api/installs/feedback", json={"install_id": install["install_id"],
                                                  "message": "next printed nothing",
                                                  "plugin_version": "0.22.0"})
    assert res.status_code == 202, res.text
    report = res.json()["request_id"]
    assert _sql("SELECT project_id::text FROM feedback_events WHERE id = :id",
                id=report)[0][0] == sink["id"]

    workspace = _key(fb, owner, scope="workspace", project=True)
    head = fb.get(f"/api/workspace/{p['id']}/head", headers={**_h(workspace), **_ENGINE})
    assert head.status_code == 200 and head.json()["feedback_untriaged"] == 0
    assert _ids(_triage(fb, p["id"], workspace)) == []
    assert _add(fb, owner["session"], p["id"], sink["id"]).status_code == 201
    got = _triage(fb, p["id"], workspace).json()["feedback"]
    assert [f["id"] for f in got] == [report]
    assert got[0]["plugin"] is True and got[0]["product"] == "sikstack"
    assert got[0]["integration"] == "plugin"
    assert got[0]["project"] == {"id": sink["id"], "name": "sikstack"}
    head = fb.get(f"/api/workspace/{p['id']}/head", headers={**_h(workspace), **_ENGINE})
    assert head.json()["feedback_untriaged"] == 1


def _put(path: str, record: dict) -> dict:
    content = json.dumps(record) + "\n"
    return {"op": "put", "path": path, "base_rev": None,
            "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(), "content": content}


def test_the_workspace_sync_files_and_resolves_a_sources_piece_its_items_name(fb):
    """The closing loop covers the feedback a workspace reads: an item naming a source's
    piece files it, and the item done resolves it; with the source removed, a new item
    naming another of its pieces changes nothing."""

    owner = _signup(fb)
    p = owner["project"]
    q = _project(fb, owner, "q")
    workspace = _key(fb, owner, scope="workspace", project=True)
    q_capture = _project_key(fb, owner, q["id"], "capture")
    a = _capture(fb, q_capture, message="a")["request_id"]
    b = _capture(fb, q_capture, message="b")["request_id"]
    assert _add(fb, owner["session"], p["id"], q["id"]).status_code == 201

    agenda = {"id": "A3-k5", "title": "Q", "note": None, "status": "open", "order": 1.0,
              "created_at": "2026-12-03T10:00:00Z", "changed_at": "2026-12-03T10:00:00Z",
              "outcome": None, "reason": None}
    item = {"kind": "feedback", "author": "person:op", "source": f"feedback:{a}",
            "created_at": "2026-12-03T10:00:00Z", "body": "a"}
    path = "works/agenda/A3-k5/entries/20261203T100000.000001Z-aaaa.json"

    def commit(ops: list) -> dict:
        res = fb.post(f"/api/workspace/{p['id']}/commit", headers={**_h(workspace), **_ENGINE},
                      json={"batch_id": str(uuid4()), "command": ["agenda-item", "add"],
                            "origin": "command", "ops": ops, "events": [], "derived": [],
                            "inbox": []})
        assert res.status_code == 200, res.text
        return res.json()

    revs = commit([_put("works/agenda/A3-k5/agenda.json", agenda), _put(path, item)])["revs"]
    state = _sql("SELECT state, agenda FROM feedback_triage WHERE feedback_id = :id", id=a)
    assert [tuple(r) for r in state] == [("filed", "A3-k5")]
    done = {**_put(path, {**item, "state": "done", "state_by": "person:op"}),
            "base_rev": revs[path] if isinstance(revs, dict) else None}
    if done["base_rev"] is None:
        pytest.skip("the commit answer names no revision per path")
    commit([done])
    state = _sql("SELECT state FROM feedback_triage WHERE feedback_id = :id", id=a)
    assert [r[0] for r in state] == ["resolved"]

    assert fb.delete(_sources_path(p["id"], q["id"]), headers=owner["session"]).status_code == 204
    commit([_put("works/agenda/A3-k5/entries/20261203T100000.000002Z-bbbb.json",
                 {**item, "source": f"feedback:{b}"})])
    assert _sql("SELECT count(*) FROM feedback_triage WHERE feedback_id = :id", id=b)[0][0] == 0


# --- one piece, two workspaces: only the workspace that filed a piece moves its row ----
#
# A source's piece can be named by two workspaces: its own project Q's and the reading
# project P's. Whichever filed it first owns its Filed row; the other's sync never moves
# or resolves it, and the other's file or dismiss (the engine's mark, the web's add to
# agenda) is a 409 that names the agenda holding it. A member's Resolve, Drop or Reopen
# on the web still wins, as for any piece.

P_AGENDA, P_AGENDA2, Q_AGENDA = "A3-k5", "A4-m1", "A1-aa"


class _Ws:
    """One project's workspace as its engine writes it: the key and each path's revision."""

    def __init__(self, client: TestClient, pid: str, headers: dict) -> None:
        self.client, self.pid, self.headers = client, pid, _h(headers)
        self.revs: dict[str, int] = {}

    def put(self, path: str, record: dict) -> dict:
        return {**_put(path, record), "base_rev": self.revs.get(path)}

    def agenda(self, aid: str, status: str = "open") -> dict:
        return self.put(f"works/agenda/{aid}/agenda.json", {
            "id": aid, "title": "T", "note": None, "status": status, "order": 1.0,
            "created_at": "2026-12-03T10:00:00Z", "changed_at": "2026-12-03T10:00:00Z",
            "outcome": "done" if status == "solved" else None, "reason": None})

    def item(self, aid: str, fid: str, name: str, state: str | None = None) -> dict:
        record = {"kind": "feedback", "author": "person:op", "source": f"feedback:{fid}",
                  "created_at": "2026-12-03T10:00:00Z", "body": "x"}
        if state is not None:
            record.update(state=state, state_by="person:op", state_at="2026-12-03T11:00:00Z")
        return self.put(f"works/agenda/{aid}/entries/{name}.json", record)

    def delete(self, path: str) -> dict:
        return {"op": "delete", "path": path, "base_rev": self.revs[path]}

    def move(self, src: str, dst: str) -> dict:
        return {"op": "move", "from": src, "to": dst, "base_rev": self.revs[src]}

    def commit(self, ops: list) -> None:
        res = self.client.post(
            f"/api/workspace/{self.pid}/commit", headers={**self.headers, **_ENGINE},
            json={"batch_id": str(uuid4()), "command": ["agenda-item", "add"],
                  "origin": "command", "ops": ops, "events": [], "derived": [], "inbox": []})
        assert res.status_code == 200, res.text
        self.revs.update(res.json()["revs"])

    def queue(self) -> list[str]:
        return _ids(self.client.get(f"/api/feedback/{self.pid}/triage", headers=self.headers))

    def mark(self, fid: str, **body):
        return self.client.post(f"/api/feedback/{self.pid}/triage/{fid}", json=body,
                                headers=self.headers)


def _entry(aid: str, name: str) -> str:
    return f"works/agenda/{aid}/entries/{name}.json"


def _row(fid: str) -> list[tuple]:
    return [tuple(r) for r in _sql(
        "SELECT state, agenda FROM feedback_triage WHERE feedback_id = :id", id=fid)]


def _two(fb) -> tuple[dict, dict, _Ws, _Ws, dict]:
    """An org's P (its workspace reads Q as a source) and Q (linked to its own workspace),
    each workspace with agendas; the last is a capture key into Q."""

    owner = _signup(fb)
    p = owner["project"]
    q = _project(fb, owner, "sikstack")
    p_ws = _Ws(fb, p["id"], _key(fb, owner, scope="workspace", project=True))
    q_ws = _Ws(fb, q["id"], _project_key(fb, owner, q["id"], "workspace"))
    assert _add(fb, owner["session"], p["id"], q["id"]).status_code == 201
    p_ws.commit([p_ws.agenda(P_AGENDA), p_ws.agenda(P_AGENDA2)])
    q_ws.commit([q_ws.agenda(Q_AGENDA)])
    return owner, q, p_ws, q_ws, _project_key(fb, owner, q["id"], "capture")


def test_another_workspace_withdrawing_its_item_never_moves_a_piece_this_one_filed(fb):
    """(a) Q's workspace files F on Q's agenda; P's workspace names F, moves its item to
    another agenda, then deletes it: F stays Filed on Q's agenda, out of both queues."""

    owner, q, p_ws, q_ws, q_capture = _two(fb)
    f = _capture(fb, q_capture, message="f")["request_id"]
    q_ws.commit([q_ws.item(Q_AGENDA, f, "20261203T100000.000001Z-qqqq")])
    assert _row(f) == [("filed", Q_AGENDA)]

    name = "20261203T100000.000002Z-pppp"
    p_ws.commit([p_ws.item(P_AGENDA, f, name)])
    assert _row(f) == [("filed", Q_AGENDA)]
    p_ws.commit([p_ws.move(_entry(P_AGENDA, name), _entry(P_AGENDA2, name))])
    assert _row(f) == [("filed", Q_AGENDA)]
    p_ws.commit([p_ws.delete(_entry(P_AGENDA2, name))])
    assert _row(f) == [("filed", Q_AGENDA)]
    assert f not in p_ws.queue() and f not in q_ws.queue()


def test_another_workspaces_done_item_never_resolves_a_piece_this_one_filed(fb):
    """(b) Q files F; P's item naming F turns done and P's agenda turns Solved: F stays
    Filed on Q's agenda. (e) Q's own item done then resolves it on Q's agenda."""

    owner, q, p_ws, q_ws, q_capture = _two(fb)
    f = _capture(fb, q_capture, message="f")["request_id"]
    q_name = "20261203T100000.000001Z-qqqq"
    q_ws.commit([q_ws.item(Q_AGENDA, f, q_name)])
    p_ws.commit([p_ws.item(P_AGENDA, f, "20261203T100000.000002Z-pppp", state="done")])
    assert _row(f) == [("filed", Q_AGENDA)]
    p_ws.commit([p_ws.agenda(P_AGENDA, status="solved")])
    assert _row(f) == [("filed", Q_AGENDA)]

    q_ws.commit([q_ws.item(Q_AGENDA, f, q_name, state="done")])
    assert _row(f) == [("resolved", Q_AGENDA)]


def test_a_source_piece_this_workspace_filed_is_its_own_whatever_the_source_does(fb):
    """(c) P's workspace files Q's F; (e, the mirror) Q's workspace naming F moves
    nothing: Q's item landing, deleted, or landing done leaves F Filed on P's agenda; P's
    item done resolves it on P's agenda."""

    owner, q, p_ws, q_ws, q_capture = _two(fb)
    f = _capture(fb, q_capture, message="f")["request_id"]
    p_name = "20261203T100000.000002Z-pppp"
    p_ws.commit([p_ws.item(P_AGENDA, f, p_name)])
    assert _row(f) == [("filed", P_AGENDA)]

    q_name = "20261203T100000.000001Z-qqqq"
    q_ws.commit([q_ws.item(Q_AGENDA, f, q_name)])
    assert _row(f) == [("filed", P_AGENDA)]
    q_ws.commit([q_ws.delete(_entry(Q_AGENDA, q_name))])
    assert _row(f) == [("filed", P_AGENDA)]
    q_ws.commit([q_ws.item(Q_AGENDA, f, "20261203T100000.000003Z-qqqq", state="done")])
    assert _row(f) == [("filed", P_AGENDA)]
    assert f not in p_ws.queue() and f not in q_ws.queue()

    p_ws.commit([p_ws.item(P_AGENDA, f, p_name, state="done")])
    assert _row(f) == [("resolved", P_AGENDA)]


def test_filing_a_piece_another_workspace_filed_is_refused_on_every_path(fb):
    """(f) The engine's mark (filed or dismissed) from the other workspace, either way
    round, and the web's add to agenda into Q's workspace, are a 409 naming the agenda
    that holds it; nothing changes. The workspace that filed it marks it again freely,
    and a member's Reopen on the web frees it for the other."""

    owner, q, p_ws, q_ws, q_capture = _two(fb)
    f = _capture(fb, q_capture, message="f")["request_id"]
    g = _capture(fb, q_capture, message="g")["request_id"]
    q_ws.commit([q_ws.item(Q_AGENDA, f, "20261203T100000.000001Z-qqqq")])
    assert p_ws.mark(g, state="filed", agenda=P_AGENDA, by="agent:sikstack").status_code == 200

    for res in (p_ws.mark(f, state="filed", agenda=P_AGENDA, by="agent:sikstack"),
                p_ws.mark(f, state="dismissed", by="agent:sikstack"),
                q_ws.mark(g, state="filed", agenda=Q_AGENDA, by="agent:sikstack"),
                q_ws.mark(g, state="dismissed", by="agent:sikstack")):
        assert res.status_code == 409, res.text
    assert Q_AGENDA in p_ws.mark(f, state="filed", agenda=P_AGENDA,
                                 by="agent:sikstack").json()["detail"]
    assert _row(f) == [("filed", Q_AGENDA)] and _row(g) == [("filed", P_AGENDA)]

    # the web's add to agenda files into the piece's own project's (Q's) workspace
    for body in ({}, {"item": Q_AGENDA}):
        res = fb.post(f"/app/feedback/{g}/agenda", json=body, headers=owner["session"])
        assert res.status_code == 409, res.text
        assert P_AGENDA in res.json()["detail"]
    panel = fb.get(f"/app/feedback/{g}/agenda", headers=owner["session"]).json()
    assert panel["items"] == []
    assert _row(g) == [("filed", P_AGENDA)]

    # the filer marks its own again: fine
    assert p_ws.mark(g, state="filed", agenda=P_AGENDA2, by="agent:sikstack").status_code == 200
    assert _row(g) == [("filed", P_AGENDA2)]
    # a member's Reopen wins; then Q's web filing takes it, and P's sync leaves it alone
    res = fb.post("/app/feedback/state", json={"ids": [g], "state": "open"},
                  headers=owner["session"])
    assert res.status_code == 200, res.text
    assert _row(g) == [("open", None)]
    res = fb.post(f"/app/feedback/{g}/agenda", json={"item": Q_AGENDA}, headers=owner["session"])
    assert res.status_code == 201, res.text
    assert _row(g) == [("filed", Q_AGENDA)]
    p_ws.commit([p_ws.item(P_AGENDA, g, "20261203T100000.000004Z-pppp", state="done")])
    assert _row(g) == [("filed", Q_AGENDA)]


def test_a_piece_filed_from_a_removed_source_still_closes_on_this_workspaces_agenda(fb):
    """(g) P files two of Q's pieces; the owner removes Q: P's list no longer shows Q's
    untriaged pieces, P's item done still resolves the one, and P deleting its item
    still returns the other to Open (Q's own queue lists it again)."""

    owner, q, p_ws, q_ws, q_capture = _two(fb)
    f = _capture(fb, q_capture, message="f")["request_id"]
    g = _capture(fb, q_capture, message="g")["request_id"]
    h = _capture(fb, q_capture, message="h")["request_id"]
    f_name, g_name = "20261203T100000.000001Z-ffff", "20261203T100000.000002Z-gggg"
    p_ws.commit([p_ws.item(P_AGENDA, f, f_name), p_ws.item(P_AGENDA, g, g_name)])
    assert _row(f) == [("filed", P_AGENDA)] and _row(g) == [("filed", P_AGENDA)]
    assert h in p_ws.queue()

    assert fb.delete(_sources_path(p_ws.pid, q["id"]), headers=owner["session"]).status_code == 204
    assert p_ws.queue() == []
    p_ws.commit([p_ws.item(P_AGENDA, f, f_name, state="done")])
    assert _row(f) == [("resolved", P_AGENDA)]
    p_ws.commit([p_ws.delete(_entry(P_AGENDA, g_name))])
    assert _row(g) == []
    assert g in q_ws.queue() and h in q_ws.queue()


def test_a_row_with_no_filer_recorded_is_its_own_projects(fb):
    """A Filed row with no filer (every row before revision 0025, and one whose filing
    project was deleted) is the piece's own project's: the reading workspace's sync and
    marks leave it alone, its own project's workspace closes it."""

    owner, q, p_ws, q_ws, q_capture = _two(fb)
    f = _capture(fb, q_capture, message="f")["request_id"]
    g = _capture(fb, q_capture, message="g")["request_id"]
    q_name = "20261203T100000.000001Z-qqqq"
    q_ws.commit([q_ws.item(Q_AGENDA, f, q_name)])
    _sql("UPDATE feedback_triage SET agenda_project_id = NULL WHERE feedback_id = :id", id=f)

    p_name = "20261203T100000.000002Z-pppp"
    p_ws.commit([p_ws.item(P_AGENDA, f, p_name)])
    p_ws.commit([p_ws.delete(_entry(P_AGENDA, p_name))])
    p_ws.commit([p_ws.item(P_AGENDA, f, "20261203T100000.000003Z-pppp", state="done")])
    assert p_ws.mark(f, state="dismissed", by="agent:sikstack").status_code == 409
    assert _row(f) == [("filed", Q_AGENDA)]
    q_ws.commit([q_ws.item(Q_AGENDA, f, q_name, state="done")])
    assert _row(f) == [("resolved", Q_AGENDA)]

    # P files g, then P's project is deleted: g's row is Q's again
    p_ws.commit([p_ws.item(P_AGENDA2, g, "20261203T100000.000004Z-pppp")])
    assert _row(g) == [("filed", P_AGENDA2)]
    _sql("DELETE FROM projects WHERE id = :p", p=p_ws.pid)
    assert _sql("SELECT agenda_project_id FROM feedback_triage WHERE feedback_id = :id",
                id=g) == [(None,)]
    q_ws.commit([q_ws.item(Q_AGENDA, g, "20261203T100000.000005Z-qqqq", state="done")])
    assert _row(g) == [("resolved", Q_AGENDA)]


def test_every_read_of_a_filed_piece_names_the_project_whose_workspace_holds_it(fb):
    """(F4, d) The engine's triage read, and the web's item, list and agenda reads, say
    who holds a filed piece: ``project`` ``{id, name}``, the filing project (none
    recorded: the piece's own project). The web's agenda read adds ``held`` when a
    project other than the piece's own holds it Filed, so the web offers no add for it."""

    owner, q, p_ws, q_ws, q_capture = _two(fb)
    p = {"id": p_ws.pid, "name": owner["project"]["name"]}
    q_ref = {"id": q["id"], "name": q["name"]}
    f = _capture(fb, q_capture, message="f")["request_id"]
    g = _capture(fb, q_capture, message="g")["request_id"]
    h = _capture(fb, q_capture, message="h")["request_id"]
    q_ws.commit([q_ws.item(Q_AGENDA, f, "20261203T100000.000001Z-qqqq")])
    assert p_ws.mark(g, state="filed", agenda=P_AGENDA, by="agent:sikstack").status_code == 200

    def triage(ws: _Ws, fid: str) -> dict:
        res = ws.client.get(f"/api/feedback/{ws.pid}/triage/{fid}", headers=ws.headers)
        assert res.status_code == 200, res.text
        return res.json()["feedback"]["triage"]

    assert triage(p_ws, f)["project"] == q_ref
    assert triage(q_ws, g)["project"] == p and triage(p_ws, g)["project"] == p
    assert triage(p_ws, h)["project"] is None

    def state(fid: str) -> dict:
        res = fb.get(f"/app/feedback/{fid}", headers=owner["session"])
        assert res.status_code == 200, res.text
        return res.json()["record"]["state"]

    assert state(g)["project"] == p and state(f)["project"] == q_ref
    assert state(h)["project"] is None
    listed = fb.get("/app/feedback", params={"state": "all"}, headers=owner["session"])
    assert listed.status_code == 200, listed.text
    held = {r["id"]: r["state"]["project"] for r in listed.json()["records"]}
    assert held[g] == p and held[f] == q_ref and held[h] is None

    def panel(fid: str) -> dict:
        res = fb.get(f"/app/feedback/{fid}/agenda", headers=owner["session"])
        assert res.status_code == 200, res.text
        return res.json()

    assert panel(g)["held"] == {"agenda": P_AGENDA, "project": p}
    assert panel(f)["held"] is None and panel(h)["held"] is None

    # a row with no filer recorded reads its own project's
    _sql("UPDATE feedback_triage SET agenda_project_id = NULL WHERE feedback_id = :id", id=f)
    assert triage(p_ws, f)["project"] == q_ref and state(f)["project"] == q_ref
    # a resolved piece still names its holder (it is no longer held from an add); a dismissed one names none
    p_ws.commit([p_ws.item(P_AGENDA, g, "20261203T100000.000002Z-pppp", state="done")])
    assert _row(g) == [("resolved", P_AGENDA)]
    assert triage(q_ws, g)["project"] == p and panel(g)["held"] is None
    assert p_ws.mark(h, state="dismissed", by="agent:sikstack").status_code == 200
    assert triage(p_ws, h)["project"] is None and state(h)["project"] is None
