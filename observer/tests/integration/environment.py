import asyncio
import shutil
import tempfile
from pathlib import Path

from kontiki.testing import MockServiceManager, MockServiceRunner
from mocks import (
    MOCK_CONFIG,
    AiMock,
    RegistryMock,
    install_session_gate,
    queue_registry_returns,
    reset_mocks,
)

LOG_DIR = Path("logs/integration")


def before_all(context):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    context.manager = MockServiceManager(log_file=str(LOG_DIR / "mock_services.log"))
    context.manager.add(RegistryMock, MOCK_CONFIG)
    context.manager.add(AiMock, MOCK_CONFIG)
    context.runner = MockServiceRunner(context.manager)
    context.runner.start()
    if not context.runner.ready_event.wait(timeout=15):
        raise RuntimeError("MockServiceRunner failed to start")
    install_session_gate(context.manager)


def before_scenario(context, scenario):
    context.current_dir = tempfile.mkdtemp(prefix="kontiki-observer-")
    context.bindings = {}
    context.container = None
    context.service_log_path = None
    context.last_rpc_result = None
    context.last_rpc_error = None
    context.registry_seen = 0
    context.ai_seen = 0
    reset_mocks()
    tags = getattr(scenario, "effective_tags", scenario.tags)
    AiMock.refuse = "session_unavailable" in tags
    queue_registry_returns(scenario)


def after_scenario(context, scenario):
    _ = scenario
    try:
        container = context.container
        if container is not None:
            future = asyncio.run_coroutine_threadsafe(
                container.stop(), context.runner.loop
            )
            future.result(timeout=20)
    finally:
        context.container = None
        if context.current_dir:
            shutil.rmtree(context.current_dir, ignore_errors=True)
            context.current_dir = None


def after_all(context):
    context.runner.stop()
