from kontiki_tui.backend.console import (
    build_console_rows,
    competing_events,
    errors_text,
    event_payload_conflict,
    parse_headers,
    parse_request,
    request_skeleton,
    rpc_parameters_conflict,
)


def _instance(status="active", group="business", entrypoints=None, omit=False):
    metadata = {"group": group}
    if not omit:
        metadata["entrypoints"] = [] if entrypoints is None else entrypoints
    return {"status": status, "metadata": metadata}


def _rpc(name, parameters=None, description="", errors=None, returns=None):
    entry = {"type": "rpc", "name": name, "handler": name}
    if description:
        entry["description"] = description
    if parameters is not None:
        entry["parameters"] = parameters
    if errors is not None:
        entry["errors"] = errors
    if returns is not None:
        entry["return"] = returns
    return entry


def _event(name, mode="competing", payload_schema=None):
    entry = {
        "type": "event",
        "name": name,
        "handler": "on_" + name,
        "mode": mode,
    }
    if payload_schema is not None:
        entry["payload_schema"] = payload_schema
    return entry


def _amount():
    return {
        "name": "amount",
        "required": True,
        "schema": {"type": "integer"},
    }


def _note():
    return {
        "name": "note",
        "required": False,
        "schema": {"type": "string"},
        "default": "",
    }


def test_catalogue_keeps_http_tasks_and_unknown_services():
    raw = {
        "Analyzer": {
            "aaaa": _instance(
                entrypoints=[
                    _rpc(
                        "charge",
                        [_amount(), _note()],
                        description="Charge the account.",
                    ),
                    _event("analysis.requested"),
                    {
                        "type": "http",
                        "method": "POST",
                        "path": "/analysis",
                        "handler": "create",
                    },
                    {"type": "task", "handler": "backup", "schedule": "0 2 * * *"},
                ]
            ),
            "bbbb": _instance(entrypoints=[_rpc("charge", [_amount(), _note()])]),
            "down": _instance(status="down", entrypoints=[_rpc("gone")]),
        },
        "Web": {
            "cccc": _instance(
                entrypoints=[
                    {"type": "http", "method": "GET", "path": "/", "handler": "index"}
                ]
            )
        },
        "Legacy": {
            "dddd": _instance(omit=True),
        },
    }
    rows = build_console_rows(raw, "all")
    assert [row["service_name"] for row in rows] == ["Analyzer", "Legacy", "Web"]
    analyzer = rows[0]
    assert analyzer["catalogue"] == "ok"
    assert analyzer["instances"] == 2
    kinds = [(item["type"], item["name"]) for item in analyzer["operations"]]
    assert kinds == [
        ("rpc", "charge"),
        ("event", "analysis.requested"),
        ("http", "/analysis"),
        ("task", "backup"),
        ("rpc", "charge"),
    ]
    charge = analyzer["operations"][0]
    assert charge["declared"] == "1/2"
    assert charge["description"] == "Charge the account."
    http = analyzer["operations"][2]
    assert http["mode"] == "POST"
    assert http["attempts"] == ""
    assert http["declared"] == "1/2"
    task = analyzer["operations"][3]
    assert task["mode"] == "0 2 * * *"
    assert rows[1]["catalogue"] == "unknown"
    assert rows[1]["operations"] == []
    assert rows[2]["operations"][0]["mode"] == "GET"
    assert competing_events(rows) == [("Analyzer", "analysis.requested")]


def test_divergent_attempts_are_separate_rows():
    first = _event("analysis.requested")
    first["handler"] = "handle_analysis"
    first["max_attempts"] = 3
    second = _event("analysis.requested")
    second["handler"] = "handle_other"
    second["max_attempts"] = 5
    raw = {
        "Analyzer": {
            "aaaa": _instance(entrypoints=[first]),
            "bbbb": _instance(entrypoints=[second]),
        }
    }
    operations = build_console_rows(raw, "all")[0]["operations"]
    assert [
        (item["handler"], item["attempts"], item["declared"]) for item in operations
    ] == [
        ("handle_analysis", "3", "1/2"),
        ("handle_other", "5", "1/2"),
    ]


def test_divergent_contracts_are_separate_rows():
    raw = {
        "Analyzer": {
            "aaaa": _instance(entrypoints=[_rpc("charge", [_amount()])]),
            "bbbb": _instance(
                entrypoints=[_rpc("charge", [_amount()], description="other")]
            ),
        }
    }
    operations = build_console_rows(raw, "all")[0]["operations"]
    assert len(operations) == 2
    assert [item["declared"] for item in operations] == ["1/2", "1/2"]
    assert rpc_parameters_conflict(raw, "Analyzer", "charge") is False


def test_rpc_conflict_ignores_the_session_group():
    raw = {
        "Analyzer": {
            "aaaa": _instance(
                group="business", entrypoints=[_rpc("charge", [_amount()])]
            ),
            "bbbb": _instance(
                group="platform",
                entrypoints=[
                    _rpc(
                        "charge",
                        [
                            {
                                "name": "amount",
                                "required": True,
                                "schema": {"type": "string"},
                            }
                        ],
                    )
                ],
            ),
        }
    }
    visible = build_console_rows(raw, "business")[0]["operations"]
    assert len(visible) == 1
    assert visible[0]["declared"] == "1/1"
    assert rpc_parameters_conflict(raw, "Analyzer", "charge") is True


def test_event_conflict_spans_the_mesh_and_skips_untyped_consumers():
    schema_a = {"type": "object", "properties": {"id": {"type": "string"}}}
    schema_b = {"type": "object", "properties": {"n": {"type": "integer"}}}
    raw = {
        "Analyzer": {
            "aaaa": _instance(
                group="business",
                entrypoints=[_event("analysis.requested", payload_schema=schema_a)],
            )
        },
        "Billing": {
            "bbbb": _instance(
                group="platform",
                entrypoints=[_event("analysis.requested", payload_schema=schema_b)],
            )
        },
        "Logger": {
            "cccc": _instance(entrypoints=[_event("analysis.requested")]),
        },
    }
    assert event_payload_conflict(raw, "analysis.requested") is True
    raw["Billing"]["bbbb"] = _instance(
        group="platform",
        entrypoints=[_event("analysis.requested", payload_schema=schema_a)],
    )
    assert event_payload_conflict(raw, "analysis.requested") is False


def test_request_skeleton_uses_defaults_and_refs():
    receipt = {
        "$defs": {
            "Receipt": {
                "type": "object",
                "title": "Receipt",
                "properties": {
                    "id": {"type": "string"},
                    "n": {"type": "integer", "default": 1},
                },
            }
        },
        "anyOf": [{"$ref": "#/$defs/Receipt"}, {"type": "null"}],
    }
    operation = build_console_rows(
        {
            "Analyzer": {
                "aaaa": _instance(
                    entrypoints=[
                        _rpc(
                            "charge",
                            [_amount(), _note()],
                            returns={"type": "string"},
                            errors=["SHOULD_FAIL"],
                        ),
                        _event("analysis.requested", payload_schema=receipt),
                    ]
                )
            }
        },
        "all",
    )[0]["operations"]
    charge = operation[0]
    assert request_skeleton(charge) == {"amount": 0, "note": ""}
    assert errors_text(charge) == "SHOULD_FAIL"
    event = operation[1]
    assert request_skeleton(event) == {"id": "", "n": 1}
    assert errors_text(event) is None


def test_parse_request_and_reserved_headers():
    body, error = parse_request('{"amount": 1, "feature": "x"}', "rpc")
    assert error is None
    assert body == {"amount": 1, "feature": "x"}
    assert parse_request("[1]", "rpc")[1] == "Request must be a JSON object"
    assert parse_request("nope", "event")[1] == "Request is not valid JSON"
    headers, error = parse_headers('{"user_header": "desk"}')
    assert error is None
    assert headers == {"user_header": "desk"}
    assert parse_headers("")[0] == {}
    assert parse_headers("[]")[1] == "Headers must be a JSON object"
    refused, message = parse_headers('{"flow_id": "abc"}')
    assert refused is None
    assert "flow_id" in message
