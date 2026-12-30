"""The part that also runs on machines with only the node, and in the process of the tools: the
two node operations and the two tools (`actl mcp` loads this entry alone)."""

from __future__ import annotations

from typing import Any

from agentctl_core.kernel.contrib import McpTool, NodeOp
from agentctl_core.kernel.errors import Refused
from agentctl_core.kernel.lazy import lazy

from actl_templates import limits, runtime

LIST_SCHEMA = {
    "type": "object",
    "properties": {"group": {"type": "string"}, "all": {"type": "boolean"}},
}
START_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "prompt": {"type": "string", "maxLength": limits.PROMPT_MAX},
        "model": {"type": "string"},
        "host": {"type": "string"},
        "dry_run": {"type": "boolean"},
    },
    "required": ["id"],
}


def list_op(payload: dict[str, Any]) -> dict[str, Any]:
    """Node op "templates.list". Anyone may list; only a person gets prompt text."""
    from agentctl_core.hosts.protocol import actor_from

    from actl_templates import listing
    from actl_templates.hub import blank_prompts
    from actl_templates.overrides import sees_prompts

    group, every = payload.get("group"), payload.get("all", False)
    if group is not None and not (isinstance(group, str) and limits.GROUP_RE.match(group)):
        raise Refused("bad_request", "not a group id")
    if not isinstance(every, bool):
        raise Refused("bad_request", "all: true or false")
    data = listing.compute(runtime.current(), group=group, all=every)
    return data if sees_prompts(actor_from(payload)) else blank_prompts(data)


def write_op(payload: dict[str, Any]) -> dict[str, Any]:
    """Node op "templates.write"."""
    return runtime.current().overrides_ops.write(payload)


def _tools() -> tuple[McpTool, McpTool]:
    return (
        McpTool(
            "templates_list",
            LIST_SCHEMA,
            lazy("actl_templates.mcp:list_tool"),
            rails="read",
            description=(
                "Common ways to start an agent in a group, mined from what was started before "
                "(read only). Start one with templates_start."
            ),
        ),
        McpTool(
            "templates_start",
            START_SCHEMA,
            lazy("actl_templates.mcp:start_tool"),
            rails="start",
            description=(
                "Start an agent from a template id of templates_list; prompt and model override it."
            ),
        ),
    )


class NodeExtension:
    id = "templates-node"
    owner = "templates"
    requires: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()

    def register(self, api: Any) -> None:
        runtime.build(api)
        api.points.contribute("core.node_ops", NodeOp("templates.list", list_op))
        api.points.contribute("core.node_ops", NodeOp("templates.write", write_op))
        for tool in _tools():
            api.points.contribute("core.mcp_tools", tool)


contributor = NodeExtension()
