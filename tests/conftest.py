"""Core's test isolation, a record store for the tests that need one, and a clean plugin."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Sequence
from pathlib import Path

import pytest
from agentctl_core.agents import records
from agentctl_core.hosts import fleet
from agentctl_core.testing.agents import make_context

from actl_templates import activity, runtime
from fixtures import make_history

pytest_plugins = ["agentctl_core.testing.isolation"]


def _forget() -> None:
    runtime.install(None)
    activity.forget()
    fleet.forget()


@pytest.fixture(autouse=True)
def _clean_plugin(isolated: Path, monkeypatch: pytest.MonkeyPatch):
    """What this process remembers of an earlier test."""
    monkeypatch.setattr(records, "_current", None)
    _forget()
    yield
    _forget()


@pytest.fixture
def context(tmp_path: Path):
    ctx = make_context(tmp_path)
    records.use(ctx)
    return ctx


@pytest.fixture
def fake_records(context):
    """Write agents into the record store of this test."""

    def write(found: Sequence) -> None:
        for rec in found:
            context.store.create(rec)

    return write


@pytest.fixture
def demo(context, tmp_path: Path):
    """Two groups, the invented history in the ledger and the directories it names."""
    from agentctl_core import groups
    from agentctl_core.model.types import Actor

    for name in ("demo-project", "docs"):
        groups.apply("new", Actor("cli", human=True), None, name=name)
    make_history.write_ledger(context.paths.state_dir, time.time())
    home = Path(os.environ["HOME"])
    for name in ("src/demo-project", "notes"):
        (home / name).mkdir(parents=True, exist_ok=True)
    return context


def booted_runtime(context):
    """A runtime over the state of this test's home, as register() builds it."""
    from agentctl_core.kernel.store import JsonStore

    from actl_templates.ledger import Ledger
    from actl_templates.overrides import OverrideOps

    own = context.paths.state_dir / "plugins" / "templates"
    store = JsonStore(own / "overrides.json", clock=context.clock)
    rt = runtime.Runtime(
        settings={},
        ledger=Ledger(JsonStore(own / "ledger.json", clock=context.clock), context.clock),
        overrides=store,
        overrides_ops=OverrideOps(store, context.clock),
        cache=JsonStore(own / "hub-cache.json", clock=context.clock),
        journal_dir=context.paths.journal_dir,
        clock=context.clock,
        log=logging.getLogger("actl.templates"),
        config=context.config,
    )
    runtime.install(rt)
    return rt


@pytest.fixture
def rt(demo):
    return booted_runtime(demo)
