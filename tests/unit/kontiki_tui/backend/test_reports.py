from datetime import datetime, timezone

from kontiki_tui.backend.export import render_report, report_stem
from kontiki_tui.backend.reports import (
    analyze_scope,
    find_observer,
    format_report_when,
    initial_report_id,
    report_body,
    report_in_group,
    scope_label,
)

NOW = datetime(2026, 12, 6, 16, 12, 4, tzinfo=timezone.utc)
RUN = "3f2a1c8e-9b0d-4aaa-8bbb-cccccccccccc"


def _rpc(name):
    return {"type": "rpc", "name": name}


def _instance(status="active", group="earth", rpcs=None, omit=False):
    metadata = {"group": group}
    if not omit:
        names = ["list_reports", "get_report"] if rpcs is None else rpcs
        metadata["entrypoints"] = [_rpc(name) for name in names]
    return {"status": status, "metadata": metadata}


def _report(run_id, origin, kind, status, name=None, window=None, at=None):
    scope = {"kind": kind}
    if name is not None:
        scope["name"] = name
    return {
        "id": run_id,
        "at": at or "2026-12-06T08:00:00Z",
        "origin": origin,
        "scope": scope,
        "window": window,
        "status": status,
    }


def test_find_observer_names_the_live_service_that_exposes_the_report_rpcs():
    raw = {
        "other": {"i1": _instance(rpcs=["list_reports"])},
        "kontiki-observer": {
            "gone": _instance(status="stopped"),
            "live": _instance(status="degraded"),
        },
    }
    assert find_observer(raw) == "kontiki-observer"


def test_find_observer_returns_none_without_a_live_report_service():
    raw = {
        "kontiki-observer": {
            "live": _instance(rpcs=["list_reports"]),
        }
    }
    assert find_observer(raw) is None
    assert find_observer({}) is None
    assert find_observer({"plain": {"i1": _instance(omit=True)}}) is None


def test_find_observer_picks_the_first_service_name():
    raw = {
        "zeta": {"i1": _instance()},
        "alpha": {"i1": _instance()},
    }
    assert find_observer(raw) == "alpha"


def test_report_in_group_keeps_system_group_and_member_services():
    raw = {
        "billing": {
            "old": {"status": "stopped", "metadata": {"group": "earth"}},
        },
        "catalog": {
            "live": {"status": "active", "metadata": {"group": "moon"}},
        },
    }
    system = _report("s", "auto", "system", "ready")
    earth = _report("g", "manual", "group", "ready", name="earth", window="24h")
    billing = _report("b", "auto", "service", "ready", name="billing")
    catalog = _report("c", "auto", "service", "ready", name="catalog")
    missing = _report("m", "auto", "service", "ready", name="gone")

    visible = [system, earth, billing, catalog, missing]
    assert [item["id"] for item in visible if report_in_group(item, "all", raw)] == [
        "s",
        "g",
        "b",
        "c",
        "m",
    ]
    assert [item["id"] for item in visible if report_in_group(item, "earth", raw)] == [
        "s",
        "g",
        "b",
    ]
    assert report_in_group(earth, "moon", raw) is False


def test_format_report_when_is_the_clock_today_and_the_date_otherwise():
    assert format_report_when("2026-12-06T08:01:02Z", now=NOW) == "08:01:02"
    assert format_report_when("2026-12-05T08:01:02+00:00", now=NOW) == "2026-12-05"
    assert format_report_when(None, now=NOW) == ""


def test_initial_report_id_prefers_ready_rows():
    system = _report("system", "auto", "system", "ready")
    newer_group = _report("group", "manual", "group", "ready", name="earth")
    pending = _report("pending", "manual", "system", "pending", window="1h")
    reports = [pending, newer_group, system]
    assert initial_report_id(reports, "all") == "system"
    assert initial_report_id(reports, "earth") == "group"
    assert initial_report_id([pending], "earth") == "pending"
    assert initial_report_id([], "all") is None


def test_analyze_scope_is_the_mesh_or_the_session_group():
    assert analyze_scope("all") == {"kind": "system"}
    assert analyze_scope("earth") == {"kind": "group", "name": "earth"}


def test_scope_label():
    assert scope_label({"kind": "system"}) == "system"
    assert scope_label({"kind": "group", "name": "earth"}) == "earth"


def test_report_body_for_ready_pending_and_failed():
    ready = _report(RUN, "auto", "system", "ready")
    ready["synthesis"] = "The mesh held."
    assert report_body(ready) == "auto · system\n\nThe mesh held."

    pending = _report(RUN, "manual", "system", "pending", window="24h")
    assert report_body(pending) == (
        "manual · system · 24h\n\nRun 3f2a1c8e9b0d in progress."
    )

    failed = _report(RUN, "auto", "group", "failed", name="earth")
    failed["code"] = "MAX_RUN_SECONDS"
    failed["message"] = "too long"
    assert report_body(failed) == ("auto · earth\n\nMAX_RUN_SECONDS\n\ntoo long")

    refined = _report(
        "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "refine",
        "system",
        "ready",
    )
    refined["parent_id"] = RUN
    refined["synthesis"] = "The hole is on catalog."
    assert report_body(refined) == (
        "refine · system\nParent 3f2a1c8e9b0d\n\nThe hole is on catalog."
    )


def test_report_export_stem_and_markdown():
    report = _report(RUN, "auto", "system", "ready", at="2026-12-06T08:01:02Z")
    report["synthesis"] = "The mesh held."
    assert report_stem(report, now=NOW) == "report-3f2a1c8e9b0d-20261206T161204"
    markdown = render_report(report)
    assert "# Report — auto system" in markdown
    assert "- Window: —" in markdown
    assert "The mesh held." in markdown
    assert "Kind" not in markdown
