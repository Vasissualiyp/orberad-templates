"""Which machine keeps the templates; read and write there, with a read cache for outages."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from agentctl_core.kernel.clock import iso
from agentctl_core.kernel.config import Config
from agentctl_core.kernel.errors import Refused, StoreError
from agentctl_core.kernel.types import Actor
from agentctl_core.model import ids

from actl_templates import limits, listing
from actl_templates.overrides import sees_prompts
from actl_templates.runtime import Runtime

TIMEOUT_S = 30.0


def hub_name(config: Config | None, own: str) -> str:
    """Config `[fleet] hub`; empty or unusable means this machine."""
    name = config.get("fleet.hub") if config is not None else None
    return name if isinstance(name, str) and ids.valid_host(name) else own


def _own() -> str:
    from agentctl_core.hosts.inventory import hosts

    return hosts()[0].name


def is_hub(config: Config | None) -> bool:
    own = _own()
    return hub_name(config, own) == own


def actor_payload(actor: Actor) -> dict[str, Any]:
    return {
        "surface": actor.surface,
        "human": actor.human,
        "agent": actor.agent,
        "role": actor.role,
    }


def blank_prompts(data: Mapping[str, Any]) -> dict[str, Any]:
    """A listing without any prompt text, for those who are not a person. It still says which
    template has a prompt of its own, so that a start from it is not silently without one."""
    rows = [
        {
            **t,
            "prompt": "",
            "prompt_hint": None,
            "prompt_withheld": bool(t.get("prompt") or t.get("prompt_withheld")),
        }
        for t in data["templates"]
    ]
    return {**data, "templates": rows}


class Hub:
    def __init__(
        self,
        *,
        config: Config,
        rt: Runtime,
        call: Callable[..., dict] | None = None,
        own: str | None = None,
    ) -> None:
        own = own or _own()
        if call is None:
            from agentctl_core.hosts.node import call
        self.name: str = hub_name(config, own)
        self.local: bool = self.name == own
        self._rt, self._call = rt, call

    def listing(self, *, group: str | None, all: bool, actor: Actor) -> dict[str, Any]:
        if self.local:
            return listing.compute(self._rt, group=group, all=all)
        key = f"{group or '*'}|{int(all)}"
        payload = {"group": group, "all": all, "actor": actor_payload(actor)}
        try:
            data = self._remote("templates.list", payload)
        except Refused as error:
            if error.code != "host_down":
                raise
            cached = self._cached(key)
            if cached is None:
                raise self._down() from error
            return cached if sees_prompts(actor) else blank_prompts(cached)
        if not _usable(data):
            raise Refused("host_down", f"{self.name} gave an unusable answer", host=self.name)
        self._remember(key, data, sees_prompts(actor))
        return data

    def write(
        self,
        op: str,
        *,
        group: str,
        tid: str | None,
        args: Mapping[str, Any],
        expect_rev: int | None,
        actor: Actor,
        by: str,
    ) -> dict[str, Any]:
        """Never queued: a write fails when the hub is down."""
        payload = {
            "op": op,
            "group": group,
            "id": tid,
            "args": dict(args),
            "expect_rev": expect_rev,
            "by": by,
            "actor": actor_payload(actor),
        }
        if self.local:
            return self._rt.overrides_ops.write({**payload, "from": self.name})
        try:
            return self._remote("templates.write", payload)
        except Refused as error:
            if error.code == "host_down":
                raise self._down() from error
            raise

    def _remote(self, op: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            return self._call(self.name, op, payload, TIMEOUT_S)
        except Refused as error:
            if error.code == "unsupported":
                text = f"the templates plugin is not installed on {self.name}"
                raise Refused("unsupported", text) from error
            raise

    def _down(self) -> Refused:
        text = f"{self.name} is unreachable: templates are kept there"
        return Refused("host_down", text, host=self.name)

    def _entries(self, data: Mapping[str, Any]) -> dict[str, Any]:
        found = data.get("listings")
        return found if data.get("hub") == self.name and isinstance(found, dict) else {}

    def _cached(self, key: str) -> dict[str, Any] | None:
        try:
            entry = self._entries(self._rt.cache.read()).get(key)
        except StoreError:
            return None
        if not isinstance(entry, dict) or not _usable(entry.get("data")):
            return None
        at = entry.get("at")
        if not isinstance(at, (int, float)) or self._rt.clock.now() - at > limits.HUB_CACHE_S:
            return None
        return {**entry["data"], "stale_listing": True, "fetched_at": iso(at)}

    def _remember(self, key: str, data: dict[str, Any], person: bool) -> None:
        now = self._rt.clock.now()

        def change(stored: dict) -> dict | None:
            kept = dict(self._entries(stored))
            old = kept.get(key)
            # an answer without prompts must not replace a fresh one that has them
            full = isinstance(old, dict) and bool(old.get("person"))
            if not person and full and now - old.get("at", 0) <= limits.HUB_CACHE_S:
                return None
            kept[key] = {"data": data, "at": now, "person": person}
            newest = sorted(kept.items(), key=lambda item: item[1].get("at", 0), reverse=True)
            return {**stored, "hub": self.name, "listings": dict(newest[: limits.HUB_CACHE_MAX])}

        try:
            self._rt.cache.update(change)
        except (OSError, StoreError):
            return  # without a cache the next outage is an error, which is safe


def _usable(data: Any) -> bool:
    rows = data.get("templates") if isinstance(data, dict) else None
    return isinstance(rows, list) and all(isinstance(t, dict) for t in rows)


def current() -> Hub:
    """The hub as this process's configuration names it."""
    from actl_templates import runtime

    rt = runtime.current()
    return Hub(config=rt.config, rt=rt)


def person_of_the_web(actor: Actor) -> Actor:
    """A signed-in owner who only reads is still a person: a GET request has no `via`."""
    if actor.surface == "web" and actor.agent is None and actor.role == "owner":
        return replace(actor, human=True)
    return actor
