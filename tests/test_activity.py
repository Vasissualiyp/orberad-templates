from types import SimpleNamespace

import pytest
from agentctl_core.kernel.clock import FakeClock, iso
from agentctl_core.kernel.journal import Journal
from agentctl_core.kernel.types import Event

from actl_templates import activity
from fixtures import make_history

NOW = 1_900_000_000.0
DAY = 86_400.0
A, B = "box1/claude-a", "box1/claude-b"


def changed(ref, at, old, new):
    data = {"key": ref.split("/")[1], "from": old, "to": new}
    return Event("agent.changed", data, scope=ref, ts=iso(at))


@pytest.fixture
def journal(tmp_path):
    log = Journal(tmp_path / "journal")
    log.append(Event("agent.added", {}, scope=A, ts=iso(NOW - 3 * DAY)))
    log.append(changed(A, NOW - 3 * DAY, "working", "done"))
    log.append(changed(A, NOW - DAY, "working", "idle"))
    log.append(changed(A, NOW - DAY, "done", "working"))
    log.append(changed(B, NOW - DAY, "working", "done"))
    log.append(changed(A, NOW - 60 * DAY, "working", "done"))
    return log


def test_journal_days_and_turns(journal):
    source = activity.JournalActivity(journal.directory, FakeClock(NOW))
    got = source.activity([A, "box1/none"], NOW - 365 * DAY, NOW)
    assert set(got) == {A} and got[A].turns == 2 and len(got[A].days) == 2
    assert got[A].last == pytest.approx(NOW - DAY)


def test_journal_line_cap_keeps_the_newest_days(journal):
    source = activity.JournalActivity(journal.directory, FakeClock(NOW), max_lines=2)
    got = source.activity([A, B], NOW - 30 * DAY, NOW)
    assert got[A].turns == 1 and B not in got


def test_journal_result_is_kept_for_a_while(journal):
    clock = FakeClock(NOW)
    source = activity.JournalActivity(journal.directory, clock)
    assert source.activity([B], NOW - 30 * DAY, NOW)[B].turns == 1
    journal.append(changed(B, NOW - 100, "working", "done"))
    assert source.activity([B], NOW - 30 * DAY, NOW)[B].turns == 1
    clock.advance(901)
    assert source.activity([B], NOW - 30 * DAY, NOW)[B].turns == 2


def test_timeline_adapter():
    seen = []

    def query(*args, **kwargs):
        seen.append((args, kwargs))
        state = SimpleNamespace(
            ref=A, kind="agent.state", ts=iso(NOW), data={"from": "working", "to": "done"}
        )
        start = SimpleNamespace(ref=A, kind="agent.started", ts=iso(NOW - DAY), data={})
        return SimpleNamespace(events=(state, start))

    got = activity.TimelineActivity(query, FakeClock(NOW)).activity([A], NOW - DAY, NOW)
    assert got[A].turns == 1 and len(got[A].days) == 2
    assert seen[0][0][2] == ["agent.started", "agent.state"] and seen[0][1]["limit"] == 2000


def test_a_failing_source_has_nothing(tmp_path):
    def query(*_, **__):
        raise RuntimeError("down")

    assert activity.TimelineActivity(query, FakeClock(NOW)).activity([A], 0, NOW) == {}
    assert activity.NoActivity().activity([A], 0, NOW) == {}


@pytest.mark.parametrize(("error", "kind"), [(NotImplementedError, "Journal"), (None, "Timeline")])
def test_pick(monkeypatch, tmp_path, error, kind):
    def query(*_, **__):
        if error:
            raise error
        return SimpleNamespace(events=())

    module = SimpleNamespace(query=query)
    monkeypatch.setattr(activity.importlib, "import_module", lambda name: module)
    found = activity.pick(tmp_path, FakeClock(NOW))
    assert type(found).__name__ == f"{kind}Activity"
    assert activity.pick(tmp_path, FakeClock(NOW)) is found


def test_enrich():
    row = make_history.rows(NOW)[0]
    act = {row.ref: activity.Act(frozenset({"2031-01-01"}), 99, row.last + 5)}
    (got,) = activity.enrich([row], act)
    assert got.turns == 99 and got.last == row.last + 5 and "2031-01-01" in got.days
    assert activity.enrich([row], {}) == [row]
