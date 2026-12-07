import json
import threading

from kontiki.messaging import Messenger, on_event, rpc, rpc_error
from kontiki.messaging.common import KONTIKI_SESSION_OPEN_RPC
from kontiki.testing import MockService

REGISTRY_NAME = "ServiceRegistry"
AI_NAME = "kontiki-ai"

MOCK_CONFIG = {
    "kontiki": {
        "amqp": {"url": "amqp://guest:guest@localhost/"},
        "http": {"disable": True},
        "registration": {"disable": True},
    }
}


class RegistryMock(MockService):
    name = REGISTRY_NAME
    _lock = threading.Lock()
    calls = []
    returns = []

    @rpc
    async def get_services(self):
        return _answer("get_services", {})

    @rpc
    async def get_events(self):
        return _answer("get_events", {})

    @rpc
    async def get_exceptions(self):
        return _answer("get_exceptions", {})

    @rpc
    async def list_failed_messages(self, service_name, name, limit):
        return _answer(
            "list_failed_messages",
            {"service_name": service_name, "name": name, "limit": limit},
        )


class AiMock(MockService):
    name = AI_NAME
    messenger = Messenger()
    _lock = threading.Lock()
    sessions = []
    refuse = False

    @on_event("ai.run.requested", in_session=True, include_headers=True)
    async def on_requested(self, payload, _headers=None):
        _record_request(payload, _headers or {})


def reset_mocks():
    with RegistryMock._lock:
        RegistryMock.calls = []
        RegistryMock.returns = []
    with AiMock._lock:
        AiMock.sessions = []
    AiMock.refuse = False


def snapshot_calls():
    with RegistryMock._lock:
        return list(RegistryMock.calls)


def snapshot_sessions():
    with AiMock._lock:
        return list(AiMock.sessions)


def queue_registry_returns(scenario):
    steps = []
    if scenario.background:
        steps.extend(scenario.background.steps)
    steps.extend(scenario.steps)
    prefix = "ServiceRegistry returns the following result for "
    queued = []
    for step in steps:
        if not step.name.startswith(prefix):
            continue
        method = step.name[len(prefix) :]
        queued.append((method, json.loads(step.text)))
    with RegistryMock._lock:
        RegistryMock.returns.extend(queued)


def install_session_gate(manager):
    container, _instance = manager.mocks[AI_NAME]
    installed = 0
    for rpc_task in container.amqp_consumer.rpc_tasks:
        if rpc_task.name != KONTIKI_SESSION_OPEN_RPC:
            continue
        original = rpc_task.task

        async def gate(container, *args, _original=original, **kwargs):
            if AiMock.refuse:
                return rpc_error("UNAVAILABLE", "Session refused.")
            return await _original(container, *args, **kwargs)

        rpc_task.task = gate
        installed += 1
    if not installed:
        raise RuntimeError("session open RPC is not registered on kontiki-ai")


def _answer(method, kwargs):
    with RegistryMock._lock:
        RegistryMock.calls.append({"method": method, "kwargs": kwargs})
        if not RegistryMock.returns:
            raise RuntimeError("no queued result for {}".format(method))
        expected, value = RegistryMock.returns.pop(0)
        if expected != method:
            raise RuntimeError(
                "queued result for {} but {} was called".format(expected, method)
            )
        return value


def _record_request(payload, headers):
    recorded = {
        "payload": payload,
        "ref": payload["ref"],
        "session_id": _header(headers, "session_id"),
        "instance_id": _header(headers, "instance_id"),
    }
    with AiMock._lock:
        AiMock.sessions.append(recorded)


def _header(headers, name):
    value = headers[name]
    if isinstance(value, bytes):
        return value.decode()
    return value
