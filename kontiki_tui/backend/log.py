import logging
import os
import re
import shutil
import subprocess
import time
from typing import Optional

_LNAV_MISSING_WARNED = False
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


def collect_flow_log_excerpt(log_directory, flow_id, instance_keys, max_lines=2000):
    """Last ``max_lines`` of matching records, including traceback
    continuations, merged chronologically across the flow's instances.

    Records are collected as blocks (matching line + continuation lines
    until the next record), then sorted by their timestamp prefix. The
    sort is stable: same-millisecond records keep scan order, and records
    without a parsable timestamp stay at the end, in scan order.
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
    blocks.sort(key=lambda item: (item[0] is None, item[0] or ""))
    lines = [line for _timestamp, block in blocks for line in block]
    cap = max_lines if isinstance(max_lines, int) and max_lines > 0 else 2000
    return lines[-cap:]


def is_lnav_available() -> bool:
    return shutil.which("lnav") is not None


def _warn_lnav_missing_once() -> None:
    global _LNAV_MISSING_WARNED
    if _LNAV_MISSING_WARNED:
        return
    logging.warning(
        "lnav is not installed; falling back to python log reader with reduced "
        "filtering capabilities."
    )
    _LNAV_MISSING_WARNED = True


def _tail_lines(path: str, max_lines: Optional[int]) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fid:
            lines = fid.readlines()
    except Exception as e:
        logging.warning("Cannot read log file %s: %s", path, e, exc_info=True)
        return ""

    if isinstance(max_lines, int) and max_lines > 0:
        lines = lines[-max_lines:]
    return "".join(lines)


def _resolve_candidate_files(
    log_folder: str, log_files: Optional[list[str]]
) -> list[str]:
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


def _python_get_log(
    pattern: str,
    log_folder: str,
    filter_out: list[str],
    max_lines: Optional[int] = None,
    log_files: Optional[list[str]] = None,
) -> str:
    candidate_files = _resolve_candidate_files(log_folder, log_files)
    if not candidate_files:
        return ""

    pattern_re = (
        re.compile(re.escape(pattern), flags=re.IGNORECASE) if pattern else None
    )
    filter_out_res = [re.compile(item, flags=re.IGNORECASE) for item in filter_out]
    collected = []

    for file_path in candidate_files:
        raw = _tail_lines(file_path, max_lines=max_lines)
        if not raw:
            continue
        for line in raw.splitlines():
            if pattern_re and not pattern_re.search(line):
                continue
            if any(regex.search(line) for regex in filter_out_res):
                continue
            collected.append(line)

    if isinstance(max_lines, int) and max_lines > 0:
        collected = collected[-max_lines:]
    return "\n".join(collected)


def _lnav_log_line_count(log_paths: list[str]) -> Optional[int]:
    """Return the number of rows in lnav's all_logs view for these paths."""
    if not log_paths:
        return None
    count_cmd = [
        "lnav",
        "-n",
        *log_paths,
        "-c",
        ";select count(*) as n from all_logs",
    ]
    try:
        count_proc = subprocess.run(
            count_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5
        )
        if count_proc.returncode != 0:
            return None
        count_text = count_proc.stdout.decode()
        match = re.search(r"\b(\d+)\b", count_text)
        if match:
            return int(match.group(1))
        return None
    except Exception as e:
        logging.debug("Unable to query log line count via lnav: %s", e, exc_info=True)
        return None


def get_log(
    pattern,
    log_folder,
    filter_out=[],
    max_lines: Optional[int] = None,
    log_files: Optional[list[str]] = None,
):
    if not is_lnav_available():
        _warn_lnav_missing_once()
        return _python_get_log(
            pattern, log_folder, filter_out, max_lines=max_lines, log_files=log_files
        )

    # lnav target: explicit file list when filtered, whole folder otherwise.
    lnav_targets = log_files if log_files is not None else [log_folder]
    if not lnav_targets:
        return ""

    if pattern:
        pattern = re.escape(pattern)
        cmd = ["lnav", "-n", "-c", rf":filter-in {pattern}"]
    else:
        cmd = ["lnav", "-n"]
    for f in filter_out:
        cmd.extend(["-c", rf":filter-out {f}"])
    cmd.extend(lnav_targets)

    # Count the same paths the read opens. Slice only when that view
    # is longer than max_lines. log_line is the 0-based index in the view,
    # so the predicate keeps the last max_lines rows and matches every row
    # when the view is shorter.
    should_slice = False
    if isinstance(max_lines, int) and max_lines > 0:
        line_count = _lnav_log_line_count(lnav_targets)
        should_slice = line_count is not None and line_count > max_lines

    if should_slice:
        cmd.extend(
            [
                "-c",
                (
                    ";UPDATE all_logs SET log_mark = 1 "
                    "WHERE log_line >= (SELECT count(*) FROM all_logs) - %d" % max_lines
                ),
                "-c",
                ":write-raw-to -",
            ]
        )

    logging.info(f"lnav cmd = {cmd}")

    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    raw_output = proc.stdout.decode()
    stderr_text = proc.stderr.decode()

    if proc.returncode == 0 and "error:" not in stderr_text.lower():
        return raw_output

    logging.warning(
        "lnav failed (exit=%s); falling back to python log reader. stderr=%s",
        proc.returncode,
        stderr_text.strip() or "(empty)",
    )
    return _python_get_log(
        pattern, log_folder, filter_out, max_lines=max_lines, log_files=log_files
    )
