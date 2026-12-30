import pytest
from agentctl_core.kernel.clock import FakeClock
from agentctl_core.kernel.errors import Conflict, NotFound, Refused
from agentctl_core.kernel.journal import Journal
from agentctl_core.kernel.store import JsonStore

from actl_templates import overrides
from actl_templates.rows import template_id

TID = "t-1a2b3c4d"
PARAMS = {"kind": "claude", "host": "box1", "cwd": "~/x", "model": "opus", "junk": 1}
PERSON = {"surface": "cli", "human": True, "agent": None, "role": "owner"}


def run(data, op, tid=TID, group="g-a", **args):
    return overrides.apply(data, op, group=group, tid=tid, args=args, at="now", by="cli")


def entry(data, tid=TID, group="g-a"):
    return data.get("groups", {}).get(group, {}).get(tid)


def test_pin_unpin():
    data = run({}, "pin", params=PARAMS)
    found = entry(data)
    assert found["pinned"] and "junk" not in found["params"] and found["by"] == "cli"
    assert entry(run(data, "unpin")) is None
    with pytest.raises(Refused):
        run({}, "pin")


def test_hide_clears_the_pin_and_pin_clears_the_hiding():
    data = run(run({}, "pin", params=PARAMS), "hide")
    assert entry(data)["hidden"] and "pinned" not in entry(data)
    assert "hidden" not in entry(run(data, "pin", params=PARAMS))
    assert entry(run(run({}, "hide"), "unhide")) is None


def test_rename_and_edit():
    data = run({}, "rename", name="  My \n template ")
    assert entry(data)["name"] == "My template"
    assert entry(run(data, "rename", name=None)) is None
    data = run({}, "edit", prompt="look at\x07 it\n\tnow", model="m-1")
    assert entry(data)["prompt"] == "look at it\n\tnow" and entry(data)["model"] == "m-1"
    assert entry(run(data, "edit", prompt=None, model=None)) is None
    assert entry(run(data, "edit", model=None))["prompt"]


@pytest.mark.parametrize(
    ("op", "args"),
    [
        ("rename", {"name": "x" * 61}),
        ("rename", {"name": "  "}),
        ("edit", {}),
        ("edit", {"prompt": "x" * 4001}),
        ("edit", {"prompt": "use token=abcdefghijklmnop"}),
        ("edit", {"model": "bad model!"}),
        ("order", {"ids": []}),
        ("order", {"ids": ["nope"]}),
        ("order", {"ids": [TID, TID]}),
        ("order", {"ids": [f"t-{i:08x}" for i in range(51)]}),
        ("explode", {}),
    ],
)
def test_refusals(op, args):
    with pytest.raises(Refused) as error:
        run({}, op, **args)
    assert error.value.code == "bad_request"


def test_secret_prompt_text():
    with pytest.raises(Refused, match="looks like it holds a secret"):
        run({}, "edit", prompt="token=abcdefghijklmnop")


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "No Kind"},
        {"host": "-x y"},
        {"cwd": "relative/path"},
        {"cwd": "/a\nb"},
        {"cwd": "/" + "a" * 400},
        {"tmux": "x" * 65},
        {"worktree": "yes"},
        {"project": {"id": "p"}},
        {"model": "a b"},
    ],
)
def test_check_params(change):
    with pytest.raises(Refused):
        overrides.check_params({**PARAMS, **change})


def test_check_params_defaults():
    found = overrides.check_params({"kind": "codex", "host": "box1", "cwd": "~"})
    assert found == {
        "kind": "codex",
        "host": "box1",
        "cwd": "~",
        "model": None,
        "tmux": "new",
        "worktree": "none",
        "project": None,
    }


def test_order_save_reset_and_flat():
    ids = [TID, "t-00000001"]
    data = run({}, "order", tid=None, ids=ids)
    assert [entry(data, i)["order"] for i in ids] == [0, 1]
    saved = run({}, "save", tid=None, params=PARAMS, name="Keep")
    tid = template_id("g-a", "claude", "box1", "~/x", "opus")
    assert entry(saved, tid)["saved"]["params"]["cwd"] == "~/x"
    assert entry(saved, tid)["name"] == "Keep"
    assert overrides.flat(saved)[tid]["group"] == "g-a"
    assert entry(run(saved, "unpin", tid=tid), tid)["saved"]
    assert run(saved, "reset", tid=tid)["groups"] == {}


def test_groups_that_are_gone_are_dropped():
    data = run({}, "hide", group="g-old")
    data = run(data, "hide", group="g-a", live_groups=["g-a"])
    assert list(data["groups"]) == ["g-a"]
    with pytest.raises(NotFound):
        run(data, "hide", group="g-old", live_groups=["g-a"])


@pytest.fixture
def ops(tmp_path):
    clock = FakeClock()
    journal = Journal(tmp_path / "journal", clock=clock)
    store = JsonStore(tmp_path / "overrides.json", clock=clock)
    return overrides.OverrideOps(store, clock, journal=lambda: journal), store, journal


def payload(op="hide", actor=PERSON, **kw):
    base = {"op": op, "group": "g-a", "id": TID, "args": {}, "by": "cli", "actor": actor}
    return {**base, **kw}


@pytest.mark.parametrize(
    ("actor", "code"),
    [
        ({**PERSON, "agent": "box1/claude-000000000001", "human": False}, "inside_agent"),
        ({**PERSON, "agent": "unknown"}, "inside_agent"),
        ({**PERSON, "role": "viewer"}, "viewer"),
        ({**PERSON, "human": False}, "human_only"),
        ({**PERSON, "surface": "plugin:other"}, "human_only"),
        (None, "viewer"),
    ],
)
def test_only_a_person_writes(ops, actor, code):
    with pytest.raises(Refused) as error:
        ops[0].write(payload(actor=actor))
    assert error.value.code == code


@pytest.mark.parametrize(
    "bad",
    [{"group": "nope"}, {"id": "t-zz"}, {"by": "No One"}, {"args": []}, {"expect_rev": "1"}],
)
def test_bad_requests(ops, bad):
    with pytest.raises(Refused) as error:
        ops[0].write(payload(**bad))
    assert error.value.code == "bad_request"


def test_write_revision_and_journal(ops):
    writer, store, journal = ops
    assert writer.write(payload("rename", args={"name": "Secret name"})) == {"rev": 1, "id": TID}
    assert writer.write(payload("rename", args={"name": "Secret name"}))["rev"] == 1
    with pytest.raises(Conflict):
        writer.write(payload(expect_rev=0))
    saved = writer.write(payload("save", id=None, args={"params": PARAMS}))
    assert saved["id"] == template_id("g-a", "claude", "box1", "~/x", "opus")
    assert store.read()["rev"] == 2
    events = [e for day in journal.days() for _, e in journal.read(day)]
    assert [e.data["op"] for e in events] == ["rename", "save"]
    assert all(e.name == "templates.changed" and e.origin == "plugin:templates" for e in events)
    assert "Secret name" not in str(events) and "~/x" not in str(events)
    assert set(events[0].data) == {"op", "group", "id", "rev"}
