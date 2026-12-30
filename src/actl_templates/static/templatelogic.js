// The texts and request bodies of the page and the start sheet: pure, no DOM.

const ago = (s) => {
  if (s < 5400) return `${Math.max(1, Math.round(s / 60))} min`;
  return s < 172800 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} d`;
};
export const MAX_PICK = 9;
export const ROUTE = '/app/x/templates';

/** The group of the page's address ("" for none). */
export const groupOf = (route) => (route?.rest ?? '').split('/')[0];
export const routeFor = (gid) => (gid ? `${ROUTE}/${encodeURIComponent(gid)}` : ROUTE);

/** The group to show: the asked one, else the first that has templates, else the first. */
export const pickGroup = (asked, groups, templates) => {
  if (groups.some((g) => g.id === asked)) return asked;
  const used = groups.find((g) => templates.some((t) => t.group === g.id));
  return (used ?? groups[0])?.id ?? '';
};

/** "12 agents, last 2 h ago": the same words as the command line. */
export const supportText = (t, now) => {
  const s = t.support || {};
  if (!s.agents) return t.source === 'saved' ? 'saved' : 'no history yet';
  const count = `${s.agents} agent${s.agents === 1 ? '' : 's'}`;
  return s.last_used ? `${count}, last ${ago(Math.max(0, now - s.last_used))} ago` : count;
};

/** What a row says besides its name and its support. */
export const extras = (t) =>
  [
    t.worktree === 'new' && 'worktree',
    t.tmux && t.tmux !== 'new' && `tmux ${t.tmux}`,
    t.project && `project ${t.project.name}`,
    t.alt_models?.length && `alt ${t.alt_models.join(',')}`,
    t.hidden && 'hidden',
  ].filter(Boolean);

export const rowLabel = (t) => t.name || t.label;

/** What a template is called without a name (a named one's `label` is its name). */
export const autoLabel = (t) => [t.kind, t.model || 'default', t.host, t.place].join(' · ');

export const canStart = (t) => !t.stale;

/**
 * The body of a start or of a look at it. A model equal to the template's and an empty prompt
 * are not sent.
 */
export const startBody = (t, form = {}) => {
  const body = {};
  const model = (form.model ?? '').trim();
  if (model && model !== t.model) body.model = model;
  if (form.prompt?.trim()) body.prompt = form.prompt;
  return body;
};

/** [operation, label] of the menu of a row. */
export const menuItems = (t) => [
  t.pinned ? ['unpin', 'Unpin'] : ['pin', 'Pin'],
  ['rename', 'Rename…'],
  ['edit', 'Edit prompt and model…'],
  t.hidden ? ['unhide', 'Unhide'] : ['hide', 'Hide'],
  ...(t.source !== 'auto' || t.name || t.prompt ? [['reset', 'Reset']] : []),
];

/** The row a key moves to (arrows, j, k, Home, End, 1-9), or null for another key. */
export const pickKey = (key, i, n) => {
  if (/^[1-9]$/.test(key)) return Number(key) <= Math.min(n, MAX_PICK) ? Number(key) - 1 : null;
  if (key === 'ArrowDown' || key === 'j') return Math.min(n - 1, i + 1);
  if (key === 'ArrowUp' || key === 'k') return Math.max(0, i - 1);
  if (key === 'Home') return 0;
  return key === 'End' ? n - 1 : null;
};
