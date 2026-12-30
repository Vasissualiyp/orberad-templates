"""The two tools an agent has: list the templates, and start one under core's start rules."""

from __future__ import annotations

from typing import Any

from agentctl_core.agents import rates, records
from agentctl_core.kernel.errors import Refused

from actl_templates import hub, listing, start

SHOWN = (
    *("id", "label", "name", "kind", "model", "alt_models", "host", "cwd", "worktree"),
    *("project", "support", "stale"),
)


def list_tool(args: dict[str, Any], caller: Any) -> dict[str, Any]:
    """Without any prompt text: a field that is not named here is not given."""
    group = listing.group_id(args["group"]) if args.get("group") else None
    data = hub.current().listing(group=group, all=bool(args.get("all")), actor=caller.actor)
    return {"group": group, "templates": [{k: t[k] for k in SHOWN} for t in data["templates"]]}


def _take_start() -> None:
    """The daily cap on agents started through tools, as core's own spawn tool counts it."""
    cap = records.context().config.get("mcp.starts_per_day", 0)
    if type(cap) is not int:
        raise Refused("bad_request", "[mcp] starts_per_day in the config must be a whole number")
    rates.take_start(cap)


def start_tool(args: dict[str, Any], caller: Any) -> dict[str, Any]:
    dry = bool(args.get("dry_run"))
    actor = caller.actor
    if not dry and actor.agent == "unknown":
        raise Refused("inside_agent", "this agent is not known here: only a dry run")
    the_hub = hub.current()
    data = the_hub.listing(group=None, all=True, actor=actor)

    def starter(spec: Any) -> start.Started:
        _take_start()
        return start.start_here(spec)

    answer, done = start.run(
        data,
        args["id"],
        actor=actor,
        here=records.context().host,
        prompt=args.get("prompt"),
        model=args.get("model"),
        host=args.get("host"),
        dry_run=dry,
        starter=starter,
    )
    if done is None:
        if answer["would"]:
            answer["would"] = {k: v for k, v in answer["would"].items() if k != "prompt"}
        return answer
    return {
        "ref": done.ref,
        "name": done.name,
        "host": done.ref.partition("/")[0],
        "group": done.group,
        "join_error": answer["join_error"],
    }
