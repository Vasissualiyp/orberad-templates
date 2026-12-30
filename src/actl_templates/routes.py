"""The web routes of the page: the listing, the changes and the start."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator, Mapping
from typing import Any

from agentctl_core import groups
from agentctl_core.agents import records
from agentctl_core.kernel.errors import ActlError, RateLimited, Refused
from agentctl_core.model.types import StartSpec
from agentctl_core.web.http import Request, Response
from agentctl_core.web.routes.session import bad, field

from actl_templates import changes, hub, limits, start

REF_MAX = 200
BY = "web"


def _keys(req: Request, *allowed: str) -> Mapping[str, Any]:
    body = req.json if isinstance(req.json, Mapping) else {}
    if unknown := sorted(set(body) - {*allowed, "via"}):
        raise bad(f"unknown field {unknown[0][:40]!r}")
    return body


@contextlib.contextmanager
def _audited(req: Request, action: str, target: str | None, args: dict) -> Iterator[None]:
    """One audit line, with ids only: never a prompt, a name or a directory."""
    result, code = "ok", None
    try:
        yield
    except ActlError as error:
        code = error.code
        refused = isinstance(error, (Refused, RateLimited))
        result = "denied" if refused else "error"
        raise
    except Exception:
        result = "error"
        raise
    finally:
        req.app.audit.write(
            action,
            result=result,
            actor=req.actor,
            device_name=req.device.name if req.device else None,
            address=req.client,
            target=target,
            args=args,
            code=code,
        )


def _groups(req: Request) -> list[dict[str, str]]:
    try:
        registry = req.app.backend.groups()
    except NotImplementedError:
        registry = groups.view()
    return [{"id": g.id, "name": g.name} for g in registry.groups if not g.archived]


def _listing(req: Request, group: str | None, every: bool) -> dict[str, Any]:
    actor = hub.person_of_the_web(req.actor)
    data = hub.current().listing(group=group, all=every, actor=actor)
    live = _groups(req)
    names = {g["id"]: g["name"] for g in live}
    rows = [{**t, "group_name": names.get(t["group"], t["group"])} for t in data["templates"]]
    return {**data, "templates": rows, "groups": live}


def _group(text: str | None) -> str | None:
    if text and not limits.GROUP_RE.match(text):
        raise bad("not a group id")
    return text or None


def list_templates(req: Request) -> Response:
    group = _group(req.arg("group"))
    return Response.json(_listing(req, group, req.arg("all") == "1"))


def _write_args(req: Request, op: str) -> dict[str, Any]:
    body = req.json if isinstance(req.json, Mapping) else {}
    if op == "rename":
        return {"name": field(req, "name", required=False)}
    if op != "edit":
        return {}
    # null clears a value, a field that is not sent leaves it
    return {k: field(req, k, required=False) for k in ("prompt", "model") if k in body}


def write_template(req: Request) -> Response:
    _keys(req, "op", "id", "group", "name", "prompt", "model", "ids", "expect_rev")
    op = field(req, "op")
    if op not in limits.OPS or op == "save":
        raise bad("unknown operation")
    tid = field(req, "id", required=False)
    group = _group(field(req, "group", required=False))
    ids = field(req, "ids", list, required=False) or []
    if len(ids) > limits.ORDER_MAX or not all(isinstance(i, str) for i in ids):
        raise bad(f"ids: 1 to {limits.ORDER_MAX} template ids")
    expect = field(req, "expect_rev", int, required=False)
    target = tid if tid and limits.TID_RE.match(tid) else None
    with _audited(req, f"templates.{op}", target, {"group": group}):
        group, _done = changes.write(
            hub.current(),
            op,
            actor=req.actor,
            by=BY,
            tid=tid,
            group=group,
            ids=ids,
            args=_write_args(req, op),
            expect_rev=expect,
        )
    return Response.json(_listing(req, group, True))


def save_template(req: Request) -> Response:
    _keys(req, "ref", "group", "name")
    ref = field(req, "ref")
    if not 0 < len(ref) <= REF_MAX:
        raise bad("not an agent")
    group = _group(field(req, "group", required=False))
    name = field(req, "name", required=False)
    with _audited(req, "templates.save", ref, {"group": group}):
        group, done = changes.save(
            hub.current(), ref, actor=req.actor, by=BY, group=group, name=name
        )
    return Response.json({**_listing(req, group, False), "id": done["id"], "group": group})


def _starter(req: Request):
    def run(spec: StartSpec) -> start.Started:
        try:
            card = req.app.backend.start(spec)
        except NotImplementedError:
            return start.start_here(spec)
        error = card.x.get("join_error")
        return start.Started(card.ref, card.name, card.group_id, error, card)

    return run


def _start(req: Request, *, dry_run: bool) -> dict[str, Any]:
    the_hub = hub.current()
    data = the_hub.listing(group=None, all=True, actor=req.actor)
    answer, done = start.run(
        data,
        req.params["id"],
        actor=req.actor,
        here=records.context().host,
        prompt=field(req, "prompt", required=False),
        model=field(req, "model", required=False),
        host=field(req, "host", required=False),
        dry_run=dry_run,
        starter=_starter(req),
    )
    if done is not None and done.card is not None:
        answer["card"] = done.card
    return answer


def start_template(req: Request) -> Response:
    _keys(req, "prompt", "model", "host", "dry_run")
    dry = field(req, "dry_run", bool, required=False) is True
    tid = req.params["id"]
    with _audited(req, "templates.start", tid[:64], {"dry_run": dry}):
        answer = _start(req, dry_run=dry)
    return Response.json(answer)


def preview_template(req: Request) -> Response:
    """What a start would do. It starts nothing, so it does not count as a start."""
    _keys(req, "prompt", "model", "host")
    return Response.json(_start(req, dry_run=True))
