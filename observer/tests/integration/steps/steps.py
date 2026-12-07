import asyncio
import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import yaml
from behave import given, then, use_step_matcher, when
from kontiki.container import ServiceContainer
from kontiki.messaging import RpcClientError
from mocks import snapshot_calls, snapshot_sessions

from kontiki_observer import SERVICE_NAME
from kontiki_observer.service import Service

# Placeholders stay bound for the whole scenario.
# [SINCE:1h] is the until of that same object, minus the window.
# A completion names the auto run just started when its ref was not
# asserted on a publish.

WINDOWS = {"1h": 3600, "6h": 6 * 3600, "24h": 86400, "7d": 7 * 86400}
_KINDS = "RUN_ID|UNTIL"
_PLACEHOLDER = re.compile(r"\[(" + _KINDS + r")(?::([^\]]+))?\]")
_FULL = re.compile(r"^\[(" + _KINDS + r")(?::([^\]]+))?\]$")
_SINCE = re.compile(r"^\[SINCE:(1h|6h|24h|7d)\]$")
_RUN = re.compile(r"\[RUN_ID(?::([^\]]+))?\]")


def _token(kind, suffix):
    if suffix:
        return "{}:{}".format(kind, suffix)
    return kind


def _substitute(text, bindings):
    def repl(match):
        token = _token(match.group(1), match.group(2))
        if token not in bindings:
            raise AssertionError("unbound placeholder [{}]".format(token))
        return bindings[token]

    return _PLACEHOLDER.sub(repl, text)


def _since_matches(token, since, until):
    if not isinstance(since, str) or not isinstance(until, str):
        return False
    since_at = datetime.fromisoformat(since)
    until_at = datetime.fromisoformat(until)
    return since_at == until_at - timedelta(seconds=WINDOWS[token])


def _timestamp(value):
    if not isinstance(value, str) or value == "":
        return False
    datetime.fromisoformat(value)
    return True


def _match(expected, actual, bindings):
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or set(expected) != set(actual):
            return False
        for key, value in expected.items():
            since = _SINCE.match(value) if isinstance(value, str) else None
            if key == "since" and since:
                if not _since_matches(
                    since.group(1), actual.get("since"), actual.get("until")
                ):
                    return False
                continue
            if not _match(value, actual[key], bindings):
                return False
        return True
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            return False
        for item, found in zip(expected, actual):
            if not _match(item, found, bindings):
                return False
        return True
    if isinstance(expected, str):
        if expected == "[TIMESTAMP]":
            return _timestamp(actual)
        full = _FULL.match(expected)
        if full:
            if not isinstance(actual, str) or actual == "":
                return False
            token = _token(full.group(1), full.group(2))
            if token not in bindings:
                bindings[token] = actual
                return True
            return bindings[token] == actual
        return _substitute(expected, bindings) == actual
    return expected == actual


def _accept(context, expected, actual):
    trial = dict(context.bindings)
    if not _match(expected, actual, trial):
        return False
    context.bindings.clear()
    context.bindings.update(trial)
    return True


def _load_expected(context):
    text = context.text.replace("[CURRENT_DIR]", context.current_dir)
    return json.loads(text)


def _load_outgoing(context):
    text = context.text.replace("[CURRENT_DIR]", context.current_dir)
    text = _substitute(text, context.bindings)
    return json.loads(text)


def _dump(value):
    return json.dumps(value, indent=2, sort_keys=True, default=str)


def _log_text(context):
    path = context.service_log_path
    if not path or not Path(path).is_file():
        return ""
    return Path(path).read_text()


def _log_tail(context):
    lines = _log_text(context).splitlines()
    return "\n".join(lines[-80:])


def _fail(context, message):
    raise AssertionError("{}\n--- log ---\n{}".format(message, _log_tail(context)))


def _log_path(config):
    handlers = config.get("logging", {}).get("handlers", {})
    for handler in handlers.values():
        filename = handler.get("filename")
        if filename:
            return filename
    return None


def _run(context, coroutine, timeout):
    future = asyncio.run_coroutine_threadsafe(coroutine, context.runner.loop)
    return future.result(timeout=timeout)


async def _boot(config):
    container = ServiceContainer(
        Service,
        "0.1.0",
        [],
        False,
        config=config,
    )
    try:
        await container.setup()
        await container.start()
    except Exception:
        await container.stop()
        raise
    return container


def _bind_unbound_runs(context, text):
    tokens = []
    for match in _RUN.finditer(text):
        token = _token("RUN_ID", match.group(1))
        if token not in context.bindings and token not in tokens:
            tokens.append(token)
    if not tokens:
        return
    deadline = time.time() + 10
    while time.time() < deadline:
        used = set(context.bindings.values())
        unused = [
            item["ref"] for item in snapshot_sessions() if item["ref"] not in used
        ]
        newest_first = list(reversed(unused))
        if len(newest_first) >= len(tokens):
            bound = []
            for token, ref in zip(tokens, newest_first):
                context.bindings[token] = ref
                bound.append(ref)
            _mark_sessions(context, bound)
            return
        time.sleep(0.05)
    _fail(
        context,
        "no auto run to bind {}\nSessions: {}".format(
            tokens, _dump(snapshot_sessions())
        ),
    )


def _mark_sessions(context, refs):
    wanted = set(refs)
    for index, item in enumerate(snapshot_sessions()):
        if item["ref"] in wanted:
            context.ai_seen = max(context.ai_seen, index + 1)


def _wait_terminal(context, ref):
    needles = (
        "run ready id={}".format(ref),
        "run unusable id={}".format(ref),
        "run failed id={}".format(ref),
        "run terminal ignored ref={}".format(ref),
    )
    deadline = time.time() + 10
    while time.time() < deadline:
        text = _log_text(context)
        for needle in needles:
            if needle in text:
                return
        time.sleep(0.05)
    _fail(context, "run {} did not reach a terminal log line".format(ref))


async def _publish_reply(context, event_type, payload, session):
    container, _instance = context.manager.mocks["kontiki-ai"]
    await container.messenger.publish(
        "{}.{}".format(event_type, session["instance_id"]),
        payload,
        session_id=session["session_id"],
    )


def _return_on_session(context, event_type):
    _bind_unbound_runs(context, context.text)
    payload = _load_outgoing(context)
    ref = payload["ref"]
    session = None
    for item in reversed(snapshot_sessions()):
        if item["ref"] == ref:
            session = item
            break
    if session is None:
        sessions = snapshot_sessions()
        if not sessions:
            _fail(context, "no session for ref {}".format(ref))
        session = sessions[-1]
    _run(
        context,
        _publish_reply(context, event_type, payload, session),
        10,
    )
    _wait_terminal(context, ref)


@given('the file "{path}" contains')
def step_file(context, path):
    dest = Path(path.replace("[CURRENT_DIR]", context.current_dir))
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(context.text)


@given("the service is running with the following configuration")
def step_service(context):
    text = context.text.replace("[CURRENT_DIR]", context.current_dir)
    config = yaml.safe_load(text)
    context.service_log_path = _log_path(config)
    container = _run(context, _boot(config), 20)
    context.container = container
    if "Service setup completed" not in _log_text(context):
        _fail(context, "service did not log setup completion")


@when("I call the RPC {method} on the service with the following arguments")
def step_rpc(context, method):
    payload = _load_outgoing(context)
    try:
        context.last_rpc_result = context.runner.call(SERVICE_NAME, method, **payload)
        context.last_rpc_error = None
    except Exception as exc:
        context.last_rpc_result = None
        context.last_rpc_error = exc


@when("the reading cron runs")
def step_cron(context):
    _run(context, context.container.service_instance.auto(), 15)


@when("{seconds:d} seconds have passed")
def step_sleep(context, seconds):
    time.sleep(seconds)


@when("ServiceRegistry returns the following result for {method}")
def step_registry_returns(context, method):
    # The result was queued before the scenario, so the call could finish.
    _ = (context, method)


@when(
    "kontiki-ai returns the ai.run.completed event on the session "
    "with the following payload"
)
def step_completed(context):
    _return_on_session(context, "ai.run.completed")


@when(
    "kontiki-ai returns the ai.run.failed event on the session "
    "with the following payload"
)
def step_failed(context):
    _return_on_session(context, "ai.run.failed")


@then("the RPC response is")
def step_response(context):
    if context.last_rpc_error is not None:
        _fail(context, "RPC failed: {}".format(context.last_rpc_error))
    expected = _load_expected(context)
    if _accept(context, expected, context.last_rpc_result):
        return
    _fail(
        context,
        "response mismatch.\nExpected: {}\nActual: {}".format(
            _dump(expected), _dump(context.last_rpc_result)
        ),
    )


@then("the RPC call fails with a {error_code}")
def step_fails_with(context, error_code):
    error = context.last_rpc_error
    if not isinstance(error, RpcClientError) or error.code != error_code:
        _fail(context, "expected {}, got {}".format(error_code, error))
    expected = _load_expected(context)
    actual = {"code": error.code, "message": error.message}
    if _accept(context, expected, actual):
        return
    _fail(
        context,
        "error mismatch.\nExpected: {}\nActual: {}".format(
            _dump(expected), _dump(actual)
        ),
    )


use_step_matcher("re")


@then(r"the RPC call fails")
def step_fails(context):
    if context.last_rpc_error is None:
        _fail(context, "RPC succeeded: {}".format(_dump(context.last_rpc_result)))


use_step_matcher("parse")


@then(
    "the service calls the {method} method on ServiceRegistry "
    "with the following parameters"
)
def step_registry_call(context, method):
    expected = _load_expected(context)
    deadline = time.time() + 10
    while time.time() < deadline:
        calls = snapshot_calls()
        if context.registry_seen < len(calls):
            call = calls[context.registry_seen]
            if call["method"] != method or not _accept(
                context, expected, call["kwargs"]
            ):
                _fail(
                    context,
                    "registry call mismatch.\nExpected {} {}\nActual: {}".format(
                        method, _dump(expected), _dump(calls[context.registry_seen :])
                    ),
                )
            context.registry_seen += 1
            return
        time.sleep(0.05)
    _fail(
        context,
        "no {} call.\nCalls: {}".format(method, _dump(snapshot_calls())),
    )


@then("the service does not call the {method} method on ServiceRegistry")
def step_registry_absent(context, method):
    found = [call for call in snapshot_calls() if call["method"] == method]
    if found:
        _fail(context, "unexpected {} call: {}".format(method, _dump(found)))


@then(
    "the service opens a session to kontiki-ai and publishes "
    "the ai.run.requested event with the following payload"
)
def step_requested(context):
    expected = _load_expected(context)
    deadline = time.time() + 10
    while time.time() < deadline:
        sessions = snapshot_sessions()
        if context.ai_seen < len(sessions):
            payload = sessions[context.ai_seen]["payload"]
            if not _accept(context, expected, payload):
                _fail(
                    context,
                    "ai.run.requested mismatch.\nExpected: {}\nActual: {}".format(
                        _dump(expected), _dump(payload)
                    ),
                )
            context.ai_seen += 1
            return
        time.sleep(0.05)
    _fail(
        context,
        "no ai.run.requested event.\nSessions: {}".format(_dump(snapshot_sessions())),
    )


@then("the service does not publish an ai.run.requested event")
def step_no_requested(context):
    deadline = time.time() + 1
    while time.time() < deadline:
        sessions = snapshot_sessions()
        if len(sessions) > context.ai_seen:
            extra = sessions[context.ai_seen :]
            _fail(context, "unexpected ai.run.requested: {}".format(_dump(extra)))
        time.sleep(0.05)
