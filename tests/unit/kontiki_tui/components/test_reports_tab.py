import asyncio
from pathlib import Path

from kontiki.messaging import RpcClientError, RpcTimeoutError
from textual.app import App
from textual.containers import Container
from textual.widgets import Button

from kontiki_tui.backend.services import MONITOR_SERVICE_NAME
from kontiki_tui.components.reports import RefineDialog, ReportsTab

_CSS = Path(__file__).resolve().parents[4] / "kontiki_tui" / "app.css"

RUN = "3f2a1c8e-9b0d-4aaa-8bbb-cccccccccccc"
PENDING = "dddddddd-dddd-dddd-dddd-dddddddddddd"


def _summary(
    run_id, origin, kind, status, name=None, window=None, prompt="", tokens=None
):
    scope = {"kind": kind}
    if name is not None:
        scope["name"] = name
    return {
        "id": run_id,
        "at": "2026-12-06T08:00:00Z",
        "origin": origin,
        "scope": scope,
        "window": window,
        "status": status,
        "prompt": prompt,
        "tokens": tokens,
    }


def _detail(summary, synthesis="", code=None, message=None):
    report = dict(summary)
    report["synthesis"] = synthesis
    report["code"] = code
    report["message"] = message
    return report


class _Messenger:
    def __init__(self):
        self.calls = []
        self.reports = []
        self.details = {}
        self.fail = None

    async def call(self, service, method, **kwargs):
        self.calls.append((service, method, kwargs))
        if self.fail is not None:
            raise self.fail
        if method == "list_reports":
            return list(self.reports)
        if method == "get_report":
            return self.details[kwargs["run_id"]]
        if method == "analyze":
            pending = _summary(
                PENDING, "manual", "system", "pending", window=kwargs["window"]
            )
            self.reports.insert(0, pending)
            self.details[PENDING] = _detail(pending, synthesis=None)
            return {"id": PENDING}
        if method == "refine":
            parent = self.details[kwargs["run_id"]]
            child = _summary(
                PENDING,
                "refine",
                parent["scope"]["kind"],
                "pending",
                name=parent["scope"].get("name"),
                window=parent["window"],
                prompt=kwargs["instructions"],
            )
            child["parent_id"] = kwargs["run_id"]
            self.reports.insert(0, child)
            detail = _detail(child, synthesis=None)
            detail["parent_id"] = kwargs["run_id"]
            self.details[PENDING] = detail
            return {"id": PENDING}
        if method == "delete_report":
            run_id = kwargs["run_id"]
            self.reports = [report for report in self.reports if report["id"] != run_id]
            self.details.pop(run_id, None)
            return {}
        raise AssertionError(method)


class _Services:
    def __init__(self, raw):
        self.raw = raw

    async def get_services(self):
        return self.raw

    async def list_registration_groups(self):
        return ["earth", "moon"]


class _Host(App):
    CSS_PATH = str(_CSS)

    def __init__(self, messenger, services):
        super().__init__()
        self.group_filter = "all"
        self._syncing_group_filter = 0
        self.messenger = messenger
        self.services = services
        self.reports_service = MONITOR_SERVICE_NAME
        self.conf = {"export": {"directory": "/tmp/kontiki-tui-exports"}}
        self.errors = []

    def _show_error_prompt(self, message, timeout=5.0):
        self.errors.append(message)

    def compose(self):
        yield ReportsTab(id_="reports")
        yield Container(id="prompt-area")


def _run(coro):
    asyncio.run(coro)


def test_reports_tab_analyze_starts_without_confirmation():
    system = _summary(RUN, "auto", "system", "ready")
    earth = _summary(
        "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        "manual",
        "group",
        "ready",
        name="earth",
        window="6h",
    )
    messenger = _Messenger()
    messenger.reports = [earth, system]
    messenger.details[RUN] = _detail(system, synthesis="## Mesh\n\nThe mesh held.")
    messenger.details[earth["id"]] = _detail(earth, synthesis="Earth only.")
    raw = {
        "billing": {
            "i1": {"status": "active", "metadata": {"group": "moon"}},
        }
    }
    app = _Host(messenger, _Services(raw))

    async def scenario():
        async with app.run_test() as pilot:
            tab = app.query_one(ReportsTab)
            assert tab.query(Button).first().variant == "primary"
            await tab.update_table()
            await pilot.pause()
            assert tab._selected_id == RUN
            assert "The mesh held." in tab.body_view.source
            assert tab.body_view.query("MarkdownHeader")

            tab.query_one("#analyze_instructions").value = "  focus on the mesh  "
            await pilot.click("#analyze_button")
            await pilot.pause()
            assert not app.query("ConfirmPrompt")
            analyze = [call for call in messenger.calls if call[1] == "analyze"]
            assert analyze[-1][0] == MONITOR_SERVICE_NAME
            sent = dict(analyze[-1][2])
            flow_id = sent.pop("flow_id")
            assert len(flow_id) == 12
            assert sent == {
                "scope": {"kind": "system"},
                "window": "24h",
                "instructions": "focus on the mesh",
            }
            assert "question" not in sent
            assert tab._selected_id == PENDING
            assert "Run dddddddddddd in progress." in tab.body_view.source

            tab.action_export_report()
            assert app.errors == ["No report selected"]

    _run(scenario())


def test_reports_table_shows_the_mission_and_the_token_total():
    mission = "Regarde les flux du mesh, les exceptions ouvertes et les files. " * 4
    ready = _summary(RUN, "auto", "system", "ready", prompt=mission, tokens=18420)
    pending = _summary(
        PENDING, "manual", "system", "pending", window="1h", prompt="   ", tokens=None
    )
    messenger = _Messenger()
    messenger.reports = [pending, ready]
    messenger.details[RUN] = _detail(ready, synthesis="Held.")
    messenger.details[PENDING] = _detail(pending, synthesis=None)
    app = _Host(messenger, _Services({}))

    async def scenario():
        async with app.run_test() as pilot:
            tab = app.query_one(ReportsTab)
            await tab.update_table()
            await pilot.pause()
            labels = [
                column.label.plain for column in tab.reports_table.ordered_columns
            ]
            assert labels == [
                "Date",
                "Instructions",
                "Origin",
                "Scope",
                "Window",
                "Status",
                "Tokens",
            ]
            pending_row = tab.reports_table.get_row_at(0)
            ready_row = tab.reports_table.get_row_at(1)
            assert pending_row[0] == "2026-12-06"
            assert pending_row[1] == ""
            assert pending_row[6].plain == ""
            assert ready_row[1].endswith("…")
            assert len(ready_row[1]) < len(mission)
            assert ready_row[6].plain == "18420"

    _run(scenario())


def test_refine_opens_for_a_ready_report_and_starts_the_run():
    mission = "Lis le mesh."
    ready = _summary(RUN, "auto", "system", "ready", prompt=mission, tokens=18420)
    messenger = _Messenger()
    messenger.reports = [ready]
    messenger.details[RUN] = _detail(ready, synthesis="Rien à signaler.")
    app = _Host(messenger, _Services({}))

    async def scenario():
        async with app.run_test() as pilot:
            tab = app.query_one(ReportsTab)
            await tab.update_table()
            await pilot.pause()
            tab.reports_table.focus()
            await pilot.press("m")
            await pilot.pause()
            dialog = app.screen
            assert isinstance(dialog, RefineDialog)
            assert not dialog.query("#refine_mission")
            label = dialog.query_one("Label")
            field = dialog.query_one("#refine_instructions")
            refine = dialog.query_one("#refine_submit")
            cancel = dialog.query_one("#refine_cancel")
            assert cancel.variant == "error"
            actions = dialog.query_one("#refine_actions")
            assert field.region.y >= label.region.bottom + 1
            assert refine.region.x == actions.region.x
            assert cancel.region.right == actions.content_region.right

            await pilot.click("#refine_submit")
            await pilot.pause()
            assert isinstance(app.screen, RefineDialog)
            assert dialog.query_one("#refine_error").content == (
                "Instructions are empty."
            )
            assert [call for call in messenger.calls if call[1] == "refine"] == []

            dialog.query_one("#refine_instructions").text = "  Vérifie le trou.  "
            await pilot.pause(0.3)
            await pilot.click("#refine_submit")
            await pilot.pause()
            refine = [call for call in messenger.calls if call[1] == "refine"]
            sent = dict(refine[-1][2])
            sent.pop("flow_id")
            assert sent == {"run_id": RUN, "instructions": "Vérifie le trou."}
            assert tab._selected_id == PENDING
            assert "Parent 3f2a1c8e9b0d" in tab.body_view.source
            assert "Run dddddddddddd in progress." in tab.body_view.source
            assert tab.reports_table.get_row_at(0)[2].plain == "refine"

    _run(scenario())


def test_refine_refuses_a_report_that_is_not_ready():
    pending = _summary(PENDING, "manual", "system", "pending", window="1h")
    messenger = _Messenger()
    messenger.reports = [pending]
    messenger.details[PENDING] = _detail(pending, synthesis=None)
    app = _Host(messenger, _Services({}))

    async def scenario():
        async with app.run_test() as pilot:
            tab = app.query_one(ReportsTab)
            await tab.update_table()
            await pilot.pause()
            tab.reports_table.focus()
            await pilot.press("m")
            await pilot.pause()
            assert app.errors == ["Report is not ready."]
            assert not isinstance(app.screen, RefineDialog)
            assert [call for call in messenger.calls if call[1] == "refine"] == []

            messenger.reports = []
            await tab.update_table()
            await pilot.pause()
            tab.reports_table.focus()
            await pilot.press("m")
            await pilot.pause()
            assert app.errors[-1] == "No report selected"

    _run(scenario())


def test_delete_removes_a_finished_report_after_confirmation():
    ready = _summary(RUN, "auto", "system", "ready", prompt="Read the mesh.")
    messenger = _Messenger()
    messenger.reports = [ready]
    messenger.details[RUN] = _detail(ready, synthesis="Held.")
    app = _Host(messenger, _Services({}))

    async def scenario():
        async with app.run_test() as pilot:
            tab = app.query_one(ReportsTab)
            await tab.update_table()
            await pilot.pause()
            tab.reports_table.focus()
            await pilot.press("d")
            await pilot.pause()
            assert app.query("ConfirmPrompt")
            await pilot.press("y")
            await pilot.pause()
            delete = [call for call in messenger.calls if call[1] == "delete_report"]
            assert delete[-1][2] == {"run_id": RUN}
            assert tab._visible == []
            assert tab.body_view.source == "No report."

    _run(scenario())


def test_delete_refuses_a_pending_report():
    pending = _summary(PENDING, "manual", "system", "pending", window="1h")
    messenger = _Messenger()
    messenger.reports = [pending]
    messenger.details[PENDING] = _detail(pending, synthesis=None)
    app = _Host(messenger, _Services({}))

    async def scenario():
        async with app.run_test() as pilot:
            tab = app.query_one(ReportsTab)
            await tab.update_table()
            await pilot.pause()
            tab.reports_table.focus()
            await pilot.press("d")
            await pilot.pause()
            assert app.errors == ["Report is not ready."]
            assert not app.query("ConfirmPrompt")
            assert [
                call for call in messenger.calls if call[1] == "delete_report"
            ] == []

    _run(scenario())


def test_reports_tab_shows_the_unreachable_error():
    system = _summary(RUN, "auto", "system", "ready")
    messenger = _Messenger()
    messenger.reports = [system]
    messenger.details[RUN] = _detail(system, synthesis="Held.")
    app = _Host(messenger, _Services({}))

    async def scenario():
        async with app.run_test() as pilot:
            tab = app.query_one(ReportsTab)
            await tab.update_table()
            await pilot.pause()
            assert "Held." in tab.body_view.source

            messenger.fail = RpcTimeoutError("list_reports")
            await tab.update_table()
            await pilot.pause()
            assert tab.body_view.source == "kontiki-monitor unreachable"

    _run(scenario())


def test_reports_tab_shows_analysis_disabled():
    messenger = _Messenger()
    messenger.fail = RpcClientError(
        "list_reports", "ANALYSIS_DISABLED", "Analysis is disabled."
    )
    app = _Host(messenger, _Services({}))

    async def scenario():
        async with app.run_test() as pilot:
            tab = app.query_one(ReportsTab)
            await tab.update_table()
            await pilot.pause()
            assert tab.body_view.source == "Analysis is disabled."

    _run(scenario())


def test_reports_tab_follows_the_group_and_shows_an_empty_journal():
    system = _summary(RUN, "auto", "system", "ready")
    moon = _summary(
        "cccccccc-cccc-cccc-cccc-cccccccccccc",
        "auto",
        "service",
        "ready",
        name="catalog",
    )
    messenger = _Messenger()
    messenger.reports = [moon, system]
    messenger.details[RUN] = _detail(system, synthesis="Held.")
    messenger.details[moon["id"]] = _detail(moon, synthesis="Moon.")
    raw = {
        "catalog": {
            "i1": {"status": "stopped", "metadata": {"group": "moon"}},
        }
    }
    app = _Host(messenger, _Services(raw))
    app.group_filter = "earth"

    async def scenario():
        async with app.run_test() as pilot:
            tab = app.query_one(ReportsTab)
            await tab.update_table()
            await pilot.pause()
            assert [report["id"] for report in tab._visible] == [RUN]
            assert tab._selected_id == RUN

            messenger.reports = []
            app.group_filter = "moon"
            await tab.update_table()
            await pilot.pause()
            assert tab.body_view.source == "No report."

    _run(scenario())
