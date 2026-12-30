// The Templates page: the templates of one group, each with Start and a menu.

import {
  errorText,
  h,
  openEditSheet,
  openRenameSheet,
  openStartSheet,
  viaOf,
} from './startsheet.js';
import {
  autoLabel,
  canStart,
  extras,
  groupOf,
  menuItems,
  pickGroup,
  pickKey,
  routeFor,
  rowLabel,
  supportText,
} from './templatelogic.js';

export const view = { current: null }; // the page shown now, for the keyboard commands

const LIST = '/api/x/templates/list';
const WRITE = '/api/x/templates/write';

export function createTemplatesPage(el, initial, api) {
  const { sdk } = api;
  let data = null;
  let every = false;
  let group = groupOf(initial.route);
  let turn = 0;
  let destroyed = false;
  let selected = 0;
  let sheet = null;
  const chips = h('div', { class: 'tp-groups', role: 'group', 'aria-label': 'Groups' });
  const check = h('input', { type: 'checkbox' });
  const note = h('p', { class: 'muted tp-note' });
  const list = h('ul', { class: 'tp-list' });
  const bar = h(
    'div',
    { class: 'tp-bar' },
    note,
    h('label', { class: 'tp-check' }, check, 'Show hidden and rare'),
  );
  const root = h('div', { class: 'tp' }, chips, bar, list);
  el.append(root);
  list.append(h('li', { class: 'placeholder' }, 'Loading…'));

  const readOnly = () => Boolean(sdk.state.get().session?.read_only);
  const shown = () => (data ? data.templates.filter((t) => t.group === group) : []);
  const rows = () => [...list.querySelectorAll('.tp-row')];

  async function load() {
    const mine = (turn += 1);
    try {
      const answer = await sdk.api.get(LIST, every ? { all: '1' } : {});
      if (destroyed || mine !== turn) return;
      data = answer;
      draw();
    } catch (error) {
      if (destroyed || mine !== turn) return;
      list.replaceChildren(h('li', { class: 'placeholder' }, errorText(error)));
    }
  }

  /** @returns {Promise<boolean>} whether it was written */
  async function write(op, t, args, via) {
    const body = { op, id: t.id, expect_rev: data.rev, via, ...args };
    try {
      await sdk.api.post(WRITE, body);
      await load();
      return true;
    } catch (error) {
      if (error?.status === 409 && error.code === 'conflict') {
        sdk.ui.toast('Changed elsewhere: reloaded', { tone: 'warn' });
        await load();
        return true;
      }
      sdk.ui.toast(errorText(error), { tone: 'error' });
      return false;
    }
  }

  async function reset(t, via) {
    const yes = await sdk.ui.confirm({
      title: 'Reset this template?',
      body: 'Its name, prompt, model, pin and hiding are forgotten.',
      confirmLabel: 'Reset',
      danger: true,
    });
    if (yes) await write('reset', t, {}, via);
  }

  function choose(op, t, event) {
    const via = viaOf(event);
    const change = (args, how) => write(op, t, args, how);
    if (op === 'rename') sheet = openRenameSheet(sdk, t, change);
    else if (op === 'edit') sheet = openEditSheet(sdk, t, change);
    else if (op === 'reset') reset(t, via);
    else write(op, t, {}, via);
  }

  function start(t) {
    if (canStart(t) && !readOnly()) sheet = openStartSheet(sdk, t);
  }

  function menu(anchor, t) {
    const items = menuItems(t).map(([op, label]) => ({
      label,
      danger: op === 'reset',
      run: (event) => choose(op, t, event),
    }));
    sdk.ui.menu(anchor, items, { title: rowLabel(t) });
  }

  function row(t, index) {
    const mark = (t.pinned && '★') || (t.source === 'saved' && '+') || '';
    const marked = t.pinned ? 'Pinned' : 'Saved';
    const item = h(
      'li',
      {
        class: t.stale ? 'tp-row tp-stale' : 'tp-row',
        tabindex: index === selected ? '0' : '-1',
        'data-id': t.id,
        'aria-label': rowLabel(t),
      },
      h(
        'div',
        { class: 'tp-main' },
        h(
          'div',
          { class: 'tp-name' },
          mark ? h('span', { class: 'tp-mark', title: marked, 'aria-label': marked }, mark) : null,
          h('strong', {}, rowLabel(t)),
        ),
        h(
          'div',
          { class: 'tp-meta' },
          h('span', { class: 'muted' }, supportText(t, Date.now() / 1000)),
          t.name ? h('span', { class: 'muted' }, autoLabel(t)) : null,
          extras(t).map((x) => h('span', { class: 'pill' }, x)),
          t.stale ? h('span', { class: 'pill tp-reason' }, t.stale) : null,
        ),
        t.prompt_hint ? h('p', { class: 'muted tp-hint' }, `“${t.prompt_hint}”`) : null,
      ),
      h(
        'div',
        { class: 'tp-buttons' },
        h(
          'button',
          {
            type: 'button',
            class: 'btn primary tp-start',
            disabled: !canStart(t) || readOnly(),
            title: t.stale,
            onclick: () => start(t),
          },
          'Start',
        ),
        h(
          'button',
          {
            type: 'button',
            class: 'btn icon-btn tp-more',
            'aria-label': 'More',
            'aria-haspopup': 'menu',
            disabled: readOnly(),
            onclick: (event) => menu(event.currentTarget, t),
          },
          sdk.ui.icon('more'),
        ),
      ),
    );
    item.addEventListener('focus', () => {
      selected = index;
    });
    item.addEventListener('keydown', (event) => {
      if (event.target !== item) return;
      if (event.key === 'Enter') {
        event.preventDefault();
        start(t);
      }
    });
    return item;
  }

  function drawGroups() {
    chips.replaceChildren(
      ...data.groups.map((g) =>
        h(
          'button',
          {
            type: 'button',
            class: 'chip',
            'aria-pressed': String(g.id === group),
            onclick: () => sdk.nav.go(routeFor(g.id)),
          },
          g.name,
        ),
      ),
    );
  }

  function empty() {
    const none = data.groups.length
      ? 'No templates yet: they appear once three agents started the same way in a group.'
      : 'There are no groups yet. Templates belong to a group.';
    const canNew = !readOnly() && sdk.points.get('core.pages', 'new');
    const query = group ? `?group=${encodeURIComponent(group)}` : '';
    const go = () => sdk.nav.go(`/app/new${query}`);
    const button = canNew
      ? h('button', { type: 'button', class: 'btn', onclick: go }, 'New agent')
      : null;
    return h('li', { class: 'placeholder tp-empty' }, h('p', {}, none), button);
  }

  function draw() {
    const active = document.activeElement;
    const focused = list.contains(active) ? active.closest('.tp-row')?.dataset.id : null;
    group = pickGroup(group, data.groups, data.templates);
    const found = shown();
    selected = Math.max(0, Math.min(selected, found.length - 1));
    drawGroups();
    const count = `${found.length} template${found.length === 1 ? '' : 's'} · from ${data.host}`;
    const cached = data.stale_listing
      ? ` · cached ${new Date(data.fetched_at).toLocaleString()}`
      : '';
    note.textContent = count + cached;
    list.replaceChildren(...(found.length ? found.map(row) : [empty()]));
    if (focused)
      rows()
        .find((r) => r.dataset.id === focused)
        ?.focus();
  }

  check.addEventListener('change', () => {
    every = check.checked;
    load();
  });

  const current = {
    /** A key that moves to a row; a digit also starts it. */
    key(name) {
      const found = rows();
      const at = found.indexOf(document.activeElement?.closest?.('.tp-row'));
      const next = pickKey(name, at < 0 ? -1 : at, found.length);
      if (next === null || next < 0) return;
      found[next].focus();
      if (/^[1-9]$/.test(name)) start(shown()[next]);
    },
    has: (name) => pickKey(name, 0, rows().length) !== null && rows().length > 0,
  };
  view.current = current;
  load();

  return {
    update({ route }) {
      const asked = groupOf(route);
      if (asked === group && data) return load();
      group = asked;
      selected = 0;
      if (data) draw();
      return load();
    },
    focus: () => rows()[0]?.focus(),
    destroy() {
      destroyed = true;
      if (view.current === current) view.current = null;
      sheet?.close();
      el.replaceChildren();
    },
  };
}
