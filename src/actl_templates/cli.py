"""`actl templates`: list, keep, change and start templates."""

from __future__ import annotations

import argparse
import stat
import sys
from pathlib import Path
from typing import Any, TextIO

from agentctl_core.agents import rails, records
from agentctl_core.cli import output
from agentctl_core.kernel.errors import Refused
from agentctl_core.model.types import Actor

from actl_templates import changes, limits, listing, runtime, start
from actl_templates.hub import Hub, blank_prompts
from actl_templates.overrides import sees_prompts

BY = "cli"
ID_OPS = {
    "pin": "keep a template first",
    "unpin": "stop keeping it first",
    "hide": "do not show a template",
    "unhide": "show it again",
    "reset": "forget what was changed",
}


def _group_option(parser: argparse.ArgumentParser, **how: Any) -> None:
    parser.add_argument("--group", metavar="G", help="group id, name or a beginning of one", **how)


class Command:
    @staticmethod
    def configure(parser: argparse.ArgumentParser) -> None:
        _group_option(parser)
        parser.add_argument("--all", action="store_true", help="also hidden and rare ones")
        ops = parser.add_subparsers(dest="op", parser_class=type(parser))
        ls = ops.add_parser("ls", help="the templates (the default)")
        _group_option(ls, default=argparse.SUPPRESS)
        ls.add_argument("--all", action="store_true", default=argparse.SUPPRESS)
        for name, text in ID_OPS.items():
            one = ops.add_parser(name, help=text)
            one.add_argument("id", metavar="ID")
            _group_option(one, default=argparse.SUPPRESS)
        _configure_changes(ops)
        go = ops.add_parser("start", help="start an agent from a template")
        go.add_argument("id", metavar="ID")
        go.add_argument("--prompt")
        go.add_argument("--model")
        go.add_argument("--host")
        go.add_argument("--dry-run", action="store_true")
        ops.add_parser("refresh", help="read the agents now")

    @staticmethod
    def run(args: argparse.Namespace, out: TextIO) -> int:
        op = args.op or "ls"
        actor = rails.cli_actor()
        if op not in ("ls", "start") and actor.agent is not None:
            raise Refused("inside_agent", "an agent may start templates, not change them")
        hub = Hub(config=args.booted.config, rt=runtime.current())
        if op == "ls":
            return _list(args, out, hub, actor)
        if op == "start":
            return _start(args, out, hub, actor)
        if op == "refresh":
            return _refresh(args, out, hub)
        group = listing.group_id(args.group) if args.group else None
        if op == "save":
            _, done = changes.save(hub, args.ref, actor=actor, by=BY, group=group, name=args.name)
        else:
            _, done = changes.write(
                hub,
                op,
                actor=actor,
                by=BY,
                tid=getattr(args, "id", None),
                group=group,
                ids=getattr(args, "ids", ()),
                args=_arguments(args, op),
            )
        return _emit(args, out, done, ["ok"])


def _configure_changes(ops: Any) -> None:
    rename = ops.add_parser("rename", help="give a template a name")
    rename.add_argument("id", metavar="ID")
    new = rename.add_mutually_exclusive_group(required=True)
    new.add_argument("name", nargs="?", metavar="NAME")
    new.add_argument("--clear", action="store_true", help="back to the automatic name")
    _group_option(rename, default=argparse.SUPPRESS)
    edit = ops.add_parser("edit", help="set its first prompt or its model")
    edit.add_argument("id", metavar="ID")
    prompt = edit.add_mutually_exclusive_group()
    prompt.add_argument("--prompt", metavar="TEXT")
    prompt.add_argument("--prompt-file", metavar="FILE")
    prompt.add_argument("--no-prompt", action="store_true")
    model = edit.add_mutually_exclusive_group()
    model.add_argument("--model", metavar="M")
    model.add_argument("--no-model", action="store_true")
    _group_option(edit, default=argparse.SUPPRESS)
    order = ops.add_parser("order", help="the order of pinned and saved templates")
    order.add_argument("ids", nargs="+", metavar="ID")
    _group_option(order, default=argparse.SUPPRESS)
    save = ops.add_parser("save", help="keep the start of an agent as a template")
    save.add_argument("ref", metavar="REF")
    save.add_argument("--name")
    _group_option(save, default=argparse.SUPPRESS)


def _prompt_file(path: str) -> str:
    try:
        file = Path(path)
        if not stat.S_ISREG(file.stat().st_mode):
            raise Refused("bad_request", "--prompt-file: not a regular file")
        with file.open("rb") as found:
            data = found.read(4 * limits.PROMPT_MAX + 1)
        text = data.decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Refused("bad_request", "--prompt-file: cannot read it as UTF-8 text") from error
    if len(text) > limits.PROMPT_MAX:
        raise Refused("bad_request", f"prompt: at most {limits.PROMPT_MAX} characters")
    return text


def _arguments(args: argparse.Namespace, op: str) -> dict[str, Any]:
    if op == "rename":
        return {"name": None if args.clear else args.name}
    if op != "edit":
        return {}
    found: dict[str, Any] = {}
    if args.prompt_file is not None:
        found["prompt"] = _prompt_file(args.prompt_file)
    elif args.prompt is not None or args.no_prompt:
        found["prompt"] = args.prompt
    if args.model is not None or args.no_model:
        found["model"] = args.model
    return found


def _emit(args: argparse.Namespace, out: TextIO, data: Any, lines: list[str]) -> int:
    if args.json:
        output.emit_json(out, data)
    else:
        for line in lines:
            print(output.clean(line, lines=True), file=out)
    return output.EXIT_OK


def _warn_stale(data: dict[str, Any], hub: Hub) -> None:
    if data.get("stale_listing"):
        note = f"warning: {hub.name} is unreachable; templates from {data['fetched_at']}"
        print(output.clean(note), file=sys.stderr)


def _list(args: argparse.Namespace, out: TextIO, hub: Hub, actor: Actor) -> int:
    group = listing.group_id(args.group) if args.group else None
    data = hub.listing(group=group, all=args.all, actor=actor)
    if not sees_prompts(actor):
        data = blank_prompts(data)
    _warn_stale(data, hub)
    names = listing.group_names()
    rows = [{**t, "group_name": names.get(t["group"], t["group"])} for t in data["templates"]]
    data = {**data, "templates": rows}
    return _emit(args, out, data, listing.text(data, names).splitlines())


def _start(args: argparse.Namespace, out: TextIO, hub: Hub, actor: Actor) -> int:
    data = hub.listing(group=None, all=True, actor=actor)
    _warn_stale(data, hub)
    answer, _done = start.run(
        data,
        args.id,
        actor=actor,
        here=records.context().host,
        prompt=args.prompt,
        model=args.model,
        host=args.host,
        dry_run=args.dry_run,
    )
    if not sees_prompts(actor) and answer["would"] and args.prompt is None:
        answer["would"] = {**answer["would"], "prompt": None}  # the template's own prompt
    return _emit(args, out, answer, _start_lines(answer))


def _summary(answer: dict[str, Any]) -> str:
    would = answer["would"]
    session = would["tmux_session"]
    parts = [
        f"{would['kind']} on {would['host']}:{would['cwd']}",
        f"model {would['model'] or 'default'}",
        f"tmux {session}" if session else "tmux new session",
    ]
    if would["worktree"]:
        parts.append("new worktree")
    names = listing.group_names()
    parts.append(f"group {names.get(would['group'], would['group'])}")
    return ", ".join(parts)


def _start_lines(answer: dict[str, Any]) -> list[str]:
    if answer["template"] is None:
        return [f"blocked: {answer['blocked']}"]
    tid = answer["template"]["id"]
    if answer["dry_run"]:
        if answer["blocked"]:
            lines = [f"blocked: {answer['blocked']}"]
        else:
            lines = [f"template {tid} (dry run): would start {_summary(answer)}"]
    else:
        agent = answer["agent"]
        head = f"started {agent['name'] or ''} ({agent['ref']}) from template {tid}"
        lines = [f"{head.replace('  ', ' ')}: {_summary(answer)}"]
        if answer["join_error"]:
            lines.append(f"join error: {answer['join_error'].get('text')}")
    if answer["would"]["prompt"]:
        lines.append(f"prompt: {answer['would']['prompt']}")
    return lines + [f"warning: {w}" for w in answer["warnings"]]


def _refresh(args: argparse.Namespace, out: TextIO, hub: Hub) -> int:
    if not hub.local:
        raise Refused("bad_request", f"run it on {hub.name}")
    changed = runtime.current().ledger.refresh(automated=runtime.automated())
    return _emit(args, out, {"changed": changed}, [f"ledger: {changed} rows changed"])


COMMAND = Command()
