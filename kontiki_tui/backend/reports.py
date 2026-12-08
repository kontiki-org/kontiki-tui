# AI Analysis rows: which service to call, which lines the group keeps,
# and the text of the bottom panel.

from datetime import datetime, timezone

from kontiki.messaging.flow import short_instance_id

from kontiki_tui.backend.services import (
    format_last_heartbeat,
    matches_group_filter,
    normalize_registration_group,
)

REPORT_RPCS = frozenset(("list_reports", "get_report"))
LIVE_STATUSES = ("active", "degraded")


def find_observer(raw_services):
    """Service name of a live instance that exposes the report RPCs."""
    found = []
    for service_name in sorted((raw_services or {}).keys()):
        instances = raw_services.get(service_name)
        if not isinstance(instances, dict):
            continue
        for entry in instances.values():
            if _exposes_reports(entry):
                found.append(service_name)
                break
    if not found:
        return None
    return found[0]


def report_in_group(report, group_filter, raw_services):
    """True if this journal row belongs in the session group slice."""
    if group_filter == "all":
        return True
    scope = report["scope"]
    kind = scope["kind"]
    if kind == "system":
        return True
    if kind == "group":
        return matches_group_filter(scope.get("name"), group_filter)
    return group_filter in service_groups(raw_services, scope.get("name"))


def service_groups(raw_services, service_name):
    """Registration groups of one service, from every instance."""
    instances = (raw_services or {}).get(service_name)
    groups = set()
    if not isinstance(instances, dict):
        return groups
    for entry in instances.values():
        if not isinstance(entry, dict):
            continue
        metadata = entry.get("metadata") or {}
        groups.add(normalize_registration_group(metadata.get("group")))
    return groups


def analyze_scope(group_filter):
    """Scope sent by a manual run. ``all`` is the mesh."""
    if group_filter == "all":
        return {"kind": "system"}
    return {"kind": "group", "name": group_filter}


def scope_label(scope):
    if scope["kind"] == "system":
        return "system"
    return scope.get("name") or ""


def format_report_when(timestamp, now=None):
    """``HH:MM:SS`` when the UTC day is today, otherwise ``YYYY-MM-DD``."""
    full = format_last_heartbeat(timestamp, now=now, omit_today=False)
    if not full:
        return ""
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)
    if full.startswith(now.strftime("%Y-%m-%d") + " "):
        return full[11:]
    return full[:10]


def initial_report_id(reports, group_filter):
    """Row to select when the journal is shown.

    A concrete group selects its newest ready report. ``all`` selects the
    newest ready report of scope ``system``. Without a ready row, the
    newest visible report.
    """
    if group_filter == "all":
        ready = [
            report
            for report in reports
            if report["status"] == "ready" and report["scope"]["kind"] == "system"
        ]
    else:
        ready = [report for report in reports if report["status"] == "ready"]
    if ready:
        return ready[0]["id"]
    if reports:
        return reports[0]["id"]
    return None


def report_summary(report):
    parts = [report["origin"], scope_label(report["scope"])]
    window = report.get("window")
    if window:
        parts.append(window)
    return " · ".join(parts)


def report_body(report):
    """Report pane: summary, then synthesis, the run line, or the error."""
    lines = [report_summary(report)]
    parent_id = report.get("parent_id")
    if parent_id:
        lines.append("Parent %s" % short_instance_id(parent_id))
    lines.append("")
    status = report["status"]
    if status == "pending":
        lines.append("Run %s in progress." % short_instance_id(report["id"]))
    elif status == "failed":
        lines.append(report.get("code") or "")
        lines.append("")
        lines.append(report.get("message") or "")
    else:
        lines.append(report.get("synthesis") or "")
    return "\n".join(lines).rstrip()


# -----
# Internal
# -----


def _exposes_reports(entry):
    if not isinstance(entry, dict):
        return False
    if str(entry.get("status") or "").lower() not in LIVE_STATUSES:
        return False
    metadata = entry.get("metadata") or {}
    if "entrypoints" not in metadata:
        return False
    names = set()
    for item in metadata["entrypoints"]:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "rpc":
            continue
        names.add(item.get("name") or "")
    return REPORT_RPCS <= names
