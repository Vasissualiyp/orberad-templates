import pytest
from agentctl_core import groups
from agentctl_core.kernel.clock import FakeClock
from agentctl_core.kernel.config import Config
from agentctl_core.kernel.errors import Refused
from agentctl_core.kernel.journal import Journal
from agentctl_core.kernel.store import JsonStore
from agentctl_core.model.types import Actor

from actl_templates import node, overrides, runtime
from actl_templates.hub import Hub
from actl_templates.ledger import Ledger
from fixtures import make_history

PERSON = Actor("cli", human=True)
AGENT = Actor("mcp", human=False, agent="box1/claude-1")
NOW = 1_900_000_000.0
ANSWER = {
    "group": None,
    "templates": [{"id": "t-00000001", "prompt": "secret plan", "prompt_hint": "hint"}],
}
REMOTE = Config({"fleet": {"hub": "box2"}})


@pytest.fixture
def rt(tmp_path):
    clock = FakeClock(NOW)
    directory = tmp_path / "plugin"
    store = JsonStore(directory / "overrides.json", clock=clock)
    found = runtime.Runtime(
        settings={},
        ledger=Ledger(JsonStore(directory / "ledger.json"), clock),
        overrides=store,
        overrides_ops=overrides.OverrideOps(store, clock),
        cache=JsonStore(directory / "hub-cache.json", clock=clock),
        journal_dir=tmp_path / "journal",
        clock=clock,
        log=None,
    )
    Journal(found.journal_dir)
    runtime.install(found)
    return found


class Calls:
    def __init__(self, answer=ANSWER):
        self.answer, self.made = answer, []

    def __call__(self, host, op, payload, timeout):
        self.made.append((host, op, payload, timeout))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def down():
    return Refused("host_down", "nope", host="box2")


def test_local(context, rt):
    groups.apply("new", PERSON, None, name="demo-project")
    rt.ledger.merge(make_history.rows(NOW))
    hub = Hub(config=Config({}), rt=rt, own="box1")
    assert hub.local and hub.name == "box1"
    data = hub.listing(group=None, all=False, actor=PERSON)
    assert data["templates"]
    tid = data["templates"][0]["id"]
    done = hub.write(
        "hide",
        group="g-demo-project",
        tid=tid,
        args={},
        expect_rev=None,
        actor=PERSON,
        by="cli",
    )
    assert done == {"rev": 1, "id": tid}


def test_remote_payloads(rt):
    call = Calls()
    hub = Hub(config=REMOTE, rt=rt, call=call, own="box1")
    assert not hub.local
    assert hub.listing(group="g-a", all=True, actor=PERSON) == ANSWER
    host, op, payload, timeout = call.made[0]
    assert (host, op, timeout) == ("box2", "templates.list", 30.0)
    assert payload["group"] == "g-a" and payload["all"] is True and payload["actor"]["human"]
    call.answer = {"rev": 1, "id": "t-00000001"}
    hub.write(
        "hide",
        group="g-a",
        tid="t-00000001",
        args={},
        expect_rev=4,
        actor=PERSON,
        by="cli",
    )
    _, op, payload, _ = call.made[1]
    assert op == "templates.write" and payload["expect_rev"] == 4 and payload["by"] == "cli"


def test_cache_when_the_hub_is_down(rt):
    call = Calls()
    hub = Hub(config=REMOTE, rt=rt, call=call, own="box1")
    hub.listing(group=None, all=False, actor=PERSON)
    call.answer = down()
    cached = hub.listing(group=None, all=False, actor=PERSON)
    assert cached["stale_listing"] and cached["fetched_at"].startswith("2030-")
    assert cached["templates"] == ANSWER["templates"]
    assert hub.listing(group=None, all=False, actor=AGENT)["templates"][0]["prompt"] == ""
    with pytest.raises(Refused, match="box2 is unreachable: templates are kept there"):
        hub.listing(group="g-other", all=False, actor=PERSON)
    with pytest.raises(Refused, match="unreachable"):
        hub.write("hide", group="g-a", tid=None, args={}, expect_rev=None, actor=PERSON, by="cli")
    rt.clock.advance(86_401)
    with pytest.raises(Refused, match="unreachable"):
        hub.listing(group=None, all=False, actor=PERSON)


def test_an_agent_answer_does_not_replace_the_persons(rt):
    call = Calls()
    hub = Hub(config=REMOTE, rt=rt, call=call, own="box1")
    hub.listing(group=None, all=False, actor=PERSON)
    call.answer = {"group": None, "templates": []}
    hub.listing(group=None, all=False, actor=AGENT)
    call.answer = down()
    assert hub.listing(group=None, all=False, actor=PERSON)["templates"]


def test_errors_of_the_hub(rt):
    call = Calls(Refused("unsupported", "no node op"))
    hub = Hub(config=REMOTE, rt=rt, call=call, own="box1")
    with pytest.raises(Refused, match="the templates plugin is not installed on box2"):
        hub.listing(group=None, all=False, actor=PERSON)
    call.answer = {"nothing": 1}
    with pytest.raises(Refused, match="unusable"):
        hub.listing(group=None, all=False, actor=PERSON)


def test_list_op_blanks_prompts_for_agents(context, rt):
    groups.apply("new", PERSON, None, name="demo-project")
    rt.ledger.merge(make_history.rows(NOW))
    person = {"surface": "cli", "human": True, "agent": None, "role": "owner"}
    full = node.list_op({"actor": person, "from": "box2"})["templates"]
    assert any(t["prompt_hint"] for t in full)
    forged = (
        {**person, "agent": "unknown"},
        {**person, "role": "viewer"},
        {**person, "surface": "plugin:other"},
        {**person, "surface": "nonsense"},
        None,
    )
    for actor in forged:
        rows = node.list_op({"actor": actor, "from": "box2"})["templates"]
        assert rows and all(t["prompt"] == "" and t["prompt_hint"] is None for t in rows)
    for bad in ({"group": "x"}, {"all": "yes"}):
        with pytest.raises(Refused):
            node.list_op(bad)
