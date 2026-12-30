import os
import subprocess
import sys
from pathlib import Path

import pytest
from agentctl_core import builtin
from agentctl_core.hosts import node
from agentctl_core.kernel import config as configuration
from agentctl_core.kernel.boot import boot
from agentctl_core.kernel.paths import Paths
from agentctl_core.testing.plugins import contract

from actl_templates import contributor, runtime

ROOT = Path(__file__).resolve().parent.parent
NODE_ONLY = """
import sys
from agentctl_core.kernel import config
from agentctl_core.kernel.paths import Paths
from agentctl_core.testing.plugins import contract
from agentctl_core.kernel.boot import boot
from agentctl_core.kernel.corepoints import CorePoints
before = set(sys.modules)
from actl_templates.node import contributor
booted = boot([CorePoints(), contributor], paths=Paths.from_env(), config=config.Config())
print(",".join(sorted(o.op for o in booted.points.items("core.node_ops"))))
for name in set(sys.modules) - before:
    top = name.split(".")[0]
    if top == "agentctl_core":
        if name != top and name.split(".")[1] not in ("kernel", "model", "hosts", "groups"):
            print("outside:", name)
    elif top != "actl_templates" and top not in sys.stdlib_module_names:
        print("outside:", name)
"""


def start(*, full: bool):
    paths = Paths.from_env()
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    config = configuration.load(paths)
    if full:
        found = builtin.contributors(
            config=config, env={}, backend="fixture", extra=list(contributor)
        )
    else:
        found = [*builtin.light_contributors(config=config, env={}), *contributor]
    return boot(found, paths=paths, config=config)


@pytest.mark.parametrize("full", [False, True])
def test_both_contributor_lists_boot(full):
    booted = start(full=full)
    report = {e.id: (e.status, e.reason) for e in booted.report if e.owner == "templates"}
    assert report == {"templates": ("ok", ""), "templates-node": ("ok", "")}
    assert runtime.current().config is booted.config


def test_what_is_contributed():
    booted = start(full=True)
    points = booted.points
    assert {"templates.list", "templates.write"} <= {o.op for o in points.items("core.node_ops")}
    command = next(c for c in points.items("core.cli") if c.name == "templates")
    assert command.target == "actl_templates.cli:COMMAND" and command.inside_agent == "allow"
    routes = [r for r in points.items("core.routes") if r.path.startswith("/api/x/templates/")]
    assert len(routes) == 5
    assert all(r.policy.role == "owner" and r.policy.audit is None for r in routes)
    assert all(r.policy.human == (r.method == "POST") for r in routes)
    preview = next(r for r in routes if "/preview/" in r.path).policy
    assert (preview.rate, preview.own_rate) == ("templates-preview", True)
    rates = {c.name: c.per_minute for c in points.items("core.rate_limits")}
    assert rates["templates-preview"] == 30
    tools = {t.name: t.rails for t in points.items("core.mcp_tools") if "templates" in t.name}
    assert tools == {"templates_list": "read", "templates_start": "start"}
    assert any(s.id == "templates" for s in points.items("core.start_sources"))
    worker = next(w for w in points.items("core.workers") if w.id == "templates-ledger")
    assert worker.every == 120
    assert any(s.owner == "templates" for s in points.items("core.settings"))
    page = ROOT / "src" / "actl_templates" / "static" / "page.js"
    assets = [a for a in points.items("core.assets") if a.owner == "templates"]
    assert bool(assets) == page.is_file()


def test_the_tools_are_there_in_the_light_boot():
    """`actl mcp` and `actl node call` load the node entry alone."""
    booted = start(full=False)
    names = {
        t.name for t in booted.points.items("core.mcp_tools") if t.name.startswith("templates")
    }
    assert names == {"templates_list", "templates_start"}


def test_the_node_dispatches_to_the_plugin():
    start(full=False)
    answer = node.call("box1", "templates.list", {"group": None, "all": False, "actor": None})
    assert answer["templates"] == [] and answer["host"] == "box1"


def test_the_plugin_check_passes():
    assert contract(ROOT) == []


def test_the_node_entry_stays_light():
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    done = subprocess.run(
        [sys.executable, "-c", NODE_ONLY],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert done.stdout.strip() == "templates.list,templates.write"
