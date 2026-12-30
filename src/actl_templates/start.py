"""Starting an agent from a template, for every surface: what would start, and why not."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentctl_core.agents import models
from agentctl_core.kernel.errors import ActlError, Ambiguous, NotFound, Refused
from agentctl_core.model import ids
from agentctl_core.model.types import Actor, StartSpec

from actl_templates import limits

PREFIX_MIN = 4  # characters after "t-" of a shortened id
PROMPT_MAX_BYTES = 100_000  # the limit of a start


@dataclass(frozen=True)
class Started:
    ref: str
    name: str | None
    group: str | None
    join_error: Mapping[str, Any] | None = None
    card: Any = None  # the web's card of the new agent


def find(listing: Mapping[str, Any], text: str) -> dict[str, Any]:
    """The template of a full id, or of a unique beginning of one."""
    rows = listing["templates"]
    for row in rows:
        if row["id"] == text:
            return row
    if text.startswith("t-") and len(text) >= len("t-") + PREFIX_MIN:
        found = [row for row in rows if row["id"].startswith(text)]
        if len(found) == 1:
            return found[0]
        if found:
            names = tuple(row["id"] for row in found)
            raise Ambiguous(f"{text} matches several templates: {', '.join(names)}", names)
    raise NotFound(f"unknown template {text}")


def started(result: Any) -> Started:
    """What `groups.start` answered."""
    agent = result.agent
    ref = ids.ref(agent.host, agent.key)
    return Started(ref, agent.name, result.group, result.join_error)


def start_here(spec: StartSpec) -> Started:
    """The start of the command line and of the tools: core's, with its limits and rules."""
    from agentctl_core import groups

    return started(groups.start(spec))


def spec_of(
    t: Mapping[str, Any],
    *,
    actor: Actor,
    prompt: str | None = None,
    model: str | None = None,
    host: str | None = None,
) -> StartSpec:
    """What a template starts; a prompt, model or machine of the request goes before it."""
    project = t.get("project")
    return StartSpec(
        kind=t["kind"],
        cwd=t["cwd"],
        actor=actor,
        host=host or t["host"],
        model=model or t["model"],
        worktree="" if t["worktree"] == "new" else None,
        tmux_session=None if t["tmux"] in (None, "new") else t["tmux"],
        group=t["group"],
        join_project=project["id"] if project else None,
        prompt=prompt or t["prompt"] or None,
        origin="templates",
        refs={"templates": t["id"]},
    )


def _listed(kind: str, catalogue: Callable[[str], Any]) -> set[str]:
    try:
        return {m.id for m in catalogue(kind)}
    except ActlError:
        return set()


def check(
    t: Mapping[str, Any],
    spec: StartSpec,
    *,
    here: str,
    catalogue: Callable[[str], Any],
) -> tuple[Refused | None, list[str]]:
    """(why it cannot start, what is worth knowing first)."""
    warnings: list[str] = []
    if t.get("stale") and spec.host == t["host"]:
        return Refused("host_down", f"template is greyed: {t['stale']}", host=spec.host), warnings
    if spec.model:
        try:
            models.resolve(spec.kind, spec.model)
        except Refused as error:
            return error, warnings
        known = _listed(spec.kind, catalogue)
        if known and spec.model not in known:
            warnings.append(
                f"{spec.model} is not in the list of {spec.kind}; it is passed on as is"
            )
    if spec.host != here:
        warnings.append(f"the directory is checked when {spec.host} starts the agent")
    elif not Path(spec.cwd).expanduser().is_dir():
        text = f"no directory {spec.cwd} on {spec.host}"
        return Refused("bad_request", text), warnings
    return None, warnings


def _checked_request(prompt: str | None, model: str | None, host: str | None) -> None:
    if prompt and len(prompt.encode("utf-8", "replace")) > PROMPT_MAX_BYTES:
        raise Refused("bad_request", f"the prompt is longer than {PROMPT_MAX_BYTES} bytes")
    if model and not limits.MODEL_RE.match(model):
        raise Refused("bad_request", "not a model id")
    if host and not ids.valid_host(host):
        raise Refused("bad_request", "not a machine name")


def _would(spec: StartSpec) -> dict[str, Any]:
    return {
        "kind": spec.kind,
        "host": spec.host,
        "cwd": spec.cwd,
        "model": spec.model,
        "worktree": spec.worktree is not None,
        "tmux_session": spec.tmux_session,
        "group": spec.group,
        "join_project": spec.join_project,
        "prompt": spec.prompt,
    }


def run(
    listing: Mapping[str, Any],
    tid: str,
    *,
    actor: Actor,
    here: str,
    prompt: str | None = None,
    model: str | None = None,
    host: str | None = None,
    dry_run: bool = False,
    starter: Callable[[StartSpec], Started] = start_here,
    catalogue: Callable[[str], Any] | None = None,
) -> tuple[dict[str, Any], Started | None]:
    """(the answer, what was started). A dry run says why not; a real one raises it."""
    if catalogue is None:
        from agentctl_core import agents

        catalogue = agents.model_catalogue
    _checked_request(prompt, model, host)
    try:
        t = find(listing, tid)
    except NotFound as error:
        if not dry_run or isinstance(error, Ambiguous):
            raise
        answer = {"dry_run": True, "blocked": str(error), "warnings": []}
        return answer | {"template": None, "would": None}, None
    spec = spec_of(t, actor=actor, prompt=prompt, model=model, host=host)
    blocked, warnings = check(t, spec, here=here, catalogue=catalogue)
    if blocked is None and t.get("prompt_withheld") and not prompt:
        hub = listing.get("host") or "the hub"
        text = (
            f"this template's own prompt is kept on {hub} and is not sent from here: give a prompt"
        )
        blocked = Refused("bad_request", text)
    answer = {
        "dry_run": dry_run,
        "blocked": str(blocked) if blocked else None,
        "warnings": warnings,
        "template": {k: t[k] for k in ("id", "group", "label", "name", "source")},
        "would": _would(spec),
    }
    if dry_run:
        return answer, None
    if blocked:
        raise blocked
    done = starter(spec)
    answer["agent"] = {"ref": done.ref, "name": done.name}
    answer["join_error"] = dict(done.join_error) if done.join_error else None
    return answer, done
