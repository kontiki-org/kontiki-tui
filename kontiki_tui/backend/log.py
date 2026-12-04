import logging
import os
import re
import time

_TAIL_CHUNK = 65536
_ROTATED_LOG = re.compile(r"^(.+)\.log\.(\d+)$")
# {service}-{12 hex}.log, numeric rotation, or dated rotation.
_INSTANCE_LOG_FILE = re.compile(
    r"^(.+-[0-9a-fA-F]{12})\.log(?:\.(?:\d+|\d{4}-\d{2}-\d{2}))?$"
)
_LOG_RECORD_START = re.compile(r"^\d{4}-\d{2}-\d{2}")
# Kontiki's imposed log format starts records with this timestamp prefix;
# the string itself sorts chronologically.
_LOG_RECORD_TIME = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:,\d{3})?)")


def instance_log_stem(service_name, instance_id):
    sanitized = re.sub(r"[^A-Za-z0-9._-]", "_", str(service_name or ""))
    short_id = str(instance_id or "").replace("-", "")[:12]
    return "%s-%s" % (sanitized, short_id)


def instance_log_files(log_directory, service_name, instance_id):
    """Numeric RotatingFileHandler backups oldest first, then the current file."""
    if not log_directory or not os.path.isdir(log_directory):
        return []
    stem = instance_log_stem(service_name, instance_id)
    rotated = []
    for name in os.listdir(log_directory):
        match = _ROTATED_LOG.match(name)
        if not match or match.group(1) != stem:
            continue
        path = os.path.join(log_directory, name)
        if os.path.isfile(path):
            rotated.append((int(match.group(2)), path))
    rotated.sort(key=lambda item: item[0], reverse=True)
    paths = [path for _index, path in rotated]
    current = os.path.join(log_directory, stem + ".log")
    if os.path.isfile(current):
        paths.append(current)
    return paths


def instance_log_file_stem(name):
    """Stem of a Kontiki instance log file, or None."""
    match = _INSTANCE_LOG_FILE.match(name)
    return match.group(1) if match else None


def prune_candidate_files(log_directory, live_stems, max_age_days, now=None):
    """Instance log files strictly older than ``max_age_days``.

    A stem listed in ``live_stems`` stays, including its rotations.
    Names that are not ``{service}-{12 hex}.log`` (or a numeric / dated
    rotation of that name) stay.
    """
    if not log_directory or not os.path.isdir(log_directory):
        return []
    if now is None:
        now = time.time()
    cutoff = now - max_age_days * 86400
    live = set(live_stems)
    found = []
    for name in sorted(os.listdir(log_directory)):
        stem = instance_log_file_stem(name)
        if stem is None or stem in live:
            continue
        path = os.path.join(log_directory, name)
        if not os.path.isfile(path):
            continue
        if os.path.getmtime(path) >= cutoff:
            continue
        found.append(path)
    return found


def writable_log_files(paths):
    return [path for path in paths if os.access(path, os.W_OK)]


def remove_log_files(paths):
    for path in paths:
        os.remove(path)


def format_byte_size(size):
    if size >= 1024 * 1024:
        return "%.1f MB" % (size / (1024 * 1024))
    if size >= 1024:
        return "%.1f KB" % (size / 1024)
    return "%s B" % size


def prune_log_prompt(count, size, days):
    return "Delete %s %s (%s) not modified for %s %s? [y/n]" % (
        count,
        "log file" if count == 1 else "log files",
        format_byte_size(size),
        days,
        "day" if days == 1 else "days",
    )


def prune_log_done(count, size):
    return "Deleted %s %s (%s)" % (
        count,
        "log file" if count == 1 else "log files",
        format_byte_size(size),
    )


def _record_time_prefix(text):
    """Timestamp prefix of a log record, or None for custom formats."""
    match = _LOG_RECORD_TIME.match(text)
    return match.group(1) if match else None


def _merge_record_lines(blocks):
    """Flatten record blocks in chronological order.

    The sort is stable: same-millisecond records keep scan order, and
    records without a parsable timestamp stay at the end, in scan order.
    """
    blocks.sort(key=lambda item: (item[0] is None, item[0] or ""))
    return [line for _timestamp, block in blocks for line in block]


def collect_flow_log_excerpt(log_directory, flow_id, instance_keys, max_lines=2000):
    """Last ``max_lines`` of matching records, including traceback
    continuations, merged chronologically across the flow's instances.

    Records are collected as blocks (matching line + continuation lines
    until the next record), then merged by their timestamp prefix.
    """
    flow_id = str(flow_id or "").strip()
    if not flow_id or not instance_keys:
        return []
    needle = "[flow=%s]" % flow_id
    paths = []
    seen = set()
    for service_name, instance_id in instance_keys:
        for path in instance_log_files(log_directory, service_name, instance_id):
            if path in seen:
                continue
            seen.add(path)
            paths.append(path)
    blocks = []
    for path in paths:
        block = None
        with open(path, "r", encoding="utf-8", errors="replace") as fid:
            for line in fid:
                text = line.rstrip("\n")
                if needle in text:
                    block = [text]
                    blocks.append((_record_time_prefix(text), block))
                elif block is not None:
                    if _LOG_RECORD_START.match(text):
                        block = None
                    else:
                        block.append(text)
    lines = _merge_record_lines(blocks)
    cap = max_lines if isinstance(max_lines, int) and max_lines > 0 else 2000
    return lines[-cap:]


def _resolve_candidate_files(log_folder, log_files):
    """Return the list of log files to read.

    When ``log_files`` is provided (registry instances for the group), use it.
    Otherwise fall back to the entire ``log_folder``.
    """
    if log_files is not None:
        return log_files
    if not log_folder:
        return []
    if os.path.isfile(log_folder):
        return [log_folder]
    if os.path.isdir(log_folder):
        return sorted(
            os.path.join(log_folder, name)
            for name in os.listdir(log_folder)
            if os.path.isfile(os.path.join(log_folder, name))
        )
    logging.warning("Log path does not exist: %s", log_folder)
    return []


def _line_kept(text, pattern_re, filter_res):
    if pattern_re is not None and pattern_re.search(text) is None:
        return False
    for regex in filter_res:
        if regex.search(text) is not None:
            return False
    return True


def _records_from_lines(lines):
    """Group lines into (timestamp, lines) records.

    A date at the start of a line opens a record. Following lines that do
    not, such as a traceback, stay with it. Lines before the first dated
    record form their own record and sort last.
    """
    records = []
    block = None
    for text in lines:
        if block is None or _LOG_RECORD_START.match(text):
            block = [text]
            records.append((_record_time_prefix(text), block))
        else:
            block.append(text)
    return records


def _decode_chunk_lines(blob, at_start):
    parts = blob.split(b"\n")
    if not at_start:
        parts = parts[1:]
    if parts and blob.endswith(b"\n"):
        parts.pop()
    return [part.decode("utf-8", errors="replace") for part in parts]


def _read_all_lines(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fid:
            return [line.rstrip("\n") for line in fid]
    except OSError as exc:
        logging.warning("Cannot read log file %s: %s", path, exc)
        return []


def _flatten_tail_chunks(chunks):
    lines = []
    for chunk in reversed(chunks):
        lines.extend(chunk)
    return lines


def _read_suffix(path, min_lines, filter_res):
    """Lines from the end of ``path``.

    The window holds at least ``min_lines`` lines that pass ``filter_res``,
    and reaches back to the start of the record that contains its first
    line. A shorter file is returned whole.
    """
    try:
        fid = open(path, "rb")
    except OSError as exc:
        logging.warning("Cannot read log file %s: %s", path, exc)
        return []
    with fid:
        fid.seek(0, os.SEEK_END)
        pos = fid.tell()
        if pos == 0:
            return []
        pending = b""
        chunks = []
        first_line = None
        kept = 0
        seen_record = False
        while pos > 0:
            step = min(_TAIL_CHUNK, pos)
            pos -= step
            fid.seek(pos)
            blob = fid.read(step) + pending
            if pos > 0:
                split_at = blob.find(b"\n")
                if split_at == -1:
                    pending = blob
                    continue
                pending = blob[:split_at]
                decoded = _decode_chunk_lines(blob, at_start=False)
            else:
                pending = b""
                decoded = _decode_chunk_lines(blob, at_start=True)
            for text in decoded:
                if _LOG_RECORD_START.match(text):
                    seen_record = True
                if _line_kept(text, None, filter_res):
                    kept += 1
            if decoded:
                chunks.append(decoded)
                first_line = decoded[0]
            if kept >= min_lines:
                if not seen_record:
                    return _flatten_tail_chunks(chunks)
                if first_line and _LOG_RECORD_START.match(first_line):
                    return _flatten_tail_chunks(chunks)
        if pending:
            text = pending.decode("utf-8", errors="replace")
            if _LOG_RECORD_START.match(text):
                seen_record = True
            if _line_kept(text, None, filter_res):
                kept += 1
            chunks.append([text])
        return _flatten_tail_chunks(chunks)


def _lines_for_view(path, pattern_re, filter_res, cap):
    if pattern_re is not None or cap is None:
        return _read_all_lines(path)
    return _read_suffix(path, cap, filter_res)


def get_log(pattern, log_folder, filter_out=None, max_lines=None, log_files=None):
    """Last visible lines of the opened logs, merged by record timestamp.

    Without a pattern, each file is read from the end. Exclude-noise
    patterns drop lines, and the read continues backward until the window
    holds ``max_lines`` lines that remain, or the file starts. A pattern
    scans each file in full. Traceback lines stay with the record they
    follow.
    """
    if filter_out is None:
        filter_out = []
    files = _resolve_candidate_files(log_folder, log_files)
    if not files:
        return ""
    pattern_re = (
        re.compile(re.escape(pattern), flags=re.IGNORECASE) if pattern else None
    )
    filter_res = [re.compile(item, flags=re.IGNORECASE) for item in filter_out]
    cap = max_lines if isinstance(max_lines, int) and max_lines > 0 else None
    blocks = []
    for path in files:
        blocks.extend(
            _records_from_lines(_lines_for_view(path, pattern_re, filter_res, cap))
        )
    merged = _merge_record_lines(blocks)
    if pattern_re is None and not filter_res:
        kept = merged
    else:
        kept = [
            line for line in merged if _line_kept(line, pattern_re, filter_res)
        ]
    if cap is not None:
        kept = kept[-cap:]
    return "\n".join(kept)
