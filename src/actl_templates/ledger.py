"""The plugin's own memory of the agents that were started, kept after core forgets them."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from agentctl_core.kernel import log
from agentctl_core.kernel.clock import Clock
from agentctl_core.kernel.errors import Refused
from agentctl_core.kernel.store import JsonStore

from actl_templates import limits
from actl_templates.rows import (
    Row,
    params_of_row,
    row_from_dict,
    row_from_record,
    row_to_dict,
)

RECORDS_MAX_AGE_S = 60.0


class Ledger:
    def __init__(self, store: JsonStore, clock: Clock) -> None:
        self._store, self._clock = store, clock

    def rows(self) -> list[Row]:
        return list(_decode(self._store.read()).values())

    def refreshed_at(self) -> float:
        at = self._store.read().get("refreshed_at")
        return at if isinstance(at, (int, float)) else 0.0

    def merge(self, fresh: Sequence[Row]) -> int:
        """Add and update rows; how many were added or changed."""
        changed = 0

        def change(data: dict) -> dict:
            nonlocal changed
            rows = _decode(data)
            for row in fresh:
                old = rows.get(row.ref)
                new = row if old is None else _combine(old, row)
                if new != old:
                    rows[row.ref] = new
                    changed += 1
            kept = _prune(rows.values(), self._clock.now())
            return {
                **data,
                "rows": {r.ref: row_to_dict(r) for r in kept},
                "refreshed_at": self._clock.now(),
            }

        self._store.update(change)
        return changed

    def refresh(self, *, automated: Sequence[str]) -> int:
        """Read the records of every machine into the ledger."""
        try:
            found = _read_fleet(automated)
        except Exception:
            log.get("templates").warning("cannot read the fleet", exc_info=True)
            return 0
        return self.merge(found)


def _cards_and_projects() -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    """({ref: annotated card}, {live project id: {"id", "name", "group"}})."""
    from agentctl_core import groups
    from agentctl_core.hosts import fleet

    registry = groups.view()
    annotated = groups.annotate(fleet.snapshot(all=True), registry)
    cards = {card.ref: card for card in annotated.cards}
    projects = {p.id: {"id": p.id, "name": p.name, "group": p.group} for p in registry.projects}
    return cards, projects


def _read_fleet(automated: Sequence[str]) -> list[Row]:
    from agentctl_core.hosts import fleet
    from agentctl_core.model import ids

    records = fleet.records(max_age=RECORDS_MAX_AGE_S)
    cards, projects = _cards_and_projects()
    found = []
    for rec in records:
        try:
            card = cards.get(ids.ref(rec.host, rec.key))
            row = row_from_record(rec, card, projects=projects, automated=automated)
        except Exception:
            log.get("templates").warning("skipping a record", exc_info=True)
            continue
        if row is not None:
            found.append(row)
    return found


def read_agent(text: str, *, automated: Sequence[str]) -> tuple[str | None, dict[str, Any]]:
    """(group or None, start parameters) of one agent, for keeping them as a template."""
    from agentctl_core.hosts import route
    from agentctl_core.model import ids

    rec = route.resolve(text)
    if rec.parent:
        raise Refused("subagent", "a subagent has no start of its own to keep")
    cards, projects = _cards_and_projects()
    card = cards.get(ids.ref(rec.host, rec.key))
    row = row_from_record(rec, card, projects=projects, automated=automated)
    if row is None:
        raise Refused("bad_request", "its directory is temporary, or it has no kind or directory")
    return row.group, params_of_row(row)


def _decode(data: dict[str, Any]) -> dict[str, Row]:
    stored = data.get("rows")
    stored = stored if isinstance(stored, dict) else {}
    found = (row_from_dict(item) for item in stored.values() if isinstance(item, dict))
    return {row.ref: row for row in found if row is not None}


def _combine(old: Row, new: Row) -> Row:
    """What was seen first stays; the model, the session and the usage follow the record."""
    return replace(
        old,
        group=old.group or new.group,
        project=old.project or new.project,
        hint_key=old.hint_key or new.hint_key,
        hint_line=old.hint_line or new.hint_line,
        model=new.model or old.model,
        tmux=new.tmux or old.tmux,
        last=max(old.last, new.last),
        turns=max(old.turns, new.turns),
        working_s=max(old.working_s, new.working_s),
        days=old.days | new.days,
    )


def _prune(rows: Any, now: float) -> list[Row]:
    oldest = now - limits.KEEP_DAYS * limits.DAY
    kept = sorted((r for r in rows if r.first >= oldest), key=lambda r: (r.first, r.ref))
    return kept[-limits.LEDGER_MAX :]


def worker_pass(stop: Any) -> None:
    """One pass of the web server's worker: only the hub keeps a ledger up to date."""
    from actl_templates import runtime
    from actl_templates.hub import is_hub

    rt = runtime.current()
    if stop.is_set() or not is_hub(rt.config):
        return
    rt.ledger.refresh(automated=runtime.automated())
