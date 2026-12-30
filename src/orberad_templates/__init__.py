"""Templates: start agents from templates mined from what you started before."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from orberad.kernel.contrib import (
    AssetBundle,
    CliCommand,
    Policy,
    RateCategory,
    Route,
    SettingsSchema,
    StartSource,
    Worker,
)
from orberad.kernel.lazy import lazy

from orberad_templates import limits, node, runtime

STATIC = Path(__file__).resolve().parent / "static"

SETTINGS_SCHEMA = {
    "type": "object",
    "properties": {
        "automated_origins": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": limits.AUTOMATED_MAX,
            "default": list(limits.DEFAULT_AUTOMATED),
            "x-restart": True,
        }
    },
}

_READ = Policy(role="owner")
_CHANGE = Policy(role="owner", human=True, rate="group", audit=None)
_START = Policy(role="owner", human=True, rate="start", audit=None)
# what would start: the sheet asks by itself as the model changes, so not the "start" or "post" rate
PREVIEW_RATE = RateCategory("templates-preview", 30)
_PREVIEW = Policy(role="owner", human=True, rate=PREVIEW_RATE.name, own_rate=True, audit=None)
_ROUTES = (
    ("GET", "/api/x/templates/list", "list_templates", _READ),
    ("POST", "/api/x/templates/write", "write_template", _CHANGE),
    ("POST", "/api/x/templates/save", "save_template", _CHANGE),
    ("POST", "/api/x/templates/start/{id}", "start_template", _START),
    ("POST", "/api/x/templates/preview/{id}", "preview_template", _PREVIEW),
)


class Extension:
    id = "templates"
    owner = "templates"
    requires: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()

    def register(self, api: Any) -> None:
        runtime.build(api)
        add = api.points.contribute
        worker = Worker(
            "templates-ledger",
            run=lazy("orberad_templates.ledger:worker_pass"),
            every=limits.REFRESH_S,
        )
        add("core.workers", worker)
        command = CliCommand(
            "templates",
            "start templates mined from what you started before",
            "orberad_templates.cli:COMMAND",
            inside_agent="allow",
        )
        add("core.cli", command)
        for method, path, name, policy in _ROUTES:
            add(
                "core.routes", Route(method, path, lazy(f"orberad_templates.routes:{name}"), policy)
            )
        source = StartSource(
            "templates", "Common in this group", lazy("orberad_templates.sources:options")
        )
        add("core.start_sources", source)
        add("core.rate_limits", PREVIEW_RATE)
        add("core.settings", SettingsSchema("templates", "server", SETTINGS_SCHEMA))
        if (STATIC / "page.js").is_file():
            bundle = AssetBundle(
                "templates",
                str(STATIC),
                entries=("page.js",),
                surface="app",
                css=("templates.css",),
            )
            add("core.assets", bundle)


contributor = (Extension(), node.contributor)
