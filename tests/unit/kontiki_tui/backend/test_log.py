import os
from pathlib import Path

import pytest

from kontiki_tui.backend import log as log_backend


@pytest.fixture
def tmp_logs_dir(tmp_path: Path) -> Path:
    d = tmp_path / "logs"
    d.mkdir()
    return d


def test_get_log_filters_pattern_and_noise(tmp_logs_dir: Path):
    path = tmp_logs_dir / "a.log"
    path.write_text(
        "\n".join(
            [
                "INFO hello world",
                "ERROR bad stuff",
                "INFO hello again",
                "DEBUG noisy",
            ]
        ),
        encoding="utf-8",
    )

    out = log_backend.get_log(
        pattern="hello",
        log_folder=str(tmp_logs_dir),
        filter_out=[r"DEBUG", r"ERROR"],
        max_lines=None,
    )
    assert out.splitlines() == ["INFO hello world", "INFO hello again"]


def test_get_log_keeps_the_last_lines(tmp_logs_dir: Path):
    path = tmp_logs_dir / "a.log"
    path.write_text("\n".join(["line %s" % i for i in range(10)]), encoding="utf-8")

    out = log_backend.get_log(
        pattern="",
        log_folder=str(tmp_logs_dir),
        filter_out=[],
        max_lines=3,
    )
    assert out.splitlines() == ["line 7", "line 8", "line 9"]


def test_get_log_reads_the_tail_not_the_old_prefix(tmp_logs_dir: Path):
    path = tmp_logs_dir / "a.log"
    lines = ["2026-09-19 13:29:25,%03d old" % i for i in range(1, 40)]
    lines.append("2026-09-19 13:29:26,000 newest")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    out = log_backend.get_log("", str(tmp_logs_dir), [], max_lines=1)
    assert out == "2026-09-19 13:29:26,000 newest"


def test_get_log_tails_past_one_chunk(tmp_logs_dir: Path):
    path = tmp_logs_dir / "a.log"
    lines = ["line %04d %s" % (index, "x" * 40) for index in range(3000)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert path.stat().st_size > log_backend._TAIL_CHUNK * 2

    out = log_backend.get_log("", str(tmp_logs_dir), [], max_lines=2000)
    assert out.splitlines() == lines[-2000:]


def test_get_log_dated_tail_crosses_a_chunk(tmp_logs_dir: Path):
    path = tmp_logs_dir / "a.log"
    lines = []
    for index in range(3000):
        lines.append(
            "2026-09-19 13:%02d:%02d,%03d %s"
            % (index // 60, index % 60, index % 1000, "y" * 40)
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    out = log_backend.get_log("", str(tmp_logs_dir), [], max_lines=2000)
    assert out.splitlines() == lines[-2000:]


def test_get_log_merges_files_chronologically(tmp_logs_dir: Path):
    monitor = tmp_logs_dir / "kontiki-monitor-4bda44271a11.log"
    engine = tmp_logs_dir / "alert-engine-service-16dc66429783.log"
    monitor.write_text(
        "\n".join(
            [
                "2026-09-19 13:29:25,101 - 4bda44271a11 - INFO - publishing",
                "2026-09-19 13:29:25,103 - 4bda44271a11 - INFO - publishing",
                "2026-09-19 13:29:25,107 - 4bda44271a11 - INFO - publishing",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    engine.write_text(
        "2026-09-19 13:29:25,105 - 16dc66429783 - INFO - received\n",
        encoding="utf-8",
    )

    out = log_backend.get_log("", str(tmp_logs_dir), [], max_lines=10)
    stamps = [line.split(" - ")[0] for line in out.splitlines()]
    assert stamps == [
        "2026-09-19 13:29:25,101",
        "2026-09-19 13:29:25,103",
        "2026-09-19 13:29:25,105",
        "2026-09-19 13:29:25,107",
    ]


def test_get_log_keeps_traceback_with_its_record(tmp_logs_dir: Path):
    failing = tmp_logs_dir / "ServiceA-aaaaaaaaaaaa.log"
    later = tmp_logs_dir / "ServiceB-bbbbbbbbbbbb.log"
    failing.write_text(
        "\n".join(
            [
                "2026-09-19 13:29:25,100 - a - ERROR - boom",
                "Traceback (most recent call last):",
                "ValueError: boom",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    later.write_text(
        "2026-09-19 13:29:25,200 - b - INFO - after\n",
        encoding="utf-8",
    )

    out = log_backend.get_log("", str(tmp_logs_dir), [], max_lines=10)
    assert out.splitlines() == [
        "2026-09-19 13:29:25,100 - a - ERROR - boom",
        "Traceback (most recent call last):",
        "ValueError: boom",
        "2026-09-19 13:29:25,200 - b - INFO - after",
    ]


def test_get_log_caps_a_record_split_by_the_window(tmp_logs_dir: Path):
    path = tmp_logs_dir / "ServiceA-aaaaaaaaaaaa.log"
    path.write_text(
        "\n".join(
            [
                "2026-09-19 13:29:25,100 - a - ERROR - boom",
                "Traceback (most recent call last):",
                "ValueError: boom",
                "2026-09-19 13:29:25,200 - b - INFO - after",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    out = log_backend.get_log("", str(tmp_logs_dir), [], max_lines=2)
    assert out.splitlines() == [
        "ValueError: boom",
        "2026-09-19 13:29:25,200 - b - INFO - after",
    ]


def test_get_log_exclude_noise_reads_past_the_noisy_tail(tmp_logs_dir: Path):
    lines = ["2026-09-19 13:29:25,001 keep"]
    lines.extend(
        "2026-09-19 13:29:25,%03d DEBUG noise" % index for index in range(2, 30)
    )
    (tmp_logs_dir / "a.log").write_text("\n".join(lines) + "\n", encoding="utf-8")

    out = log_backend.get_log("", str(tmp_logs_dir), [r"DEBUG"], max_lines=1)
    assert out == "2026-09-19 13:29:25,001 keep"


def test_get_log_pattern_searches_the_whole_file(tmp_logs_dir: Path):
    lines = ["2026-09-19 13:29:25,001 needle here"]
    lines.extend("2026-09-19 13:29:25,%03d other" % index for index in range(2, 20))
    (tmp_logs_dir / "a.log").write_text("\n".join(lines) + "\n", encoding="utf-8")

    out = log_backend.get_log("needle", str(tmp_logs_dir), [], max_lines=1)
    assert out == "2026-09-19 13:29:25,001 needle here"


def test_get_log_same_millisecond_keeps_file_order(tmp_logs_dir: Path):
    (tmp_logs_dir / "ServiceA-aaaaaaaaaaaa.log").write_text(
        "2026-09-19 13:29:25,100 - a - INFO - first\n",
        encoding="utf-8",
    )
    (tmp_logs_dir / "ServiceB-bbbbbbbbbbbb.log").write_text(
        "2026-09-19 13:29:25,100 - b - INFO - second\n",
        encoding="utf-8",
    )

    out = log_backend.get_log("", str(tmp_logs_dir), [], max_lines=10)
    assert out.splitlines() == [
        "2026-09-19 13:29:25,100 - a - INFO - first",
        "2026-09-19 13:29:25,100 - b - INFO - second",
    ]


def test_get_log_with_log_files(tmp_logs_dir: Path):
    biz = tmp_logs_dir / "OrderSvc-aabbccddeeff.log"
    plat = tmp_logs_dir / "PlatformSvc-112233445566.log"
    biz.write_text("biz line\n", encoding="utf-8")
    plat.write_text("plat line\n", encoding="utf-8")

    out = log_backend.get_log(
        pattern="",
        log_folder=str(tmp_logs_dir),
        filter_out=[],
        log_files=[str(biz)],
    )
    assert out.strip() == "biz line"
    assert "plat line" not in out


def test_get_log_empty_log_files_list(tmp_logs_dir: Path):
    (tmp_logs_dir / "a.log").write_text("something\n", encoding="utf-8")
    out = log_backend.get_log(
        pattern="",
        log_folder=str(tmp_logs_dir),
        filter_out=[],
        log_files=[],
    )
    assert out == ""


def test_instance_log_files_numeric_rotations_oldest_first(tmp_logs_dir: Path):
    stem = "OrderSvc-aabbccddeeff"
    (tmp_logs_dir / ("%s.log" % stem)).write_text("cur\n", encoding="utf-8")
    (tmp_logs_dir / ("%s.log.1" % stem)).write_text("r1\n", encoding="utf-8")
    (tmp_logs_dir / ("%s.log.2" % stem)).write_text("r2\n", encoding="utf-8")
    (tmp_logs_dir / ("%s.log.2026-09-19" % stem)).write_text(
        "dated\n", encoding="utf-8"
    )
    (tmp_logs_dir / "OtherSvc-ffffffffffff.log.1").write_text(
        "nope\n", encoding="utf-8"
    )
    paths = log_backend.instance_log_files(
        str(tmp_logs_dir),
        "OrderSvc",
        "aabbccddeeff-0000-0000-0000-000000000000",
    )
    names = [Path(path).name for path in paths]
    assert names == [
        "%s.log.2" % stem,
        "%s.log.1" % stem,
        "%s.log" % stem,
    ]


def _age(path, mtime):
    os.utime(path, (mtime, mtime))


def test_prune_candidate_files_keeps_live_stems_and_recent_files(tmp_logs_dir: Path):
    now = 1_700_000_000
    old = now - 8 * 86400
    recent = now - 2 * 86400
    live = tmp_logs_dir / "OrderSvc-aabbccddeeff.log"
    live_rotated = tmp_logs_dir / "OrderSvc-aabbccddeeff.log.2"
    dead_old = tmp_logs_dir / "OldSvc-ffffffffffff.log"
    dead_old_rotated = tmp_logs_dir / "OldSvc-ffffffffffff.log.1"
    dead_recent = tmp_logs_dir / "OldSvc-eeeeeeeeeeee.log"
    dead_dated = tmp_logs_dir / "OldSvc-dddddddddddd.log.2026-09-19"
    registry_old = tmp_logs_dir / "ServiceRegistry-111111111111.log"
    other = tmp_logs_dir / "some_legacy.log"
    for path in (
        live,
        live_rotated,
        dead_old,
        dead_old_rotated,
        dead_recent,
        dead_dated,
        registry_old,
        other,
    ):
        path.write_text("x\n", encoding="utf-8")
    for path in (
        live,
        live_rotated,
        dead_old,
        dead_old_rotated,
        dead_dated,
        registry_old,
    ):
        _age(path, old)
    _age(dead_recent, recent)
    _age(other, old)
    found = log_backend.prune_candidate_files(
        str(tmp_logs_dir),
        {"OrderSvc-aabbccddeeff"},
        7,
        now=now,
    )
    assert [Path(path).name for path in found] == [
        "OldSvc-dddddddddddd.log.2026-09-19",
        "OldSvc-ffffffffffff.log",
        "OldSvc-ffffffffffff.log.1",
        "ServiceRegistry-111111111111.log",
    ]


def test_prune_candidate_files_boundary_is_strict(tmp_logs_dir: Path):
    now = 1_700_000_000
    cutoff = now - 7 * 86400
    exact = tmp_logs_dir / "OldSvc-ffffffffffff.log"
    older = tmp_logs_dir / "OldSvc-eeeeeeeeeeee.log"
    exact.write_text("x\n", encoding="utf-8")
    older.write_text("x\n", encoding="utf-8")
    _age(exact, cutoff)
    _age(older, cutoff - 1)
    found = log_backend.prune_candidate_files(str(tmp_logs_dir), set(), 7, now=now)
    assert [Path(path).name for path in found] == ["OldSvc-eeeeeeeeeeee.log"]


def test_writable_log_files_skips_unwritable(tmp_logs_dir: Path):
    open_file = tmp_logs_dir / "OldSvc-ffffffffffff.log"
    closed = tmp_logs_dir / "OldSvc-eeeeeeeeeeee.log"
    open_file.write_text("x\n", encoding="utf-8")
    closed.write_text("x\n", encoding="utf-8")
    closed.chmod(0)
    try:
        found = log_backend.writable_log_files([str(open_file), str(closed)])
    finally:
        closed.chmod(0o644)
    assert found == [str(open_file)]


def test_prune_log_prompt_and_remove(tmp_logs_dir: Path):
    path = tmp_logs_dir / "OldSvc-ffffffffffff.log"
    path.write_text("x\n", encoding="utf-8")
    assert log_backend.prune_log_prompt(1, 512, 1) == (
        "Delete 1 log file (512 B) not modified for 1 day? [y/n]"
    )
    assert log_backend.prune_log_done(2, 1024 * 1024) == "Deleted 2 log files (1.0 MB)"
    log_backend.remove_log_files([str(path)])
    assert not path.exists()


def test_collect_flow_log_excerpt_filters_and_caps(tmp_logs_dir: Path):
    uuid = "aabbccddeeff-0000-0000-0000-000000000000"
    current = tmp_logs_dir / "OrderSvc-aabbccddeeff.log"
    rotated = tmp_logs_dir / "OrderSvc-aabbccddeeff.log.1"
    rotated.write_text(
        "[flow=deadbeef0000] old other\n[flow=a1b2c3d4e5f6] from rotated\n",
        encoding="utf-8",
    )
    current.write_text(
        "no flow here\n[flow=a1b2c3d4e5f6] from current\n[flow=a1b2c3d4e5f6] latest\n",
        encoding="utf-8",
    )
    lines = log_backend.collect_flow_log_excerpt(
        str(tmp_logs_dir),
        "a1b2c3d4e5f6",
        [("OrderSvc", uuid)],
        max_lines=2,
    )
    assert lines == [
        "[flow=a1b2c3d4e5f6] from current",
        "[flow=a1b2c3d4e5f6] latest",
    ]


def test_collect_flow_log_excerpt_keeps_traceback(tmp_logs_dir: Path):
    uuid = "aabbccddeeff-0000-0000-0000-000000000000"
    (tmp_logs_dir / "OrderSvc-aabbccddeeff.log").write_text(
        "\n".join(
            [
                "2026-09-19 11:40:10,123 [flow=a1b2c3d4e5f6] Uncaught in rpc_example",
                "Traceback (most recent call last):",
                '  File "rpc_service.py", line 42, in rpc_example',
                '    raise RuntimeError("Unexpected Server error")',
                "RuntimeError: Unexpected Server error",
                "2026-09-19 11:40:10,200 INFO other line without this flow",
                "2026-09-19 11:40:10,300 [flow=deadbeef0000] other flow",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    lines = log_backend.collect_flow_log_excerpt(
        str(tmp_logs_dir),
        "a1b2c3d4e5f6",
        [("OrderSvc", uuid)],
        max_lines=20,
    )
    assert lines == [
        "2026-09-19 11:40:10,123 [flow=a1b2c3d4e5f6] Uncaught in rpc_example",
        "Traceback (most recent call last):",
        '  File "rpc_service.py", line 42, in rpc_example',
        '    raise RuntimeError("Unexpected Server error")',
        "RuntimeError: Unexpected Server error",
    ]


def test_collect_flow_log_excerpt_merges_instances_chronologically(
    tmp_logs_dir: Path,
):
    uuid_a = "aaaaaaaaaaaa-0000-0000-0000-000000000000"
    uuid_b = "bbbbbbbbbbbb-0000-0000-0000-000000000000"
    (tmp_logs_dir / "ServiceA-aaaaaaaaaaaa.log").write_text(
        "\n".join(
            [
                "2026-09-28 09:00:00,100 - hostA - INFO - [flow=f1] publish",
                "2026-09-28 09:00:00,300 - hostA - INFO - [flow=f1] done",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_logs_dir / "ServiceB-bbbbbbbbbbbb.log").write_text(
        "\n".join(
            [
                "2026-09-28 09:00:00,200 - hostB - ERROR - [flow=f1] handler failed",
                "Traceback (most recent call last):",
                "ValueError: boom",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    lines = log_backend.collect_flow_log_excerpt(
        str(tmp_logs_dir), "f1", [("ServiceA", uuid_a), ("ServiceB", uuid_b)], 2000
    )
    assert lines == [
        "2026-09-28 09:00:00,100 - hostA - INFO - [flow=f1] publish",
        "2026-09-28 09:00:00,200 - hostB - ERROR - [flow=f1] handler failed",
        "Traceback (most recent call last):",
        "ValueError: boom",
        "2026-09-28 09:00:00,300 - hostA - INFO - [flow=f1] done",
    ]


def test_collect_flow_log_excerpt_unparsable_records_stay_last(
    tmp_logs_dir: Path,
):
    uuid = "aabbccddeeff-0000-0000-0000-000000000000"
    (tmp_logs_dir / "OrderSvc-aabbccddeeff.log").write_text(
        "\n".join(
            [
                "[flow=f1] no timestamp scanned first",
                "2026-09-28 09:00:00,100 - host - INFO - [flow=f1] dated record",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    lines = log_backend.collect_flow_log_excerpt(
        str(tmp_logs_dir), "f1", [("OrderSvc", uuid)], 2000
    )
    assert lines == [
        "2026-09-28 09:00:00,100 - host - INFO - [flow=f1] dated record",
        "[flow=f1] no timestamp scanned first",
    ]
