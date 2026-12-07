import logging

from kontiki.messaging import RpcClientError, RpcServerError, RpcTimeoutError
from kontiki.messaging.flow import generate_flow_id
from rich.cells import cell_len
from rich.text import Text
from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Input, Label, Markdown, Select, Static

from kontiki_tui.backend.export import render_report, report_stem
from kontiki_tui.backend.reports import (
    analyze_scope,
    format_report_when,
    initial_report_id,
    report_body,
    report_in_group,
    scope_label,
)
from kontiki_tui.components.group_filter import (
    GROUP_FILTER_SELECT_CLASS,
    GroupFilterChanged,
    current_group_filter,
    is_group_filter_sync,
    make_group_filter_select,
    refresh_group_filter_options,
)
from kontiki_tui.components.markdown_export import (
    finish_markdown_export,
    request_markdown_export,
)
from kontiki_tui.components.prompt import ConfirmPrompt

_WINDOWS = (
    ("1h", "1h"),
    ("6h", "6h"),
    ("24h", "24h"),
    ("7d", "7d"),
)

_HEADERS = (
    "Date",
    "Instructions",
    "Origin",
    "Scope",
    "Window",
    "Status",
    "Tokens",
)
_INSTRUCTIONS = 1

_RPC_ERRORS = (RpcClientError, RpcServerError, RpcTimeoutError)


class ReportsTab(Static):
    BINDINGS = [
        Binding("r", "refresh_reports", "Refresh"),
        Binding("e", "export_report", "Export"),
    ]

    def __init__(self, id_="reports"):
        super().__init__(id=id_)
        self.reports_table = None
        self.body_view = None
        self._visible = []
        self._row_ids = {}
        self._selected_id = None
        self._prefer_id = None
        self._report = None
        self._suppress_highlight = False
        self._load_token = 0
        self._listed_group = None
        self._instruction_room = None

    def compose(self):
        with Vertical(id="reports_split"):
            with Horizontal(id="reports_filters"):
                yield Label("Window")
                yield Select(
                    _WINDOWS,
                    value="24h",
                    id="analyze_window",
                    allow_blank=False,
                )
                label, select = make_group_filter_select(
                    self.app, "reports_group_filter"
                )
                yield label
                yield select
                yield Label("Instructions")
                yield Input(
                    placeholder="for this run",
                    id="analyze_instructions",
                )
                yield Button("Analyze", id="analyze_button", variant="primary")
            table = DataTable(
                id="reports_table",
                classes="datatables",
                cursor_type="row",
            )
            table.border_title = "Reports"
            self.reports_table = table
            yield table
            body = Markdown(id="report_body", open_links=False)
            body.border_title = "Report"
            self.body_view = body
            yield body

    def on_mount(self):
        self._ensure_columns(self.reports_table, _HEADERS, (0, _INSTRUCTIONS))

    def on_resize(self, event):
        if self.reports_table is None or not self._visible:
            return
        measured = [_row(report, None) for report in self._visible]
        other = _content_widths(_HEADERS, measured, _INSTRUCTIONS)
        room = _instruction_room(self.reports_table, other)
        if room == self._instruction_room:
            return
        self._suppress_highlight = True
        self._render_table(self._selected_id)
        self.app.call_after_refresh(self._enable_highlight)

    @on(Select.Changed)
    def on_select_changed(self, event):
        if GROUP_FILTER_SELECT_CLASS not in event.select.classes:
            return
        if is_group_filter_sync(self.app):
            return
        value = event.value
        if value is None or value is Select.BLANK:
            return
        value = str(value)
        if value == current_group_filter(self.app):
            return
        self.post_message(GroupFilterChanged(value))

    @on(Button.Pressed)
    async def on_button_pressed(self, event):
        if event.button.id != "analyze_button":
            return
        await self.action_analyze()

    async def action_refresh_reports(self):
        logging.info("reports refresh")
        await self.update_table()

    def action_export_report(self):
        report = self._report
        if not report or report.get("status") != "ready":
            self.app._show_error_prompt("No report selected")
            return
        request_markdown_export(
            self,
            report,
            "No report selected",
            report_stem,
            render_report,
        )

    async def action_analyze(self):
        group = current_group_filter(self.app)
        window = str(self.query_one("#analyze_window", Select).value)
        instructions = self.query_one("#analyze_instructions", Input).value.strip()
        await self._run_analyze(
            {
                "group": group,
                "window": window,
                "instructions": instructions,
            }
        )

    @on(ConfirmPrompt.Result)
    def on_confirm_prompt_result(self, event):
        finish_markdown_export(self, event)

    async def _run_analyze(self, payload):
        group = payload.get("group") or "all"
        window = payload.get("window") or "24h"
        instructions = payload.get("instructions") or ""
        scope = analyze_scope(group)
        flow_id = generate_flow_id()
        logging.info(
            "analyze scope=%s window=%s flow=%s",
            scope["kind"],
            window,
            flow_id,
        )
        result = await self._rpc(
            "analyze",
            scope=scope,
            window=window,
            instructions=instructions,
            flow_id=flow_id,
        )
        if result is None:
            return
        self._prefer_id = result["id"]
        await self.update_table()

    async def update_table(self):
        if self.reports_table is None:
            return
        if (
            self.app.services is None
            or self.app.messenger is None
            or not self.app.reports_service
        ):
            await self._show_unreachable()
            return
        await refresh_group_filter_options(self.app)
        group_filter = current_group_filter(self.app)
        try:
            raw_services = await self.app.services.get_services()
        except _RPC_ERRORS as exc:
            logging.warning("reports registry failed: %s", exc)
            await self._show_unreachable()
            return
        reports = await self._rpc("list_reports")
        if reports is None:
            return
        visible = [
            report
            for report in reports
            if report_in_group(report, group_filter, raw_services)
        ]
        self._visible = visible
        keep = group_filter == self._listed_group
        self._listed_group = group_filter
        chosen = self._choose_id(visible, keep)
        self._suppress_highlight = True
        self._render_table(chosen)
        logging.info("reports listed count=%s", len(visible))
        await self._load_bottom()
        self.app.call_after_refresh(self._enable_highlight)

    async def _load_bottom(self):
        self._load_token += 1
        token = self._load_token
        row = self._row_by_id(self._selected_id)
        if row is None:
            self._report = None
            await self._set_body("No report." if not self._visible else "", "Report")
            return
        if self._report and self._report.get("id") != row["id"]:
            self._report = None
        report = await self._rpc("get_report", token=token, run_id=row["id"])
        if report is None or token != self._load_token:
            return
        self._report = report
        await self._set_body(report_body(report), "Report")

    @on(DataTable.RowHighlighted)
    def on_row_highlighted(self, event):
        if event.control is not self.reports_table or self._suppress_highlight:
            return
        cursor_row = event.cursor_row
        if cursor_row is None:
            return
        keys = list(self.reports_table.rows.keys())
        if cursor_row < 0 or cursor_row >= len(keys):
            return
        run_id = self._row_ids.get(keys[cursor_row])
        if run_id is None or run_id == self._selected_id:
            return
        self._selected_id = run_id
        self.run_worker(self._load_bottom())

    def _choose_id(self, visible, keep):
        ids = [report["id"] for report in visible]
        prefer = self._prefer_id
        self._prefer_id = None
        if prefer in ids:
            return prefer
        if keep and self._selected_id in ids:
            return self._selected_id
        return initial_report_id(visible, current_group_filter(self.app))

    def _enable_highlight(self):
        self._suppress_highlight = False

    def _render_table(self, chosen):
        self._ensure_columns(self.reports_table, _HEADERS, (0, _INSTRUCTIONS))
        measured = [_row(report, None) for report in self._visible]
        other = _content_widths(_HEADERS, measured, _INSTRUCTIONS)
        room = _instruction_room(self.reports_table, other)
        self._instruction_room = room
        rows = [_row(report, room) for report in self._visible]
        _fit_columns(self.reports_table, _HEADERS, rows)
        self.reports_table.clear()
        self._row_ids = {}
        self._selected_id = chosen
        if rows:
            keys = self.reports_table.add_rows(rows)
            for key, report in zip(keys, self._visible):
                self._row_ids[key] = report["id"]
            index = 0
            for position, report in enumerate(self._visible):
                if report["id"] == chosen:
                    index = position
                    break
            self.reports_table.move_cursor(row=index)
        self.reports_table.refresh(layout=True)

    async def _set_body(self, text, title):
        self.body_view.border_title = title
        await self.body_view.update(text)

    async def _show_unreachable(self):
        name = self.app.reports_service or "kontiki-observer"
        logging.warning("reports unreachable service=%s", name)
        self._report = None
        await self._set_body("%s unreachable" % name, "Report")

    async def _rpc(self, method, token=None, **kwargs):
        service = self.app.reports_service
        if self.app.messenger is None or not service:
            if token is None or token == self._load_token:
                await self._show_unreachable()
            return None
        try:
            result = await self.app.messenger.call(service, method, **kwargs)
        except _RPC_ERRORS as exc:
            logging.warning("reports %s failed: %s", method, exc)
            if token is not None and token != self._load_token:
                return None
            if method == "analyze":
                message = exc.message or "%s unreachable" % service
                self.app._show_error_prompt(message)
            else:
                await self._show_unreachable()
            return None
        if token is not None and token != self._load_token:
            return None
        return result

    def _row_by_id(self, run_id):
        for report in self._visible:
            if report["id"] == run_id:
                return report
        return None

    def _ensure_columns(self, table, headers, left):
        if len(table.columns) == len(headers):
            return
        table.clear(columns=True)
        for index, label in enumerate(headers):
            if index in left:
                table.add_column(label)
            else:
                table.add_column(Text(label, justify="center"))


def _row(report, room):
    mission = _one_line(report.get("prompt") or "")
    if room is not None:
        mission = _clip(mission, room)
    tokens = report.get("tokens")
    token_text = "" if tokens is None else str(tokens)
    return (
        format_report_when(report.get("at")),
        mission,
        Text(report.get("origin") or "", justify="center"),
        Text(scope_label(report["scope"]), justify="center"),
        Text(report.get("window") or "", justify="center"),
        Text(report.get("status") or "", justify="center"),
        Text(token_text, justify="center"),
    )


def _one_line(text):
    return " ".join(str(text).split())


def _clip(text, width):
    if width < 1 or cell_len(text) <= width:
        return text
    if width == 1:
        return "…"
    kept = text
    limit = width - 1
    while cell_len(kept) > limit:
        kept = kept[:-1]
    return kept + "…"


def _content_widths(headers, rows, skip):
    widths = []
    for index, header in enumerate(headers):
        if index == skip:
            continue
        width = cell_len(header)
        for row in rows:
            cell = row[index]
            if isinstance(cell, Text):
                size = cell.cell_len
            else:
                size = cell_len(str(cell))
            if size > width:
                width = size
        widths.append(width)
    return widths


def _instruction_room(table, other_widths):
    inner = table.content_size.width
    if inner <= 0:
        return None
    padding = 2 * table.cell_padding
    other = sum(width + padding for width in other_widths)
    room = inner - other - padding
    header = cell_len(_HEADERS[_INSTRUCTIONS])
    if room < header:
        return header
    return room


def _fit_columns(table, headers, rows):
    widths = [cell_len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            if isinstance(cell, Text):
                width = cell.cell_len
            else:
                width = cell_len(str(cell))
            if width > widths[index]:
                widths[index] = width
    for column, width in zip(table.ordered_columns, widths):
        column.auto_width = False
        column.width = width
        column.content_width = width
