"""The numbers and patterns the plugin works with."""

from __future__ import annotations

import re

WINDOW_DAYS, ROLLUP_DAYS, KEEP_DAYS = 30, 365, 365
HALF_LIFE = 7.0
MIN_AGENTS, MIN_DAYS, MIN_WEIGHT = 3, 2, 2.0
MINED_MAX, SHOWN_MAX = 5, 8
ROLLUP_FACTOR = 0.3
ALT_SHARE, WORKTREE_SHARE, TMUX_SHARE, PROJECT_SHARE, HINT_SHARE, HINT_MIN = (
    0.35,
    0.5,
    0.6,
    0.6,
    0.4,
    3,
)
DEFAULT_AUTOMATED = ("runner", "supervisor", "schedules")
AUTOMATED_MAX = 20
LEDGER_MAX, HINT_MAX, NAME_MAX, PROMPT_MAX = 20_000, 100, 60, 4000
REFRESH_S, ACTIVITY_CACHE_S, HUB_CACHE_S = 120, 900, 86_400
LISTING_REFRESH_S = 30
JOURNAL_MAX_LINES = 300_000
JOURNAL_MAX_DAYS = 31
HUB_CACHE_MAX = 50
ORDER_MAX = 50
CWD_MAX, TMUX_MAX, PROJECT_TEXT_MAX = 400, 64, 200
DAY = 86_400.0
TID_RE = re.compile(r"t-[0-9a-f]{8}\Z")
GROUP_RE = re.compile(r"g-[A-Za-z0-9_.-]{1,64}\Z")
BY_RE = re.compile(r"[a-z][a-z0-9:_-]{0,39}\Z")
OPS = ("pin", "unpin", "hide", "unhide", "rename", "edit", "reset", "order", "save")
CLAUDE_FAMILIES = ("opus", "sonnet", "haiku", "fable")
MODEL_RE = re.compile(r"[A-Za-z0-9._:/#@+-]{1,120}\Z")
EMPTY_TEXT = "No templates yet: they appear once three agents started the same way in a group."
