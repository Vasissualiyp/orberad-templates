import json
import stat
import threading

import pytest
from agentctl_core import groups
from agentctl_core.kernel.clock import FakeClock
from agentctl_core.kernel.config import Config
from agentctl_core.kernel.store import JsonStore
from agentctl_core.model.types import Actor

from actl_templates import ledger, limits, rows, runtime
from fixtures import make_history

NOW = 1_900_000_000.0
DAY = 86_400.0


@pytest.fixture
def store(tmp_path):
    return JsonStore(tmp_path / "ledger.json")


@pytest.fixture
def book(store):
    return ledger.Ledger(store, FakeClock(NOW))


def one(**kw):
    base = make_history.rows(NOW)[0]
    return rows.row_from_dict({**rows.row_to_dict(base), **kw})


def test_refresh_reads_the_records(context, fake_records, tmp_path):
    home = tmp_path / "home"
    directory = str(home / "src" / "demo-project")
    rules = [{"type": "cwd_prefix", "value": directory, "host": "*"}]
    groups.apply("new", Actor("cli", human=True), None, name="demo-project", rules=rules)
    found = make_history.records(NOW)
    wanted = [found[0], found[1], found[-3], found[-1]]
    cwds = [directory, directory, directory, "/tmp/scratch"]
    fake_records(
        [
            type(r)(**{**r.__dict__, "cwd": cwd, "host": "box1"})
            for r, cwd in zip(wanted, cwds, strict=True)
        ]
    )
    book = ledger.Ledger(JsonStore(tmp_path / "ledger.json"), FakeClock(NOW))
    assert book.refresh(automated=limits.DEFAULT_AUTOMATED) == 2
    got = book.rows()
    assert {r.cwd for r in got} == {"~/src/demo-project"}
    assert {r.group for r in got} == {"g-demo-project"}
    assert book.refreshed_at() == NOW
    assert book.refresh(automated=limits.DEFAULT_AUTOMATED) == 0


def test_a_failing_fleet_read_changes_nothing(book, monkeypatch):
    def broken(*_):
        raise OSError("no")

    monkeypatch.setattr(ledger, "_read_fleet", broken)
    assert book.refresh(automated=()) == 0 and book.refreshed_at() == 0


def test_merge_keeps_what_was_first_seen(book):
    first = one(group=None, model="sonnet", turns=1, hint_line=None, hint_key=None)
    assert book.merge([first]) == 1
    later = one(
        cwd="~/other",
        worktree=True,
        group="g-new",
        model="opus",
        turns=9,
        working_s=900.0,
        tmux="t2",
        first=NOW - 1,
        last=NOW,
        days=["2030-03-17"],
    )
    assert book.merge([later]) == 1
    (got,) = book.rows()
    assert (got.cwd, got.worktree, got.first) == (first.cwd, first.worktree, first.first)
    assert (got.group, got.model, got.turns, got.tmux) == ("g-new", "opus", 9, "t2")
    assert got.last == NOW and got.days == first.days | {"2030-03-17"}
    assert got.hint_line == later.hint_line
    assert book.merge([later]) == 0
    book.merge([one(group="g-third")])
    assert book.rows()[0].group == "g-new"


def test_old_rows_are_pruned_and_capped(book, monkeypatch):
    old = one(ref="box1/old", first=NOW - 366 * DAY)
    assert book.merge([old]) == 1 and book.rows() == []
    monkeypatch.setattr(limits, "LEDGER_MAX", 2)
    book.merge([one(ref=f"box1/{i}", first=NOW - (5 - i) * DAY) for i in range(4)])
    assert sorted(r.ref for r in book.rows()) == ["box1/2", "box1/3"]


def test_malformed_rows_are_dropped(book, store):
    book.merge([one()])
    store.update(lambda d: {**d, "rows": {**d["rows"], "box1/x": {"ref": 1}, "box1/y": 3}})
    assert len(book.rows()) == 1
    book.merge([])
    assert list(store.read()["rows"]) == [one().ref]


def test_the_file_is_private_and_holds_no_token(tmp_path):
    path = make_history.write_ledger(tmp_path / "state", NOW)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert "abcdefghijklmnop" not in path.read_text()
    assert len(json.loads(path.read_text())["rows"]) == 40


@pytest.mark.parametrize(("hub", "expected"), [("", 1), ("box1", 1), ("box2", 0)])
def test_the_worker_pass_runs_on_the_hub_only(context, book, monkeypatch, hub, expected):
    calls = []
    monkeypatch.setattr(book, "refresh", lambda **kw: calls.append(kw))
    rt = runtime.Runtime({}, book, None, None, None, None, None, None)
    rt.config = Config({"fleet": {"hub": hub}})
    runtime.install(rt)
    ledger.worker_pass(threading.Event())
    assert len(calls) == expected


def test_automated_origins_setting():
    for value, wanted in (
        (["ci"], ("ci",)),
        ("ci", limits.DEFAULT_AUTOMATED),
        (["x"] * 21, limits.DEFAULT_AUTOMATED),
    ):
        rt = runtime.Runtime({"automated_origins": value}, None, None, None, None, None, None, None)
        runtime.install(rt)
        assert runtime.automated() == wanted
