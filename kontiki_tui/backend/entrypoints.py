"""Failed-message rows for the Replay tab, and the service-name filter."""


FAILED_LIST_LIMIT = 100


def failed_message_rows(piles):
    """One row per retained body, oldest first, numbering restarting per pile.

    ``piles`` is ``(service_name, event_name, messages)`` in catalogue order.
    """
    rows = []
    for service_name, event_name, messages in piles:
        index = 1
        for body in messages:
            rows.append(
                {
                    "index": index,
                    "service_name": service_name,
                    "event_name": event_name,
                    "body": body,
                }
            )
            index += 1
    return rows


def apply_entrypoint_service_filter(rows, field, value):
    if not field or field == "all" or not value:
        return list(rows)
    expected = value.lower()
    return [
        row
        for row in rows
        if expected in str(row.get("service_name", "") or "").lower()
    ]
