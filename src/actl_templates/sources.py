"""The chips of the start form: the common starts of the group that the form is for."""

from __future__ import annotations

from typing import Any

from agentctl_core.kernel import log
from agentctl_core.model.types import Actor

from actl_templates import hub, limits, listing, runtime
from actl_templates.overrides import sees_prompts

CHIPS = 12  # what core shows of one source


def options(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """`core.start_sources`: an option only fills the form, nothing is started."""
    group = ctx.get("group")
    if not isinstance(group, str) or not limits.GROUP_RE.match(group):
        return []
    actor = hub.person_of_the_web(ctx.get("actor") or Actor("core", human=False, role="viewer"))
    try:
        data = hub.current().listing(group=group, all=False, actor=actor)
        if not sees_prompts(actor):
            data = hub.blank_prompts(data)
        now = runtime.current().clock.now()
        return [_option(t, now) for t in data["templates"][:CHIPS]]
    except Exception:  # a form without chips is better than a failing form
        log.get("templates").warning("no templates for the start form", exc_info=True)
        return []


def _option(t: dict[str, Any], now: float) -> dict[str, Any]:
    # a chip fills texts only: "" is a new worktree, a field left out stays as the form has it
    project = t.get("project")
    fill = {
        "kind": t["kind"],
        "host": t["host"],
        "cwd": t["cwd"],
        "model": t["model"],
        "worktree": "" if t["worktree"] == "new" else None,
        "tmux_session": None if t["tmux"] == "new" else t["tmux"],
        "group": t["group"],
        "join_project": project["id"] if project else None,
        "prompt": t["prompt"] or None,  # the person's own prompt, never the hint
    }
    return {
        "id": t["id"],
        "label": t["name"] or t["label"],
        "detail": listing.support_text(t, now),
        "disabled": t["stale"],
        "fill": {k: v for k, v in fill.items() if v is not None},
    }
