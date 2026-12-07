import logging
from datetime import datetime

from kontiki.delegate import ServiceDelegate
from kontiki.registry.client.proxy import ServiceRegistryProxy

from kontiki_observer.logs import flow_line, period_line, read

CONTEXT_EVENT = "registry.context.recorded"
RPC_EVENT = "_rpc_event"
_EXCEPTION_FIELDS = (
    "service_name",
    "instance_id",
    "exception_type",
    "message",
    "timestamp",
    "flow_id",
    "hop_id",
    "exception_id",
    "entrypoint",
    "operation",
)


class RegistryDelegate(ServiceDelegate):
    def __init__(self, messenger):
        super().__init__()
        self.registry = ServiceRegistryProxy(messenger)

    async def census(self, scope, since, until):
        services = await self.registry.get_services()
        events = await self.registry.get_events()
        result = _period(events, since, until)
        result["instances"] = _instances(scope, services)
        logging.info(
            "census scope=%s covered=%s instances=%s",
            scope.kind,
            result["covered"],
            len(result["instances"]),
        )
        return result

    async def exceptions(self, scope, since, until):
        groups = {}
        if scope.kind == "group":
            groups = _groups(await self.registry.get_services())
        raw = await self.registry.get_exceptions()
        events = await self.registry.get_events()
        result = _period(events, since, until)
        result["exceptions"] = _exceptions(scope, raw, groups, result["since"], until)
        logging.info(
            "exceptions scope=%s covered=%s count=%s",
            scope.kind,
            result["covered"],
            len(result["exceptions"]),
        )
        return result

    async def flows(self, scope, since, until):
        groups = {}
        if scope.kind == "group":
            groups = _groups(await self.registry.get_services())
        events = await self.registry.get_events()
        exceptions = await self.registry.get_exceptions()
        result = _period(events, since, until)
        result["flows"] = _flows(
            scope, events, exceptions, groups, result["since"], until
        )
        logging.info(
            "flows scope=%s covered=%s count=%s",
            scope.kind,
            result["covered"],
            len(result["flows"]),
        )
        return result

    async def flow(self, flow_id):
        events = await self.registry.get_events()
        exceptions = await self.registry.get_exceptions()
        retained = _retained_from(events)
        result = {
            "flow_id": flow_id,
            "retained_from": retained,
            "covered": retained is not None,
            "hops": _tree(flow_id, events, exceptions),
        }
        logging.info(
            "flow id=%s covered=%s hops=%s",
            flow_id,
            result["covered"],
            len(result["hops"]),
        )
        return result

    async def log(self, flow_id):
        events = await self.registry.get_events()
        logs = self.container.settings.app.logs
        lines, truncated = read(
            logs.directory,
            _flow_instances(flow_id, events),
            logs.max_lines,
            lambda record: flow_line(flow_id, record),
        )
        logging.info(
            "log id=%s truncated=%s lines=%s",
            flow_id,
            truncated,
            len(lines),
        )
        return {"flow_id": flow_id, "truncated": truncated, "lines": lines}

    async def logs(self, scope, since, until):
        services = await self.registry.get_services()
        logs = self.container.settings.app.logs
        lines, truncated = read(
            logs.directory,
            _scope_instances(scope, services),
            logs.max_lines,
            lambda record: period_line(since, until, record),
        )
        logging.info(
            "logs scope=%s truncated=%s lines=%s",
            scope.kind,
            truncated,
            len(lines),
        )
        return {
            "since": since,
            "until": until,
            "truncated": truncated,
            "lines": lines,
        }

    async def failed_queues(self, scope):
        services = await self.registry.get_services()
        queues = []
        for service, event in _competing(services, scope):
            listed = await self.registry.list_failed_messages(
                service_name=service,
                name=event,
                limit=1,
            )
            if listed["count"]:
                queues.append(
                    {"service": service, "event": event, "count": listed["count"]}
                )
        events = await self.registry.get_events()
        retained = _retained_from(events)
        result = {
            "retained_from": retained,
            "covered": retained is not None,
            "queues": queues,
        }
        logging.info(
            "failed_queues scope=%s covered=%s queues=%s",
            scope.kind,
            result["covered"],
            len(queues),
        )
        return result

    async def retained_from(self):
        """Oldest event timestamp in the tracker, or None when it is empty."""
        events = await self.registry.get_events()
        return _retained_from(events)


# -----
# Internal
# -----


def _period(events, since, until):
    retained = _retained_from(events)
    start = retained if since is None else since
    return {
        "retained_from": retained,
        "since": start,
        "until": until,
        "covered": _covered(retained, since),
    }


def _retained_from(events):
    oldest = None
    oldest_at = None
    for event in events:
        at = _parse(event["timestamp"])
        if oldest_at is None or at < oldest_at:
            oldest = event["timestamp"]
            oldest_at = at
    return oldest


def _covered(retained, since):
    if retained is None:
        return False
    if since is None:
        return True
    return _parse(retained) <= _parse(since)


def _parse(value):
    return datetime.fromisoformat(value)


def _in_window(timestamp, start, until):
    at = _parse(timestamp)
    if start is not None and at < _parse(start):
        return False
    if until is not None and at >= _parse(until):
        return False
    return True


def _groups(services):
    groups = {}
    for service, instances in services.items():
        for info in instances.values():
            groups[service] = info["metadata"]["group"]
            break
    return groups


def _service_in_scope(service, scope, groups):
    if scope.kind == "system":
        return True
    if scope.kind == "service":
        return service == scope.name
    return groups.get(service) == scope.name


def _instances(scope, services):
    rows = []
    for service, instances in services.items():
        for instance_id, info in instances.items():
            meta = info["metadata"]
            group = meta["group"]
            if scope.kind == "group" and group != scope.name:
                continue
            if scope.kind == "service" and service != scope.name:
                continue
            rows.append(
                {
                    "service": service,
                    "instance_id": instance_id,
                    "group": group,
                    "status": info["status"],
                    "degraded_reason": info["degraded_reason"],
                    "service_version": meta["service_version"],
                    "kontiki_version": meta["kontiki_version"],
                }
            )
    rows.sort(key=lambda row: (row["service"], row["instance_id"]))
    return rows


def _exceptions(scope, raw, groups, start, until):
    kept = []
    for item in raw:
        if not _service_in_scope(item["service_name"], scope, groups):
            continue
        if not _in_window(item["timestamp"], start, until):
            continue
        kept.append({field: item[field] for field in _EXCEPTION_FIELDS})
    return kept


def _flow_instances(flow_id, events):
    found = []
    seen = set()
    for event in events:
        if event.get("flow_id") != flow_id:
            continue
        if _event_type(event) == CONTEXT_EVENT:
            continue
        pair = (event["service_name"], event["instance_id"])
        if pair in seen:
            continue
        seen.add(pair)
        found.append(pair)
    return found


def _scope_instances(scope, services):
    return [(row["service"], row["instance_id"]) for row in _instances(scope, services)]


def _flows(scope, events, exceptions, groups, start, until):
    summaries = []
    for flow_id, grouped in _by_flow(events):
        hops, contexts = _hops(grouped, start, until)
        if not hops:
            continue
        if not any(_service_in_scope(hop["service"], scope, groups) for hop in hops):
            continue
        hop_ids = {hop["hop_id"] for hop in hops}
        summaries.append(
            {
                "at": hops[0]["at"],
                "flow_id": flow_id,
                "origin": hops[0]["service"],
                "types": [hop["type"] for hop in hops],
                "hop_count": len(hops),
                "hop_delays_seconds": _delays(hops),
                "exception_ids": _exception_ids(flow_id, hop_ids, exceptions),
                "context_ids": _context_ids(contexts, hop_ids),
            }
        )
    summaries.sort(key=lambda item: (_parse(item["at"]), item["flow_id"]))
    for item in summaries:
        del item["at"]
    return summaries


def _tree(flow_id, events, exceptions):
    grouped = [event for event in events if event.get("flow_id") == flow_id]
    hops, contexts = _hops(grouped, None, None)
    detailed = []
    for hop in hops:
        detailed.append(
            {
                "hop_id": hop["hop_id"],
                "parent_hop_id": hop["parent_hop_id"],
                "service": hop["service"],
                "at": hop["at"],
                "type": hop["type"],
                "exceptions": _hop_exceptions(flow_id, hop["hop_id"], exceptions),
                "context_ids": _context_ids(contexts, {hop["hop_id"]}),
            }
        )
    return detailed


def _by_flow(events):
    grouped = {}
    order = []
    for event in events:
        if "flow_id" not in event:
            continue
        flow_id = event["flow_id"]
        if flow_id not in grouped:
            grouped[flow_id] = []
            order.append(flow_id)
        grouped[flow_id].append(event)
    return [(flow_id, grouped[flow_id]) for flow_id in order]


def _hops(events, start, until):
    contexts = []
    raw = []
    for event in events:
        if _event_type(event) == CONTEXT_EVENT:
            contexts.append(event)
            continue
        if (start is not None or until is not None) and not _in_window(
            event["timestamp"], start, until
        ):
            continue
        raw.append(event)
    raw.sort(key=lambda event: (_parse(event["timestamp"]), event["hop_id"]))
    hops = []
    seen = set()
    for event in raw:
        hop_id = event["hop_id"]
        if hop_id in seen:
            continue
        seen.add(hop_id)
        if "parent_hop_id" in event:
            parent = event["parent_hop_id"]
        else:
            parent = None
        hops.append(
            {
                "hop_id": hop_id,
                "parent_hop_id": parent,
                "service": event["service_name"],
                "at": event["timestamp"],
                "type": _hop_type(event),
            }
        )
    return hops, contexts


def _hop_type(event):
    if _event_type(event) == RPC_EVENT:
        return event["remote_method"]
    return _event_type(event)


def _event_type(event):
    return event.get("event_type", RPC_EVENT)


def _delays(hops):
    delays = []
    for earlier, later in zip(hops, hops[1:]):
        seconds = (_parse(later["at"]) - _parse(earlier["at"])).total_seconds()
        if seconds == int(seconds):
            seconds = int(seconds)
        delays.append(seconds)
    return delays


def _exception_ids(flow_id, hop_ids, exceptions):
    found = []
    for item in exceptions:
        if item["flow_id"] != flow_id or item["hop_id"] not in hop_ids:
            continue
        if item["exception_id"] not in found:
            found.append(item["exception_id"])
    return found


def _hop_exceptions(flow_id, hop_id, exceptions):
    found = []
    for item in exceptions:
        if item["flow_id"] != flow_id or item["hop_id"] != hop_id:
            continue
        found.append(
            {
                "exception_id": item["exception_id"],
                "exception_type": item["exception_type"],
                "message": item["message"],
            }
        )
    return found


def _context_ids(contexts, hop_ids):
    found = []
    for event in contexts:
        if event["hop_id"] not in hop_ids:
            continue
        if event["context_id"] not in found:
            found.append(event["context_id"])
    return found


def _competing(services, scope):
    targets = []
    for service in sorted(services):
        group = None
        names = set()
        for info in services[service].values():
            meta = info["metadata"]
            group = meta["group"]
            for entry in meta["entrypoints"]:
                if entry["type"] == "event" and entry["mode"] == "competing":
                    names.add(entry["name"])
        if scope.kind == "group" and group != scope.name:
            continue
        if scope.kind == "service" and service != scope.name:
            continue
        for name in sorted(names):
            targets.append((service, name))
    return targets
