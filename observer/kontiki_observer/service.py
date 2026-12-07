from typing import Literal

from kontiki.messaging import Messenger, on_event, rpc
from kontiki.task.task import task

from kontiki_observer import SERVICE_NAME
from kontiki_observer.config import ServiceConfig
from kontiki_observer.journal import JournalDelegate
from kontiki_observer.models import Scope
from kontiki_observer.registry import RegistryDelegate


class Service:
    name = SERVICE_NAME
    config_model = ServiceConfig
    messenger = Messenger()
    registry = RegistryDelegate(messenger)
    journal = JournalDelegate(messenger, registry)

    # ----- Journal RPCs -----

    @task(cron="app.cron", use_config=True)
    async def auto(self):
        """Start the system auto reading from the last ready cursor."""
        await self.journal.open_run(origin="auto")

    @rpc
    async def analyze(
        self,
        scope: Scope,
        window: Literal["1h", "6h", "24h", "7d"],
        instructions: str,
    ):
        """Start a manual reading for one scope and window."""
        return await self.journal.open_run(
            origin="manual",
            scope=scope,
            window=window,
            instructions=instructions,
        )

    @on_event("ai.run.completed", in_session=True)
    async def on_completed(self, payload):
        """Finish a pending run from a successful AI result."""
        await self.journal.complete(payload)

    @on_event("ai.run.failed", in_session=True)
    async def on_failed(self, payload):
        """Mark a pending run failed from the AI session."""
        await self.journal.fail(payload)

    @rpc
    async def list_reports(self):
        """List journal reports, newest first."""
        return self.journal.list_reports()

    @rpc
    async def get_report(self, run_id: str):
        """Return one journal report by id."""
        return self.journal.get_report(run_id)

    @task(interval="app.recover_interval_seconds", immediate=True)
    async def recover(self):
        """Fail a run whose session never returns, so the next auto can start."""
        await self.journal.expire()

    # ----- Registry RPCs ----- #

    @rpc
    async def census(self, scope: Scope, since: str | None, until: str | None):
        """List live instances in scope for a covered period."""
        return await self.registry.census(scope, since, until)

    @rpc
    async def exceptions(self, scope: Scope, since: str | None, until: str | None):
        """List exceptions in scope for a covered period."""
        return await self.registry.exceptions(scope, since, until)

    @rpc
    async def flows(self, scope: Scope, since: str | None, until: str | None):
        """Summarise flows that touch the scope in a covered period."""
        return await self.registry.flows(scope, since, until)

    @rpc
    async def flow(self, _id: str):
        """Return the hop tree of one flow without its context bodies."""
        return await self.registry.flow(_id)

    @rpc
    async def log(self, _id: str):
        """Return the log lines of one flow."""
        return await self.registry.log(_id)

    @rpc
    async def logs(self, scope: Scope, since: str | None, until: str | None):
        """Return log lines in scope for a period."""
        return await self.registry.logs(scope, since, until)

    @rpc
    async def failed_queues(self, scope: Scope):
        """List competing failed-queue counts in scope."""
        return await self.registry.failed_queues(scope)
