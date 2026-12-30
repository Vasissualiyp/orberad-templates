// The sheets: starting from a template, renaming it and editing its prompt and model. Text of a
// template goes into the page as text only.

import { canStart, rowLabel, startBody } from './templatelogic.js';

const PREVIEW_MS = 400;
let ids = 0;

/** An element; strings become text nodes. */
export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs ?? {})) {
    if (name.startsWith('on')) el.addEventListener(name.slice(2), value);
    else if (value !== false && value !== null && value !== undefined) {
      el.setAttribute(name, value === true ? '' : String(value));
    }
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

/** How a press or a submit was made, as the server wants it said. */
export const viaOf = (event) => (event?.type === 'keydown' ? 'key' : 'click');

export const errorText = (error) => {
  if (error?.status === 429) {
    const wait = error.retryAfter ? `: try again in ${error.retryAfter} s` : '';
    return `Too many requests${wait}`;
  }
  return error?.message || 'It did not work';
};

/** A labelled field; `control` gets an id for its label. */
function field(label, control) {
  ids += 1;
  control.id = `tp-field-${ids}`;
  return h('div', { class: 'tp-field' }, h('label', { for: control.id }, label), control);
}

function modelInput(sdk, t, value) {
  const list = h('datalist', { id: `tp-models-${(ids += 1)}` });
  const input = h('input', {
    type: 'text',
    list: list.id,
    autocomplete: 'off',
    spellcheck: 'false',
    placeholder: 'default model',
  });
  input.value = value ?? '';
  sdk.api.get('/api/models', { kind: t.kind, host: t.host }).then(
    (answer) => {
      const found = answer.models ?? [];
      list.replaceChildren(...found.map((m) => h('option', { value: m.id }, m.label ?? m.id)));
    },
    () => {}, // no list: any model can still be typed
  );
  return { input, list };
}

function facts(t) {
  const rows = [
    ['Machine', t.host],
    ['Directory', t.cwd],
    ['Harness', t.kind],
    ['Worktree', t.worktree === 'new' ? 'a new one' : 'no'],
    ['tmux', t.tmux === 'new' ? 'a new session' : t.tmux],
    ['Project', t.project ? t.project.name : 'none'],
  ];
  return h(
    'dl',
    { class: 'tp-facts' },
    rows.map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]),
  );
}

/** The chips that fill a field: the other models, and the usual first line of a prompt. */
function suggestions(t, model, prompt, changed) {
  const chip = (label, run, more) =>
    h('button', { type: 'button', class: 'chip', onclick: run, ...more }, label);
  const models = (t.alt_models ?? []).map((m) =>
    chip(m, () => {
      model.value = m;
      changed();
    }),
  );
  const use = () => {
    prompt.value = t.prompt_hint;
    prompt.focus();
  };
  const hint = t.prompt_hint && !t.prompt;
  const more = { class: 'chip tp-hint-chip', title: t.prompt_hint };
  return {
    models: models.length ? h('div', { class: 'tp-chips' }, models) : null,
    hint: hint ? h('div', { class: 'tp-chips' }, chip(`Use: ${t.prompt_hint}`, use, more)) : null,
  };
}

/** The sheet that starts one template. @returns the sheet of sdk.ui */
export function openStartSheet(sdk, t) {
  let turn = 0;
  let timer = null;
  let sending = false;
  let blocked = null;
  const note = h('div', { class: 'tp-note', role: 'status' });
  const model = modelInput(sdk, t, t.model);
  const prompt = h('textarea', {
    rows: '4',
    maxlength: '20000',
    placeholder: 'Nothing is sent when empty',
  });
  prompt.value = t.prompt ?? '';
  const start = h('button', { type: 'submit', class: 'btn primary lg' }, 'Start');
  const cancel = h('button', { type: 'button', class: 'btn lg' }, 'Cancel');
  const offLine = Boolean(sdk.state.get().session?.read_only);

  const show = (answer) => {
    blocked = answer.blocked;
    start.disabled = Boolean(blocked) || offLine || sending;
    note.replaceChildren(
      ...[blocked && h('p', { class: 'tp-blocked' }, `Cannot start: ${blocked}`)].filter(Boolean),
      ...(answer.warnings ?? []).map((w) => h('p', { class: 'muted' }, w)),
    );
  };

  async function preview() {
    const mine = (turn += 1);
    const body = { ...startBody(t, { model: model.input.value }), via: 'click' };
    try {
      const answer = await sdk.api.post(`/api/x/templates/preview/${t.id}`, body);
      if (mine === turn) show(answer);
    } catch (error) {
      if (mine === turn) note.replaceChildren(h('p', { class: 'muted' }, errorText(error)));
    }
  }

  const later = () => {
    clearTimeout(timer);
    timer = setTimeout(preview, PREVIEW_MS);
  };
  model.input.addEventListener('input', later);

  const chips = suggestions(t, model.input, prompt, later);

  async function run(via) {
    if (sending || start.disabled) return;
    sending = true;
    start.disabled = true;
    try {
      const body = { ...startBody(t, { model: model.input.value, prompt: prompt.value }), via };
      const answer = await sdk.api.post(`/api/x/templates/start/${t.id}`, body);
      sheet.close();
      const failed = answer.join_error?.text;
      const name = answer.agent.name || rowLabel(t);
      sdk.ui.toast(failed ? `Started ${name}, but: ${failed}` : `Started ${name}`, {
        tone: failed ? 'warn' : 'info',
        action: { label: 'Open', run: () => sdk.nav.go(sdk.nav.agent(answer.agent.ref)) },
      });
    } catch (error) {
      sdk.ui.toast(errorText(error), { tone: 'error' });
      sending = false;
      start.disabled = Boolean(blocked) || offLine;
    }
  }

  const form = h(
    'form',
    { class: 'tp-sheet' },
    facts(t),
    field('Model', model.input),
    model.list,
    chips.models,
    field('First prompt', prompt),
    chips.hint,
    note,
    h('div', { class: 'tp-actions' }, cancel, start),
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    run('click');
  });
  prompt.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      run('key');
    }
  });
  const sheet = sdk.ui.sheet(`Start ${rowLabel(t)}`, form, {
    onClose: () => {
      clearTimeout(timer);
      turn += 1;
    },
  });
  cancel.addEventListener('click', sheet.close);
  start.disabled = !canStart(t) || offLine;
  // the sheet focuses its first field: Enter is to start, and a phone is not to open its keyboard
  (start.disabled ? cancel : start).focus();
  if (t.stale) show({ blocked: t.stale });
  else preview();
  return sheet;
}

/** A form of a few fields in a sheet; `save(via)` answers whether the sheet may close. */
function formSheet(sdk, title, fields, label, save) {
  const ok = h('button', { type: 'submit', class: 'btn primary lg' }, label);
  const cancel = h('button', { type: 'button', class: 'btn lg' }, 'Cancel');
  const form = h(
    'form',
    { class: 'tp-sheet' },
    fields,
    h('div', { class: 'tp-actions' }, cancel, ok),
  );
  const sheet = sdk.ui.sheet(title, form);
  cancel.addEventListener('click', sheet.close);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    ok.disabled = true;
    if (await save('click')) sheet.close();
    else ok.disabled = false;
  });
  return sheet;
}

/** `change(args, via)` writes and answers whether it was done. */
export function openRenameSheet(sdk, t, change) {
  const name = h('input', {
    type: 'text',
    maxlength: '60',
    autocomplete: 'off',
    'data-autofocus': '',
    placeholder: t.label,
  });
  name.value = t.name ?? '';
  const fields = [field('Name (empty: the automatic one)', name)];
  return formSheet(sdk, 'Rename template', fields, 'Rename', (via) =>
    change({ name: name.value.trim() || null }, via),
  );
}

export function openEditSheet(sdk, t, change) {
  const prompt = h('textarea', { rows: '6', maxlength: '4000', 'data-autofocus': '' });
  prompt.value = t.prompt ?? '';
  const model = modelInput(sdk, t, t.model);
  const fields = [field('First prompt', prompt), field('Model', model.input), model.list];
  return formSheet(sdk, 'Edit prompt and model', fields, 'Save', (via) => {
    const args = {};
    // only what was changed, so that the automatic model stays automatic
    if (prompt.value !== (t.prompt ?? '')) args.prompt = prompt.value || null;
    if (model.input.value.trim() !== (t.model ?? '')) args.model = model.input.value.trim() || null;
    return Object.keys(args).length ? change(args, via) : true;
  });
}
