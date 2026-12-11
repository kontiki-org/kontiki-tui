# Changelog

## [Unreleased]

## [2.4.1] 2026-12-11

- Alerts open-disk source is `kontiki-host` (replaces `host-check-service`).

## [2.4.0] 2026-12-10

- AI Analysis tab (before Exceptions): journal from `kontiki-monitor`
  (`list_reports`, `get_report`). **Analyze** starts a manual reading;
  `m` refines a ready report; `d` deletes a finished report after
  confirmation; `e` exports Markdown. Without `app.observer.analysis`,
  the pane shows `Analysis is disabled.`
- Flows hop context tooltip: long values are one line and truncated;
  the tooltip is not rebuilt on every mouse move over the same row.
- Example stack: `kontiki-registry:2.8.0`, `kontiki-monitor:4.0.0`,
  `boomerang-subscription:1.1.0`, `boomerang-email-notifier:1.1.0`
  (`boomerang-alert-engine` stays `1.0.0`). Monitor config uses
  `app.monitor`. Monitor starts after the alert path with a longer
  registration delay.

## [2.3.3] 2026-12-05

- Logs Pattern search waits `logs.search-debounce-ms` (default 300) after the
  last keystroke before reloading.

## [2.3.2] 2026-12-04

- Logs tab reads instance logs in Python and merges records by timestamp.
  The line count next to the group Select starts from `logs.max-lines`.
- Entrypoints Description and Errors columns are centered.

## [2.3.1] 2026-12-02

- Logs tab focuses the log view when opened, so `c` and `r` stay in the footer.
- `c` leaves files the current user cannot write.
- Example stack services that write `./logs` run as the host uid and gid
  (`make stack-up`).

## [2.3.0] 2026-12-02

- Logs tab `c` deletes instance log files older than `logs.prune-after-days`
  (default 7), after confirmation. Files of instances still in the registry
  stay.

## [2.2.0] 2026-12-02

- Logs tab counts and slices the files opened for the current group.
  A view shorter than `max-lines` is shown in full.
- Example stack configs live in `examples/config`.
- Entrypoints calls a live RPC or publishes an event from the catalogue,
  with a JSON body and extra headers. HTTP and task rows stay listed;
  Send, Request, Headers and Result are disabled on HTTP and task rows.
  An event leaves Result disabled. A publish says so on the banner, with
  the flow id, until Escape. The caller name is the OS login
  (`kontiki-standalone-<user>`), so the hop stays in Events and Flows.
- Replay lists retained competing messages, oldest first. `p` replays
  the oldest of the selected pile, `d` drops it.
- Tab order: Services, Flows, Events, Logs, Alerts, Exceptions,
  Entrypoints, Replay, Silences, Settings.
- Require Kontiki `>=2.6.0`. Example stack registry image is
  `ghcr.io/kontiki-org/kontiki-registry:2.6.0`.

## [2.1.3] 2026-11-30

- Entrypoints HTTP rows show the path in Name and the method in Mode.
- Group Select is 24 columns wide. A 9-character group name stays fully visible.
- Example stack broker is LavinMQ 2.11 (`cloudamqp/lavinmq:2.11.1`).
  AMQP on port 5672, management UI on 15672 (`guest` / `guest`).

## [2.1.2] 2026-10-24

- Events and Exceptions Time column shows centiseconds (`HH:MM:SS.ff`).
  A UTC date prefixes the clock when the instant is not today.
- Services Last Heartbeat and Incidents Occurred show `HH:MM:SS` when the
  instant is UTC today, and `YYYY-MM-DD HH:MM:SS` otherwise.
- Example stack pulls `ghcr.io/kontiki-org/kontiki-registry:2.3.2`,
  `kontiki-monitor:3.0.0`, and Boomerang subscription, alert-engine, and
  email notifier (`:1.0.0`). `RpcService` and `SimpleEventService` stay a
  local build. Fleet alerts go to the email notifier (MailHog on port 8025).

## [2.1.1] 2026-10-07

- Services, Incidents and Silences tables size centered columns before the
  first paint, so hosts, timestamps and identifiers are not clipped to the
  header.
- Services mute bindings are `m` / `M`. The confirm says Unmute when the
  service, or every live service in the group, is already silenced.
- Flows child-hop mark is a single-width arrow, so the Messages table
  border stays intact on those rows.

## [2.1.0] 2026-10-06

- Entrypoints tab: catalogue declared by live instances, retained competing
  messages, replay (`p`) or drop (`d`) of the oldest one.
- Require Kontiki `>=2.2.0` (`entrypoints` on registration,
  `list_failed_messages`, `replay_failed_messages`, `drop_failed_messages`).
  The demo image installs that release from PyPI.

## [2.0.0] 2026-09-29

- Require Kontiki `>=2.0.0` (`hop_id` / `parent_hop_id` / `rpc_service` on
  bus emissions; `hop_id` / `exception_id` on exception records;
  `add_context` / `activity_tracker` for Flow annotations).
- Require `boomerang-contracts` `>=2.0.0`. Incidents reads `list_open_alerts`
  as JSON (`NormalizedAlert` dict or `model_dump`); the alert fields are
  unchanged.
- Flow Markdown export: the Logs section merges the flow instances records
  in chronological order (tracebacks stay attached to their record).
- Flows: `registry.context.recorded` entries (Kontiki registry 2.0)
  render as annotations, not hops. A hop's contexts aggregate into one
  `💡 N context values [context_id]` row (cyan) at its chronological
  place among the hop's rows; exception and annotation rows show their
  record time. Hovering shows the `context` payloads in a tooltip.
  Markdown export: the row appears in the Timeline table plus a
  `## Contexts` section with one `### [<context_id>] - <service>: <operation>` block per record
  (keys in the first column, values in the second).
- Examples and demo stack conform to Kontiki 2.0: `max_attempts=2`
  replaces the removed `requeue_on_error` / `reject_on_redelivered`
  (`bounded_retry_event`), `rpc_example` records contexts, registry
  config uses `activity_tracker.*`, RabbitMQ 4.3. The demo image overlays
  Kontiki from the `2.0.0_alpha` GitHub branch (`--no-deps` after Poetry).
- Events tab omits `registry.context.recorded` (Flow annotations).

## [1.6.0] - 2026-09-19

- Require Kontiki `>=1.16.0` (`hop_id` / `parent_hop_id` / `rpc_service` on
  bus emissions; `hop_id` / `exception_id` on exception records).
- Flows tree: Type prefix `↪️  [+12ms]` (child hop) / `💥` (exception),
  indent by depth. No Δ column. Roots unmarked. Exception rows in red,
  after the hop's message children.
- Flows hops: column widths follow cell content (Type included), so
  long labels stay fully visible when switching flows.
- Flow Markdown export: Timeline is a table (Time, Group, Service,
  Instance, Type, Host). Type repeats `↪️` by depth (`↪️↪️ …`) so
  nesting survives GFM. Empty hops stay `—`. Logs section is the last
  `[flow={id}]` lines from those instances' files (`logs.directory`,
  including `.log.N`), plus traceback lines until the next log record.
- Logs tab (and flow export) reads numeric RotatingFileHandler backups
  (`{service}-{12hex}.log.N`), oldest first then the current file.
- Example `simple_example` gives each publish its own `flow_id`.
  `SimpleEventService` calls `RpcService.rpc_example` on `simple_event` ;
  `standard_case` publishes `chain.b`, then `chain.c` (depth 3).
  `make run-simple-event-example`.

## [1.5.0] - 2026-09-18

- Require Kontiki `>=1.15.0` (exception record: `flow_id`, `entrypoint`,
  `operation`).
- Exceptions tab: Flow, Entrypoint, Operation columns. No Context column.
  Local filters include Flow ID, Entrypoint, Operation.
- Flows tab: AMQP chains grouped by `flow_id` (hops in chronological
  order). Session Group lists flows that touch the group and still shows
  the full chain. Events stays the flat journal. Census RPCs
  (`get_services`, `list_instances`, tracker/silence/open-alert reads)
  are hidden on Events and Flows.
- Events, Exceptions, and Flows hops show the same 12-hex Instance as
  Services. Field labels: Service, Instance.
- Tab order: Services, Incidents, Flows, Events, Exceptions, Logs,
  Silences, Settings.
- `e` on Incidents, Flows, and Exceptions confirms the target path
  (`Export …? [y/n]`), then writes a Markdown file of the selected row to
  `export.directory` (default `/tmp/kontiki-tui-exports`) and overwrites
  `kontiki-tui-last.md` in the same folder.

## [1.4.0] - 2026-09-16

- Require Kontiki `>=1.14.0` (registration `public` mapping).
- Example Docker stack runs `kontiki-monitor` (fleet expectations on
  `RpcService` and `SimpleEventService`).
- Services Configuration pane: tooltip for the top-level `public` mapping.
  Example `SimpleEventService` publishes `event` there.

## [1.3.0] - 2026-09-15

- Silences tab: inventory of monitor `list_silences` (present / absent in the
  registry). `s` clears the selected silence.
- Incidents Host column shows `N/A` for `kontiki-monitor` opens (disk alerts
  still use `attributes.host`).

## [1.2.1] - 2026-09-14

- Depend on `boomerang-contracts` so pickled `NormalizedAlert` payloads from
  `list_open_alerts` can be decoded (Incidents tab).

## [1.2.0] - 2026-09-14

- Incidents tab: open `NormalizedAlert` snapshots from `kontiki-monitor` and
  `host-check-service` (`list_instances` then `list_open_alerts` per instance).
- Services tab: Mute column and bindings `s` / `S` (monitor silences).
- Require Kontiki `>=1.13.0`.

## [1.1.3] - 2026-09-12

- Logs tab opens only log files of instances currently in the registry (same
  Group Select as the other tabs). Leftover files from deregistered instances
  and non-Kontiki filenames are omitted.
- Rollback of 1.1.2: Logs pattern search is live again (each keystroke), not
  Enter.

## [1.1.2] - 2026-09-12

- Logs tab: pattern search runs on Enter, not on each keystroke.

## [1.1.1] - 2026-09-05

- Fix crash (`InvalidSelectValueError`) when picking a Group that other tabs
  had not loaded yet.
- Group Select options are `all` plus groups discovered in the registry (no
  hardcoded `business` / `platform`). The same list is loaded once at startup
  on every tab. Default at startup is `all`.

## [1.1.0] - 2026-09-05

- Services tab: local `Field` / `Value` filters (service name, instance id,
  status, host, service version, Kontiki version). Instance id matches the short
  id and the full UUID. Status matches the registry value (`active` /
  `degraded` / `down`), not the emoji. No `Limit` (fleet snapshot).
- Services tab shows instance `kontiki_version` (column **Kontiki**; empty when
  absent). Header subtitle is the KontikiTUI package version.
- Require Kontiki `>=1.10.0` (`kontiki_version` on `get_services`).

## [1.0.0] - 2026-09-04

- Session **Group** Select on Services / Events / Exceptions / Logs: change in one
  tab updates all tabs. Default at startup is `business`. Options: `all` + groups
  from the registry (`business` / `platform` always listed).
- Group filtering for Events / Exceptions (registry jointure) and Logs (Kontiki
  ≥1.8.1 `{service_name}-{12hex}.log` naming). Unknown / deregistered instances
  fall back to `business`. Events hide `ServiceRegistry` bookkeeping and
  `kontiki_tui` observer traffic (domain publishes and RPC calls stay visible);
  Logs never open `ServiceRegistry-*.log`.
- Removed config key `services.group_filter` (UI-only session filter).
- Services tab shows Kontiki **short instance id** (12 hex) instead of the full UUID.
- Services tab shows registry **Last Heartbeat** (full ISO timestamp) and
  **Degraded Reason** from Kontiki `get_services` (`last_heartbeat`,
  `degraded_reason`; reason shows `-` when absent).
- Removed local CPU / memory / open-FD columns (`psutil`).
- Require Kontiki `>=1.9.0` (instance health on `get_services`; log file naming
  from ≥1.8.1).
- Updated example stack (`common.docker.yaml`) to use `logging.directory: logs`;
  removed manual `filename` from service configs.

## [0.2.0] - 2026-07-22

- Services tab defaults to the **business** registration group via `services.group_filter`
  in `~/.config/kontiki_tui.yaml` (`business` | `all`; edit in Settings).
- Missing / blank Registry `group` is treated as `business`.
- Require Kontiki `>=1.4.0` (registration `group` on the wire).
- Example `rpc_service` registers with `group: platform` for local filter checks.

## [0.1.1] - 2026-07-17

- Fixes empty Logs tab when `lnav` truncates to `max_lines`: mark visible rows before `:write-raw-to` (lnav requires marks).
- Falls back to the Python log reader when `lnav` reports an error on stderr even with exit code 0.

## [0.1.0] - 2026-03-27

Initial public release.
See `README.md` for an overview of the TUI (services, events, exceptions, logs, settings).
