import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock

import pytest

from kontiki_tui.backend.services import (
    CONTEXT_EVENT_TYPE,
    Services,
    format_degraded_reason,
    format_last_heartbeat,
    implied_platform_group,
    instance_id_filter_matches,
    matches_group_filter,
    normalize_registration_group,
)


@pytest.fixture
def messenger():
    return Mock(name="messenger")


@pytest.fixture
def services(messenger):
    return Services(messenger=messenger)


@pytest.mark.parametrize(
    "raw, expected",
    [
        (None, "business"),
        ("", "business"),
        ("   ", "business"),
        ("business", "business"),
        ("platform", "platform"),
        (" batch ", "batch"),
        (123, "business"),
    ],
)
def test_normalize_registration_group(raw, expected):
    assert normalize_registration_group(raw) == expected


def test_matches_group_filter_business_only():
    assert matches_group_filter(None, "business")
    assert matches_group_filter("", "business")
    assert matches_group_filter("  ", "business")
    assert matches_group_filter("business", "business")
    assert not matches_group_filter("platform", "business")
    assert not matches_group_filter("batch", "business")


def test_matches_group_filter_concrete_group():
    assert matches_group_filter("platform", "platform")
    assert not matches_group_filter("business", "platform")
    assert matches_group_filter("batch", "batch")


def test_matches_group_filter_all():
    assert matches_group_filter("platform", "all")
    assert matches_group_filter("business", "all")
    assert matches_group_filter(None, "all")
    assert matches_group_filter("batch", "all")


def test_group_filter_select_options_from_discovered():
    from kontiki_tui.backend.services import group_filter_select_options

    options = group_filter_select_options(["earth", "batch"])
    values = [v for _, v in options]
    assert values[0] == "all"
    assert values[1:] == ["batch", "earth"]
    assert "business" not in values
    assert "platform" not in values


def test_group_filter_select_options_empty():
    from kontiki_tui.backend.services import group_filter_select_options

    assert [v for _, v in group_filter_select_options([])] == ["all"]
    assert [v for _, v in group_filter_select_options(None)] == ["all"]


def test_implied_platform_group():
    assert implied_platform_group("ServiceRegistry") == "platform"
    assert implied_platform_group("OrderSvc") is None
    assert implied_platform_group(None) is None


def test_is_internal_registry_event(services):
    # Hide observer + ServiceRegistry + census RPCs; keep domain and other RPC.
    assert not services._is_internal_registry_event({"event_type": "_rpc_event"})
    assert not services._is_internal_registry_event(
        {"remote_method": "rpc_example", "service_name": "SvcA"}
    )
    assert services._is_internal_registry_event({"service_name": "ServiceRegistry"})
    assert services._is_internal_registry_event({"service_name": "kontiki_tui"})
    assert services._is_internal_registry_event(
        {"service_name": "kontiki_tui-standalone-x"}
    )
    assert services._is_internal_registry_event(
        {"remote_method": "get_services", "service_name": "kontiki-monitor"}
    )
    assert services._is_internal_registry_event(
        {"remote_method": "list_open_alerts", "service_name": "kontiki-monitor"}
    )
    assert services._is_internal_registry_event(
        {"remote_method": "list_failed_messages", "service_name": "SvcA"}
    )
    assert services._is_internal_registry_event(
        {"remote_method": "replay_failed_messages", "service_name": "SvcA"}
    )
    assert services._is_internal_registry_event(
        {"remote_method": "drop_failed_messages", "service_name": "SvcA"}
    )

    assert not services._is_internal_registry_event(
        {"event_type": "simple_event", "service_name": "SvcA"}
    )
    assert not services._is_internal_registry_event(
        {"event_type": "alert.normalized", "service_name": "kontiki-monitor"}
    )
    assert not services._is_internal_registry_event({"service_name": "kontiki"})
    assert not services._is_internal_registry_event({"service_name": "MyService"})


def test_filter_registry_events(services):
    events = [
        {"remote_method": "rpc_example", "service_name": "SvcA"},
        {"event_type": "business", "service_name": "SvcA"},
        {"event_type": "business", "service_name": "ServiceRegistry"},
        {"event_type": "business", "service_name": "kontiki_tui"},
        {"remote_method": "get_services", "service_name": "kontiki-monitor"},
        {"event_type": "business", "service_name": "SvcB"},
    ]

    kept = services._filter_registry_events(events, include_internal=False)
    assert kept == [
        {"remote_method": "rpc_example", "service_name": "SvcA"},
        {"event_type": "business", "service_name": "SvcA"},
        {"event_type": "business", "service_name": "SvcB"},
    ]

    kept_internal = services._filter_registry_events(events, include_internal=True)
    assert kept_internal == events


def test_instance_id_filter_matches_short_and_full():
    full = "aabbccddeeff001122334455"
    assert instance_id_filter_matches(full, "aabbccdd")
    assert instance_id_filter_matches(full, "001122334455")
    assert instance_id_filter_matches(full, "AABB")
    assert instance_id_filter_matches(full, "")
    assert not instance_id_filter_matches(full, "zzzz")
    assert not instance_id_filter_matches("", "aabb")


def test_format_last_heartbeat():
    assert format_last_heartbeat(None) == ""
    assert format_last_heartbeat("") == ""
    assert format_last_heartbeat("  ") == ""
    assert (
        format_last_heartbeat("2026-09-04T11:59:48.123456+00:00")
        == "2026-09-04 11:59:48"
    )
    assert format_last_heartbeat("2026-09-04T11:59:48Z") == "2026-09-04 11:59:48"
    now = datetime(2026, 9, 4, 12, 0, tzinfo=timezone.utc)
    assert (
        format_last_heartbeat(
            "2026-09-04T11:59:48.123456+00:00", now=now, omit_today=True
        )
        == "11:59:48"
    )
    assert (
        format_last_heartbeat("2026-09-03T11:59:48Z", now=now, omit_today=True)
        == "2026-09-03 11:59:48"
    )


def test_format_degraded_reason():
    assert format_degraded_reason(None) == "-"
    assert format_degraded_reason("") == "-"
    assert format_degraded_reason("   ") == "-"
    assert format_degraded_reason("amqp timeout") == "amqp timeout"


def test_get_events_filters_observer_and_registry_noise(services):
    raw = [
        {"remote_method": "rpc_example", "service_name": "SvcA"},
        {"event_type": "business", "service_name": "SvcA"},
        {"event_type": "business", "service_name": "ServiceRegistry"},
        {"event_type": "business", "service_name": "kontiki_tui"},
        {"remote_method": "get_services", "service_name": "kontiki-monitor"},
        {"event_type": "alert.normalized", "service_name": "kontiki-monitor"},
        {"event_type": "business", "service_name": "SvcB"},
    ]

    services.services.get_events = AsyncMock(return_value=raw)
    out = asyncio.run(services.get_events())
    assert out == [
        {"remote_method": "rpc_example", "service_name": "SvcA"},
        {"event_type": "business", "service_name": "SvcA"},
        {"event_type": "alert.normalized", "service_name": "kontiki-monitor"},
        {"event_type": "business", "service_name": "SvcB"},
    ]


def test_get_events_omits_context_records(services):
    raw = [
        {"event_type": "order.placed", "service_name": "SvcA", "flow_id": "aa"},
        {
            "event_type": CONTEXT_EVENT_TYPE,
            "service_name": "SvcA",
            "flow_id": "aa",
            "hop_id": "h1",
            "context": {"k": 1},
        },
    ]
    services.services.get_events = AsyncMock(return_value=raw)
    assert asyncio.run(services.get_events()) == [raw[0]]
    kept = asyncio.run(services.get_events(include_contexts=True))
    assert kept == raw


# ---------------------------------------------------------------------------
# group_filter on events
# ---------------------------------------------------------------------------


def _make_registry(group_map):
    """Return a get_services mock payload from {(svc, inst): group}."""
    result = {}
    for (svc, inst), group in group_map.items():
        result.setdefault(svc, {})[inst] = {
            "status": "active",
            "metadata": {"group": group, "pid": 1, "host": "h"},
        }
    return result


def test_get_events_group_filter_business(services):
    raw = [
        {
            "event_type": "order.placed",
            "service_name": "OrderSvc",
            "instance_id": "inst-1",
        },
        {
            "event_type": "infra.ping",
            "service_name": "PlatformSvc",
            "instance_id": "inst-2",
        },
    ]
    services.services.get_events = AsyncMock(return_value=raw)
    services.services.get_services = AsyncMock(
        return_value=_make_registry(
            {
                ("OrderSvc", "inst-1"): "business",
                ("PlatformSvc", "inst-2"): "platform",
            }
        )
    )
    out = asyncio.run(services.get_events(group_filter="business"))
    assert out == [
        {
            "event_type": "order.placed",
            "service_name": "OrderSvc",
            "instance_id": "inst-1",
        }
    ]


def test_get_events_group_filter_all(services):
    raw = [
        {
            "event_type": "order.placed",
            "service_name": "OrderSvc",
            "instance_id": "inst-1",
        },
        {
            "event_type": "infra.ping",
            "service_name": "PlatformSvc",
            "instance_id": "inst-2",
        },
    ]
    services.services.get_events = AsyncMock(return_value=raw)
    out = asyncio.run(services.get_events(group_filter="all"))
    assert len(out) == 2


def test_get_events_unknown_instance_defaults_to_business(services):
    """Deregistered instance (not in registry) falls back to business."""
    raw = [{"event_type": "x", "service_name": "Gone", "instance_id": "old-inst"}]
    services.services.get_events = AsyncMock(return_value=raw)
    services.services.get_services = AsyncMock(return_value={})
    out = asyncio.run(services.get_events(group_filter="business"))
    assert out == raw


# ---------------------------------------------------------------------------
# group_filter on exceptions
# ---------------------------------------------------------------------------


def test_get_exceptions_group_filter_business(services):
    raw = [
        {
            "exception_type": "ValueError",
            "service_name": "OrderSvc",
            "instance_id": "inst-1",
        },
        {
            "exception_type": "RuntimeError",
            "service_name": "PlatformSvc",
            "instance_id": "inst-2",
        },
    ]
    services.services.get_exceptions = AsyncMock(return_value=raw)
    services.services.get_services = AsyncMock(
        return_value=_make_registry(
            {
                ("OrderSvc", "inst-1"): "business",
                ("PlatformSvc", "inst-2"): "platform",
            }
        )
    )
    out = asyncio.run(services.get_exceptions(group_filter="business"))
    assert out == [
        {
            "exception_type": "ValueError",
            "service_name": "OrderSvc",
            "instance_id": "inst-1",
        }
    ]


def test_get_exceptions_group_filter_all(services):
    raw = [
        {
            "exception_type": "ValueError",
            "service_name": "OrderSvc",
            "instance_id": "inst-1",
        },
        {
            "exception_type": "RuntimeError",
            "service_name": "PlatformSvc",
            "instance_id": "inst-2",
        },
    ]
    services.services.get_exceptions = AsyncMock(return_value=raw)
    out = asyncio.run(services.get_exceptions(group_filter="all"))
    assert len(out) == 2


# ---------------------------------------------------------------------------
# get_log_files_for_group
# ---------------------------------------------------------------------------


def test_live_log_stems(services):
    services.services.get_services = AsyncMock(
        return_value=_make_registry(
            {
                ("OrderSvc", "aabbccddeeff-0000-0000-0000-000000000000"): "business",
                ("PlatformSvc", "11223344-5566-0000-0000-000000000000"): "platform",
            }
        )
    )
    stems = asyncio.run(services.live_log_stems())
    assert stems == {"OrderSvc-aabbccddeeff", "PlatformSvc-112233445566"}


def test_live_log_stems_registry_failure_propagates(services):
    services.services.get_services = AsyncMock(side_effect=RuntimeError("down"))
    with pytest.raises(RuntimeError):
        asyncio.run(services.live_log_stems())


def test_get_log_files_for_group_all(services, tmp_path):
    (tmp_path / "OrderSvc-aabbccddeeff.log").write_text("x")
    (tmp_path / "PlatformSvc-112233445566.log").write_text("x")
    (tmp_path / "OldSvc-ffffffffffff.log").write_text("x")
    (tmp_path / "ServiceRegistry-8403559c88ae.log").write_text("x")
    services.services.get_services = AsyncMock(
        return_value=_make_registry(
            {
                ("OrderSvc", "aabbccddeeff-0000-0000-0000-000000000000"): "business",
                ("PlatformSvc", "11223344-5566-0000-0000-000000000000"): "platform",
            }
        )
    )
    out = asyncio.run(services.get_log_files_for_group(str(tmp_path), "all"))
    assert out == [
        str(tmp_path / "OrderSvc-aabbccddeeff.log"),
        str(tmp_path / "PlatformSvc-112233445566.log"),
    ]


def test_get_log_files_for_group_business(services, tmp_path):
    (tmp_path / "OrderSvc-aabbccddeeff.log").write_text("x")
    (tmp_path / "PlatformSvc-112233445566.log").write_text("x")

    # OrderSvc inst UUID starts with aabbccddeeff
    services.services.get_services = AsyncMock(
        return_value=_make_registry(
            {
                ("OrderSvc", "aabbccddeeff-0000-0000-0000-000000000000"): "business",
                ("PlatformSvc", "11223344-5566-0000-0000-000000000000"): "platform",
            }
        )
    )
    out = asyncio.run(services.get_log_files_for_group(str(tmp_path), "business"))
    assert len(out) == 1
    assert "OrderSvc" in out[0]


def test_get_log_files_omits_non_kontiki_file(services, tmp_path):
    (tmp_path / "some_legacy.log").write_text("x")
    (tmp_path / "OrderSvc-aabbccddeeff.log").write_text("x")
    services.services.get_services = AsyncMock(
        return_value=_make_registry(
            {
                ("OrderSvc", "aabbccddeeff-0000-0000-0000-000000000000"): "business",
            }
        )
    )
    out = asyncio.run(services.get_log_files_for_group(str(tmp_path), "all"))
    assert out == [str(tmp_path / "OrderSvc-aabbccddeeff.log")]


def test_get_log_files_skips_missing_file_for_registered_instance(services, tmp_path):
    services.services.get_services = AsyncMock(
        return_value=_make_registry(
            {
                ("OrderSvc", "aabbccddeeff-0000-0000-0000-000000000000"): "business",
            }
        )
    )
    out = asyncio.run(services.get_log_files_for_group(str(tmp_path), "all"))
    assert out == []


def test_get_log_files_for_group_empty_dir(services, tmp_path):
    services.services.get_services = AsyncMock(return_value={})
    out = asyncio.run(services.get_log_files_for_group(str(tmp_path), "business"))
    assert out == []


def test_get_log_files_for_group_missing_dir(services):
    out = asyncio.run(services.get_log_files_for_group("/nonexistent/path", "business"))
    assert out == []


def test_get_log_files_always_excludes_service_registry(services, tmp_path):
    """ServiceRegistry-*.log is never listed, including group_filter=platform/all."""
    (tmp_path / "OrderSvc-aabbccddeeff.log").write_text("x")
    (tmp_path / "ServiceRegistry-8403559c88ae.log").write_text("x")
    services.services.get_services = AsyncMock(
        return_value=_make_registry(
            {
                ("OrderSvc", "aabbccddeeff-0000-0000-0000-000000000000"): "business",
            }
        )
    )
    for group_filter in ("business", "platform", "all"):
        out = asyncio.run(services.get_log_files_for_group(str(tmp_path), group_filter))
        assert all("ServiceRegistry" not in path for path in out)
    business = asyncio.run(services.get_log_files_for_group(str(tmp_path), "business"))
    assert len(business) == 1
    assert "OrderSvc" in business[0]


def test_get_log_files_includes_numeric_rotations(services, tmp_path):
    (tmp_path / "OrderSvc-aabbccddeeff.log.2").write_text("old")
    (tmp_path / "OrderSvc-aabbccddeeff.log.1").write_text("mid")
    (tmp_path / "OrderSvc-aabbccddeeff.log").write_text("new")
    (tmp_path / "OrderSvc-aabbccddeeff.log.2026-09-19").write_text("dated")
    (tmp_path / "OldSvc-ffffffffffff.log.1").write_text("leftover")
    services.services.get_services = AsyncMock(
        return_value=_make_registry(
            {
                ("OrderSvc", "aabbccddeeff-0000-0000-0000-000000000000"): "business",
            }
        )
    )
    out = asyncio.run(services.get_log_files_for_group(str(tmp_path), "all"))
    names = [path.rsplit("/", 1)[-1] for path in out]
    assert names == [
        "OrderSvc-aabbccddeeff.log.2",
        "OrderSvc-aabbccddeeff.log.1",
        "OrderSvc-aabbccddeeff.log",
    ]


def test_get_exceptions_excludes_service_registry(services):
    raw = [
        {
            "exception_type": "ValueError",
            "service_name": "OrderSvc",
            "instance_id": "inst-1",
        },
        {
            "exception_type": "RuntimeError",
            "service_name": "ServiceRegistry",
            "instance_id": "reg-1",
        },
    ]
    services.services.get_exceptions = AsyncMock(return_value=raw)
    services.services.get_services = AsyncMock(return_value={})
    out = asyncio.run(services.get_exceptions(group_filter="business"))
    assert out == [
        {
            "exception_type": "ValueError",
            "service_name": "OrderSvc",
            "instance_id": "inst-1",
        }
    ]
