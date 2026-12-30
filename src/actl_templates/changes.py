"""The changes a person makes, as the command line and the page ask for them."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from agentctl_core.kernel.errors import Refused
from agentctl_core.model.types import Actor

from actl_templates import listing, runtime, start
from actl_templates.hub import Hub
from actl_templates.ledger import read_agent

PINNED_FIELDS = ("kind", "host", "cwd", "model", "tmux", "worktree", "project")


def write(
    hub: Hub,
    op: str,
    *,
    actor: Actor,
    by: str,
    tid: str | None = None,
    group: str | None = None,
    ids: Sequence[str] = (),
    args: Mapping[str, Any] | None = None,
    expect_rev: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """(the group that changed, {rev, id}). Ids may be shortened."""
    args = dict(args or {})
    data = hub.listing(group=group, all=True, actor=actor)
    if op == "order":
        if not group:
            raise Refused("bad_request", "order: name the group")
        args["ids"] = [start.find(data, one)["id"] for one in ids]
        found = None
    else:
        if not tid:
            raise Refused("bad_request", "name the template")
        t = start.find(data, tid)
        group, found = t["group"], t["id"]
        if op == "pin":
            args["params"] = {k: t[k] for k in PINNED_FIELDS}
    done = hub.write(
        op, group=group, tid=found, args=args, expect_rev=expect_rev, actor=actor, by=by
    )
    return group, done


def save(
    hub: Hub,
    ref: str,
    *,
    actor: Actor,
    by: str,
    group: str | None = None,
    name: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Keep the start of one agent as a template of a group."""
    own_group, params = read_agent(ref, automated=runtime.automated())
    group = group or own_group
    if not group:
        text = "that agent has no group: put it into one first, or name one with --group"
        raise Refused("bad_request", text)
    args: dict[str, Any] = {"params": params, "live_groups": sorted(listing.group_names())}
    if name is not None:
        args["name"] = name
    done = hub.write("save", group=group, tid=None, args=args, expect_rev=None, actor=actor, by=by)
    return group, done
