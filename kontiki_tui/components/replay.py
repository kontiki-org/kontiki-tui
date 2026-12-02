import json
import logging

from kontiki.messaging import RpcClientError, RpcTimeoutError
from rich.cells import cell_len
from rich.text import Text
from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import DataTable, Input, Label, Select, Static, TextArea

from kontiki_tui.backend.console import build_console_rows, competing_events
from kontiki_tui.backend.entrypoints import (
    FAILED_LIST_LIMIT,
    apply_entrypoint_service_filter,
    failed_message_rows,
)
from kontiki_tui.components.group_filter import (
    GROUP_FILTER_SELECT_CLASS,
    GroupFilterChanged,
    current_group_filter,
    is_group_filter_sync,
    make_group_filter_select,
    refresh_group_filter_options,
)
from kontiki_tui.components.prompt import ConfirmPrompt, show_confirm

_HEADERS = ("#", "Service", "Event")
_JUSTIFY = ("center", "left", "left")
_FIELD_OPTIONS = [
    ("All", "all"),
    ("Service", "service_name"),
]
_UNREACHABLE = "ServiceRegistry unreachable"


class ReplayTab(Static):
    BINDINGS = [
        Binding("r", "refresh_replay", description="Refresh replay"),
        Binding("p", "replay", description="Replay oldest failed"),
        Binding("d", "drop", description="Drop oldest failed"),
    ]

    def __init__(self, id_="replay"):
        super().__init__(id=id_)
        self.messages_table = None
        self.message_view = None
        self.field_input = None
        self.value_input = None
        self.group_filter_select = None
        self._rows = []
        self._row_map = {}
        self._rendering = 0

    def compose(self):
        with Vertical(id="replay_split"):
            with Horizontal(id="replay_filters"):
                yield Label("Field:")
                self.field_input = Select(
                    options=_FIELD_OPTIONS,
                    value="all",
                    id="replay_field",
                )
                yield self.field_input
                yield Label("Value:")
                self.value_input = Input(placeholder="filter value", id="replay_value")
                yield self.value_input
                label, select = make_group_filter_select(
                    self.app, "replay_group_filter"
                )
                self.group_filter_select = select
                yield label
                yield select
            messages_table = DataTable(
                id="replay_table",
                classes="datatables",
                cursor_type="row",
            )
            messages_table.border_title = "Failed"
            self.messages_table = messages_table
            yield messages_table
            message_view = TextArea(
                id="replay_message",
                language="json",
                read_only=True,
            )
            message_view.border_title = "Message"
            message_view.can_focus = False
            self.message_view = message_view
            yield message_view

    def on_mount(self):
        self._ensure_columns(self.messages_table, _HEADERS, _JUSTIFY)
        self._sync_value_input_state()

    def _session_group_filter(self):
        return current_group_filter(self.app)

    def _sync_value_input_state(self):
        if not self.value_input or not self.field_input:
            return
        field = (
            str(self.field_input.value).strip().lower()
            if self.field_input.value is not None
            else "all"
        )
        self.value_input.disabled = field == "all"

    def _get_filter_state(self):
        field = (
            str(self.field_input.value).strip().lower()
            if self.field_input and self.field_input.value is not None
            else "all"
        )
        value = self.value_input.value.strip() if self.value_input else ""
        return field, value

    def on_input_changed(self, event: Input.Changed):
        if event.input.id == "replay_value":
            self._render_messages()

    @on(Select.Changed)
    def on_select_changed(self, event: Select.Changed):
        if GROUP_FILTER_SELECT_CLASS in event.select.classes:
            if is_group_filter_sync(self.app):
                return
            value = event.value
            if value is None or value is Select.BLANK:
                return
            value = str(value)
            if value == current_group_filter(self.app):
                return
            self.post_message(GroupFilterChanged(value))
            return
        if event.select.id == "replay_field":
            self._sync_value_input_state()
            self._render_messages()

    async def action_refresh_replay(self):
        logging.info("action_refresh_replay called")
        await self.update_table()

    def action_replay(self):
        self._confirm_oldest(
            "Replay oldest failed message for %s %s ? [y/n]",
            "replay_failed",
        )

    def action_drop(self):
        self._confirm_oldest(
            "Drop oldest failed message for %s %s ? [y/n]",
            "drop_failed",
        )

    def _confirm_oldest(self, prompt, action):
        if self.messages_table is None or not self.messages_table.has_focus:
            return
        row = self._selected_message()
        if not row or row["index"] != 1:
            return
        show_confirm(
            self.app,
            self,
            prompt % (row["service_name"], row["event_name"]),
            action,
            {
                "service_name": row["service_name"],
                "event_name": row["event_name"],
            },
        )

    @on(ConfirmPrompt.Result)
    async def on_confirm_prompt_result(self, event):
        if not event.confirmed:
            return
        if event.action == "replay_failed":
            await self._apply_oldest(event, "replay")
        elif event.action == "drop_failed":
            await self._apply_oldest(event, "drop")

    async def _apply_oldest(self, event, kind):
        backend = self.app.services
        if backend is None:
            return
        service_name = event.payload["service_name"]
        event_name = event.payload["event_name"]
        if kind == "replay":
            call = backend.replay_failed_messages
            counted = "replayed"
            started = "Replay oldest failed message for %s %s"
            finished = "Replayed %s failed message(s) for %s %s"
            failed = "replay_failed_messages failed: %s"
        else:
            call = backend.drop_failed_messages
            counted = "dropped"
            started = "Drop oldest failed message for %s %s"
            finished = "Dropped %s failed message(s) for %s %s"
            failed = "drop_failed_messages failed: %s"
        logging.info(started, service_name, event_name)
        try:
            result = await call(service_name, event_name, 1)
        except RpcClientError as exc:
            if exc.code == "ENTRYPOINT_UNAVAILABLE":
                self.app._show_error_prompt(exc.message)
                return
            logging.warning(failed, exc)
            self.app._show_error_prompt(_UNREACHABLE)
            return
        except RpcTimeoutError:
            self.app._show_error_prompt(_UNREACHABLE)
            return
        except Exception as exc:
            logging.error(failed, exc, exc_info=True)
            self.app._show_error_prompt(_UNREACHABLE)
            return
        logging.info(finished, result[counted], service_name, event_name)
        await self.update_table()

    @on(DataTable.RowHighlighted)
    def on_row_highlighted(self, event):
        if self._rendering:
            return
        if event.control.id == "replay_table":
            self._render_message()

    async def update_table(self):
        if self.messages_table is None:
            return
        backend = self.app.services
        if backend is None:
            logging.error("Services backend instance not available on app")
            return
        try:
            raw_services = await backend.get_services()
        except Exception as exc:
            logging.error("Error getting services from backend: %s", exc, exc_info=True)
            return
        if self.group_filter_select is not None:
            await refresh_group_filter_options(self.app)
        catalogue = build_console_rows(raw_services, self._session_group_filter())
        piles = await self._load_piles(backend, competing_events(catalogue))
        if piles is None:
            return
        self._rows = failed_message_rows(piles)
        logging.info("Replay refreshed: %s message(s)", len(self._rows))
        self._render_messages()

    async def _load_piles(self, backend, events):
        piles = []
        for service_name, event_name in events:
            try:
                listed = await backend.list_failed_messages(
                    service_name, event_name, FAILED_LIST_LIMIT
                )
            except RpcClientError as exc:
                if exc.code == "ENTRYPOINT_UNAVAILABLE":
                    logging.warning(
                        "list_failed_messages refused for %s %s: %s",
                        service_name,
                        event_name,
                        exc.message,
                    )
                    continue
                logging.warning(
                    "list_failed_messages failed for %s %s: %s",
                    service_name,
                    event_name,
                    exc,
                )
                self.app._show_error_prompt(_UNREACHABLE)
                return None
            except Exception as exc:
                logging.warning(
                    "list_failed_messages failed for %s %s: %s",
                    service_name,
                    event_name,
                    exc,
                )
                self.app._show_error_prompt(_UNREACHABLE)
                return None
            piles.append((service_name, event_name, listed["messages"]))
        return piles

    def _render_messages(self):
        if self.messages_table is None:
            return
        self._rendering += 1
        try:
            self._render_messages_body()
        finally:
            self._rendering -= 1

    def _render_messages_body(self):
        self._ensure_columns(self.messages_table, _HEADERS, _JUSTIFY)
        selected = self._selected_identity()
        field, value = self._get_filter_state()
        visible = apply_entrypoint_service_filter(self._rows, field, value)
        cells = [self._cells(row) for row in visible]
        self._fit_columns(self.messages_table, _HEADERS, cells)
        self.messages_table.clear()
        self._row_map = {}
        if visible:
            keys = self.messages_table.add_rows(cells)
            for key, row in zip(keys, visible):
                self._row_map[key] = row
            if selected is not None:
                self._move_to(
                    visible,
                    lambda row: (
                        row["service_name"],
                        row["event_name"],
                        row["index"],
                    )
                    == selected,
                )
        self._render_message()

    def _render_message(self):
        if self.message_view is None:
            return
        row = self._selected_message()
        if row is None:
            self.message_view.text = ""
            return
        self.message_view.text = _format_body(row["body"])

    def _cells(self, row):
        return (
            _text(str(row["index"]), "center"),
            _text(row["service_name"], "left"),
            _text(row["event_name"], "left"),
        )

    def _selected_message(self):
        return self._selected_row(self.messages_table, self._row_map)

    def _selected_identity(self):
        row = self._selected_message()
        if not row:
            return None
        return (row["service_name"], row["event_name"], row["index"])

    def _selected_row(self, table, row_map):
        if table is None:
            return None
        cursor_row = table.cursor_row
        if cursor_row is None:
            return None
        row_keys = list(table.rows.keys())
        if cursor_row < 0 or cursor_row >= len(row_keys):
            return None
        return row_map.get(row_keys[cursor_row])

    def _move_to(self, rows, predicate):
        for index, row in enumerate(rows):
            if predicate(row):
                self.messages_table.move_cursor(row=index)
                return

    def _ensure_columns(self, table, headers, justifies):
        if table is not None and len(table.columns) == 0:
            for label, justify in zip(headers, justifies):
                table.add_column(Text(label, justify=justify))

    def _fit_columns(self, table, headers, rows):
        widths = [cell_len(header) for header in headers]
        for row in rows:
            for index, cell in enumerate(row):
                width = cell.cell_len
                if width > widths[index]:
                    widths[index] = width
        for column, width in zip(table.ordered_columns, widths):
            column.auto_width = False
            column.width = width
            column.content_width = width


def _text(value, justify):
    return Text(str(value), justify=justify)


def _format_body(body):
    if body is None:
        return ""
    try:
        return json.dumps(body, indent=2, sort_keys=True)
    except TypeError:
        return repr(body)
