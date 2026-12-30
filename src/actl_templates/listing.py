"""The listing every surface shows: mined templates, overrides, greyed machines."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from agentctl_core.kernel import log
from agentctl_core.kernel.errors import Ambiguous, NotFound
from agentctl_core.model.types import HostRow

from actl_templates import activity, limits, mine, overrides, runtime
from actl_templates.rows import Row
from actl_templates.runtime import Runtime

FIELDS = (
    *("id", "group", "label", "name", "kind", "model", "alt_models", "host", "cwd", "place"),
    *("worktree", "tmux", "project", "prompt", "prompt_hint", "support", "source", "pinned"),
    *("hidden", "stale"),
)


@dataclass(frozen=True)
class Inputs:
    rows: list[Row]
    overrides: dict[str, Any]  # the data of overrides.json
    hosts: tuple[HostRow, ...]
    live_projects: frozenset[str]
    now: float
    host: str = ""  # the machine that computes
    live_groups: frozenset[str] | None = None  # None: not known, nothing is left out


def _registry() -> tuple[frozenset[str], frozenset[str] | None]:
    """(live project ids, live group ids or None when they cannot be told)."""
    from agentctl_core import groups

    try:
        registry = groups.view()
    except Exception:
        log.get("templates").warning("cannot read the groups", exc_info=True)
        return frozenset(), None
    live = None if registry.stale else frozenset(g.id for g in registry.groups if not g.archived)
    return frozenset(p.id for p in registry.projects), live


def group_names() -> dict[str, str]:
    """{id: name} of the groups that are not archived."""
    from agentctl_core import groups

    return {g.id: g.name for g in groups.view().groups if not g.archived}


def group_id(text: str) -> str:
    """The group of an id, of its name whatever the case, or of a unique beginning of either."""
    names = group_names()
    if text in names:
        return text
    lower = text.lower()
    for match in (lambda v: v == lower, lambda v: v.startswith(lower)):
        found = tuple(g for g, name in names.items() if match(name.lower()) or match(g.lower()))
        if len(found) == 1:
            return found[0]
        if found:
            raise Ambiguous(f"{text!r} matches several groups: {', '.join(found)}", found)
    raise NotFound(f"no group {text!r}")


def _hosts() -> tuple[tuple[HostRow, ...], str]:
    from agentctl_core.hosts import fleet, inventory

    own = inventory.hosts()[0].name
    try:
        return fleet.snapshot().hosts, own
    except Exception:
        log.get("templates").warning("cannot read the machines", exc_info=True)
        return (), own


def gather(rt: Runtime, *, refresh: bool = True) -> Inputs:
    """This machine's inputs: it is the hub."""
    now = rt.clock.now()
    if refresh and now - rt.ledger.refreshed_at() > limits.LISTING_REFRESH_S:
        rt.ledger.refresh(automated=runtime.automated())
    rows = rt.ledger.rows()
    source = activity.pick(rt.journal_dir, rt.clock)
    seen = source.activity({r.ref for r in rows}, now - limits.KEEP_DAYS * limits.DAY, now)
    hosts, own = _hosts()
    projects, groups = _registry()
    return Inputs(
        activity.enrich(rows, seen), rt.overrides.read(), hosts, projects, now, own, groups
    )


def _age_text(seconds: float) -> str:
    s = int(seconds)
    if s >= 172_800:
        return f"{s // 86400} d"
    return f"{round(s / 3600)} h" if s >= 5400 else f"{max(1, s // 60)} min"


def stale_reason(t: Mapping[str, Any], hosts: Sequence[HostRow], now: float) -> str | None:
    """Why a template is greyed, or None. Without any machine rows nothing is."""
    if not hosts:
        return None
    row = next((h for h in hosts if h.name == t["host"]), None)
    if row is None:
        return "unknown machine"
    if not row.up or row.stale:
        return f"offline for {_age_text(row.age_s)}" if row.age_s else "offline"
    if row.mode == "agentless" or not row.interactive:
        return "read-only machine"
    return None


def _shape(t: Mapping[str, Any], inputs: Inputs) -> dict[str, Any]:
    out = {
        **t,
        "place": mine.place_of(t["cwd"]),
        "stale": stale_reason(t, inputs.hosts, inputs.now),
    }
    if out["project"] and out["project"]["id"] not in inputs.live_projects:
        out["project"] = None
    return {k: out[k] for k in FIELDS}


def build(inputs: Inputs, *, group: str | None = None, all: bool = False) -> dict[str, Any]:
    """The listing from explicit inputs."""
    flat = overrides.flat(inputs.overrides)

    def wanted(t: Mapping[str, Any]) -> bool:
        live = inputs.live_groups is None or t["group"] in inputs.live_groups
        return live and group in (None, t["group"])

    shown = [t for t in mine.mine(inputs.rows, flat, inputs.now) if wanted(t)]
    every = [t for t in mine.pool(inputs.rows, flat, inputs.now) if wanted(t)]
    hidden = sorted(
        (t for t in every if t["hidden"]), key=lambda t: (-t["support"]["weight"], t["id"])
    )
    if all:
        have = {t["id"] for t in shown} | {t["id"] for t in hidden}
        rest = sorted(
            (t for t in every if t["id"] not in have),
            key=lambda t: (-t["support"]["weight"], t["id"]),
        )
        shown += [mine.clean(t) for t in hidden + rest]
        shown.sort(key=lambda t: t["group"])  # stable: the ranking stays within a group
    return {
        "group": group,
        "rev": int(inputs.overrides.get("rev") or 0),
        "computed_at": inputs.now,
        "hidden": len(hidden),
        "host": inputs.host,
        "stale_listing": False,
        "fetched_at": None,
        "templates": [_shape(t, inputs) for t in shown],
    }


def compute(rt: Runtime, *, group: str | None = None, all: bool = False) -> dict[str, Any]:
    return build(gather(rt), group=group, all=all)


def support_text(t: Mapping[str, Any], now: float) -> str:
    support = t.get("support") or {}
    agents, last = support.get("agents"), support.get("last_used")
    if not agents:
        return "saved" if t.get("source") == "saved" else "no history yet"
    text = f"{agents} agent{'s' if agents != 1 else ''}"
    return f"{text}, last {_age_text(max(0, now - last))} ago" if last else text


def _extras(t: Mapping[str, Any]) -> list[str]:
    found = (
        t.get("name") and f"({mine.label_of(t)})",
        t["worktree"] == "new" and "worktree",
        t["tmux"] not in (None, "new") and f"tmux {t['tmux']}",
        t.get("project") and f"project {t['project']['name']}",
        t.get("alt_models") and "alt " + ",".join(t["alt_models"]),
        t.get("hidden") and "hidden",
        t.get("stale") and f"[{t['stale']}]",
    )
    return [x for x in found if x]


def text(data: Mapping[str, Any], names: Mapping[str, str]) -> str:
    """The text form: a block per group, a line per template."""
    templates, hidden = data["templates"], data.get("hidden")
    note = f"({hidden} hidden: --all)"
    if not templates:
        return f"{limits.EMPTY_TEXT}\n{note}" if hidden else limits.EMPTY_TEXT
    lines, last = [], None
    for t in templates:
        if not data.get("group") and t["group"] != last:
            lines.append(f"▌{names.get(t['group'], t['group'])} ({t['group']})")
        last = t["group"]
        mark = "★" if t.get("pinned") else "+" if t.get("source") == "saved" else " "
        line = f"  {t['id']} {mark} {t.get('name') or t['label']}  "
        line += support_text(t, data["computed_at"])
        if extras := _extras(t):
            line += "  " + " ".join(extras)
        lines.append(line)
        if t.get("prompt_hint"):
            lines.append(f"      hint: {t['prompt_hint']}")
    if hidden and not any(t.get("hidden") for t in templates):
        lines.append(note)
    return "\n".join(lines)
