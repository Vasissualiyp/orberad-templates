"""Rows of past agents into ranked templates per group. Pure: no clock, no files."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from orberad_templates import limits
from orberad_templates.rows import Row, model_short, template_id


@dataclass(frozen=True)
class _Entry:
    row: Row
    weight: float


Key = tuple[str, str, str, str]  # group, kind, host, directory


def place_of(cwd: str) -> str:
    return "/".join([p for p in cwd.split("/") if p][-2:])


def label_of(t: Mapping[str, Any]) -> str:
    return " · ".join([t["kind"], model_short(t.get("model")), t["host"], place_of(t["cwd"])])


def _entries(rows: Sequence[Row], now: float) -> dict[Key, list[_Entry]]:
    out: dict[Key, list[_Entry]] = {}
    for row in rows:
        if not row.group or not row.first:
            continue
        age = max(0.0, (now - row.first) / limits.DAY)
        if age > limits.ROLLUP_DAYS:
            continue
        engaged = 1.0 if row.turns >= 2 or row.working_s >= 60 else 0.3
        weight = math.exp(-age / limits.HALF_LIFE) * engaged * (0.5 if row.automated else 1.0)
        if age > limits.WINDOW_DAYS:
            weight *= limits.ROLLUP_FACTOR
        key = (row.group, row.kind, row.host, row.cwd)
        out.setdefault(key, []).append(_Entry(row, weight))
    return out


def _stats(entries: list[_Entry]) -> dict[str, Any]:
    days = set().union(*[e.row.days for e in entries]) if entries else set()
    return {"agents": len(entries), "days": len(days), "weight": sum(e.weight for e in entries)}


def _passes(stats: Mapping[str, Any]) -> bool:
    enough = stats["agents"] >= limits.MIN_AGENTS and stats["days"] >= limits.MIN_DAYS
    return enough or stats["weight"] >= limits.MIN_WEIGHT


def _share(entries: list[_Entry], value: Callable[[Row], str | None]) -> dict[str, float]:
    """Weight share of each value; entries without one count in the total only."""
    total = sum(e.weight for e in entries) or 1.0
    found: dict[str, float] = {}
    for e in entries:
        if (v := value(e.row)) is not None:
            found[v] = found.get(v, 0.0) + e.weight
    return {k: v / total for k, v in found.items()}


def _winner(shares: Mapping[str, float], needed: float) -> str | None:
    if not shares or max(shares.values()) < needed:
        return None
    return max(shares, key=lambda k: (shares[k], k))


def _models(entries: list[_Entry]) -> tuple[str | None, list[str]]:
    weights: dict[str, float] = {}
    newest: dict[str, float] = {}
    for e in entries:
        name = e.row.model or ""
        weights[name] = weights.get(name, 0.0) + e.weight
        newest[name] = max(newest.get(name, 0.0), e.row.first)
    total = sum(weights.values()) or 1.0
    order = sorted(weights, key=lambda m: (-weights[m], -newest[m], m))
    others = [m for m in order[1:] if m and weights[m] / total >= limits.ALT_SHARE]
    return order[0] or None, others[:2]


def _project(entries: list[_Entry]) -> dict[str, str] | None:
    shares = _share(entries, lambda r: r.project["id"] if r.project else None)
    wanted = _winner(shares, limits.PROJECT_SHARE)
    if wanted is None:
        return None
    found = next(e.row.project for e in entries if e.row.project and e.row.project["id"] == wanted)
    return {k: found.get(k, "") for k in ("id", "name", "group")}


def _hint(entries: list[_Entry]) -> str | None:
    counts: dict[str, int] = {}
    for e in entries:
        if e.row.hint_key:
            counts[e.row.hint_key] = counts.get(e.row.hint_key, 0) + 1
    if not counts:
        return None
    key = max(counts, key=lambda k: (counts[k], k))
    if counts[key] < limits.HINT_MIN or counts[key] / len(entries) < limits.HINT_SHARE:
        return None
    return max((e.row for e in entries if e.row.hint_key == key), key=lambda r: r.first).hint_line


def _build(key: Key, entries: list[_Entry], supported: bool) -> dict[str, Any]:
    group, kind, host, cwd = key
    stats = _stats(entries)
    model, alternatives = _models(entries)
    in_worktrees = sum(e.weight for e in entries if e.row.worktree)
    total = sum(e.weight for e in entries) or 1.0
    worktree = "new" if in_worktrees / total >= limits.WORKTREE_SHARE else "none"
    tmux = _winner(_share(entries, lambda r: r.tmux), limits.TMUX_SHARE) or "new"
    params = {"kind": kind, "host": host, "cwd": cwd, "model": model, "worktree": worktree}
    t = _template(
        template_id(group, kind, host, cwd, model),
        group,
        {**params, "tmux": tmux, "project": _project(entries)},
    )
    t.update(alt_models=alternatives, prompt_hint=_hint(entries), supported=supported)
    t["support"] = {
        "agents": stats["agents"],
        "days": stats["days"],
        "last_used": max(e.row.first for e in entries),
        "weight": round(stats["weight"], 4),
    }
    return t


def _template(tid: str, group: str, p: Mapping[str, Any]) -> dict[str, Any]:
    t = {
        "id": tid,
        "group": group,
        "kind": p["kind"],
        "model": p.get("model") or None,
        "alt_models": [],
        "host": p["host"],
        "cwd": p["cwd"],
        "worktree": "new" if p.get("worktree") == "new" else "none",
        "tmux": p.get("tmux") or "new",
        "project": p.get("project") if isinstance(p.get("project"), dict) else None,
        "prompt": "",
        "prompt_hint": None,
        "name": None,
        "support": {"agents": 0, "days": 0, "last_used": None, "weight": 0.0},
        "source": "auto",
        "pinned": False,
        "hidden": False,
        "supported": False,
    }
    t["label"] = label_of(t)
    return t


def candidates(rows: Sequence[Row], now: float) -> list[dict[str, Any]]:
    """Every key of every group, supported or not. Keys that fail on several machines for the
    same directory are tried together, on the machine used last."""
    out: list[dict[str, Any]] = []
    failing: dict[tuple[str, str, str], list[tuple[str, list[_Entry]]]] = {}
    for key, entries in _entries(rows, now).items():
        group, kind, host, cwd = key
        if _passes(_stats(entries)):
            out.append(_build(key, entries, True))
        else:
            failing.setdefault((group, kind, cwd), []).append((host, entries))
    for (group, kind, cwd), parts in failing.items():
        merged = [e for _, entries in parts for e in entries]
        latest = max(parts, key=lambda p: (max(e.row.first for e in p[1]), p[0]))[0]
        if len(parts) > 1 and _passes(_stats(merged)):
            out.append(_build((group, kind, latest, cwd), merged, True))
        else:
            out += [_build((group, kind, h, cwd), es, False) for h, es in parts]
    return sorted(out, key=lambda t: (-t["support"]["weight"], t["id"]))


def _from_override(tid: str, ov: Mapping[str, Any]) -> dict[str, Any] | None:
    """A pinned, saved or hidden template that history no longer gives, from its stored values."""
    saved = ov.get("saved")
    params = (saved.get("params") if isinstance(saved, dict) else None) or ov.get("params")
    if not ov.get("group") or not isinstance(params, dict):
        return None
    if not all(params.get(k) for k in ("kind", "host", "cwd")):
        return None
    return _template(tid, ov["group"], params)


def _apply(t: dict[str, Any], ov: Mapping[str, Any] | None) -> dict[str, Any]:
    t = {**t, "order": None}
    if not ov:
        return t
    for field in ("model", "prompt", "name"):
        if ov.get(field):
            t[field] = ov[field]
    if ov.get("pinned"):
        t["pinned"], t["source"] = True, "pinned"
    if ov.get("saved"):
        t["source"] = "saved"
    t["hidden"] = bool(ov.get("hidden"))
    t["label"] = ov.get("name") or label_of(t)
    t["order"] = ov["order"] if isinstance(ov.get("order"), int) else None
    return t


def pool(
    rows: Sequence[Row], overrides: Mapping[str, Mapping[str, Any]], now: float
) -> list[dict[str, Any]]:
    """Every candidate and every kept template, with its overrides, hidden ones included."""
    found = {t["id"]: t for t in candidates(rows, now)}
    for tid, ov in overrides.items():
        kept = ov.get("pinned") or ov.get("saved") or ov.get("hidden")
        if tid not in found and kept and (t := _from_override(tid, ov)):
            found[tid] = t
    return [_apply(t, overrides.get(tid)) for tid, t in found.items()]


def clean(t: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in t.items() if k not in ("supported", "order")}


def _rank_fixed(t: Mapping[str, Any]) -> tuple:
    order = t["order"] if t["order"] is not None else 1 << 30
    return (0 if t["pinned"] else 1, order, -t["support"]["weight"], t["id"])


def mine(
    rows: Sequence[Row], overrides: Mapping[str, Mapping[str, Any]], now: float
) -> list[dict[str, Any]]:
    """Per group: pinned and saved first (at most 8), then up to 5 mined ones within the 8."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for t in pool(rows, overrides, now):
        if not t["hidden"]:
            groups.setdefault(t["group"], []).append(t)
    out: list[dict[str, Any]] = []
    for _, items in sorted(groups.items()):
        fixed = [t for t in items if t["pinned"] or t["source"] == "saved"]
        fixed = sorted(fixed, key=_rank_fixed)[: limits.SHOWN_MAX]
        auto = [t for t in items if t["supported"] and t["source"] == "auto"]
        auto.sort(key=lambda t: (-t["support"]["weight"], t["id"]))
        room = max(0, min(limits.MINED_MAX, limits.SHOWN_MAX - len(fixed)))
        out += [clean(t) for t in fixed + auto[:room]]
    return out
