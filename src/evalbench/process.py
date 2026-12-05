"""Run a command with a wall-clock timeout, process-group cleanup and resource limits.

Output goes straight to a log file (never into memory), and the command runs in its own
session so a timeout can kill grandchildren such as test binaries spawned by ``go test``.
"""

from __future__ import annotations

import contextlib
import os
import resource
import shlex
import signal
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

# Largest file the command may write, including its own log. Runaway output is a
# common way for a broken test to fill the disk of an evaluation machine.
DEFAULT_MAX_FILE_BYTES = 256 * 1024 * 1024
TERM_GRACE_SECONDS = 3.0


@dataclass(frozen=True)
class CommandResult:
    argv: tuple[str, ...]
    exit_code: int
    timed_out: bool
    duration: float
    log_path: Path

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def describe_exit(self) -> str:
        if self.timed_out:
            return "timed out"
        if self.exit_code < 0:
            try:
                name = signal.Signals(-self.exit_code).name
            except ValueError:
                name = f"signal {-self.exit_code}"
            if name == "SIGXFSZ":
                return f"killed by {name} (file size limit exceeded)"
            return f"killed by {name}"
        return f"exit code {self.exit_code}"


def _set_limits(max_file_bytes: int) -> Callable[[], None]:
    # apply() runs in the child between fork and exec, where coverage cannot follow it;
    # tests/test_process.py checks its effect on the command instead.
    def apply() -> None:  # pragma: no cover
        _soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
        limit = max_file_bytes if hard == resource.RLIM_INFINITY else min(max_file_bytes, hard)
        resource.setrlimit(resource.RLIMIT_FSIZE, (limit, hard))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    return apply


def _signal_group(pgid: int, sig: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pgid, sig)


def run_logged(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout: float,
    log_path: Path,
    on_timeout: Callable[[], None] | None = None,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> CommandResult:
    """Run ``argv`` with stdout and stderr appended to ``log_path``."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with log_path.open("wb") as log:
        log.write(f"$ {shlex.join(argv)}\n".encode())
        log.flush()
        proc = subprocess.Popen(
            list(argv),
            cwd=cwd,
            env=dict(env),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            preexec_fn=_set_limits(max_file_bytes),
        )
        timed_out = False
        try:
            exit_code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            if on_timeout is not None:
                on_timeout()
            _signal_group(proc.pid, signal.SIGTERM)
            try:
                exit_code = proc.wait(timeout=TERM_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                _signal_group(proc.pid, signal.SIGKILL)
                exit_code = proc.wait()
        finally:
            # Background processes left behind by the command die with it.
            _signal_group(proc.pid, signal.SIGKILL)
    return CommandResult(tuple(argv), exit_code, timed_out, time.monotonic() - started, log_path)


def tail(path: Path, lines: int = 20) -> str:
    """Last ``lines`` lines of a log file, decoded leniently."""
    if not path.is_file():
        return ""
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        handle.seek(max(0, size - 64 * 1024))
        data = handle.read()
    return "\n".join(data.decode("utf-8", "replace").splitlines()[-lines:])
