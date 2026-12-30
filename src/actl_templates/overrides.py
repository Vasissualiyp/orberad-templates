"""What the person decided about templates: pins, names, edits and saved ones."""

from __future__ import annotations

import contextlib
import copy
from collections.abc import Callable, Mapping
from typing import Any

from agentctl_core.hosts.protocol import actor_from
from agentctl_core.kernel import redact
from agentctl_core.kernel.clock import Clock, iso
from agentctl_core.kernel.errors import NotFound, Refused
from agentctl_core.kernel.journal import Journal
from agentctl_core.kernel.store import JsonStore
from agentctl_core.kernel.types import Actor, Event
from agentctl_core.model import ids

from actl_templates import limits
from actl_templates.rows import template_id

_KEEPS = ("pinned", "hidden", "name", "prompt", "model", "saved", "order")
_NO_ID = ("order", "save")


def _bad(text: str) -> Refused:
    return Refused("bad_request", text)


def _line(value: Any, limit: int) -> bool:
    return isinstance(value, str) and 0 < len(value) <= limit and not set("\0\n\r") & set(value)


def _model(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not limits.MODEL_RE.match(value):
        raise _bad("not a model id")
    return value


def _project(value: Any) -> dict[str, str] | None:
    if value is None:
        return None
    keys = ("id", "name", "group")
    if not isinstance(value, dict) or not all(
        _line(value.get(k), limits.PROJECT_TEXT_MAX) for k in keys
    ):
        raise _bad("project: needs id, name and group")
    return {k: value[k] for k in keys}


def check_params(p: Any) -> dict[str, Any]:
    """The start parameters of a kept template, checked; other keys are left out."""
    if not isinstance(p, Mapping):
        raise _bad("params: not an object")
    kind, host, cwd = p.get("kind"), p.get("host"), p.get("cwd")
    tmux, worktree = p.get("tmux") or "new", p.get("worktree") or "none"
    if not isinstance(kind, str) or not ids.valid_kind(kind):
        raise _bad("kind: not a harness kind")
    if not isinstance(host, str) or not ids.valid_host(host):
        raise _bad("host: not a machine name")
    if not _line(cwd, limits.CWD_MAX) or not (cwd.startswith(("/", "~/")) or cwd == "~"):
        raise _bad("cwd: not an absolute or ~ path")
    if not _line(tmux, limits.TMUX_MAX):
        raise _bad("tmux: not a session name")
    if worktree not in ("new", "none"):
        raise _bad('worktree: "new" or "none"')
    return {
        "kind": kind,
        "host": host,
        "cwd": cwd,
        "model": _model(p.get("model")),
        "tmux": tmux,
        "worktree": worktree,
        "project": _project(p.get("project")),
    }


def _name(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _bad("name: not text")
    name = " ".join("".join(c for c in value if c.isprintable() or c.isspace()).split())
    if not 0 < len(name) <= limits.NAME_MAX:
        raise _bad(f"name: 1 to {limits.NAME_MAX} characters")
    return name


def _prompt(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _bad("prompt: not text")
    text = "".join(c for c in value if c in "\n\t" or c.isprintable())
    if len(text) > limits.PROMPT_MAX:
        raise _bad(f"prompt: at most {limits.PROMPT_MAX} characters")
    if redact.text(text) != text:
        raise _bad("the prompt looks like it holds a secret")
    return text or None


def _set(entry: dict[str, Any], key: str, value: Any) -> None:
    if value is None:
        entry.pop(key, None)
    else:
        entry[key] = value


def _change(entry: dict[str, Any], op: str, args: Mapping[str, Any]) -> None:
    """One operation on one entry, in place."""
    if op == "pin":
        entry.update(pinned=True, params=check_params(args.get("params")))
        entry.pop("hidden", None)
    elif op == "unpin":
        for key in ("pinned", "params", "order"):
            entry.pop(key, None)
    elif op == "hide":
        entry["hidden"] = True
        entry.pop("pinned", None)
    elif op == "unhide":
        entry.pop("hidden", None)
    elif op == "rename":
        _set(entry, "name", _name(args.get("name")))
    elif op == "edit":
        if "prompt" not in args and "model" not in args:
            raise _bad("edit: give a prompt or a model")
        if "prompt" in args:
            _set(entry, "prompt", _prompt(args["prompt"]))
        if "model" in args:
            _set(entry, "model", _model(args["model"]))


def _targets(
    op: str, group: str, tid: str | None, args: Mapping[str, Any]
) -> list[tuple[str, dict[str, Any]]]:
    """(template id, fields to set) of the entries an operation touches."""
    if op == "save":
        params = check_params(args.get("params"))
        found = template_id(group, params["kind"], params["host"], params["cwd"], params["model"])
        fields: dict[str, Any] = {"saved": {"params": params}}
        if args.get("name") is not None:
            fields["name"] = _name(args["name"])
        return [(found, fields)]
    if op == "order":
        wanted = args.get("ids")
        if not isinstance(wanted, list) or not 0 < len(wanted) <= limits.ORDER_MAX:
            raise _bad(f"ids: 1 to {limits.ORDER_MAX} template ids")
        if not all(isinstance(i, str) and limits.TID_RE.match(i) for i in wanted):
            raise _bad("ids: not a template id")
        if len(set(wanted)) != len(wanted):
            raise _bad("ids: each template once")
        return [(one, {"order": index}) for index, one in enumerate(wanted)]
    if not tid or not limits.TID_RE.match(tid):
        raise _bad("not a template id")
    return [(tid, {})]


def _live(groups: dict[str, Any], group: str, args: Mapping[str, Any]) -> dict[str, Any]:
    """Without the groups that are gone, when the caller says which ones live."""
    live = args.get("live_groups")
    if live is None:
        return groups
    if not isinstance(live, list) or not all(isinstance(g, str) for g in live):
        raise _bad("live_groups: a list of group ids")
    if group not in live:
        raise NotFound(f"no group {group!r}")
    return {gid: items for gid, items in groups.items() if gid in live}


def apply(
    data: dict,
    op: str,
    *,
    group: str,
    tid: str | None,
    args: Mapping[str, Any],
    at: str,
    by: str,
) -> dict:
    """The new data after one operation. Pure."""
    if op not in limits.OPS:
        raise _bad("unknown operation")
    groups = data.get("groups")
    groups = copy.deepcopy(groups) if isinstance(groups, dict) else {}
    groups = _live(groups, group, args)
    entries = groups.get(group)
    entries = entries if isinstance(entries, dict) else {}
    for target, fields in _targets(op, group, tid, args):
        old = entries.get(target)
        old = old if isinstance(old, dict) else {}
        entry = {} if op == "reset" else {**old, **fields}
        if op == "save":
            entry.pop("hidden", None)
        _change(entry, op, args)
        if not any(k in entry for k in _KEEPS):
            entries.pop(target, None)
        elif _meaning(entry) != _meaning(old):
            entries[target] = {**entry, "at": at, "by": by}
    if entries:
        groups[group] = entries
    else:
        groups.pop(group, None)
    return {**data, "groups": groups}


def _meaning(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in entry.items() if k not in ("at", "by")}


def flat(data: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """{template id: entry with its "group"}."""
    groups = data.get("groups")
    out: dict[str, dict[str, Any]] = {}
    for gid, items in (groups if isinstance(groups, dict) else {}).items():
        for tid, entry in (items if isinstance(items, dict) else {}).items():
            if isinstance(entry, dict):
                out[tid] = {**entry, "group": gid}
    return out


def is_person(actor: Actor) -> bool:
    return actor.human and actor.agent is None and not actor.surface.startswith("plugin:")


def sees_prompts(actor: Actor) -> bool:
    """Prompts and hints are for the owner in person: not for agents, viewers or programs."""
    return is_person(actor) and actor.role == "owner"


def _may_write(actor: Actor) -> None:
    if actor.agent is not None:
        raise Refused("inside_agent", "an agent may start templates, not change them")
    if actor.role != "owner":
        raise Refused("viewer", "a viewer cannot change templates")
    if not is_person(actor):
        raise Refused("human_only", "templates are changed by a person")


def _request(payload: Mapping[str, Any]) -> tuple:
    op, group, tid = payload.get("op"), payload.get("group"), payload.get("id")
    args, by, expect = payload.get("args"), payload.get("by"), payload.get("expect_rev")
    if op not in limits.OPS:
        raise _bad("unknown operation")
    if not isinstance(group, str) or not limits.GROUP_RE.match(group):
        raise _bad("not a group id")
    if op not in _NO_ID and not (isinstance(tid, str) and limits.TID_RE.match(tid)):
        raise _bad("not a template id")
    if not isinstance(args, Mapping):
        raise _bad("args: not an object")
    if not isinstance(by, str) or not limits.BY_RE.match(by):
        raise _bad("by: not a name")
    if expect is not None and (type(expect) is not int or expect < 0):
        raise _bad("expect_rev: not a revision")
    return op, group, None if op in _NO_ID else tid, args, by, expect


class OverrideOps:
    def __init__(
        self, store: JsonStore, clock: Clock, *, journal: Callable[[], Journal] | None = None
    ) -> None:
        self._store, self._clock, self._journal = store, clock, journal

    def write(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Node op "templates.write"."""
        _may_write(actor_from(payload))
        op, group, tid, args, by, expect = _request(payload)
        if op == "save":
            tid = _targets(op, group, None, args)[0][0]
        changed = False

        def change(data: dict) -> dict | None:
            nonlocal changed
            new = apply(data, op, group=group, tid=tid, args=args, at=iso(clock=self._clock), by=by)
            changed = new.get("groups") != data.get("groups", {})
            return new if changed else None

        rev = self._store.update(change, expect_rev=expect)["rev"]
        if changed:
            self._record({"op": op, "group": group, "id": tid, "rev": rev})
        return {"rev": rev, "id": tid}

    def _record(self, data: dict[str, Any]) -> None:
        if self._journal is None:
            return
        with contextlib.suppress(Exception):  # a failing journal never fails the write
            self._journal().append(Event("templates.changed", data, origin="plugin:templates"))
