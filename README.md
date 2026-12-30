# orberad-templates

<img src="docs/orberad.svg" align="right" width="72" alt="The logo of Orberad">

Start agents from templates mined from what you started before. A plugin of
[Orberad](https://github.com/Vasissualiyp/orberad).

![The Templates page: three ways you often start an agent, each with a Start button](docs/screenshots/desktop.png)

The third template in this picture names a machine that is not set up, so its Start button is off.

## What it does

A template is a way to start an agent that you used again and again in a project group: machine, directory,
harness, model, whether it ran in a fresh worktree, tmux session, project, and a hint of the usual first
prompt. You can pin, hide, rename, edit and save templates, and start an agent from one in a click or one
command. [How they are mined](docs/mining.md).

![On a phone: the sheet that starts an agent from a template](docs/screenshots/phone.png)

## What you need

- Orberad, interface 1.12 or newer (below 2). No other plugin, program or Python package.
- Some history: a template appears once about three agents were started the same way in a group.

## Install

1. Install [Orberad](https://github.com/Vasissualiyp/orberad) and check it with `orberad doctor`.
2. Add the plugin. It shows what it declares and asks before it installs:

   ```
   orberad plugin add https://github.com/Vasissualiyp/orberad-templates
   ```

3. If the web server runs, `orberad web restart`.
4. See that it works: `orberad templates` lists them (or says that there are none yet), and the web has a _Templates_
   page.

**From a checkout** instead of step 2:

```toml
[plugins]
paths = ["~/src/orberad-templates"]
```

**Update, switch off, remove** (restart the web server after each):

```
orberad plugin update templates
orberad plugin disable templates     # back on: orberad plugin enable templates
orberad plugin remove templates      # --purge also deletes its state and settings
```

Install it on the hub (`[fleet] hub`), and on every other machine whose command line or agents should list
templates.

## Use it

### The page

_Templates_ (on a phone under **More**) shows one group's templates with a Start button and a menu. Starting
opens a sheet with the model, the prompt and a preview of what would happen. Keys: `j`/`k` move, `Enter` opens
the sheet of the row, `1`-`9` the sheet of the nth. Every agent's menu has **Save as template**.

The plugin also offers a group's templates to core's New agent form as start chips ("Common in this group"); a
chip only fills the form.

### Commands

```
orberad templates [ls] [--group G] [--all]
orberad templates pin|unpin|hide|unhide|reset ID
orberad templates rename ID (NAME | --clear)
orberad templates edit ID [--prompt TEXT | --prompt-file FILE | --no-prompt] [--model M | --no-model]
orberad templates order --group G ID...
orberad templates save REF [--group G] [--name NAME]
orberad templates start ID [--prompt TEXT] [--model M] [--host H] [--dry-run]
orberad templates refresh
```

An id may be shortened to a unique prefix. Agents may list and start templates, not change them.
Agents also get two MCP tools, `templates_list` and `templates_start`. A start by an agent obeys
core's start rules and limits, `[mcp] starts_per_day` included for the tool. The hub gives
prompts to people only, so on a machine that is not the hub an agent's start of a template with
a saved prompt is refused unless the agent gives a prompt of its own.

## Settings

| Name                | Default                                 | Meaning                              |
| ------------------- | --------------------------------------- | ------------------------------------ |
| `automated_origins` | `["runner", "supervisor", "schedules"]` | agents from these origins count half |

```toml
[plugins.templates]
automated_origins = ["runner", "supervisor", "schedules"]
```

It is a list of names, so it can also be set on the web's Settings page. The plugin has no setting that names a
program, file, directory or address.

## Privacy and security

- The ledger keeps a redacted first line (at most 100 characters) of each agent's first prompt for
  365 days, and listings show it as a hint. Redaction is pattern based and best effort. To clear the
  ledger, stop the web server and delete `<state>/plugins/templates/ledger.json`. Agents whose
  records still exist are read again on the next pass.
- Hints and edited prompts are shown to you only: agents and viewers get listings without them,
  and the MCP tools never return them. An agent that starts a template on the hub sends its prompt
  to the new agent without being shown it. A machine that is not the hub keeps the listings you
  asked for, hints and prompts included, in its `hub-cache.json` for up to 24 hours.
- Only a person changes templates. Journal events name the operation and ids, never a prompt, name
  or path.
- A start request can change the prompt, model and machine, never the directory.

## Limits and what is not verified

- Mining was tested on made-up history only.
- The pictures are from a browser at desktop and phone size, over made-up data; no real phone was used.

## For other plugins

- Start source `templates` in `core.start_sources` ("Common in this group"). `options(ctx)` takes
  `{"group": id}` and returns `{"id", "label", "detail", "disabled", "fill": {"kind", "host", "cwd",
"model", "worktree", "tmux_session", "group", "join_project", "prompt"}}` items.
- Record ref namespace `templates`: an agent started from a template has
  `refs["templates"]` set to the template id.

## Development

Python 3.11 or newer and a checkout of orberad. The plugin itself is not installed: the tests
load it from this directory.

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e "../orberad[dev]"   # pytest, Playwright, ruff
playwright install chromium                    # for the browser tests

python -m pytest -q -m "not e2e"
python -m pytest -q -m e2e tests/e2e   # needs Playwright; ORBERAD_SHOTS=DIR keeps the pictures
node --test tests/js/*.test.mjs
ruff format --check src tests && ruff check src tests
```

## Licence

AGPL-3.0-or-later. See [LICENSE](LICENSE).
