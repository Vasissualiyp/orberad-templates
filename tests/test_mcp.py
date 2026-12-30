import json

import pytest
from agentctl_core import groups
from agentctl_core.agents import records
from agentctl_core.kernel.errors import NotFound, RateLimited, Refused
from agentctl_core.mcp.identity import Caller
from agentctl_core.model.types import Actor

from actl_templates import mcp, start

KNOWN = Caller(Actor("mcp", human=False, agent="box1/fake-000000000001"), None, None)
UNKNOWN = Caller(Actor("mcp", human=False, agent="unknown"), None, None)
SECRET = "the words of the person"


@pytest.fixture
def one(rt):
    """A template with a prompt of its own."""
    first = mcp.list_tool({"group": "demo-project"}, KNOWN)["templates"][0]
    rt.overrides_ops.write(
        {
            "op": "edit",
            "group": "g-demo-project",
            "id": first["id"],
            "args": {"prompt": SECRET},
            "by": "cli",
            "expect_rev": None,
            "actor": {"surface": "cli", "human": True, "agent": None, "role": "owner"},
        }
    )
    return first


def test_list_has_no_prompt_text(rt, one):
    found = mcp.list_tool({}, KNOWN)
    assert found["group"] is None and len(found["templates"]) >= 4
    assert SECRET not in json.dumps(found)
    assert not any("prompt" in k or "hint" in k for t in found["templates"] for k in t)
    assert mcp.list_tool({"group": "docs"}, KNOWN)["group"] == "g-docs"
    with pytest.raises(NotFound):
        mcp.list_tool({"group": "nothing"}, KNOWN)


def test_a_dry_run_says_what_without_the_prompt(rt, one):
    dry = mcp.start_tool({"id": one["id"], "dry_run": True}, UNKNOWN)
    assert dry["would"]["cwd"] == one["cwd"] and SECRET not in json.dumps(dry)


def test_an_unknown_caller_cannot_start(rt, one, monkeypatch):
    monkeypatch.setattr(start, "start_here", lambda spec: pytest.fail("started"))
    with pytest.raises(Refused) as error:
        mcp.start_tool({"id": one["id"]}, UNKNOWN)
    assert error.value.code == "inside_agent"


def test_start_goes_through_core_with_the_caller_and_the_daily_cap(rt, one, monkeypatch):
    seen = []

    def starter(spec):
        seen.append(spec)
        return start.Started("box1/fake-000000000002", "b", "g-demo-project")

    monkeypatch.setattr(start, "start_here", starter)
    config = records.context().config
    get = config.get
    monkeypatch.setattr(config, "get", lambda k, *d: 1 if k == "mcp.starts_per_day" else get(k, *d))
    done = mcp.start_tool({"id": one["id"]}, KNOWN)
    assert done == {
        "ref": "box1/fake-000000000002",
        "name": "b",
        "host": "box1",
        "group": "g-demo-project",
        "join_error": None,
    }
    assert seen[0].actor is KNOWN.actor and seen[0].prompt == SECRET
    with pytest.raises(RateLimited):
        mcp.start_tool({"id": one["id"]}, KNOWN)
    assert len(seen) == 1 and groups.view()


def test_an_agent_on_another_machine_is_told_that_the_prompt_stays_on_the_hub(rt, one, monkeypatch):
    """The hub gives an agent a listing without prompts: the start must not go on without one."""
    from agentctl_core.kernel.config import Config

    from actl_templates import hub, node

    def call(host, op, payload, timeout):
        assert (host, op) == ("box2", "templates.list")
        # what the hub answers; it names itself
        return {**node.list_op({**payload, "from": "box1"}), "host": "box2"}

    monkeypatch.setattr(
        hub,
        "current",
        lambda: hub.Hub(config=Config({"fleet": {"hub": "box2"}}), rt=rt, call=call, own="box1"),
    )
    monkeypatch.setattr(start, "start_here", lambda spec: pytest.fail("started"))
    dry = mcp.start_tool({"id": one["id"], "dry_run": True}, KNOWN)
    assert "kept on box2" in dry["blocked"] and SECRET not in json.dumps(dry)
    with pytest.raises(Refused, match="give a prompt"):
        mcp.start_tool({"id": one["id"]}, KNOWN)
    seen = []
    monkeypatch.setattr(
        start,
        "start_here",
        lambda spec: (
            seen.append(spec) or start.Started("box1/fake-000000000003", "c", "g-demo-project")
        ),
    )
    mcp.start_tool({"id": one["id"], "prompt": "the agent's own"}, KNOWN)
    assert seen[0].prompt == "the agent's own"
