import getpass
import logging
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Type

from kontiki.messaging import Messenger, RpcClientError, RpcServerError, RpcTimeoutError
from textual import on, work
from textual.app import App
from textual.binding import Binding
from textual.containers import Container
from textual.widgets import Footer, Header, RichLog, TabbedContent, TabPane

from kontiki_tui.backend.log import get_log
from kontiki_tui.backend.reports import find_observer
from kontiki_tui.backend.services import Services
from kontiki_tui.components.entrypoints import EntrypointsTab
from kontiki_tui.components.events import EventsTab
from kontiki_tui.components.exceptions import ExceptionsTab
from kontiki_tui.components.flows import FlowsTab
from kontiki_tui.components.group_filter import (
    GroupFilterChanged,
    current_group_filter,
    refresh_group_filter_options,
    sync_group_filter_selects,
)
from kontiki_tui.components.incidents import IncidentsTab
from kontiki_tui.components.log import LogTab, render_log_output
from kontiki_tui.components.prompt import ErrorPrompt, InfoPrompt, Prompt, WarningPrompt
from kontiki_tui.components.replay import ReplayTab
from kontiki_tui.components.reports import ReportsTab
from kontiki_tui.components.services import ServicesTab
from kontiki_tui.components.settings import SettingsTab
from kontiki_tui.components.silences import SilencesTab
from kontiki_tui.components.tabs import KontikiTabs
from kontiki_tui.config import CONF_FILE, load

# -----------------------------------------------------------------------------

# Application file logging (debugging); normal app output is the TUI.
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    filename="kontiki_tui.log",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# -----------------------------------------------------------------------------


def _select_css_path() -> str:
    user_css = Path.home() / ".config" / "kontiki_tui.tcss"
    pkg_css = Path(__file__).with_name("app.css")

    if user_css.is_file():
        return str(user_css)
    if pkg_css.is_file():
        return str(pkg_css)

    # No CSS found: log a clear error and exit cleanly.
    msg = (
        "No CSS file found for kontiki_tui UI.\n"
        f"Expected either '{user_css}' or '{pkg_css}'.\n"
        "Please create one of these files (you can copy the packaged app.css "
        "into ~/.config/kontiki_tui.tcss) and retry."
    )
    logging.getLogger("kontiki_tui").error(msg)
    raise SystemExit(msg)


class KontikiTuiApp(App):
    CSS_PATH = _select_css_path()

    BINDINGS = [
        Binding(key="q", action="quit", description="Quit the app"),
    ]

    def __init__(self):
        super().__init__()
        self.messenger = None
        self.console_messenger = None
        self._amqp_url = None
        self.conf = {}
        self.services = None
        self.reports_service = None
        self._reports_tab_added = False
        # Session group filter (Selects sync on this).
        self.group_filter = "all"
        self._syncing_group_filter = 0

    async def action_quit(self) -> None:
        await self._stop_messenger(self.messenger)
        await self._stop_messenger(self.console_messenger)
        self.exit()

    async def _stop_messenger(self, messenger):
        if messenger is None:
            return
        try:
            await messenger.stop()
        except Exception as e:
            logging.getLogger("kontiki_tui").warning(
                "Error while stopping messenger: %s", e, exc_info=True
            )

    def compose(self):
        yield Header(show_clock=True)
        yield KontikiTabs()
        yield Container(id="prompt-area")
        yield Footer(id="app_footer")  # type: ignore[attr-defined]

    def _show_prompt(
        self,
        message: str,
        timeout: float = 5.0,
        prompt_type: Type[Prompt] = ErrorPrompt,
    ) -> None:
        logger = logging.getLogger("kontiki_tui")
        try:
            prompt_area = self.query_one("#prompt-area")
            prompt_area.remove_children()
            prompt_area.mount(prompt_type(message, timeout))
            logger.info(f"{prompt_type.__name__} shown: {message}")
        except Exception as e:
            logger.error(
                f"Could not display {prompt_type.__name__} in prompt: {e}",
                exc_info=True,
            )

    def _show_error_prompt(self, message: str, timeout: float = 5.0) -> None:
        self._show_prompt(message, timeout, ErrorPrompt)

    def _show_warning_prompt(self, message: str, timeout: float = 5.0) -> None:
        self._show_prompt(message, timeout, WarningPrompt)

    def _show_info_prompt(self, message: str, timeout: float = 5.0) -> None:
        self._show_prompt(message, timeout, InfoPrompt)

    def _show_sticky_info(self, message: str) -> None:
        """Info banner that stays until Escape."""
        self._show_prompt(message, None, InfoPrompt)

    @work(thread=True, exclusive=True, exit_on_error=False)
    def load_logs_worker(
        self, pattern: str, exclude_noise: bool, max_lines, log_files: list = None
    ) -> None:
        """Background worker to load logs without blocking the UI."""
        logger = logging.getLogger("kontiki_tui")
        try:
            logger.info(
                "load_logs_worker started (pattern=%r, exclude_noise=%s, max_lines=%s)",
                pattern,
                exclude_noise,
                max_lines,
            )
            logs_conf = self.conf.get("logs", {})
            log_folder = logs_conf.get("directory")
            if not log_folder:
                logger.error("Log directory not configured under 'logs.directory'")
                return

            filter_out = logs_conf.get("filter-out", []) if exclude_noise else []

            raw_output = get_log(
                pattern,
                log_folder,
                filter_out,
                max_lines=max_lines,
                log_files=log_files,
            )

            def update_ui() -> None:
                try:
                    log_tab = self.query_one("#log", LogTab)
                    log_widget = log_tab.query_one("#logs", RichLog)
                    render_log_output(raw_output, pattern, log_widget)
                except Exception as e:
                    logger.warning(f"Could not update logs view: {e}", exc_info=True)

            self.call_from_thread(update_ui)
            logger.info(
                "load_logs_worker finished (pattern=%r, exclude_noise=%s, "
                "max_lines=%s, bytes=%d)",
                pattern,
                exclude_noise,
                max_lines,
                len(raw_output),
            )
        except Exception as e:
            logger.warning(f"Error in load_logs_worker: {e}", exc_info=True)

    async def _init_from_conf(self):
        self.conf = load(CONF_FILE)
        self.query_one("#log", LogTab).apply_max_lines_default(self.conf)

        # Initialize AMQP messenger safely to avoid crashing on bad configuration.
        try:
            amqp_url = self.conf["amqp"]["url"]
        except Exception as e:
            logger.error(
                f"AMQP URL not configured correctly in conf file {CONF_FILE}: {e}",
                exc_info=True,
            )
            self._show_error_prompt(
                "AMQP URL is not configured correctly in kontiki_tui.yaml",
                timeout=10.0,
            )
            return False
        # Close existing messenger and recreate only if AMQP URL changed.
        old_url = self._amqp_url
        old_messenger = self.messenger
        url_changed = old_url is not None and old_url != amqp_url

        # Close existing messenger only if URL changed (or if we need to recreate).
        if old_messenger is not None and url_changed:
            logger.info(
                f"AMQP URL changed from '{old_url}' to '{amqp_url}', stopping "
                "existing messenger."
            )
            await self._stop_messenger(old_messenger)
            await self._stop_messenger(self.console_messenger)
            # Clear the reference after stopping
            self.messenger = None
            self.console_messenger = None

        # Create or re-create the messenger only if needed (no messenger yet,
        # or URL has changed).
        if old_messenger is None or url_changed:
            try:
                self.messenger = Messenger(
                    amqp_url=amqp_url,
                    standalone=True,
                    client_name="kontiki_tui",
                )
                await self.messenger.setup()
            except Exception as e:
                logger.error(
                    f"Failed to set up AMQP messenger with URL '{amqp_url}': {e}",
                    exc_info=True,
                )
                # Do not crash the TUI; instead, display a clear error to the user.
                self.messenger = None
                self._show_error_prompt(
                    f"Cannot connect to AMQP broker with URL: {amqp_url}",
                    timeout=10.0,
                )
                return False

        if self.console_messenger is None:
            try:
                self.console_messenger = Messenger(
                    amqp_url=amqp_url,
                    standalone=True,
                    client_name=getpass.getuser(),
                )
                await self.console_messenger.setup()
            except Exception as e:
                logger.error(
                    "Failed to set up console messenger with URL '%s': %s",
                    amqp_url,
                    e,
                    exc_info=True,
                )
                self.console_messenger = None
                self._show_error_prompt(
                    "Cannot open the console connection to the AMQP broker",
                    timeout=10.0,
                )

        # Remember the URL we successfully initialized with.
        self._amqp_url = amqp_url

        self.services = Services(self.messenger)
        await refresh_group_filter_options(self)
        await self._maybe_add_reports_tab()

        # Initialize focus for the default tab (View) after configuration load
        # to avoid focus conflicts during mount
        self.call_after_refresh(self._init_default_tab_focus)

        return True

    async def on_mount(self):
        self.title = "KontikiTUI"
        self.sub_title = package_version("kontiki-tui")

        await self._init_from_conf()

    def _init_default_tab_focus(self) -> None:
        """Initialize focus for the default tab (View) at startup."""
        try:
            service_tab = self.query_one("#services", ServicesTab)
            if service_tab.services_table is not None:
                service_tab.services_table.focus()
        except Exception as e:
            logging.getLogger("kontiki_tui").warning(
                f"Could not initialize default tab focus: {e}", exc_info=True
            )

    @on(TabbedContent.TabActivated)
    async def on_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        tab_id = event.tab.id if hasattr(event.tab, "id") else None
        tab_label_raw = event.tab.label if hasattr(event.tab, "label") else None
        tab_label = str(tab_label_raw) if tab_label_raw is not None else None
        logging.getLogger("kontiki_tui").info(
            f"Tab activated: id={tab_id}, label={tab_label}"
        )

        if tab_label == "Services":
            services_tab = self.query_one("#services", ServicesTab)
            self.run_worker(services_tab.update_table(warn_orphans=True))
            if services_tab.services_table is not None:
                services_tab.services_table.focus()
        elif tab_label == "Entrypoints":
            entrypoints_tab = self.query_one("#entrypoints", EntrypointsTab)
            self.run_worker(entrypoints_tab.update_table())
            if entrypoints_tab.services_table is not None:
                entrypoints_tab.services_table.focus()
        elif tab_label == "Replay":
            replay_tab = self.query_one("#replay", ReplayTab)
            self.run_worker(replay_tab.update_table())
            if replay_tab.messages_table is not None:
                replay_tab.messages_table.focus()
        elif tab_label == "Alerts":
            incidents_tab = self.query_one("#incidents", IncidentsTab)
            self.run_worker(incidents_tab.update_table())
            if incidents_tab.incidents_table is not None:
                incidents_tab.incidents_table.focus()
        elif tab_label == "AI Analysis":
            reports_tab = self.query_one("#reports", ReportsTab)
            self.run_worker(reports_tab.update_table())
            if reports_tab.reports_table is not None:
                reports_tab.reports_table.focus()
        elif tab_label == "Flows":
            flows_tab = self.query_one("#flows", FlowsTab)
            self.run_worker(flows_tab.update_table())
            if flows_tab.flows_table is not None:
                flows_tab.flows_table.focus()
        elif tab_label == "Events":
            events_tab = self.query_one("#events", EventsTab)
            self.run_worker(events_tab.update_table())
            if events_tab.events_table is not None:
                events_tab.events_table.focus()
        elif tab_label == "Exceptions":
            exceptions_tab = self.query_one("#exceptions", ExceptionsTab)
            self.run_worker(exceptions_tab.update_table())
            if exceptions_tab.exceptions_table is not None:
                exceptions_tab.exceptions_table.focus()
        elif tab_label == "Logs":
            log_tab = self.query_one("#log", LogTab)
            self.run_worker(self._refresh_logs_tab(log_tab))
            log_tab.query_one("#logs", RichLog).focus()
        elif tab_label == "Silences":
            silences_tab = self.query_one("#silences", SilencesTab)
            self.run_worker(silences_tab.update_table())
            if silences_tab.silences_table is not None:
                silences_tab.silences_table.focus()

    async def _maybe_add_reports_tab(self):
        """Insert AI Analysis before Exceptions when a live observer is registered."""
        if self._reports_tab_added or self.services is None:
            return
        try:
            raw_services = await self.services.get_services()
        except (RpcClientError, RpcServerError, RpcTimeoutError) as exc:
            logger.warning("reports discovery failed: %s", exc)
            return
        name = find_observer(raw_services)
        if not name:
            return
        tabbed = self.query_one("#kontiki_tabs", TabbedContent)
        exceptions = self.query_one("#exceptions", ExceptionsTab)
        await tabbed.add_pane(
            TabPane("AI Analysis", ReportsTab(id_="reports")),
            before=exceptions.parent.id,
        )
        self.reports_service = name
        self._reports_tab_added = True
        logger.info("AI Analysis tab for %s", name)

    async def _refresh_logs_tab(self, log_tab: LogTab) -> None:
        await log_tab.prepare_group_filter_options()
        log_tab.action_refresh_logs()

    def _refresh_active_group_filtered_tab(self) -> None:
        """Refresh only the visible tab (avoids concurrent registry RPC storms).

        TabbedContent.active is the auto TabPane id (``tab-1``, …), not the
        child widget id (``services``). Resolve via the active pane's child.
        """
        tabbed = self.query_one("#kontiki_tabs", TabbedContent)
        pane = tabbed.active_pane
        if pane is None:
            return
        if pane.query(ServicesTab):
            self.run_worker(self.query_one("#services", ServicesTab).update_table())
        elif pane.query(EntrypointsTab):
            self.run_worker(
                self.query_one("#entrypoints", EntrypointsTab).update_table()
            )
        elif pane.query(ReplayTab):
            self.run_worker(self.query_one("#replay", ReplayTab).update_table())
        elif pane.query(IncidentsTab):
            self.run_worker(self.query_one("#incidents", IncidentsTab).update_table())
        elif pane.query(ReportsTab):
            self.run_worker(self.query_one("#reports", ReportsTab).update_table())
        elif pane.query(FlowsTab):
            self.run_worker(self.query_one("#flows", FlowsTab).update_table())
        elif pane.query(EventsTab):
            self.run_worker(self.query_one("#events", EventsTab).update_table())
        elif pane.query(ExceptionsTab):
            self.run_worker(self.query_one("#exceptions", ExceptionsTab).update_table())
        elif pane.query(LogTab):
            self.run_worker(self._refresh_logs_tab(self.query_one("#log", LogTab)))
        elif pane.query(SilencesTab):
            self.run_worker(self.query_one("#silences", SilencesTab).update_table())

    @on(GroupFilterChanged)
    async def on_group_filter_changed(self, event: GroupFilterChanged) -> None:
        """Keep session filter + all Selects in sync, then refresh the active tab."""
        value = str(event.group_filter).strip() or "all"
        if value == self.group_filter:
            sync_group_filter_selects(self, value)
            return
        self.group_filter = value
        sync_group_filter_selects(self, value)
        logging.getLogger("kontiki_tui").info("group_filter session set to %r", value)
        # Only the active tab: refreshing all four in parallel caused Select
        # resets to "all" and kontiki "Response … already handled" warnings.
        self._refresh_active_group_filtered_tab()

    @on(LogTab.UpdateLog)
    def on_update_log(self, event: LogTab.UpdateLog) -> None:
        """Start log loading in background without blocking the UI."""
        logger = logging.getLogger("kontiki_tui")
        try:
            log_tab = self.query_one("#log", LogTab)
            log_widget = log_tab.query_one("#logs", RichLog)
            log_widget.clear()
            log_widget.write("Loading logs...")
            # Resolve group-filtered file list async, then launch thread worker.
            self.run_worker(
                self._start_log_worker(
                    event.pattern, event.exclude_noise, event.max_lines
                )
            )
        except Exception as e:
            logger.warning(f"Could not start log worker: {e}", exc_info=True)

    async def _start_log_worker(
        self, pattern: str, exclude_noise: bool, max_lines
    ) -> None:
        """Resolve log files for the current group_filter
        then start the thread worker."""
        logger = logging.getLogger("kontiki_tui")
        logs_conf = self.conf.get("logs", {})
        log_folder = logs_conf.get("directory")
        log_files = None

        if log_folder and self.services is not None:
            group_filter = current_group_filter(self)
            try:
                log_files = await self.services.get_log_files_for_group(
                    log_folder, group_filter
                )
                logger.info(
                    "Log files for group_filter=%r: %d file(s)",
                    group_filter,
                    len(log_files),
                )
            except Exception as e:
                logger.warning(
                    "Could not resolve log files for group filter: %s", e, exc_info=True
                )
                log_files = None  # fall back to full folder

        self.load_logs_worker(pattern, exclude_noise, max_lines, log_files=log_files)

    @on(SettingsTab.SettingsSave)
    async def on_settings_save(self, event: SettingsTab.SettingsSave) -> None:
        """Handle Save & Reload from the Settings tab."""
        logger = logging.getLogger("kontiki_tui")
        try:
            # Write new YAML configuration to disk.
            with open(CONF_FILE, "w") as fid:
                fid.write(event.yaml)
            logger.info(f"Configuration saved to {CONF_FILE}")
        except Exception as e:
            logger.error(
                f"Error saving configuration to {CONF_FILE}: {e}", exc_info=True
            )
            self._show_error_prompt(f"Error saving configuration: {e}")
            return

        # Re-initialize the app from the updated configuration.
        success = await self._init_from_conf()
        if success:
            try:
                services_tab = self.query_one("#services", ServicesTab)
                self.run_worker(services_tab.update_table())
            except Exception as e:
                logger.warning(
                    f"Could not refresh services after reload: {e}",
                    exc_info=True,
                )
            self._show_info_prompt("Configuration reloaded successfully", timeout=3.0)
        # If initialization failed, _init_from_conf() already displayed an error message


def main():
    KontikiTuiApp().run()


if __name__ == "__main__":
    main()
