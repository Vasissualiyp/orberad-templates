"""The routes over a real server with fixture data."""

import json
import os
import time
from pathlib import Path

import pytest
from agentctl_core import groups
from agentctl_core.model.types import Actor
from agentctl_core.testing.plugins import fixture_server
from agentctl_core.testing.web import InProcessServer

from actl_templates import contributor
from fixtures import make_history

ROOT = Path(__file__).resolve().parent.parent
LIST = "/api/x/templates/list"
WRITE = "/api/x/templates/write"


@pytest.fixture
def server(isolated):
    for name in ("demo-project", "docs"):
        groups.apply("new", Actor("cli", human=True), None, name=name)
    make_history.write_ledger(isolated / "state", time.time())
    home = Path(os.environ["HOME"])
    for name in ("src/demo-project", "notes"):
        (home / name).mkdir(parents=True, exist_ok=True)
    with fixture_server(ROOT, home=isolated) as found:
        yield found


def get(server, query="group=g-demo-project"):
    reply = server.session.get(f"{LIST}?{query}")
    assert reply.status == 200, reply.body
    return reply.json()


def post(server, path, body, status=200):
    reply = server.session.post(path, {"via": "click", **body})
    assert reply.status == status, (reply.status, reply.body)
    return reply.json()


def audit_text(home):
    found = [f.read_text() for f in home.rglob("*audit*") if f.is_file()]
    return "".join(found)


def test_list_with_groups(server):
    data = get(server, "")
    assert {g["id"] for g in data["groups"]} >= {"g-demo-project", "g-docs"}
    assert {t["group_name"] for t in data["templates"]} >= {"demo-project", "docs"}
    assert server.session.get(f"{LIST}?group=../x").status == 400


def test_changes(server, isolated):
    b = get(server)["templates"][1]
    data = post(server, WRITE, {"op": "pin", "id": b["id"]})
    assert data["templates"][0]["id"] == b["id"] and data["templates"][0]["pinned"]
    rev = data["rev"]
    post(server, WRITE, {"op": "rename", "id": b["id"], "name": "My secret name"})
    data = post(server, WRITE, {"op": "edit", "id": b["id"], "prompt": "whisper this"})
    assert data["templates"][0]["prompt"] == "whisper this"
    # the person who only reads sees the prompt too: the start sheet shows it
    assert get(server)["templates"][0]["prompt"] == "whisper this"
    stale = post(server, WRITE, {"op": "hide", "id": b["id"], "expect_rev": rev}, status=409)
    assert stale["code"] == "conflict"
    data = post(server, WRITE, {"op": "edit", "id": b["id"], "prompt": None})
    assert data["templates"][0]["prompt"] == ""
    post(server, WRITE, {"op": "order", "group": "g-demo-project", "ids": [b["id"]]})
    post(server, WRITE, {"op": "hide", "id": b["id"]})
    assert b["id"] not in [t["id"] for t in get(server)["templates"]]
    assert b["id"] in [t["id"] for t in get(server, "group=g-demo-project&all=1")["templates"]]
    post(server, WRITE, {"op": "nonsense", "id": b["id"]}, status=400)
    post(server, WRITE, {"op": "pin", "id": b["id"], "cwd": "/"}, status=400)
    post(server, WRITE, {"op": "hide", "id": "t-ffffffff"}, status=404)
    log = audit_text(isolated)
    assert "templates.pin" in log and "templates.rename" in log and b["id"] in log
    assert "secret name" not in log and "whisper" not in log


def test_only_a_person_changes(server):
    one = get(server)["templates"][0]["id"]
    reply = server.session.post(WRITE, {"op": "hide", "id": one})
    assert reply.status == 403 and reply.json()["code"] == "human_only"
    for path in (f"/api/x/templates/start/{one}", f"/api/x/templates/preview/{one}"):
        assert server.session.post(path, {"dry_run": True}).status == 403


def test_a_viewer_is_refused(isolated):
    with InProcessServer(list(contributor)) as server:
        session = server.session(role="viewer")
        assert session.get(LIST).status == 403
        assert session.post(WRITE, {"via": "click", "op": "hide"}).status == 403


def test_save(server):
    agents = server.session.get("/api/fleet").json()["cards"]
    local = next(c for c in agents if c["host"] == "box1" and not c.get("parent"))
    reply = post(server, "/api/x/templates/save", {"ref": local["ref"], "group": "g-docs"}, 404)
    assert reply["code"] == "not_found"  # the fixture's agents have no records here
    post(server, "/api/x/templates/save", {"ref": "x" * 201}, status=400)


def test_preview_and_start(server, isolated):
    one = next(t for t in get(server)["templates"] if t["tmux"] == "demo")
    path = f"/api/x/templates/start/{one['id']}"
    dry = post(server, path, {"dry_run": True, "prompt": "never logged"})
    assert dry["blocked"] is None and dry["would"]["prompt"] == "never logged"
    preview = post(server, f"/api/x/templates/preview/{one['id']}", {"model": "opus"})
    assert preview["dry_run"] and preview["would"]["model"] == "opus"
    done = post(server, path, {"prompt": "never logged either"})
    assert done["agent"]["ref"] == done["card"]["ref"]
    assert done["join_error"] is None
    post(server, "/api/x/templates/start/t-ffffffff", {}, status=404)
    log = audit_text(isolated)
    assert "templates.start" in log and one["id"] in log
    assert "never logged" not in log and "demo-project" not in log.replace("g-demo-project", "")


def test_a_preview_starts_nothing_and_has_a_rate_of_its_own(server):
    one = next(t for t in get(server)["templates"] if t["tmux"] == "demo")
    cards = len(server.session.get("/api/fleet").json()["cards"])
    path = f"/api/x/templates/preview/{one['id']}"
    for _ in range(30):
        assert post(server, path, {})["dry_run"] is True
    assert server.session.post(path, {"via": "click"}).status == 429
    assert len(server.session.get("/api/fleet").json()["cards"]) == cards
    # the previews did not use up the person's other requests, nor the starts
    data = post(server, WRITE, {"op": "pin", "id": one["id"]})
    assert data["templates"][0]["pinned"]
    done = post(server, f"/api/x/templates/start/{one['id']}", {})
    assert done["agent"]["ref"]


def test_the_start_source_over_the_api(server):
    reply = server.session.get("/api/new/choices?group=g-demo-project")
    assert reply.status == 200, reply.body
    source = next(s for s in reply.json()["sources"] if s["id"] == "templates")
    assert source["label"] == "Common in this group"
    chip = next(o for o in source["options"] if o["disabled"] is None)
    assert chip["fill"]["group"] == "g-demo-project" and chip["fill"]["cwd"]
    assert "agents" in chip["detail"] and "prompt" not in chip["fill"]
    assert json.dumps(source)
