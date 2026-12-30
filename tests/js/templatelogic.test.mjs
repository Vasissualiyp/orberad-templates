// The pure texts and request bodies of the page.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as T from '../../src/orberad_templates/static/templatelogic.js';

const tpl = {
  id: 't-1a2b3c4d',
  group: 'g1',
  kind: 'opencode',
  model: 'flash',
  host: 'box1',
  cwd: '~/src/x',
  label: 'opencode · flash · box1 · src/x',
  name: null,
  source: 'auto',
  worktree: 'none',
  tmux: 'new',
  project: null,
  prompt: '',
  alt_models: [],
  hidden: false,
  stale: null,
  support: { agents: 12, days: 6, last_used: 1764940000 },
};

test('the address holds the group', () => {
  assert.equal(T.groupOf({ rest: '' }), '');
  assert.equal(T.groupOf({ rest: 'g-docs' }), 'g-docs');
  assert.equal(T.routeFor('g-docs'), '/app/x/templates/g-docs');
  assert.equal(T.routeFor(''), '/app/x/templates');
  const groups = [{ id: 'a' }, { id: 'b' }];
  assert.equal(T.pickGroup('b', groups, []), 'b');
  assert.equal(T.pickGroup('', groups, [{ group: 'b' }]), 'b');
  assert.equal(T.pickGroup('gone', groups, []), 'a');
  assert.equal(T.pickGroup('', [], []), '');
});
test("startBody leaves out what is the template's own", () => {
  assert.deepEqual(T.startBody(tpl, {}), {});
  assert.deepEqual(T.startBody(tpl, { model: 'flash', prompt: '  ' }), {});
  assert.deepEqual(T.startBody(tpl, { model: ' pro ', prompt: 'go' }), {
    model: 'pro',
    prompt: 'go',
  });
});
test('supportText', () => {
  assert.match(T.supportText(tpl, 1764947200), /12 agents, last 2 h ago/);
  assert.equal(
    T.supportText({ support: { agents: 1, last_used: 100 } }, 160),
    '1 agent, last 1 min ago',
  );
  assert.equal(T.supportText({ support: { agents: 3, last_used: 0 } }, 3 * 86400), '3 agents');
  assert.equal(
    T.supportText({ support: { agents: 3, last_used: 1000 } }, 1000 + 3 * 86400),
    '3 agents, last 3 d ago',
  );
  assert.equal(T.supportText({ source: 'saved', support: { agents: 0 } }, 1), 'saved');
  assert.equal(T.supportText({ source: 'pinned', support: {} }, 1), 'no history yet');
});
test('extras and the label', () => {
  assert.deepEqual(T.extras(tpl), []);
  const full = {
    ...tpl,
    worktree: 'new',
    tmux: 's1',
    project: { name: 'P' },
    alt_models: ['a', 'b'],
    hidden: true,
  };
  assert.deepEqual(T.extras(full), ['worktree', 'tmux s1', 'project P', 'alt a,b', 'hidden']);
  assert.equal(T.rowLabel(tpl), tpl.label);
  assert.equal(T.rowLabel({ ...tpl, name: 'Mine' }), 'Mine');
  const named = { ...tpl, name: 'Mine', label: 'Mine', place: 'src/x' };
  assert.equal(T.autoLabel(named), 'opencode · flash · box1 · src/x');
  assert.equal(T.canStart(tpl), true);
  assert.equal(T.canStart({ ...tpl, stale: 'offline' }), false);
});
test('menuItems offers reset only where something was decided', () => {
  const ops = (t) => T.menuItems(t).map((x) => x[0]);
  assert.deepEqual(ops(tpl), ['pin', 'rename', 'edit', 'hide']);
  assert.deepEqual(ops({ ...tpl, pinned: true, source: 'pinned' }), [
    'unpin',
    'rename',
    'edit',
    'hide',
    'reset',
  ]);
  assert.deepEqual(ops({ ...tpl, hidden: true, name: 'x' }), [
    'pin',
    'rename',
    'edit',
    'unhide',
    'reset',
  ]);
});
test('pickKey: arrows, j and k, numbers, bounds', () => {
  assert.equal(T.pickKey('ArrowDown', 0, 3), 1);
  assert.equal(T.pickKey('j', 2, 3), 2);
  assert.equal(T.pickKey('k', 0, 3), 0);
  assert.equal(T.pickKey('j', -1, 3), 0);
  assert.equal(T.pickKey('2', 0, 3), 1);
  assert.equal(T.pickKey('4', 0, 3), null);
  assert.equal(T.pickKey('9', 0, 12), 8);
  assert.equal(T.pickKey('x', 0, 3), null);
  assert.equal(T.pickKey('End', 0, 3), 2);
});
