from agentctl_core import groups
from agentctl_core.model.types import Actor, HostRow

from actl_templates import listing, rows, runtime
from fixtures import make_history

NOW = 1_900_000_000.0
DAY = 86_400.0
HOSTS = (
    HostRow("box1", local=True),
    HostRow("box2", up=False, age_s=10_800.0),
)


def inputs(found=None, over=None, **kw):
    base = {
        "rows": make_history.rows(NOW) if found is None else found,
        "overrides": over or {},
        "hosts": HOSTS,
        "live_projects": frozenset(),
        "now": NOW,
        "host": "box1",
    }
    return listing.Inputs(**{**base, **kw})


def test_shape():
    data = listing.build(inputs(), group="g-demo-project")
    assert set(data) == {
        "group",
        "rev",
        "computed_at",
        "hidden",
        "host",
        "stale_listing",
        "fetched_at",
        "templates",
    }
    assert data["group"] == "g-demo-project" and data["host"] == "box1"
    assert {t["group"] for t in data["templates"]} == {"g-demo-project"}
    assert set(data["templates"][0]) == set(listing.FIELDS)
    assert data["templates"][0]["place"] == "src/demo-project"


def test_stale_reasons():
    by_host = {t["host"]: t["stale"] for t in listing.build(inputs())["templates"]}
    assert by_host == {"box1": None, "box2": "offline for 3 h", "box9": "unknown machine"}
    for row, reason in (
        (HostRow("box1", mode="agentless"), "read-only machine"),
        (HostRow("box1", interactive=False), "read-only machine"),
        (HostRow("box1", stale=True), "offline"),
    ):
        assert listing.stale_reason({"host": "box1"}, (row,), NOW) == reason
    assert listing.stale_reason({"host": "box1"}, (), NOW) is None


def test_hidden_and_all():
    shown = listing.build(inputs(), group="g-demo-project")["templates"]
    tid = shown[0]["id"]
    over = {"rev": 3, "groups": {"g-demo-project": {tid: {"hidden": True}}}}
    data = listing.build(inputs(over=over), group="g-demo-project")
    assert data["hidden"] == 1 and data["rev"] == 3
    assert tid not in [t["id"] for t in data["templates"]]
    every = listing.build(inputs(over=over), group="g-demo-project", all=True)["templates"]
    assert [t["hidden"] for t in every if t["id"] == tid] == [True]
    weak = [r for r in make_history.rows(NOW) if r.kind == "fake"][:1]
    assert listing.build(inputs(weak))["templates"] == []
    assert len(listing.build(inputs(weak), all=True)["templates"]) == 1


def test_project_and_group_that_are_gone():
    project = {"id": "p1", "name": "plots", "group": "g-demo-project"}
    found = [
        rows.row_from_dict({**rows.row_to_dict(r), "project": project})
        for r in make_history.rows(NOW)
    ]
    live = listing.build(inputs(found, live_projects=frozenset({"p1"})))["templates"]
    assert all(t["project"] == project for t in live)
    assert all(t["project"] is None for t in listing.build(inputs(found))["templates"])
    left = listing.build(inputs(live_groups=frozenset({"g-docs"})))["templates"]
    assert {t["group"] for t in left} == {"g-docs"}


def test_text():
    base = make_history.rows(NOW)
    found = [r for r in base if r.group == "g-docs" and r.host == "box1"]
    (t,) = listing.build(inputs(found))["templates"]
    expected = (
        "▌docs (g-docs)\n"
        f"  {t['id']}   claude · sonnet · box1 · ~/notes  5 agents, last 2 d ago  tmux notes\n"
        "      hint: tidy the meeting notes"
    )
    assert listing.text(listing.build(inputs(found)), {"g-docs": "docs"}) == expected
    empty = listing.build(inputs([]))
    assert listing.text(empty, {}).startswith("No templates yet: they appear once three")
    over = {"groups": {"g-docs": {t["id"]: {"hidden": True}}}}
    assert listing.text(listing.build(inputs(found, over)), {}).endswith("(1 hidden: --all)")


def test_marks_and_support_text():
    assert listing.support_text({"source": "saved", "support": {"agents": 0}}, NOW) == "saved"
    assert listing.support_text({"source": "auto", "support": {}}, NOW) == "no history yet"
    support = {"agents": 1, "last_used": NOW - 3 * DAY}
    assert listing.support_text({"support": support}, NOW) == "1 agent, last 3 d ago"


def test_compute_reads_this_machine(context, tmp_path):
    groups.apply("new", Actor("cli", human=True), None, name="demo-project")
    groups.apply("new", Actor("cli", human=True), None, name="docs")
    make_history.write_ledger(context.paths.state_dir, context.clock.now())
    api = _api(context)
    rt = runtime.build(api)
    data = listing.compute(rt)
    assert data["host"] == "box1"
    assert {t["group"] for t in data["templates"]} == {"g-demo-project", "g-docs"}


def _api(ctx):
    from types import SimpleNamespace

    from agentctl_core.kernel.store import JsonStore

    directory = ctx.paths.plugin_state_dir / "templates"
    return SimpleNamespace(
        store=lambda name: JsonStore(directory / f"{name}.json"),
        settings={},
        journal=lambda: ctx.journal,
        paths=ctx.paths,
        clock=ctx.clock,
        log=None,
        on_ready=lambda fn: None,
    )
