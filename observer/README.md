# kontiki-observer

An experiment in AI observation of a distributed
[Kontiki](https://github.com/kontiki-org/kontiki) system.

It opens a session to [kontiki-ai](https://github.com/kontiki-org/kontiki-ai),
gives the model a bounded view of the Registry, the service logs, and the
journal, then stores the prompt and the synthesis. One replica, one SQLite
file. It does not call the model itself, or replay or drop messages.

```text
┌──────────────┐  cron | analyze              ┌──────────────────┐
│  site / TUI  │ ────────────────────────────►│ kontiki-observer │◄──┐
└──────────────┘                              └────────┬─────────┘   │
                                                       │             │ tools (census, …)
                                  open_session(peer=ai)│             │ ai.run.completed
                                  ai.run.requested     │             │ ai.run.failed
                                                       ▼             │
                                              ┌────────────────┐     │
                                              │  kontiki-ai    │─────┘
                                              │                │──► LLM
                                              └────────────────┘
```

Service name: `kontiki-observer`. Framework options (`kontiki.*`) are documented
with Kontiki. Map peer `ai` to `kontiki-ai` in site config. Restart after a YAML
change. An invalid config fails at startup.

KontikiTUI shows **AI Reports** when a live instance exposes `list_reports`
and `get_report`.

| Image | Kontiki |
|--------|---------|
| `ghcr.io/kontiki-org/kontiki-observer:0.6.0` | `==2.7.0` |

Sources live in the `observer/` directory of the
[kontiki-tui](https://github.com/kontiki-org/kontiki-tui) repository.
A release tag is `observer-<version>`.

## Readings

Two origins share the journal.

**`auto`** — cron task. Whole mesh (`system`), no window. Period from the
previous ready auto run to now. The first run sets `since` to the oldest
Registry event. An empty tracker leaves `since` empty. The mission is the
prompt file, reread each run. Only one auto pending at a time.

**`manual`** — RPC `analyze`. Returns `{id}` immediately. Scope is `system`, a
group, or a service. Window is `1h`, `6h`, `24h`, or `7d`. `instructions`
are the mission for that run. May run while an auto is pending.

```python
await self.messenger.call(
    "kontiki-observer",
    "analyze",
    {
        "scope": {"kind": "group", "name": "earth"},
        "window": "24h",
        "instructions": "Le délai a-t-il doublé ?",
    },
)
```

The observer opens `open_session(peer="ai")`, publishes `ai.run.requested` with
`ai.profile`, the preamble file then the mission, `response_schema`, and `input`.
The mission is the prompt file for `auto`, and `instructions` for `analyze`. The
text sent to the model is the preamble, a blank line, then the mission. `ref` is
the run id. The input is the frame of the run: origin, scope, window when there
is one, `since`, and `until`. Previous reports are not in it. The model opens
them with `list_reports` and `get_report` when the prompt asks. Terminals arrive
on `@on_event(..., in_session=True)`. If either process dies mid-run, the session
is gone; the run stays `pending` until `run_timeout_seconds`, then `failed`
(`EXPIRED`). That scan also runs at startup, so a stuck auto does not block the
next cron.

### Journal RPCs

| RPC | Role |
|-----|------|
| `list_reports` | Journal index, newest first. |
| `get_report` | One report: prompt, synthesis, or the failure. |

### Tool RPCs

Allowlisted on the kontiki-ai profile used for these runs. Registry reads
call ServiceRegistry, then clip to the scope and the period. Entrypoint
catalogues and failed message bodies are not returned. Replay/drop failed
messages are not tools.
`log` and `logs` read `app.logs.directory` instead.

| RPC | Role |
|-----|------|
| `census` | Instances: service, group, status, versions. |
| `exceptions` | Filtered exception index. |
| `flows` | Bounded flow summaries. |
| `flow` | Hop tree for one flow. Argument: `_id`. |
| `log` | Log lines of one flow. Argument: `_id`. |
| `logs` | Log lines of a scope over `[since, until)`. |
| `failed_queues` | Competing failed-queue counts. |

`list_reports` and `get_report` are on the same allowlist.

`flow` and `log` take `_id`. `Messenger.call` reserves the keyword `flow_id`
for the tracing header.

`census`, `exceptions`, `flows`, `flow`, and `failed_queues` include
`retained_from` and `covered`. `covered` false means a data gap (empty tracker
or retention hole). `log` and `logs` do not: they read files. An instance file
is `{service}-{id}.log`, `id` the instance id without dashes, first 12
characters, plus numeric backups `{stem}.log.N` (highest N first). A flow read
opens instances that have a hop on that flow, and keeps lines
containing `[flow=<id>]` with their continuation. A period read opens instances
in scope and keeps records inside `[since, until)`. Both return the last
`app.logs.max_lines` lines and `truncated` when the cap drops some.

## Report

The model returns `synthesis`. A non-empty string makes the run `ready`. A
missing field, or an empty string, is `failed` (`UNUSABLE_RESULT`).
`ai.run.failed` stores the code and message and leaves the synthesis empty.

The journal row keeps the mission read at launch: the prompt file for `auto`,
the `instructions` argument for `analyze`. The preamble stays site
configuration. `list_reports` is the index. `get_report` adds `prompt`,
`synthesis`, `code`, and `message`.

## `app`

| Key | Description |
|-----|-------------|
| `app.sqlite_path` | Journal SQLite file. |
| `app.cron` | Cron expression for auto readings. |
| `app.ai.profile` | kontiki-ai profile name for these runs. |
| `app.ai.preamble` | Path to the preamble file, reread each run and placed before the mission. Reference: `prompts/preamble.md`, `prompts/preamble_fr.md`. |
| `app.ai.prompt` | Path to the auto mission file (reread each run). Reference: `prompts/reading.md`, `prompts/reading_fr.md`. |
| `app.run_timeout_seconds` | Pending → `EXPIRED` after this many seconds. Keep above the profile `max_run_seconds`. |
| `app.recover_interval_seconds` | How often to scan for expired pending runs. |
| `app.logs.directory` | Directory of instance log files. Required. |
| `app.logs.max_lines` | Maximum lines returned by `log` and `logs`. |

```yaml
app:
  sqlite_path: /var/lib/kontiki-observer/observer.sqlite
  cron: "0 7 * * *"
  ai:
    profile: ops
    preamble: /etc/kontiki-observer/prompts/preamble.md
    prompt: /etc/kontiki-observer/prompts/reading.md
  run_timeout_seconds: 900
  recover_interval_seconds: 60
  logs:
    directory: /var/log/kontiki
    max_lines: 200
```

Broker URL and peers (`ai: kontiki-ai`) come from site `--config` files, not
from the image.

## Install

```bash
pip install kontiki-observer
```

The package version is the image tag. After install the command is
`kontiki-observer`.

## Run

The image does not choose the broker URL. Pass it with `--config`.

```bash
docker run --rm \
  -v "$PWD/config:/config:ro" \
  -v "$PWD/prompts:/etc/kontiki-observer/prompts:ro" \
  -v observer-data:/var/lib/kontiki-observer \
  -v /var/log/kontiki:/var/log/kontiki:ro \
  ghcr.io/kontiki-org/kontiki-observer:0.6.0 \
  --config /config/kontiki-observer.yaml
```

From a checkout:

```bash
poetry run kontiki-observer --config config/kontiki-observer.yaml
```

License: Apache-2.0.
