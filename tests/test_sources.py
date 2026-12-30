import json

from agentctl_core.model.types import Actor

from actl_templates import sources

OWNER = Actor("web")
PERSON = {"surface": "cli", "human": True, "agent": None, "role": "owner"}


def options(group="g-demo-project", actor=OWNER):
    return sources.options({"group": group, "host": None, "kind": None, "actor": actor})


def edit(rt, tid, args, op="edit"):
    payload = {"op": op, "group": "g-demo-project", "id": tid, "args": args, "by": "cli"}
    rt.overrides_ops.write({**payload, "expect_rev": None, "actor": PERSON})


def test_a_chip_fills_the_form_and_no_more(rt):
    chips = options()
    assert chips and len(chips) <= 8
    worn = next(c for c in chips if c["fill"].get("tmux_session") == "demo")
    assert worn["fill"]["kind"] == "claude" and worn["fill"]["group"] == "g-demo-project"
    assert "worktree" not in worn["fill"] and "prompt" not in worn["fill"]
    assert "agents" in worn["detail"] and worn["disabled"] is None
    assert all(isinstance(v, str) for c in chips for v in c["fill"].values())
    assert any(c["disabled"] == "unknown machine" for c in chips)


def test_only_the_persons_own_prompt_and_only_for_a_person(rt):
    first = options()[0]["id"]
    edit(rt, first, {"prompt": "my own words"})
    assert options()[0]["fill"]["prompt"] == "my own words"
    for actor in (Actor("web", role="viewer"), Actor("mcp", agent="unknown"), None):
        assert "my own words" not in json.dumps(options(actor=actor))
    edit(rt, first, {}, op="hide")
    assert first not in [c["id"] for c in options()]


def test_no_group_or_no_runtime_means_no_chips(context):
    assert options(group=None) == []
    assert options() == []  # nothing is booted: the form stays without chips
