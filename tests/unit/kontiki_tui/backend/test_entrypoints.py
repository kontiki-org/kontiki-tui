from kontiki_tui.backend.entrypoints import (
    apply_entrypoint_service_filter,
    failed_message_rows,
)


def test_failed_rows_number_each_pile_from_the_oldest():
    rows = failed_message_rows(
        [
            ("Analyzer", "analysis.requested", [{"id": "a"}, {"id": "b"}]),
            ("Billing", "invoice.created", [{"id": "c"}]),
        ]
    )
    assert [
        (row["index"], row["service_name"], row["event_name"], row["body"]["id"])
        for row in rows
    ] == [
        (1, "Analyzer", "analysis.requested", "a"),
        (2, "Analyzer", "analysis.requested", "b"),
        (1, "Billing", "invoice.created", "c"),
    ]


def test_empty_piles_add_no_rows():
    assert failed_message_rows([("Analyzer", "analysis.requested", [])]) == []


def test_service_name_filter():
    rows = [
        {"service_name": "Analyzer"},
        {"service_name": "Billing"},
    ]
    assert apply_entrypoint_service_filter(rows, "all", "ana") == rows
    assert apply_entrypoint_service_filter(rows, "service_name", "") == rows
    assert [
        row["service_name"]
        for row in apply_entrypoint_service_filter(rows, "service_name", "BILL")
    ] == ["Billing"]
