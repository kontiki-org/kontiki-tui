import logging
import os
import re

from rich.text import Text
from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Input, Label, RichLog, Select, Static, Switch

from kontiki_tui.backend.log import (
    prune_candidate_files,
    prune_log_done,
    prune_log_prompt,
    remove_log_files,
    writable_log_files,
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
from kontiki_tui.config import BASE_CONF

# -----------------------------------------------------------------------------


def configured_max_lines(conf):
    """Line count shown when the Logs field still has its default."""
    logs_conf = (conf or {}).get("logs") or {}
    if "max-lines" not in logs_conf:
        return BASE_CONF["logs"]["max-lines"]
    value = logs_conf["max-lines"]
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return BASE_CONF["logs"]["max-lines"]
    return value


def configured_search_debounce_ms(conf):
    """Milliseconds to wait after Pattern keystrokes before reloading."""
    logs_conf = (conf or {}).get("logs") or {}
    if "search-debounce-ms" not in logs_conf:
        return BASE_CONF["logs"]["search-debounce-ms"]
    value = logs_conf["search-debounce-ms"]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return BASE_CONF["logs"]["search-debounce-ms"]
    return value


def render_log_output(raw_output, pattern, widget):
    """Render raw log output into the given widget, with optional highlighting."""
    widget.clear()

    if raw_output:
        text = Text(raw_output)
        if pattern:
            # Highlight matches in the output
            escaped_pattern = re.escape(pattern)
            for match in re.finditer(escaped_pattern, raw_output, flags=re.IGNORECASE):
                start_idx, end_idx = match.span()
                text.stylize("bold red", start_idx, end_idx)
        widget.write(text)
    else:
        widget.write(Text("No log output", style="bold red"))


# -----------------------------------------------------------------------------


class LogTab(Static):
    BINDINGS = [
        Binding("r", "refresh_logs", description="Refresh logs"),
        Binding("c", "prune_logs", description="Prune old logs"),
    ]

    class UpdateLog(Message):
        def __init__(self, pattern, exclude_noise, max_lines):
            super().__init__()
            self.pattern = pattern
            self.exclude_noise = exclude_noise
            self.max_lines = max_lines

    def __init__(self, id_="log"):
        super().__init__(id=id_)
        self.border_title = "Logs"
        self.group_filter_select = None
        self._max_lines_default = None
        self._pattern_timer = None

    def compose(self):
        rich = RichLog(id="logs", highlight=True, auto_scroll=True, markup=True)
        label, select = make_group_filter_select(self.app, "logs_group_filter")
        self.group_filter_select = select
        yield Vertical(
            Horizontal(
                Input(placeholder="Pattern to search", id="pattern_input"),
                Label("exclude noise:", id="noise_label"),
                Switch(value=False, id="noise_switch"),
                Label("Lines:"),
                Input(id="log_max_lines"),
                label,
                select,
                id="pattern_horizontal",
            ),
            rich,
            id="log_vertical",
        )

    def apply_max_lines_default(self, conf):
        """Show the configured line count until the field is edited."""
        default = configured_max_lines(conf)
        field = self.query_one("#log_max_lines", Input)
        current = field.value.strip()
        previous = self._max_lines_default
        if previous is None or current == "" or current == str(previous):
            with field.prevent(Input.Changed):
                field.value = str(default)
        self._max_lines_default = default

    def _selected_max_lines(self):
        raw = self.query_one("#log_max_lines", Input).value.strip()
        if raw.isdigit():
            value = int(raw)
            if value > 0:
                return value
        if self._max_lines_default:
            return self._max_lines_default
        return BASE_CONF["logs"]["max-lines"]

    def _cancel_pattern_timer(self):
        timer = self._pattern_timer
        self._pattern_timer = None
        if timer is not None:
            timer.stop()

    def _post_log_update(self):
        self._cancel_pattern_timer()
        pattern = self.query_one("#pattern_input", Input).value.strip()
        exclude_noise = self.query_one("#noise_switch", Switch).value
        self.post_message(
            self.UpdateLog(pattern, exclude_noise, self._selected_max_lines())
        )

    def _schedule_pattern_update(self):
        delay_ms = configured_search_debounce_ms(getattr(self.app, "conf", None))
        self._cancel_pattern_timer()
        if delay_ms == 0:
            self._post_log_update()
            return
        self._pattern_timer = self.set_timer(delay_ms / 1000.0, self._post_log_update)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "log_max_lines":
            raw = event.value.strip()
            if raw.isdigit() and int(raw) > 0:
                self._post_log_update()
            return
        if event.input.id != "pattern_input":
            return
        self._schedule_pattern_update()

    def on_switch_changed(self, event):
        self._post_log_update()

    @on(Select.Changed)
    def on_group_filter_select_changed(self, event: Select.Changed) -> None:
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

    async def prepare_group_filter_options(self) -> None:
        if self.group_filter_select is not None:
            await refresh_group_filter_options(self.app)

    def action_refresh_logs(self) -> None:
        self._post_log_update()

    async def action_prune_logs(self) -> None:
        logger = logging.getLogger("kontiki_tui")
        logs_conf = self.app.conf.get("logs", {})
        log_directory = logs_conf.get("directory")
        if not log_directory or not os.path.isdir(log_directory):
            self.app._show_error_prompt("Log directory does not exist")
            return
        if "prune-after-days" in logs_conf:
            days = logs_conf["prune-after-days"]
        else:
            days = BASE_CONF["logs"]["prune-after-days"]
        if isinstance(days, bool) or not isinstance(days, int) or days <= 0:
            self.app._show_error_prompt(
                "logs.prune-after-days must be a positive integer"
            )
            return
        backend = self.app.services
        if backend is None:
            self.app._show_error_prompt("Registry is not available")
            return
        try:
            live_stems = await backend.live_log_stems()
        except Exception as exc:
            logger.error("Prune logs: registry census failed: %s", exc, exc_info=True)
            self.app._show_error_prompt(
                "Could not read the registry; old logs were kept"
            )
            return
        candidates = prune_candidate_files(log_directory, live_stems, days)
        if not candidates:
            self.app._show_info_prompt("No log files older than %s days" % days)
            return
        writable = writable_log_files(candidates)
        denied = len(candidates) - len(writable)
        if not writable:
            self.app._show_error_prompt(
                "%s log files older than %s days are not writable" % (denied, days)
            )
            return
        total = 0
        for path in writable:
            total += os.path.getsize(path)
        logger.info(
            "Prune logs: %s file(s), %s bytes, older than %s days",
            len(writable),
            total,
            days,
        )
        show_confirm(
            self.app,
            self,
            prune_log_prompt(len(writable), total, days),
            "prune_logs",
            {"paths": writable, "size": total, "denied": denied},
        )

    @on(ConfirmPrompt.Result)
    def on_confirm_prompt_result(self, event):
        if not event.confirmed or event.action != "prune_logs":
            return
        paths = event.payload["paths"]
        logger = logging.getLogger("kontiki_tui")
        try:
            remove_log_files(paths)
        except OSError as exc:
            logger.error("Prune logs failed: %s", exc, exc_info=True)
            self.app._show_error_prompt("Could not delete log files: %s" % exc)
            return
        logger.info("Deleted %s log file(s)", len(paths))
        message = prune_log_done(len(paths), event.payload["size"])
        denied = event.payload["denied"]
        if denied:
            message = "%s. %s not writable" % (message, denied)
        self.app._show_info_prompt(message)
