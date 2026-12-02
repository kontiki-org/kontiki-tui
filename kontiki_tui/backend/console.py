"""Catalogue rows and request bodies for the Entrypoints tab.

Live instances are active or degraded. A service is ``unknown`` when any
live instance in the session group has no ``entrypoints`` field. HTTP
and tasks stay in the catalogue. Two replicas that disagree on the
contract are two rows.
"""

import json

from kontiki.utils import validate_extra_headers

from kontiki_tui.backend.services import (
    matches_group_filter,
    normalize_registration_group,
)

LIVE_STATUSES = ("active", "degraded")

IN_SESSION = "in_session events need an open session"


def build_console_rows(raw_services, group_filter):
    """One row per service that has a live instance in the session group."""
    rows = []
    for service_name in sorted((raw_services or {}).keys()):
        instances = raw_services.get(service_name)
        if not isinstance(instances, dict):
            continue
        live = _live(instances, group_filter)
        if not live:
            continue
        unknown = any("entrypoints" not in metadata for _, metadata in live)
        rows.append(
            {
                "service_name": service_name,
                "instances": len(live),
                "catalogue": "unknown" if unknown else "ok",
                "operations": [] if unknown else _merge_operations(live),
            }
        )
    return rows


def competing_events(rows):
    """Competing event names in catalogue order, once per service."""
    found = []
    seen = set()
    for row in rows:
        if row["catalogue"] != "ok":
            continue
        for operation in row["operations"]:
            if operation["type"] != "event" or operation["mode"] != "competing":
                continue
            key = (row["service_name"], operation["name"])
            if key in seen:
                continue
            seen.add(key)
            found.append(key)
    return found


def operation_key(operation):
    return (
        operation["type"],
        operation["name"],
        operation["handler"],
        operation["mode"],
        operation["attempts"],
        operation["contract"],
    )


def rpc_parameters_conflict(raw_services, service_name, method_name):
    """True when live instances of this service disagree on the method's parameters.

    The session group is ignored: the shared RPC queue is per service name.
    """
    found = set()
    instances = (raw_services or {}).get(service_name)
    if not isinstance(instances, dict):
        return False
    for _, metadata in _live(instances, None):
        if "entrypoints" not in metadata:
            continue
        for entry in metadata["entrypoints"]:
            if entry.get("type") != "rpc":
                continue
            if (entry.get("name") or "") != method_name:
                continue
            found.add(canon(entry.get("parameters") or []))
    return len(found) > 1


def event_payload_conflict(raw_services, event_name):
    """True when two live consumers export different payload schemas.

    A consumer without ``payload_schema`` does not count. Every service
    and every group is included.
    """
    found = set()
    for service_name in raw_services or {}:
        instances = raw_services.get(service_name)
        if not isinstance(instances, dict):
            continue
        for _, metadata in _live(instances, None):
            if "entrypoints" not in metadata:
                continue
            for entry in metadata["entrypoints"]:
                if entry.get("type") != "event":
                    continue
                if (entry.get("name") or "") != event_name:
                    continue
                schema = entry.get("payload_schema")
                if schema is None:
                    continue
                found.add(canon(schema))
    return len(found) > 1


def request_skeleton(operation):
    if operation["type"] == "rpc":
        body = {}
        for param in operation.get("parameters") or []:
            body[param["name"]] = _parameter_value(param)
        return body
    schema = operation.get("payload_schema")
    if schema is None:
        return {}
    return empty_value(schema)


def errors_text(operation):
    """Business codes, ``—`` for an empty list, ``None`` when undeclared."""
    errors = operation.get("errors")
    if errors is None:
        return None
    if not errors:
        return "—"
    return ", ".join(errors)


def format_json(value):
    return json.dumps(value, indent=2, sort_keys=True, default=str)


def parse_request(text, kind):
    value, error = _loads(text, "Request is not valid JSON")
    if error:
        return None, error
    if kind == "rpc" and not isinstance(value, dict):
        return None, "Request must be a JSON object"
    return value, None


def parse_headers(text):
    stripped = (text or "").strip()
    if not stripped:
        value = {}
    else:
        value, error = _loads(stripped, "Headers are not valid JSON")
        if error:
            return None, error
    if not isinstance(value, dict):
        return None, "Headers must be a JSON object"
    try:
        validate_extra_headers(value)
    except ValueError as exc:
        return None, str(exc)
    return value, None


def empty_value(schema, root=None):
    if not isinstance(schema, dict):
        return {}
    if root is None:
        root = schema
    if "$ref" in schema:
        return empty_value(_resolve_ref(root, schema["$ref"]), root)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            for option in schema[key]:
                if isinstance(option, dict) and option.get("type") == "null":
                    continue
                return empty_value(option, root)
            return None
    if "default" in schema:
        shown = schema["default"]
        try:
            json.dumps(shown)
        except TypeError:
            pass
        else:
            return shown
    kind = schema.get("type")
    if isinstance(kind, list):
        for item in kind:
            if item != "null":
                kind = item
                break
    if kind == "string":
        return ""
    if kind in ("integer", "number"):
        return 0
    if kind == "boolean":
        return False
    if kind == "array":
        return []
    if kind == "null":
        return None
    if kind == "object" or "properties" in schema:
        filled = {}
        for name, child in (schema.get("properties") or {}).items():
            filled[name] = empty_value(child, root)
        return filled
    return {}


def canon(value):
    return json.dumps(value, sort_keys=True)


# -----
# Internal
# -----


def _live(instances, group_filter):
    live = []
    for instance_id, entry in instances.items():
        if not isinstance(entry, dict):
            continue
        status = str(entry.get("status") or "").lower()
        if status not in LIVE_STATUSES:
            continue
        metadata = entry.get("metadata") or {}
        if group_filter is not None:
            group = normalize_registration_group(metadata.get("group"))
            if not matches_group_filter(group, group_filter):
                continue
        live.append((str(instance_id), metadata))
    live.sort(key=lambda item: item[0])
    return live


def _merge_operations(live):
    total = len(live)
    order = []
    counts = {}
    views = {}
    for _, metadata in live:
        seen = set()
        for entry in metadata["entrypoints"]:
            view = _view(entry)
            if view is None:
                continue
            key = operation_key(view)
            if key in seen:
                continue
            seen.add(key)
            if key not in counts:
                order.append(key)
                counts[key] = 0
                views[key] = view
            counts[key] += 1
    merged = []
    for key in order:
        view = dict(views[key])
        view["declared"] = "%s/%s" % (counts[key], total)
        merged.append(view)
    return merged


def _view(entry):
    kind = entry.get("type")
    handler = entry.get("handler") or ""
    description = entry.get("description") or ""
    if kind == "rpc":
        view = _blank("rpc", entry.get("name") or "", handler, "", description)
        view["parameters"] = entry.get("parameters") or []
        view["return_schema"] = entry.get("return")
        view["errors"] = entry.get("errors")
    elif kind == "event":
        mode = entry.get("mode") or ""
        view = _blank("event", entry.get("name") or "", handler, mode, description)
        view["payload_schema"] = entry.get("payload_schema")
        if mode == "competing" and entry.get("max_attempts") is not None:
            view["attempts"] = str(entry["max_attempts"])
    elif kind == "http":
        view = _blank(
            "http",
            entry.get("path") or "",
            handler,
            entry.get("method") or "",
            description,
        )
    elif kind == "task":
        schedule = entry.get("schedule")
        mode = "" if schedule is None else str(schedule)
        view = _blank("task", handler, handler, mode, description)
    else:
        return None
    view["contract"] = canon(_contract_blob(view))
    return view


def _blank(kind, name, handler, mode, description):
    return {
        "type": kind,
        "name": name,
        "handler": handler,
        "mode": mode,
        "attempts": "",
        "description": description,
        "parameters": [],
        "return_schema": None,
        "errors": None,
        "payload_schema": None,
    }


def _contract_blob(view):
    return {
        "description": view["description"],
        "parameters": view["parameters"],
        "return": view["return_schema"],
        "errors": view["errors"],
        "payload_schema": view["payload_schema"],
    }


def _parameter_value(param):
    if "default" in param:
        try:
            json.dumps(param["default"])
        except TypeError:
            return empty_value(param.get("schema") or {})
        return param["default"]
    return empty_value(param.get("schema") or {})


def _resolve_ref(root, ref):
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return {}
    node = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            return {}
        node = node[part]
    return node


def _loads(text, invalid):
    try:
        return json.loads(text), None
    except json.JSONDecodeError:
        return None, invalid
