# actl-templates

Start agents from templates mined from what you started before. A plugin of
[agentctl-core](https://github.com/Vasissualiyp/agentctl-core).

![The Templates page: three ways you often start an agent, each with a Start button](docs/screenshots/desktop.png)

The third template in this picture names a machine that is not set up, so its Start button is off.

## What it does

A template is a way to start an agent that you used again and again in a project group: machine, directory,
harness, model, whether it ran in a fresh worktree, tmux session, project, and a hint of the usual first
prompt. You can pin, hide, rename, edit and save templates, and start an agent from one in a click or one
command. [How they are mined](docs/mining.md).

![On a phone: the sheet that starts an agent from a template](docs/screenshots/phone.png)

## What you need

- agentctl-core, interface 1.12 or newer (below 2). No other plugin, program or Python package.
- Some history: a template appears once about three agents were started the same way in a group.

## Install

1. Install [agentctl-core](https://github.com/Vasissualiyp/agentctl-core) and check it with `actl doctor`.
2. Add the plugin. It shows what it declares and asks before it installs:

   ```
   actl plugin add https://github.com/Vasissualiyp/actl-templates
   ```

3. If the web server runs, `actl web restart`.
4. See that it works: `actl templates` lists them (or says that there are none yet), and the web has a *Templates*
   page.

**From a checkout** instead of step 2:

```toml
[plugins]
paths = ["~/src/actl-templates"]
```

**Update, switch off, remove** (restart the web server after each):

```
actl plugin update templates
actl plugin disable templates     # back on: actl plugin enable templates
actl plugin remove templates      # --purge also deletes its state and settings
```

Install it on the hub (`[fleet] hub`), and on every other machine whose command line or agents should list
templates.

## Use it

### The page

*Templates* (on a phone under **More**) shows one group's templates with a Start button and a menu. Starting
opens a sheet with the model, the prompt and a preview of what would happen. Keys: `j`/`k` move, `Enter` opens
the sheet of the row, `1`-`9` the sheet of the nth. Every agent's menu has **Save as template**.

The plugin also offers a group's templates to core's New agent form as start chips ("Common in this group"); a
chip only fills the form.

### Commands

```
actl templates [ls] [--group G] [--all]
actl templates pin|unpin|hide|unhide|reset ID
actl templates rename ID (NAME | --clear)
actl templates edit ID [--prompt TEXT | --prompt-file FILE | --no-prompt] [--model M | --no-model]
actl templates order --group G ID...
actl templates save REF [--group G] [--name NAME]
actl templates start ID [--prompt TEXT] [--model M] [--host H] [--dry-run]
actl templates refresh
```

An id may be shortened to a unique prefix. Agents may list and start templates, not change them.
Agents also get two MCP tools, `templates_list` and `templates_start`. A start by an agent obeys
core's start rules and limits, `[mcp] starts_per_day` included for the tool. The hub gives
prompts to people only, so on a machine that is not the hub an agent's start of a template with
a saved prompt is refused unless the agent gives a prompt of its own.

## Settings

| Name | Default | Meaning |
|---|---|---|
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

Python 3.11 or newer and a checkout of agentctl-core. The plugin itself is not installed: the tests
load it from this directory.

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e "../agentctl-core[dev]"   # pytest, Playwright, ruff
playwright install chromium                    # for the browser tests

python -m pytest -q -m "not e2e"
python -m pytest -q -m e2e tests/e2e   # needs Playwright; ACTL_SHOTS=DIR keeps the pictures
node --test tests/js/*.test.mjs
ruff format --check src tests && ruff check src tests
```

## Licence

AGPL-3.0-or-later. See [LICENSE](LICENSE).
