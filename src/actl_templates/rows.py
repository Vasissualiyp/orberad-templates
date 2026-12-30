"""One row per agent that was started: what is needed to start another one like it."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from agentctl_core.kernel import redact
from agentctl_core.kernel.clock import parse
from agentctl_core.model import ids
from agentctl_core.model.types import Agent, Card

from actl_templates import limits

_ANY_HOME = re.compile(r"(?:/home|/Users)/[^/]+")
_WT_SIBLING = re.compile(r"^(?P<main>.+?)-wt-[^/]+(?P<sub>/.*)?$")
_WT_CLAUDE = re.compile(r"^(?P<main>.+?)/\.claude/worktrees/[^/]+(?P<sub>/.*)?$")
_PATH = re.compile(r"(?:~|[\w.-]*)/[\w./~-]+")
_NUMBER = re.compile(r"\d+")


@dataclass(frozen=True)
class Row:
    ref: str
    host: str
    kind: str
    cwd: str  # "~" form, the main checkout
    worktree: bool  # this agent ran in a fresh worktree
    model: str | None
    origin: str
    automated: bool
    first: float  # epoch
    last: float
    turns: int
    working_s: float
    tmux: str | None
    group: str | None  # group id at first sight
    project: dict[str, str] | None  # {"id", "name", "group"} at first sight
    hint_key: str | None
    hint_line: str | None  # redacted, one line
    days: frozenset[str] = frozenset()  # UTC days seen


def utc_day(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).date().isoformat()


def tilde(path: str, home: str | None = None) -> str:
    """`/home/alice/x` as `~/x`, for this home and for any user's home of another machine."""
    path = (path or "").rstrip("/")
    home = (os.environ.get("HOME", "") if home is None else home).rstrip("/")
    other = _ANY_HOME.match(path)
    for prefix in (home, other.group(0) if other else ""):
        if prefix and (path == prefix or path.startswith(prefix + "/")):
            return "~" + path[len(prefix) :]
    return path


def main_checkout(cwd: str, git_common: str | None) -> tuple[str, bool]:
    """(main checkout, ran in a worktree). A directory inside the repository is not a worktree."""
    common = (git_common or "").rstrip("/")
    if common.endswith("/.git"):
        main = common.removesuffix("/.git")
        if main and cwd != main and not cwd.startswith(main + "/"):
            return main, True
    for pattern in (_WT_SIBLING, _WT_CLAUDE):
        if found := pattern.match(cwd):
            return found["main"] + (found["sub"] or ""), True
    return cwd, False


def model_name(kind: str, model: str | None) -> str | None:
    """Claude ids become their family; a display label that no start could pass on is dropped."""
    name = (str(model).strip() if model else "") or None
    if name is None or not limits.MODEL_RE.match(name):
        return None
    if kind == "claude":
        lower = name.lower()
        return next((f for f in limits.CLAUDE_FAMILIES if f in lower), name)
    return name


def model_short(model: str | None) -> str:
    return str(model).split("/")[-1] if model else "default"


def hint_key(text: str | None) -> str | None:
    """The pattern of a first prompt: lower case, paths and numbers replaced, first 8 words."""
    cleaned = _PATH.sub("<path>", redact.text(text or "").lower())
    return " ".join(_NUMBER.sub("#", cleaned).split()[:8]) or None


def clean_line(text: str | None) -> str | None:
    """The first non-empty line, redacted and cut."""
    lines = redact.text(text or "").splitlines()
    line = next((part.strip() for part in lines if part.strip()), "")
    return line[: limits.HINT_MAX] or None


def is_temporary(cwd: str) -> bool:
    if cwd.startswith("~"):
        return False
    path = os.path.normpath(cwd)
    roots = ("/tmp", "/var/tmp", tempfile.gettempdir())  # noqa: S108 - names, not used
    return any(path == r or path.startswith(r.rstrip("/") + "/") for r in roots)


def row_from_record(
    rec: Agent,
    card: Card | None,
    *,
    projects: Mapping[str, dict[str, str]],
    automated: Sequence[str],
    home: str | None = None,
) -> Row | None:
    """None for subagents, records without kind or directory, and temporary directories."""
    if rec.parent or not rec.kind or not rec.cwd or not rec.host:
        return None
    cwd = tilde(rec.cwd, home)
    if is_temporary(cwd):
        return None
    common = rec.extra.get("git_common")
    common = tilde(common, home) if isinstance(common, str) else None
    main, worktree = main_checkout(cwd, common)
    first = parse(rec.started_at) or parse(rec.last_event_at)
    if not first:
        return None
    last = parse(rec.last_event_at) or first
    project = projects.get(card.project_id) if card and card.project_id else None
    return Row(
        ref=ids.ref(rec.host, rec.key),
        host=rec.host,
        kind=rec.kind,
        cwd=main,
        worktree=worktree,
        model=model_name(rec.kind, rec.model),
        origin=rec.origin,
        automated=bool(rec.spawned_by) or rec.origin in automated,
        first=first,
        last=last,
        turns=rec.usage.turns,
        working_s=rec.usage.working_s,
        tmux=(rec.tmux.session or None) if rec.tmux else None,
        group=card.group_id if card else None,
        project=dict(project) if project else None,
        hint_key=hint_key(rec.task),
        hint_line=clean_line(rec.task),
        days=frozenset({utc_day(first), utc_day(last)}),
    )


def row_to_dict(row: Row) -> dict[str, Any]:
    return {**asdict(row), "days": sorted(row.days)}


_TEXTS = ("ref", "host", "kind", "cwd", "origin")
_OPTIONAL = ("model", "tmux", "group", "hint_key", "hint_line")


def row_from_dict(data: Mapping[str, Any]) -> Row | None:
    """None when the stored row is malformed."""
    try:
        if not all(isinstance(data[k], str) and data[k] for k in _TEXTS):
            return None
        if not all(data[k] is None or isinstance(data[k], str) for k in _OPTIONAL):
            return None
        project, days = data["project"], data["days"]
        if project is not None and not (
            isinstance(project, dict) and isinstance(project.get("id"), str)
        ):
            return None
        if not isinstance(days, list) or not all(isinstance(d, str) for d in days):
            return None
        return Row(
            **{k: data[k] for k in (*_TEXTS, *_OPTIONAL)},
            worktree=bool(data["worktree"]),
            automated=bool(data["automated"]),
            first=float(data["first"]),
            last=float(data["last"]),
            turns=int(data["turns"]),
            working_s=float(data["working_s"]),
            project=project,
            days=frozenset(days),
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def params_of_row(row: Row) -> dict[str, Any]:
    return {
        "kind": row.kind,
        "host": row.host,
        "cwd": row.cwd,
        "model": row.model,
        "tmux": row.tmux or "new",
        "worktree": "new" if row.worktree else "none",
        "project": row.project,
    }


def template_id(group: str, kind: str, host: str, cwd: str, model: str | None) -> str:
    key = f"{group}|{kind}|{host}|{cwd}|{model or ''}"
    return "t-" + hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()[:8]
