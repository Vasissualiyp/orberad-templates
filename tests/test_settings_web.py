"""The plugin's one setting over the web of a real server, and what the web may not touch: the
machine that keeps the templates comes from the config file, never from settings.json."""

import json
import time
from pathlib import Path

import pytest
from agentctl_core import groups
from agentctl_core.model.types import Actor
from agentctl_core.testing import plugins, web

from fixtures import make_history

TREE = Path(__file__).resolve().parent.parent
LIST = "/api/x/templates/list?group=g-demo-project"


@pytest.fixture
def home(isolated):
    for name in ("demo-project", "docs"):
        groups.apply("new", Actor("cli", human=True), None, name=name)
    make_history.write_ledger(isolated / "state", time.time())
    plugins.home_with(TREE, isolated)
    return isolated


def serve(home, paired=None):
    server = web.ServerProcess(env={"ACTL_HOME": str(home)})
    if paired is None:
        return server, web.pair(server.url, server.pair_link)
    session = web.HttpSession(server.url)
    session.cookie, session.token = paired.cookie, paired.token
    return server, session


def own_schema(found):
    if isinstance(found, dict) and "schemas" in found:
        found = found["schemas"]
    [entry] = [s for s in found if s.get("owner") == "templates"]
    return entry["schema"]


def save(session, values, rev):
    return session.post(
        "/api/settings", {"owner": "templates", "values": values, "expect_rev": rev}
    )


def still_here(session):
    """The listing is computed on this machine, which nothing but the config file can change."""
    reply = session.get(LIST)
    assert reply.status == 200, reply.body
    data = reply.json()
    assert data["host"] == "box1" and not data["stale_listing"] and data["templates"]


def test_the_web_sets_the_origins_and_nothing_else(home):
    server, session = serve(home)
    with server:
        properties = own_schema(session.get("/api/settings/schema").json())["properties"]
        assert set(properties) == {"automated_origins"}
        assert properties["automated_origins"]["x-restart"] is True
        rev = session.get("/api/settings").json()["rev"]
        for values in ({"hub": "box7"}, {"automated_origins": "ci"}, {"automated_origins": [1]}):
            refused = save(session, values, rev)
            assert (refused.status, refused.json()["code"]) == (400, "bad_request"), values
        assert save(session, {"automated_origins": ["ci"]}, rev).status == 200
        found = session.get("/api/settings").json()["values"]["templates"]
        assert found == {"automated_origins": ["ci"]}
        still_here(session)


def test_a_hand_written_settings_file_does_not_move_the_hub(home):
    server, session = serve(home)
    with server:
        assert save(session, {"automated_origins": ["ci"]}, 0).status == 200
    [path] = list(home.rglob("settings.json"))
    data = json.loads(path.read_text())
    data["items"]["templates"]["hub"] = "box7"
    data["items"]["core"] = {"fleet": {"hub": "box7"}}
    path.write_text(json.dumps(data))
    server, session = serve(home, session)
    with server:
        still_here(session)
        assert "box7" not in server.logs
