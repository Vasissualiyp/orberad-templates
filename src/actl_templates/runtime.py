"""What register() leaves for the command line, the routes, the tools and the worker."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentctl_core.kernel.clock import Clock
from agentctl_core.kernel.config import Config
from agentctl_core.kernel.store import JsonStore

from actl_templates import limits
from actl_templates.ledger import Ledger
from actl_templates.overrides import OverrideOps


@dataclass
class Runtime:
    settings: Any  # this plugin's settings view
    ledger: Ledger
    overrides: JsonStore
    overrides_ops: OverrideOps
    cache: JsonStore
    journal_dir: Path
    clock: Clock
    log: logging.Logger
    config: Config | None = None  # core's configuration, known once boot is over


_current: Runtime | None = None


def build(api: Any) -> Runtime:
    """The runtime of this process, from what core hands to register()."""
    overrides = api.store("overrides")
    rt = Runtime(
        settings=api.settings,
        ledger=Ledger(api.store("ledger"), api.clock),
        overrides=overrides,
        overrides_ops=OverrideOps(overrides, api.clock, journal=api.journal),
        cache=api.store("hub-cache"),
        journal_dir=api.paths.journal_dir,
        clock=api.clock,
        log=api.log,
    )
    api.on_ready(lambda booted: setattr(rt, "config", booted.config))
    install(rt)
    return rt


def install(rt: Runtime | None) -> None:
    global _current  # noqa: PLW0603 - one runtime per process
    _current = rt


def current() -> Runtime:
    if _current is None:
        raise RuntimeError("the templates plugin is not booted")
    return _current


def automated() -> tuple[str, ...]:
    """The origins that count as started by a program."""
    value = current().settings.get("automated_origins", limits.DEFAULT_AUTOMATED)
    if (
        isinstance(value, (list, tuple))
        and len(value) <= limits.AUTOMATED_MAX
        and all(isinstance(v, str) for v in value)
    ):
        return tuple(value)
    return limits.DEFAULT_AUTOMATED
