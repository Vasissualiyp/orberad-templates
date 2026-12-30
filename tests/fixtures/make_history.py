"""Invented history: the only source of test data. Run with a state directory to write a ledger."""

from __future__ import annotations

import sys
import time
from dataclasses import replace
from pathlib import Path

from agentctl_core.kernel.clock import FakeClock, iso
from agentctl_core.kernel.store import JsonStore
from agentctl_core.model.card import card_of
from agentctl_core.model.types import Agent, TmuxLoc, Usage

from actl_templates import limits
from actl_templates.ledger import Ledger
from actl_templates.rows import Row, row_from_record

DAY = 86_400.0
HOME = "/home/alice"
PROJECT = f"{HOME}/src/demo-project"
WORKTREE = f"{HOME}/src/demo-project-wt-a1"
NOTES = f"{HOME}/notes"
GROUPS = {PROJECT: "g-demo-project", WORKTREE: "g-demo-project", NOTES: "g-docs"}
TOKEN_PROMPT = "deploy the preview with token=abcdefghijklmnop please"

# (count, kind, host, cwd, model, prompt, tmux session)
_SETS = (
    (
        10,
        "claude",
        "box1",
        PROJECT,
        "claude-sonnet-5-0",
        "fix the failing test in src/app.py",
        "demo",
    ),
    (
        5,
        "claude",
        "box1",
        WORKTREE,
        "claude-sonnet-5-0",
        "fix the failing test in src/api.py",
        "demo",
    ),
    (6, "claude", "box1", PROJECT, "claude-opus-5-0", "review the last change", None),
    (6, "opencode", "box2", PROJECT, "provider-a/model-x", "add a test for the parser", None),
    (4, "fake", "box1", PROJECT, None, "say hello", None),
    (5, "claude", "box1", NOTES, "claude-sonnet-5-0", "tidy the meeting notes", "notes"),
    (4, "opencode", "box9", NOTES, "provider-a/model-x", "index the notes folder", None),
)


def _record(n: int, now: float, kind: str, host: str, cwd: str, **fields) -> Agent:
    first = now - fields.pop("age") * DAY
    return Agent(
        key=f"{kind}-{n:012x}",
        host=host,
        kind=kind,
        cwd=cwd,
        state="done",
        started_at=iso(first),
        last_event_at=iso(first + 600),
        usage=Usage(working_s=300.0, turns=4),
        **fields,
    )


def records(now: float) -> list[Agent]:
    """40 agents to mine from, then two subagents and one in a temporary directory."""
    found: list[Agent] = []
    for count, kind, host, cwd, model, prompt, session in _SETS:
        for i in range(count):
            n = len(found) + 1
            found.append(
                _record(
                    n,
                    now,
                    kind,
                    host,
                    cwd,
                    age=0.1 + (i * 3 + n % 3) % 20,
                    model=model,
                    task=prompt,
                    tmux=TmuxLoc(socket="/run/demo.sock", session=session) if session else None,
                )
            )
    found[0] = replace(found[0], task=TOKEN_PROMPT)
    for index in (1, 11, 21):
        found[index] = replace(found[index], origin="runner")
    extra = [
        _record(101, now, "claude", "box1", PROJECT, age=1.0, parent=found[0].key, task="sub"),
        _record(102, now, "claude", "box1", PROJECT, age=2.0, parent=found[0].key, task="sub"),
        _record(103, now, "claude", "box1", "/tmp/scratch", age=1.0, task="try something"),
    ]
    return found + extra


def rows(now: float) -> list[Row]:
    out = []
    for rec in records(now):
        card = replace(card_of(rec), group_id=GROUPS.get(rec.cwd, "g-demo-project"))
        row = row_from_record(rec, card, projects={}, automated=limits.DEFAULT_AUTOMATED, home=HOME)
        if row is not None:
            out.append(row)
    return out


def alternative_rows(now: float) -> list[Row]:
    """Six recent agents with opus where sonnet was used before: opus becomes the usual model and
    sonnet is offered as the alternative."""
    out = []
    for i in range(6):
        rec = _record(
            200 + i,
            now,
            "claude",
            "box1",
            PROJECT,
            age=0.2 + i,
            model="claude-opus-5-0",
            task="review the last change",
            tmux=TmuxLoc(socket="/run/demo.sock", session="demo"),
        )
        card = replace(card_of(rec), group_id="g-demo-project")
        row = row_from_record(rec, card, projects={}, automated=(), home=HOME)
        out.append(row)
    return out


def write_ledger(state_dir: Path, now: float) -> Path:
    path = Path(state_dir) / "plugins" / "templates" / "ledger.json"
    Ledger(JsonStore(path), FakeClock(now)).merge(rows(now))
    return path


if __name__ == "__main__":
    write_ledger(Path(sys.argv[1]), time.time())
