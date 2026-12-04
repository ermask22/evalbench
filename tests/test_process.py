from __future__ import annotations

import os
import time
from pathlib import Path

from evalbench.process import run_logged, tail

ENV = {"PATH": "/usr/bin:/bin"}


def is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A zombie still answers signal 0; check its state.
    status = Path(f"/proc/{pid}/stat")
    return not (status.exists() and status.read_text().split()[2] == "Z")


def wait_until_gone(pid: int, seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not is_running(pid):
            return True
        time.sleep(0.05)
    return False


def test_captures_output_and_exit_code(tmp_path: Path) -> None:
    log = tmp_path / "out.log"
    result = run_logged(
        ["bash", "-c", "echo to-stdout; echo to-stderr >&2; exit 3"],
        cwd=tmp_path,
        env=ENV,
        timeout=10,
        log_path=log,
    )
    assert result.exit_code == 3
    assert not result.ok
    assert result.describe_exit() == "exit code 3"
    text = log.read_text()
    assert text.startswith("$ bash -c ")
    assert "to-stdout" in text
    assert "to-stderr" in text


def test_timeout_kills_the_whole_process_group(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    started = time.monotonic()
    result = run_logged(
        ["bash", "-c", f"sleep 60 & echo $! > {pid_file}; wait"],
        cwd=tmp_path,
        env=ENV,
        timeout=0.5,
        log_path=tmp_path / "out.log",
    )
    assert result.timed_out
    assert result.describe_exit() == "timed out"
    assert time.monotonic() - started < 10
    assert wait_until_gone(int(pid_file.read_text())), "the grandchild survived the timeout"


def test_background_processes_die_with_the_command(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    result = run_logged(
        ["bash", "-c", f"sleep 60 & echo $! > {pid_file}"],
        cwd=tmp_path,
        env=ENV,
        timeout=10,
        log_path=tmp_path / "out.log",
    )
    assert result.ok
    assert wait_until_gone(int(pid_file.read_text())), "a background process outlived the command"


def test_file_size_limit_stops_runaway_output(tmp_path: Path) -> None:
    result = run_logged(
        ["dd", "if=/dev/zero", f"of={tmp_path / 'big'}", "bs=1M", "count=4"],
        cwd=tmp_path,
        env=ENV,
        timeout=10,
        log_path=tmp_path / "out.log",
        max_file_bytes=1024 * 1024,
    )
    assert not result.ok
    assert result.describe_exit() == "killed by SIGXFSZ (file size limit exceeded)"
    assert (tmp_path / "big").stat().st_size <= 1024 * 1024


def test_environment_is_exactly_what_was_given(tmp_path: Path) -> None:
    log = tmp_path / "env.log"
    run_logged(
        ["env"],
        cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin", "ONLY": "this"},
        timeout=10,
        log_path=log,
    )
    lines = set(log.read_text().splitlines()[1:])
    assert lines == {"PATH=/usr/bin:/bin", "ONLY=this"}


def test_tail_returns_last_lines(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    log.write_text("".join(f"line {i}\n" for i in range(100)))
    assert tail(log, 2) == "line 98\nline 99"
    assert tail(tmp_path / "missing.log") == ""
