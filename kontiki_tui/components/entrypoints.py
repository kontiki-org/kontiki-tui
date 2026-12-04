import getpass
import logging

from kontiki.messaging import RpcClientError, RpcServerError, RpcTimeoutError
from kontiki.messaging.flow import generate_flow_id
from rich.cells import cell_len
from rich.text import Text
from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Input, Label, Select, Static, TextArea

from kontiki_tui.backend.console import (
    IN_SESSION,
    build_console_rows,
    errors_text,
    event_payload_conflict,
    format_json,
    operation_key,
    parse_headers,
    parse_request,
    request_skeleton,
    rpc_parameters_conflict,
)
from kontiki_tui.backend.entrypoints import apply_entrypoint_service_filter
from kontiki_tui.components.group_filter import (
    GROUP_FILTER_SELECT_CLASS,
    GroupFilterChanged,
    current_group_filter,
    is_group_filter_sync,
    make_group_filter_select,
    refresh_group_filter_options,
)
from kontiki_tui.components.prompt import ConfirmPrompt, show_confirm

_SERVICE_HEADERS = ("Service", "Instances", "Catalog")
_SERVICE_JUSTIFY = ("left", "center", "center")
_ENTRY_HEADERS = (
    "Type",
    "Name",
    "Mode",
    "Attempts",
    "Declared",
    "Description",
    "Errors",
)
_ENTRY_JUSTIFY = ("left", "left", "center", "center", "center", "center", "center")
_CALL_TYPES = ("rpc", "event")
_FIELD_OPTIONS = [
    ("All", "all"),
    ("Service", "service_name"),
]
_NO_MESSENGER = "Call connection is not open"


class EntrypointsTab(Static):
    BINDINGS = [
        Binding("r", "refresh_entrypoints", description="Refresh entrypoints"),
    ]

    def __init__(self, id_="entrypoints"):
        super().__init__(id=id_)
        self.services_table = None
        self.entrypoints_table = None
        self.request_view = None
        self.headers_view = None
        self.result_view = None
        self.field_input = None
        self.value_input = None
        self.group_filter_select = None
        self._raw_services = {}
        self._services_cache = []
        self._service_rows = {}
        self._operation_rows = {}
        self._request_key = None
        self._sending = False
        self._confirming = False
        self._rendering = 0

    def compose(self):
        with Vertical(id="entrypoints_split"):
            with Horizontal(id="entrypoints_filters"):
                yield Label("Field:")
                self.field_input = Select(
                    options=_FIELD_OPTIONS,
                    value="all",
                    id="entrypoints_field",
                )
                yield self.field_input
                yield Label("Value:")
                self.value_input = Input(
                    placeholder="filter value", id="entrypoints_value"
                )
                yield self.value_input
                label, select = make_group_filter_select(
                    self.app, "entrypoints_group_filter"
                )
                self.group_filter_select = select
                yield label
                yield select
            with Horizontal(id="entrypoints_tables"):
                services_table = DataTable(
                    id="entrypoints_services_table",
                    classes="datatables",
                    cursor_type="row",
                )
                services_table.border_title = "Services"
                self.services_table = services_table
                yield services_table
                entrypoints_table = DataTable(
                    id="entrypoints_table",
                    classes="datatables",
                    cursor_type="row",
                )
                entrypoints_table.border_title = "Entrypoints"
                self.entrypoints_table = entrypoints_table
                yield entrypoints_table
            with Horizontal(id="entrypoints_editors"):
                with Vertical(id="entrypoints_request_column"):
                    request_view = TextArea(
                        text="{}",
                        id="entrypoints_request",
                        language="json",
                    )
                    request_view.border_title = "Request"
                    self.request_view = request_view
                    yield request_view
                    headers_view = TextArea(
                        text="{}",
                        id="entrypoints_headers",
                        language="json",
                    )
                    headers_view.border_title = "Headers"
                    self.headers_view = headers_view
                    yield headers_view
                result_view = TextArea(
                    id="entrypoints_result",
                    language="json",
                    read_only=True,
                )
                result_view.border_title = "Result"
                self.result_view = result_view
                yield result_view
            yield Button("Send", id="entrypoints_send_button", variant="success")

    def on_mount(self):
        self._ensure_columns(self.services_table, _SERVICE_HEADERS, _SERVICE_JUSTIFY)
        self._ensure_columns(self.entrypoints_table, _ENTRY_HEADERS, _ENTRY_JUSTIFY)
        self._sync_value_input_state()
        self._sync_call_controls()

    def _set_send_enabled(self, enabled):
        self.query_one("#entrypoints_send_button", Button).disabled = not enabled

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
        if event.input.id == "entrypoints_value":
            self._render_services()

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
        if event.select.id == "entrypoints_field":
            self._sync_value_input_state()
            self._render_services()

    async def action_refresh_entrypoints(self):
        logging.info("action_refresh_entrypoints called")
        await self.update_table()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "entrypoints_send_button":
            self.action_send()

    def action_send(self):
        if self._sending:
            return
        operation = self._selected_operation()
        if not operation:
            return
        if operation["type"] not in _CALL_TYPES:
            return
        if self.app.console_messenger is None:
            self.app._show_error_prompt(_NO_MESSENGER)
            return
        if operation["type"] == "event" and operation["mode"] == "in_session":
            self.app._show_error_prompt(IN_SESSION)
            return
        if operation["type"] == "rpc" and rpc_parameters_conflict(
            self._raw_services, operation["service_name"], operation["name"]
        ):
            self.app._show_error_prompt(
                "%s has two live parameter contracts" % operation["name"]
            )
            return
        if operation["type"] == "event" and event_payload_conflict(
            self._raw_services, operation["name"]
        ):
            self.app._show_error_prompt(
                "%s has two live payload contracts" % operation["name"]
            )
            return
        body, error = parse_request(self.request_view.text, operation["type"])
        if error:
            self.app._show_error_prompt(error)
            return
        headers, error = parse_headers(self.headers_view.text)
        if error:
            self.app._show_error_prompt(error)
            return
        user = getpass.getuser()
        if operation["type"] == "rpc":
            prompt = "Call %s.%s as %s ? [y/n]" % (
                operation["service_name"],
                operation["name"],
                user,
            )
        else:
            prompt = "Publish %s to every subscriber as %s ? [y/n]" % (
                operation["name"],
                user,
            )
        self._confirming = True
        self._sync_call_controls()
        show_confirm(
            self.app,
            self,
            prompt,
            "entrypoints_send",
            {
                "service_name": operation["service_name"],
                "type": operation["type"],
                "name": operation["name"],
                "key": operation_key(operation),
                "body": body,
                "headers": headers,
            },
        )

    @on(ConfirmPrompt.Result)
    async def on_confirm_prompt_result(self, event):
        if event.action != "entrypoints_send":
            return
        self._confirming = False
        if not event.confirmed:
            self._sync_call_controls()
            return
        if self._sending:
            return
        self._sending = True
        self._sync_call_controls()
        try:
            await self._send(event.payload)
        finally:
            self._sending = False
            self._sync_call_controls()

    async def _send(self, payload):
        messenger = self.app.console_messenger
        if messenger is None:
            self.app._show_error_prompt(_NO_MESSENGER)
            return
        flow_id = generate_flow_id()
        kind = payload["type"]
        name = payload["name"]
        service_name = payload["service_name"]
        logging.info(
            "Entrypoints %s %s.%s flow %s",
            kind,
            service_name,
            name,
            flow_id,
        )
        try:
            if kind == "rpc":
                shown = await messenger.call(
                    service_name,
                    name,
                    extra_headers=payload["headers"],
                    flow_id=flow_id,
                    **payload["body"],
                )
            else:
                await messenger.publish(
                    name,
                    payload["body"],
                    extra_headers=payload["headers"],
                    flow_id=flow_id,
                )
                shown = None
        except (RpcClientError, RpcServerError, RpcTimeoutError) as exc:
            logging.warning("Entrypoints %s %s failed: %s", kind, name, exc)
            if kind != "rpc":
                self.app._show_error_prompt("%s: %s" % (exc.code, exc.message))
                return
            shown = {"error": exc.code, "message": exc.message}
        except Exception as exc:
            logging.error(
                "Entrypoints %s %s failed: %s", kind, name, exc, exc_info=True
            )
            self.app._show_error_prompt(str(exc))
            return
        logging.info("Entrypoints %s %s finished flow %s", kind, name, flow_id)
        if kind == "rpc":
            if self._selected_operation_key() == tuple(payload["key"]):
                self.result_view.text = format_json(shown)
            self.app._show_sticky_info("flow %s" % flow_id)
            return
        self.app._show_sticky_info("Published %s, flow %s" % (name, flow_id))

    async def update_table(self):
        if self.services_table is None:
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
        self._raw_services = raw_services
        if self.group_filter_select is not None:
            await refresh_group_filter_options(self.app)
        rows = build_console_rows(raw_services, self._session_group_filter())
        self._services_cache = rows
        logging.info("Entrypoints refreshed: %s service(s)", len(rows))
        self._render_services()

    @on(DataTable.RowHighlighted)
    def on_row_highlighted(self, event):
        if self._rendering:
            return
        control_id = event.control.id
        if control_id == "entrypoints_services_table":
            self._render_operations(self._selected_operation_key())
        elif control_id == "entrypoints_table":
            self._sync_request()

    def _render_services(self):
        if self.services_table is None:
            return
        self._rendering += 1
        try:
            self._render_services_body()
        finally:
            self._rendering -= 1

    def _render_services_body(self):
        self._ensure_columns(self.services_table, _SERVICE_HEADERS, _SERVICE_JUSTIFY)
        selected_service = self._selected_name(self.services_table, self._service_rows)
        selected_operation = self._selected_operation_key()
        field, value = self._get_filter_state()
        filtered = apply_entrypoint_service_filter(self._services_cache, field, value)
        service_rows = [self._service_cells(row) for row in filtered]
        self._fit_columns(self.services_table, _SERVICE_HEADERS, service_rows)
        self.services_table.clear()
        self._service_rows = {}
        if filtered:
            keys = self.services_table.add_rows(service_rows)
            for key, row in zip(keys, filtered):
                self._service_rows[key] = row
            self._move_to(
                self.services_table,
                filtered,
                lambda row: row["service_name"] == selected_service,
            )
        self._render_operations(selected_operation)

    def _render_operations(self, restore_key=None):
        if self.entrypoints_table is None:
            return
        self._ensure_columns(self.entrypoints_table, _ENTRY_HEADERS, _ENTRY_JUSTIFY)
        service = self._selected_service()
        self.entrypoints_table.clear()
        self._operation_rows = {}
        if service:
            visible = []
            for operation in service["operations"]:
                item = dict(operation)
                item["service_name"] = service["service_name"]
                visible.append(item)
            if visible:
                operation_rows = [self._operation_cells(item) for item in visible]
                self._fit_columns(
                    self.entrypoints_table, _ENTRY_HEADERS, operation_rows
                )
                keys = self.entrypoints_table.add_rows(operation_rows)
                for key, item in zip(keys, visible):
                    self._operation_rows[key] = item
                if restore_key is not None:
                    self._move_to(
                        self.entrypoints_table,
                        visible,
                        lambda item: operation_key(item) == restore_key,
                    )
        self._sync_request()

    def _sync_request(self):
        operation = self._selected_operation()
        key = None if operation is None else operation_key(operation)
        self._sync_call_controls()
        if key == self._request_key:
            return
        self._request_key = key
        if operation is None or operation["type"] not in _CALL_TYPES:
            self.request_view.text = "{}"
        else:
            self.request_view.text = format_json(request_skeleton(operation))
        self.result_view.text = ""

    def _sync_call_controls(self):
        operation = self._selected_operation()
        callable_row = operation is not None and operation["type"] in _CALL_TYPES
        shows_result = operation is not None and operation["type"] == "rpc"
        if self.request_view is not None:
            self.request_view.disabled = not callable_row
        if self.headers_view is not None:
            self.headers_view.disabled = not callable_row
        if self.result_view is not None:
            self.result_view.disabled = not shows_result
        locked = self._sending or self._confirming
        self._set_send_enabled(callable_row and not locked)

    def _service_cells(self, row):
        values = (row["service_name"], str(row["instances"]), row["catalogue"])
        return tuple(
            _text(value, justify) for value, justify in zip(values, _SERVICE_JUSTIFY)
        )

    def _operation_cells(self, operation):
        errors = errors_text(operation)
        if errors is None:
            errors_cell = _na()
        else:
            errors_cell = _text(errors, "center")
        description = " ".join((operation.get("description") or "").split())
        if description:
            description_cell = _text(description, "center")
        else:
            description_cell = _na()
        return (
            _text(operation["type"], "left"),
            _text(operation["name"], "left"),
            _value_or_na(operation["mode"]),
            _value_or_na(operation["attempts"]),
            _text(operation["declared"], "center"),
            description_cell,
            errors_cell,
        )

    def _selected_service(self):
        return self._selected_row(self.services_table, self._service_rows)

    def _selected_operation(self):
        return self._selected_row(self.entrypoints_table, self._operation_rows)

    def _selected_operation_key(self):
        operation = self._selected_operation()
        if not operation:
            return None
        return operation_key(operation)

    def _selected_name(self, table, row_map):
        row = self._selected_row(table, row_map)
        if not row:
            return None
        return row.get("service_name")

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

    def _move_to(self, table, rows, predicate):
        for index, row in enumerate(rows):
            if predicate(row):
                table.move_cursor(row=index)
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


def _na():
    return Text("n/a", style="dim", justify="center")


def _value_or_na(value):
    if value:
        return _text(value, "center")
    return _na()
