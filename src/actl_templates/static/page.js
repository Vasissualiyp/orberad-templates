// What the plugin adds to the app: the Templates page, its keys and "Save as template".

import { ROUTE } from './templatelogic.js';

const keyCommand = (id, label, keys) => ({
  id: `templates.${id}`,
  label,
  keys,
  scope: 'page:templates',
  group: 'Templates',
  when: (ctx) => {
    const name = ctx.event?.key ?? keys[0];
    return pages.view?.current?.has(name) ?? false;
  },
  run: (ctx) => pages.view?.current?.key(ctx.event?.key ?? keys[0]),
});

const pages = { view: null }; // templates.js, once the page was opened

async function load() {
  const module = await import('./templates.js');
  pages.view = module.view;
  return module.createTemplatesPage;
}

async function save(card, sdk, ctx) {
  const body = { ref: card.ref, via: ctx?.via ?? 'click' };
  if (card.group_id) body.group = card.group_id;
  try {
    await sdk.api.post('/api/x/templates/save', body);
    sdk.ui.toast('Saved as template');
  } catch (error) {
    sdk.ui.toast(error?.message || 'It was not saved', { tone: 'error' });
  }
}

export function register(sdk) {
  // the stylesheet of the bundle is applied by the server's page itself
  sdk.points.contribute('core.pages', {
    id: 'templates',
    title: 'Templates',
    icon: 'copy',
    route: ROUTE,
    section: 'more',
    order: 61,
    gate: (session) => Boolean(session) && session.role === 'owner',
    load,
  });
  sdk.points.contribute('core.commands', keyCommand('down', 'Next template', ['j']));
  sdk.points.contribute('core.commands', keyCommand('up', 'Previous template', ['k']));
  sdk.points.contribute(
    'core.commands',
    keyCommand('pick', 'Start the nth template', ['1', '2', '3', '4', '5', '6', '7', '8', '9']),
  );
  sdk.points.contribute('core.agent_actions', {
    id: 'templates.save',
    label: 'Save as template',
    group: 'manage',
    surfaces: ['menu'],
    applies: (card, ctx) => ctx?.role !== 'viewer' && !card.parent && card.kind !== 'tmux',
    run: save,
  });
}
