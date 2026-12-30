# How templates are mined

- Agents of the last 30 days count, newer ones more (weight `exp(-age / 7 days)`). Agents of 31 to
  365 days ago still count, at 0.3 of that.
- An agent that did little (fewer than two turns and under a minute of work) counts 0.3; one
  started by another agent or by an automated origin counts 0.5.
- Subagents, agents without a group and temporary directories are left out. A git worktree counts
  as its main checkout, and Claude model ids as their family (`opus`, `sonnet`, ...).
- Agents of one group, harness, machine and directory make a template when there are at least three
  on two different days, or their weight reaches 2.0. The same directory used on several machines
  is tried together.
- The model is the weighted majority (up to two common alternatives are offered). A new worktree,
  a tmux session, a project and a prompt hint appear when enough of the agents agree.
- Each group shows at most 8 templates: your pinned and saved ones first, then up to 5 mined ones.

## Where the data lives

The hub keeps three files under `<state>/plugins/templates/`, readable by you only:

- `ledger.json`: one row per agent, kept for 365 days (at most 20000). It is filled from the agent
  records of every machine, every two minutes while the web server runs and whenever templates are
  listed on the hub. Activity (days, turns) comes from the timeline, or from the event journal
  where there is none.
- `overrides.json`: your pins, names, edits and saved templates.
- `hub-cache.json`: on other machines, the last listings, used for up to 24 hours when the hub
  cannot be reached. Starting never needs the hub.

Other machines reach the hub only through Orberad's node protocol. A hub without a web server can
run `orberad templates refresh` from cron.
