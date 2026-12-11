# KontikiTUI

> **Part of the Kontiki suite** — Python runtime, registry, terminal UI, and
> fleet monitoring for distributed services.
>
> Full suite overview → https://kontiki-org.github.io/
>
> Ops demo → [kontiki-monitor Quickstart](https://github.com/kontiki-org/kontiki-monitor#quickstart--demo-app--telegram).


## Overview

**KontikiTUI** is a terminal UI for a [Kontiki](https://github.com/kontiki-org/kontiki)
fleet: one SSH entry point for registry census, open ops alerts, AI analysis
reports, flow trees, events, exceptions, logs, and silences.

It is built with [Textual](https://textual.textualize.io/). A session **Group**
Select slices every monitoring tab the same way (`all` plus groups discovered
in the registry).

---

## Tabs

Every monitoring tab uses the same session **Group** Select (`all` plus
groups from the live registry). Changing it in one tab updates all tabs.
Instance ids are the Kontiki 12-hex short id. `r` refreshes the active tab.

- **Services**: live instances (status, heartbeat, host/pid, versions).
  Row → public config JSON. `m` / `M` mute via kontiki-monitor (confirmed).

  ![Services tab](assets/services.png)


- **Flows**: AMQP chains by `flow_id` (list + message tree). Exceptions nest
  under the hop that failed. Context records (Kontiki 2.0) are annotations
  on the tree, not hops. `e` exports the tree and matching log lines
  (`[flow=…]`, including traceback). Requires Kontiki ≥2.0.0.

  ![Flows tab](assets/flows.png)

- **Events**: publishes and RPC calls in time order. Hides
  `registry.context.recorded` (Flow annotations, Kontiki 2.0).

  ![Events tab](assets/events.png)

- **Logs**: current instance log files under `logs.directory`. Records are
  merged by timestamp. The line count next to the group Select starts at
  `logs.max-lines` (default 2000). Pattern waits
  `logs.search-debounce-ms` (default 300) after the last keystroke.
  Group Select applies. `c` deletes instance log files older than
  `logs.prune-after-days` (default 7), after confirmation. Files of
  instances still in the registry stay.

  ![Logs tab](assets/logs.png)

- **Alerts**: open alerts from `kontiki-monitor` and `kontiki-host`.
  Row → alert JSON. `e` exports Markdown.

  ![Alerts tab](assets/incidents.png)

- **AI Analysis** *(beta)*: journal from `kontiki-monitor`
  (`list_reports`, `get_report`). Needs `app.observer.analysis` on the
  monitor and a live `kontiki-ai` peer; otherwise the pane shows
  `Analysis is disabled.` The tab sits before Exceptions. **Analyze**
  starts a manual reading; `m` refines, `d` deletes, `e` exports.

  ![AIAnalysis tab](assets/ai_analysis.png)

- **Exceptions**: registry exception index. Tracebacks stay in Logs.
  `e` exports Markdown.

  ![Exceptions tab](assets/exceptions.png)

- **Entrypoints**: catalogue a service exposes (events, RPC, HTTP, tasks).
  **Send** calls an RPC or publishes an event (confirmed). HTTP and tasks
  stay disabled. The caller name is the OS login.

  ![Entrypoints tab](assets/entrypoints.png)

- **Replay**: retained competing messages, oldest first. `p` replays the
  oldest of the selected pile, `d` drops it (both confirmed). Requires
  Kontiki ≥2.2.0.

  ![Replay Tab](assets/replay.png)

- **Silences**: monitor mutes, including names no longer registered.
  `s` clears the selected row. Mute is set from Services.

  ![Silences tab](assets/silences.png)

- **Settings**: `~/.config/kontiki_tui.yaml` (reload on save).
  Markdown exports go to `export.directory` (`e` then `y`).

  ![Settings tab](assets/settings.png)

---

## Requirements

- Kontiki 2.6.0
- LavinMQ (AMQP 0-9-1), for example 2.11

## Quickstart

### Install from PyPI

```bash
pip install kontiki-tui
kontiki-tui
```

([package on PyPI](https://pypi.org/project/kontiki-tui/))

### Install from source (Poetry)

```bash
make install
make run
```

### Test stack (LavinMQ + GHCR registry, monitor, Boomerang + example services)

Pulls `kontiki-registry:2.8.0`, `kontiki-monitor:4.0.0`,
`boomerang-subscription:1.1.0`, `boomerang-alert-engine:1.0.0`, and
`boomerang-email-notifier:1.1.0`. Monitor config is
`examples/config/kontiki_monitor.yaml` (`app.monitor`). This stack does
not enable `app.observer.analysis` or run `kontiki-ai`.

In one terminal:

```bash
make stack-up
```

In another terminal:

```bash
make run
```

Launch examples to view events and exceptions
```
make run-rpc-example
make run-simple-event-example
```

To stop:

```bash
make stack-down
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
