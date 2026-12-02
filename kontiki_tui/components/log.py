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
        def __init__(self, pattern, exclude_noise):
            super().__init__()
            self.pattern = pattern
            self.exclude_noise = exclude_noise

    def __init__(self, id_="log"):
        super().__init__(id=id_)
        self.border_title = "Logs"
        self.group_filter_select = None

    def compose(self):
        rich = RichLog(id="logs", highlight=True, auto_scroll=True, markup=True)
        label, select = make_group_filter_select(self.app, "logs_group_filter")
        self.group_filter_select = select
        yield Vertical(
            Horizontal(
                Input(placeholder="Pattern to search", id="pattern_input"),
                Label("exclude noise:", id="noise_label"),
                Switch(value=False, id="noise_switch"),
                label,
                select,
                id="pattern_horizontal",
            ),
            rich,
            id="log_vertical",
        )

    def on_input_changed(self, event: Input.Changed) -> None:
        exclude_noise = self.query_one("#noise_switch", Switch).value
        self.post_message(self.UpdateLog(event.value.strip(), exclude_noise))

    def on_switch_changed(self, event):
        value = self.query_one("#pattern_input", Input).value
        self.post_message(self.UpdateLog(value.strip(), event.value))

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
        pattern_input = self.query_one("#pattern_input", Input).value
        exclude_noise = self.query_one("#noise_switch", Switch).value
        self.post_message(self.UpdateLog(pattern_input.strip(), exclude_noise))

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
