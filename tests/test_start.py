from types import SimpleNamespace

import pytest
from agentctl_core.kernel.errors import Ambiguous, NotFound, Refused
from agentctl_core.model.types import Actor

from actl_templates import start

PERSON = Actor("cli", human=True)


def template(**kw):
    base = {
        "id": "t-1a2b3c4d",
        "group": "g-a",
        "label": "claude · sonnet · box1 · src/x",
        "name": None,
        "source": "auto",
        "kind": "claude",
        "model": "sonnet",
        "host": "box1",
        "cwd": "~/src/x",
        "worktree": "none",
        "tmux": "new",
        "project": None,
        "prompt": "",
        "stale": None,
    }
    return {**base, **kw}


def listing(*templates):
    return {"templates": list(templates)}


def nothing(_kind):
    return ()


@pytest.fixture(autouse=True)
def home(tmp_path, context):
    (tmp_path / "home" / "src" / "x").mkdir(parents=True, exist_ok=True)


def run(t, **kw):
    kw.setdefault("catalogue", nothing)
    return start.run(listing(t), t["id"], actor=PERSON, here="box1", **kw)


def test_what_a_template_starts():
    t = template(worktree="new", tmux="demo", project={"id": "p-1"}, prompt="go")
    spec = start.spec_of(t, actor=PERSON)
    assert (spec.kind, spec.host, spec.cwd, spec.model) == ("claude", "box1", "~/src/x", "sonnet")
    assert (spec.worktree, spec.tmux_session, spec.group) == ("", "demo", "g-a")
    assert (spec.join_project, spec.prompt, spec.origin) == ("p-1", "go", "templates")
    assert spec.refs == {"templates": "t-1a2b3c4d"} and spec.actor is PERSON
    plain = start.spec_of(template(), actor=PERSON, prompt="mine", model="opus", host="box2")
    assert (plain.worktree, plain.tmux_session, plain.join_project) == (None, None, None)
    assert (plain.prompt, plain.model, plain.host) == ("mine", "opus", "box2")
    assert start.spec_of(template(), actor=PERSON).prompt is None


def test_find_by_beginning():
    a, b = template(), template(id="t-1a2b9999")
    assert start.find(listing(a, b), "t-1a2b3") is a
    with pytest.raises(Ambiguous):
        start.find(listing(a, b), "t-1a2b")
    for short in ("t-1a2", "t-ffff", "1a2b3c4d"):
        with pytest.raises(NotFound):
            start.find(listing(a, b), short)


@pytest.mark.parametrize(
    ("t", "code", "text"),
    [
        (template(stale="offline for 3 h"), "host_down", "greyed: offline for 3 h"),
        (template(cwd="~/src/none"), "bad_request", "no directory ~/src/none on box1"),
        (template(model="big-model"), "denied_model", "denied"),
    ],
)
def test_what_blocks(context, monkeypatch, t, code, text):
    monkeypatch.setattr(context.config, "get", denying(context.config.get))
    dry, done = run(t, dry_run=True)
    assert done is None and text in dry["blocked"]
    with pytest.raises(Refused) as error:
        run(t, starter=lambda spec: pytest.fail("started"))
    assert error.value.code == code


def denying(get):
    return lambda key, *d: ["BIG-*"] if key == "models.deny" else get(key, *d)


def test_warnings():
    dry, _ = run(template(), dry_run=True, catalogue=lambda k: [SimpleNamespace(id="opus")])
    assert dry["blocked"] is None
    assert dry["warnings"] == ["sonnet is not in the list of claude; it is passed on as is"]
    other, _ = run(template(cwd="/nowhere"), dry_run=True, host="box2")
    assert other["blocked"] is None
    assert other["warnings"] == ["the directory is checked when box2 starts the agent"]
    # a greyed machine says nothing about another one that is asked for instead
    moved, _ = run(template(stale="offline"), dry_run=True, host="box2")
    assert moved["blocked"] is None


@pytest.mark.parametrize("bad", [{"prompt": "x" * 100_001}, {"model": "a b"}, {"host": "no host"}])
def test_bad_requests(bad):
    for dry in (True, False):
        with pytest.raises(Refused) as error:
            run(template(), dry_run=dry, **bad)
        assert error.value.code == "bad_request"


def test_unknown_template():
    args = {"actor": PERSON, "here": "box1", "catalogue": nothing}
    dry, done = start.run(listing(), "t-ffffffff", dry_run=True, **args)
    assert done is None and dry["blocked"] == "unknown template t-ffffffff"
    with pytest.raises(NotFound):
        start.run(listing(), "t-ffffffff", **args)


def test_a_dry_run_starts_nothing_and_a_start_does():
    seen = []

    def starter(spec):
        seen.append(spec)
        return start.Started("box1/claude-1", "a", "g-a", {"code": "x", "text": "no project"})

    dry, _ = run(template(), dry_run=True, starter=starter)
    assert not seen and dry["would"]["cwd"] == "~/src/x" and dry["would"]["worktree"] is False
    answer, done = run(template(), starter=starter)
    assert len(seen) == 1 and done.ref == "box1/claude-1"
    assert answer["agent"] == {"ref": "box1/claude-1", "name": "a"}
    assert answer["join_error"]["text"] == "no project"


def test_a_withheld_prompt_is_never_dropped_silently():
    """A listing without prompts (an agent's, on a machine that is not the hub) still says
    which template has one: starting it without a prompt of the caller's is refused."""
    t = template(prompt="", prompt_withheld=True)
    found = {"host": "box2", "templates": [t]}
    started = []
    dry, _ = start.run(found, t["id"], actor=PERSON, here="box1", dry_run=True, catalogue=nothing)
    assert dry["blocked"] == (
        "this template's own prompt is kept on box2 and is not sent from here: give a prompt"
    )
    with pytest.raises(Refused, match="kept on box2"):
        start.run(
            found, t["id"], actor=PERSON, here="box1", catalogue=nothing, starter=started.append
        )
    assert started == []
    done = SimpleNamespace(ref="box1/fake-1", name="a", group="g-a", join_error=None)
    answer, _ = start.run(
        found,
        t["id"],
        actor=PERSON,
        here="box1",
        catalogue=nothing,
        prompt="mine",
        starter=lambda spec: started.append(spec) or done,
    )
    assert answer["blocked"] is None and started[0].prompt == "mine"
