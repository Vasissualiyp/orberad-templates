"""A fixture server with the plugin and the invented history, and browsers for it."""

import os
import time
from pathlib import Path

import pytest
from agentctl_core import groups
from agentctl_core.model.types import Actor
from agentctl_core.testing import browser
from agentctl_core.testing.plugins import home_with
from agentctl_core.testing.web import ServerProcess

from fixtures import make_history

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def browsers():
    with browser.shared_browsers():
        yield


@pytest.fixture
def server(isolated):
    for name in ("demo-project", "docs"):
        groups.apply("new", Actor("cli", human=True), None, name=name)
    make_history.write_ledger(isolated / "state", time.time())
    home = Path(os.environ["HOME"])
    for name in ("src/demo-project", "notes"):
        (home / name).mkdir(parents=True, exist_ok=True)
    env = {"ACTL_HOME": str(home_with(ROOT, isolated))}
    # not plugins.fixture_server: it uses up the pairing link, which the browser needs
    with ServerProcess("--fixture", env=env) as found:
        yield found
