from textual.widgets import Static, TabbedContent

from kontiki_tui.components.entrypoints import EntrypointsTab
from kontiki_tui.components.events import EventsTab
from kontiki_tui.components.exceptions import ExceptionsTab
from kontiki_tui.components.flows import FlowsTab
from kontiki_tui.components.incidents import IncidentsTab
from kontiki_tui.components.log import LogTab
from kontiki_tui.components.replay import ReplayTab
from kontiki_tui.components.reports import ReportsTab
from kontiki_tui.components.services import ServicesTab
from kontiki_tui.components.settings import SettingsTab
from kontiki_tui.components.silences import SilencesTab

# -----------------------------------------------------------------------------


class KontikiTabs(Static):
    class KontikiContent(TabbedContent):
        def __init__(self):
            super().__init__(
                "Services",
                "Flows",
                "Events",
                "Logs",
                "Alerts",
                "AI Analysis",
                "Exceptions",
                "Entrypoints",
                "Replay",
                "Silences",
                "Settings",
                id="kontiki_tabs",
            )

    def __init__(self):
        super().__init__(id="commands")

    def compose(self):
        with self.KontikiContent():
            yield ServicesTab(id_="services")
            yield FlowsTab(id_="flows")
            yield EventsTab(id_="events")
            yield LogTab(id_="log")
            yield IncidentsTab(id_="incidents")
            yield ReportsTab(id_="reports")
            yield ExceptionsTab(id_="exceptions")
            yield EntrypointsTab(id_="entrypoints")
            yield ReplayTab(id_="replay")
            yield SilencesTab(id_="silences")
            yield SettingsTab(id_="settings")
