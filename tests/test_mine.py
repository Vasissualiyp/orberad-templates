import math

from fixtures import make_history
from orberad_templates import mine, rows

NOW = 1_900_000_000.0
DAY = 86_400.0


def row(a="a1", age=1.0, **kw):
    first = NOW - age * DAY
    values = {
        "ref": f"{kw.get('host', 'box1')}/{a}",
        "host": "box1",
        "kind": "claude",
        "cwd": "~/proj",
        "worktree": False,
        "model": "opus",
        "origin": "user",
        "automated": False,
        "first": first,
        "last": first,
        "turns": 4,
        "working_s": 300.0,
        "tmux": None,
        "group": "g-1",
        "project": None,
        "hint_key": None,
        "hint_line": None,
        "days": frozenset({rows.utc_day(first)}),
    }
    if prompt := kw.pop("prompt", None):
        values.update(hint_key=rows.hint_key(prompt), hint_line=rows.clean_line(prompt))
    return rows.Row(**{**values, **kw})


def agents(n, ages=(0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5), **kw):
    name = f"{kw.get('cwd', '')}-{kw.get('host', '')}"
    return [row(f"{name}-{i}", ages[i % len(ages)], **kw) for i in range(n)]


def run(found, overrides=None):
    return mine.mine(found, overrides or {}, NOW)


def weight(found):
    return run(found)[0]["support"]["weight"]


def test_support_needs_three_agents_on_two_days_or_weight_two():
    assert run(agents(2)) == []
    assert len(run([row(f"x{i}", 0.2 + i * 0.01) for i in range(3)])) == 1
    assert run([row(f"y{i}", 20 + i * 0.01) for i in range(3)]) == []
    assert len(run([row("p", 20), row("q", 21), row("r", 22)])) == 1


def test_recency_weight():
    older = agents(4, ages=(5.5, 6.5, 7.5, 8.5))
    newer = agents(4, ages=(0.5, 1.5, 2.5, 3.5))
    assert abs(weight(older) / weight(newer) - math.exp(-5 / 7)) < 0.02


def test_automated_and_thin_agents_weigh_less():
    full = weight(agents(4))
    assert abs(weight(agents(4, automated=True)) / full - 0.5) < 1e-3
    assert abs(weight(agents(4, turns=1, working_s=5.0)) / full - 0.3) < 1e-3


def test_at_most_five_mined_per_group_and_groups_are_independent():
    found = [r for i in range(7) for r in agents(4, cwd=f"~/p{i}")]
    out = run(found)
    weights = [t["support"]["weight"] for t in out]
    assert len(out) == 5 and weights == sorted(weights, reverse=True)
    both = run(found + agents(4, cwd="~/other", group="g-2"))
    assert [t["group"] for t in both].count("g-1") == 5
    assert [t["group"] for t in both].count("g-2") == 1


def test_rows_without_a_group_are_left_out():
    assert run(agents(4, group=None)) == []


def test_worktree_share_sets_worktree_new():
    plain, in_tree = agents(3), agents(3, worktree=True, host="box1", cwd="~/proj")
    assert run(plain)[0]["worktree"] == "none"
    assert run(in_tree)[0]["worktree"] == "new"


def test_model_majority_with_alternatives():
    a = [row(f"m{i}", 0.5 + i, kind="opencode", model="provider-a/one") for i in range(5)]
    b = [row(f"n{i}", 0.6 + i, kind="opencode", model="provider-a/two") for i in range(3)]
    (t,) = run(a + b)
    assert t["model"] == "provider-a/one" and t["alt_models"] == ["provider-a/two"]
    rare = [row(f"m{i}", 0.5 + i, model="one") for i in range(8)] + [row("z", 0.5, model="other")]
    assert run(rare)[0]["alt_models"] == []


def test_missing_model_means_the_harness_default():
    (t,) = run(agents(4, model=None))
    assert t["model"] is None and t["label"].split(" · ")[1] == "default"


def test_tmux_project_and_hint_thresholds():
    project = {"id": "p1", "name": "plots", "group": "g-1"}
    found = [
        row(f"a{i}", 0.5 + i, tmux="work", project=project, prompt="fix the failing test")
        for i in range(5)
    ] + [row("b", 0.5), row("c", 1.0)]
    (t,) = run(found)
    assert t["tmux"] == "work" and t["project"] == project
    assert t["prompt_hint"] == "fix the failing test" and t["prompt"] == ""
    low = [
        row(f"a{i}", 0.5 + i, tmux="work" if i < 2 else None, project=project if i < 2 else None)
        for i in range(6)
    ]
    (u,) = run(low)
    assert u["tmux"] == "new" and u["project"] is None and u["prompt_hint"] is None
    two = [row(f"a{i}", 0.5 + i, prompt="fix test 12") for i in range(2)] + agents(3)
    assert run(two)[0]["prompt_hint"] is None


def test_hint_is_redacted_and_one_line():
    token = "ghp_" + "Ab1" * 12
    found = [row(f"a{i}", 0.5 + i, prompt=f"use {token} to push\nsecond") for i in range(4)]
    hint = run(found)[0]["prompt_hint"]
    assert token not in hint and "\n" not in hint


def test_backoff_merges_failing_machines_of_one_directory():
    found = [row("a", 0.5, host="box1"), row("b", 1.5, host="box2"), row("c", 2.5, host="box3")]
    (t,) = run(found)
    assert t["host"] == "box1" and t["support"]["agents"] == 3
    assert run(found[:2]) == []


def test_old_rows_weigh_thirty_percent_and_very_old_none():
    base = weight(agents(4))
    old = agents(4, ages=(31.0, 32.0, 33.0, 34.0))
    assert run(old) and weight(old) < base * 0.3
    assert run(agents(4, ages=(400.0, 401.0))) == []


def test_ids_are_stable_and_order_does_not_matter():
    (t,) = run(agents(4))
    assert t["id"] == rows.template_id("g-1", "claude", "box1", "~/proj", "opus")
    assert run(agents(4)) == run(list(reversed(agents(4))))


def test_labels():
    (t,) = run(agents(4, kind="opencode", model="provider-a/model-x", cwd="~/src/demo-project"))
    assert t["label"] == "opencode · model-x · box1 · src/demo-project"
    named = {t["id"]: {"name": "Daily", "group": "g-1"}}
    out = run(
        agents(4, kind="opencode", model="provider-a/model-x", cwd="~/src/demo-project"), named
    )
    assert out[0]["label"] == "Daily" and out[0]["name"] == "Daily"


def test_pinned_always_shown_and_total_capped_at_eight():
    found = [r for i in range(7) for r in agents(4, cwd=f"~/p{i}")]
    every = mine.candidates(found, NOW)
    weak = every[-1]["id"]
    out = run(found, {weak: {"pinned": True, "group": "g-1"}})
    assert out[0]["id"] == weak and out[0]["source"] == "pinned" and len(out) == 6
    many = {t["id"]: {"pinned": True, "group": "g-1"} for t in every}
    assert len(run(found, many)) == 7
    more = [r for i in range(10) for r in agents(4, cwd=f"~/q{i}")]
    pins = {t["id"]: {"pinned": True, "group": "g-1"} for t in mine.candidates(more, NOW)}
    assert len(run(more, pins)) == 8


def test_hidden_never_and_pinned_order():
    found = [r for i in range(3) for r in agents(4, cwd=f"~/p{i}")]
    ids = [t["id"] for t in run(found)]
    out = run(
        found,
        {
            ids[0]: {"hidden": True, "group": "g-1"},
            ids[2]: {"pinned": True, "order": 1, "group": "g-1"},
            ids[1]: {"pinned": True, "order": 2, "group": "g-1"},
        },
    )
    assert [t["id"] for t in out] == [ids[2], ids[1]]


def test_a_pin_survives_a_model_flip():
    (t,) = run(agents(4))
    params = {"kind": "claude", "host": "box1", "cwd": "~/proj", "model": "opus"}
    pinned = {t["id"]: {"pinned": True, "group": "g-1", "params": params}}
    flipped = run(agents(4, model="sonnet"), pinned)
    assert flipped[0]["id"] == t["id"] and flipped[0]["model"] == "opus"
    assert flipped[0]["support"]["agents"] == 0 and len(flipped) == 2


def test_saved_template_shows_without_history_and_edits_apply():
    tid = rows.template_id("g-1", "codex", "box1", "~/s", None)
    params = {"kind": "codex", "host": "box1", "cwd": "~/s", "model": None}
    entry = {"saved": {"params": params}, "group": "g-1", "prompt": "hello", "model": "m-1"}
    (t,) = run([], {tid: {**entry, "name": "Mine"}})
    assert (t["source"], t["prompt"], t["model"], t["name"]) == ("saved", "hello", "m-1", "Mine")
    assert t["support"]["agents"] == 0 and "order" not in t and "supported" not in t


def test_the_fixture_history():
    found = make_history.rows(NOW)
    out = mine.mine(found, {}, NOW)
    assert {t["group"] for t in out} == {"g-demo-project", "g-docs"}
    assert all([t["group"] for t in out].count(g) <= 5 for g in ("g-demo-project", "g-docs"))
    assert len({t["id"] for t in out}) == len(out)
    first = next(t for t in out if t["kind"] == "claude" and t["cwd"] == "~/src/demo-project")
    assert first["model"] == "sonnet" and "failing test" in first["prompt_hint"]
    assert not any("abcdefgh" in str(t) for t in out)
