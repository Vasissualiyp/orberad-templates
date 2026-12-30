from dataclasses import replace

from agentctl_core.model.card import card_of
from agentctl_core.model.types import Agent, TmuxLoc, Usage

from actl_templates import limits, rows
from fixtures import make_history

NOW = 1_900_000_000.0


def record(**kw) -> Agent:
    base = {
        "key": "claude-000000000001",
        "host": "box1",
        "kind": "claude",
        "cwd": "/home/alice/src/demo-project",
        "model": "claude-sonnet-5-0",
        "started_at": "2030-03-01T10:00:00+00:00",
        "last_event_at": "2030-03-02T10:00:00+00:00",
        "task": "fix the build",
        "usage": Usage(working_s=90, turns=3),
    }
    return Agent(**{**base, **kw})


def row(rec, card=None, projects=None):
    return rows.row_from_record(
        rec, card, projects=projects or {}, automated=limits.DEFAULT_AUTOMATED
    )


def test_tilde_for_own_and_other_homes():
    assert rows.tilde("/srv/me/x", "/srv/me") == "~/x"
    assert rows.tilde("/home/alice/x/", "/srv/me") == "~/x"
    assert rows.tilde("/Users/alice", "/srv/me") == "~"
    assert rows.tilde("/opt/x", "/srv/me") == "/opt/x"


def test_main_checkout():
    common = "~/src/repo/.git"
    assert rows.main_checkout("~/elsewhere", common) == ("~/src/repo", True)
    assert rows.main_checkout("~/src/repo", common) == ("~/src/repo", False)
    assert rows.main_checkout("~/src/repo/docs", common) == ("~/src/repo/docs", False)
    assert rows.main_checkout("~/src/repo-wt-fix", None) == ("~/src/repo", True)
    assert rows.main_checkout("~/src/repo/.claude/worktrees/a", common) == ("~/src/repo", True)


def test_model_names():
    assert rows.model_name("claude", "claude-opus-5-0") == "opus"
    assert rows.model_name("opencode", "provider-a/model-x") == "provider-a/model-x"
    assert rows.model_name("opencode", "Model X (display)") is None
    assert rows.model_name("claude", "") is None
    assert rows.model_short("provider-a/model-x") == "model-x"
    assert rows.model_short(None) == "default"


def test_hint_key_and_clean_line():
    assert rows.hint_key("Fix test 12 in src/app.py now") == "fix test # in <path> now"
    assert rows.hint_key("") is None and rows.hint_key(None) is None
    line = rows.clean_line("\n  use token=abcdefghijklmnop to push \nsecond")
    assert "abcdefgh" not in line and "second" not in line
    assert "abcdefgh" not in rows.hint_key(make_history.TOKEN_PROMPT)
    assert len(rows.clean_line("x " * 200)) <= limits.HINT_MAX


def test_row_from_record():
    projects = {"p1": {"id": "p1", "name": "plots", "group": "g-a"}}
    rec = record(tmux=TmuxLoc(socket="/run/s", session="work"))
    card = replace(card_of(rec), group_id="g-a", project_id="p1")
    found = row(rec, card, projects)
    assert found.ref == "box1/claude-000000000001" and found.cwd == "~/src/demo-project"
    assert (found.model, found.tmux, found.group) == ("sonnet", "work", "g-a")
    assert found.project == projects["p1"] and found.turns == 3 and len(found.days) == 2
    assert not found.automated
    assert row(rec).group is None and row(rec).project is None
    assert row(record(origin="runner")).automated
    assert row(record(spawned_by="box1/claude-2")).automated


def test_row_from_record_leaves_out_what_is_not_a_template():
    assert row(record(parent="claude-000000000002")) is None
    assert row(record(cwd="/tmp/scratch")) is None
    assert row(record(cwd="/var/tmp")) is None
    assert row(record(cwd="")) is None


def test_git_common_of_the_record():
    rec = record(cwd="/home/alice/other", extra={"git_common": "/home/alice/src/repo/.git"})
    found = row(rec)
    assert found.cwd == "~/src/repo" and found.worktree


def test_round_trip_and_malformed():
    found = make_history.rows(NOW)[0]
    assert rows.row_from_dict(rows.row_to_dict(found)) == found
    assert rows.row_from_dict({}) is None
    assert rows.row_from_dict({**rows.row_to_dict(found), "first": "x"}) is None
    assert rows.row_from_dict({**rows.row_to_dict(found), "days": 3}) is None


def test_template_id_is_stable():
    one = rows.template_id("g-a", "claude", "box1", "~/x", "opus")
    assert one == rows.template_id("g-a", "claude", "box1", "~/x", "opus")
    assert limits.TID_RE.match(one)
    assert one != rows.template_id("g-b", "claude", "box1", "~/x", "opus")


def test_params_of_row():
    found = make_history.rows(NOW)[0]
    params = rows.params_of_row(found)
    assert params["tmux"] == "demo" and params["worktree"] == "none"


def test_the_fixture_history():
    found = make_history.rows(NOW)
    assert len(found) == 40 and len(make_history.records(NOW)) == 43
    assert not any("abcdefgh" in (r.hint_line or "") for r in found)
