"""When each agent was active, from the event journal now and from the timeline later."""

from __future__ import annotations

import importlib
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from agentctl_core.kernel import log
from agentctl_core.kernel.clock import Clock, iso, parse
from agentctl_core.kernel.journal import Journal

from actl_templates import limits
from actl_templates.rows import Row, utc_day

TIMELINE_LIMIT = 2000


@dataclass(frozen=True)
class Act:
    days: frozenset[str]
    turns: int
    last: float


class Activity(Protocol):
    def activity(self, refs: Collection[str], start: float, end: float) -> dict[str, Act]: ...


class NoActivity:
    def activity(self, refs: Collection[str], start: float, end: float) -> dict[str, Act]:
        return {}


def _fold(events: Iterable[tuple[str | None, str, float, Mapping[str, Any]]]) -> dict[str, Act]:
    """(ref, kind, time, data) folded per agent; `kind` is "turn?" for a change of state."""
    days: dict[str, set[str]] = {}
    turns: dict[str, int] = {}
    last: dict[str, float] = {}
    for ref, kind, at, data in events:
        if not ref or not at:
            continue
        days.setdefault(ref, set()).add(utc_day(at))
        last[ref] = max(last.get(ref, 0.0), at)
        done = data.get("from") == "working" and data.get("to") in ("done", "idle")
        turns[ref] = turns.get(ref, 0) + (kind == "turn?" and done)
    return {ref: Act(frozenset(days[ref]), turns[ref], last[ref]) for ref in days}


class _Kept:
    """An adapter whose answer is kept 15 minutes per window of days, and whose source may fail:
    it then has nothing, and says so once."""

    _said = False

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._kept: tuple[tuple[str, str], float, dict[str, Act]] | None = None

    def activity(self, refs: Collection[str], start: float, end: float) -> dict[str, Act]:
        try:
            found = self._all(start, end)
        except Exception:
            if not self._said:
                self._said = True
                log.get("templates").warning("cannot read the activity of agents", exc_info=True)
            return {}
        return {ref: found[ref] for ref in refs if ref in found}

    def _all(self, start: float, end: float) -> dict[str, Act]:
        start = self._start(start, end)
        window, now = (utc_day(start), utc_day(end)), self._clock.monotonic()
        if self._kept and self._kept[0] == window and now - self._kept[1] < limits.ACTIVITY_CACHE_S:
            return self._kept[2]
        found = _fold(self._read(window, start, end))
        self._kept = (window, now, found)
        return found

    def _start(self, start: float, end: float) -> float:
        return start

    def _read(self, window: tuple[str, str], start: float, end: float) -> Iterable:
        raise NotImplementedError


class JournalActivity(_Kept):
    """This machine's journal: at most 31 days, newest first, and a cap of lines per pass."""

    def __init__(
        self, journal_dir: Path, clock: Clock, *, max_lines: int = limits.JOURNAL_MAX_LINES
    ) -> None:
        super().__init__(clock)
        self._journal = Journal(journal_dir, clock=clock)
        self._max_lines = max_lines

    def _start(self, start: float, end: float) -> float:
        return max(start, end - limits.JOURNAL_MAX_DAYS * limits.DAY)

    def _read(self, window: tuple[str, str], start: float, end: float) -> Iterable:
        days = [d for d in self._journal.days() if window[0] <= d <= window[1]]
        lines = 0
        for day in reversed(days):
            for _offset, event in self._journal.read(day):
                lines += 1
                if lines > self._max_lines:
                    return
                at = parse(event.ts)
                if start <= at <= end:
                    kind = "turn?" if event.name == "agent.changed" else event.name
                    yield event.scope, kind, at, event.data


class TimelineActivity(_Kept):
    """The newest events of the timeline. A query may ask other machines, so it is kept."""

    def __init__(self, query: Callable[..., Any], clock: Clock) -> None:
        super().__init__(clock)
        self._query = query

    def _read(self, window: tuple[str, str], start: float, end: float) -> Iterable:
        page = self._query(
            None, (iso(start), iso(end)), ["agent.started", "agent.state"], limit=TIMELINE_LIMIT
        )
        return (
            (e.ref, "turn?" if e.kind == "agent.state" else e.kind, parse(e.ts), e.data)
            for e in page.events
        )


_picked: dict[Path, Activity] = {}  # decided once per process


def pick(journal_dir: Path, clock: Clock) -> Activity:
    """The timeline when core has it, else the journal."""
    if journal_dir not in _picked:
        _picked[journal_dir] = _choose(journal_dir, clock)
    return _picked[journal_dir]


def _choose(journal_dir: Path, clock: Clock) -> Activity:
    try:
        query = importlib.import_module("agentctl_core.timeline").query
        now = clock.now()
        query(None, (iso(now - 1), iso(now)), None, limit=1)
    except Exception:  # not there, or "planned" (NotImplementedError)
        return JournalActivity(journal_dir, clock)
    return TimelineActivity(query, clock)


def forget() -> None:
    """Drop the choice this process made (tests)."""
    _picked.clear()


def enrich(rows: Sequence[Row], act: Mapping[str, Act]) -> list[Row]:
    """Widen each row with what its activity shows; a row without any stays as it is."""
    out = []
    for row in rows:
        found = act.get(row.ref)
        out.append(
            row
            if found is None
            else replace(
                row,
                days=row.days | found.days,
                turns=max(row.turns, found.turns),
                last=max(row.last, found.last),
            )
        )
    return out
