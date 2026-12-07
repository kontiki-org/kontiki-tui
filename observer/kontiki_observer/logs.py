# Instance log files: one stem per instance, lines capped.
#
# A stem is {service}-{id}.log. id is the instance id without dashes,
# first 12 characters. Numeric backups {stem}.log.N are read highest N
# first, then the current file.
import re
from datetime import datetime, timezone
from pathlib import Path

_RECORD_START = re.compile(r"^\d{4}-\d{2}-\d{2}")
_RECORD_TIME = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})(?:,(\d{3}))?")
_ROTATED = re.compile(r"^(.+)\.log\.(\d+)$")


def read(directory, instances, max_lines, keep):
    records = []
    index = 0
    for service, instance_id in instances:
        for path in _files(directory, service, instance_id):
            for record in _records(path):
                if not keep(record):
                    continue
                records.append((_at(record[0]), index, record))
                index += 1
    records.sort(key=lambda item: (item[0] is None, item[0] or "", item[1]))
    lines = [line for _at, _index, record in records for line in record]
    truncated = len(lines) > max_lines
    if truncated:
        lines = lines[-max_lines:]
    return lines, truncated


def flow_line(flow_id, record):
    return "[flow={}]".format(flow_id) in record[0]


def period_line(since, until, record):
    at = _at(record[0])
    if at is None:
        return False
    if since is not None and at < _parse(since):
        return False
    if until is not None and at >= _parse(until):
        return False
    return True


# -----
# Internal
# -----


def _stem(service, instance_id):
    sanitized = re.sub(r"[^A-Za-z0-9._-]", "_", service)
    short_id = instance_id.replace("-", "")[:12]
    return "{}-{}".format(sanitized, short_id)


def _files(directory, service, instance_id):
    stem = _stem(service, instance_id)
    folder = Path(directory)
    rotated = []
    for path in folder.iterdir():
        match = _ROTATED.match(path.name)
        if match is None or match.group(1) != stem or not path.is_file():
            continue
        rotated.append((int(match.group(2)), path))
    rotated.sort(key=lambda item: item[0], reverse=True)
    paths = [path for _index, path in rotated]
    current = folder / "{}.log".format(stem)
    if current.is_file():
        paths.append(current)
    return paths


def _records(path):
    records = []
    current = None
    for line in path.read_text().splitlines():
        if _RECORD_START.match(line):
            if current is not None:
                records.append(current)
            current = [line]
        elif current is not None:
            current.append(line)
    if current is not None:
        records.append(current)
    return records


def _at(line):
    match = _RECORD_TIME.match(line)
    if match is None:
        return None
    text = "{}T{}".format(match.group(1), match.group(2))
    if match.group(3):
        text = "{}.{}".format(text, match.group(3))
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def _parse(value):
    return datetime.fromisoformat(value)
