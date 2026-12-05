"""The execution backends, without needing a Docker daemon."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from evalbench import backends
from evalbench.backends import (
    CONTAINER_PATH,
    DockerBackend,
    LocalBackend,
    docker_version,
    make_backend,
)
from evalbench.layout import Layout
from evalbench.process import CommandResult
from evalbench.sandbox import create_sandbox
from evalbench.taskspec import Task
from evalbench.toolchain import ToolStatus


def options(argv: list[str], flag: str) -> list[str]:
    """Every value given to ``flag`` in ``argv``."""
    return [argv[i + 1] for i, arg in enumerate(argv[:-1]) if arg == flag]


def test_docker_runs_offline_capped_and_with_a_read_only_verifier(
    bench: Layout, task: Task, tmp_path: Path
) -> None:
    sandbox = create_sandbox(task, parent=tmp_path)
    argv = DockerBackend(bench, memory="1g").run_argv(
        task, sandbox, sandbox.verifier / "run.sh", "evalbench-tiny-sum-1"
    )
    assert argv[:3] == ["docker", "run", "--rm"]
    assert options(argv, "--name") == ["evalbench-tiny-sum-1"]
    assert options(argv, "--network") == ["none"]
    assert options(argv, "--memory") == ["1g"]
    assert options(argv, "--pids-limit") == ["1024"]
    assert options(argv, "--user") == [f"{os.getuid()}:{os.getgid()}"]
    assert options(argv, "--mount") == [
        f"type=bind,source={sandbox.root},target=/task",
        f"type=bind,source={sandbox.verifier},target=/task/verifier,readonly",
    ]
    assert options(argv, "--workdir") == ["/task/work"]
    assert argv[-3:] == ["evalbench-tiny-sum:local", "bash", "/task/verifier/run.sh"]


def test_docker_environment_uses_container_paths_only(
    bench: Layout, task: Task, tmp_path: Path
) -> None:
    sandbox = create_sandbox(task, parent=tmp_path)
    argv = DockerBackend(bench).run_argv(task, sandbox, sandbox.verifier / "run.sh", "c")
    env = dict(item.split("=", 1) for item in options(argv, "--env"))
    assert env["PATH"] == CONTAINER_PATH
    assert env["HOME"] == "/task/home"
    assert env["TMPDIR"] == "/task/tmp"
    assert env["EVALBENCH_WORKSPACE"] == "/task/work"
    assert env["EVALBENCH_VERIFIER"] == "/task/verifier"
    assert env["EVALBENCH_RESULTS"] == "/task/results"
    assert env["EVALBENCH_PYTHON"] == "python3"
    assert env["TZ"] == "UTC"
    host_paths = [value for value in env.values() if str(tmp_path) in value]
    assert host_paths == []


def test_docker_client_keeps_the_callers_settings_and_the_container_gets_none(
    bench: Layout, task: Task, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}

    def fake_run_logged(argv: list[str], **kwargs: Any) -> CommandResult:
        seen.update(kwargs, argv=argv)
        return CommandResult(tuple(argv), 0, False, 0.0, kwargs["log_path"])

    monkeypatch.setattr(backends, "run_logged", fake_run_logged)
    monkeypatch.setenv("DOCKER_HOST", "unix:///run/user/1000/docker.sock")
    sandbox = create_sandbox(task, parent=tmp_path)
    DockerBackend(bench).run_script(task, sandbox, sandbox.verifier / "run.sh", tmp_path / "log")
    # A rootless or remote daemon is reached through the caller's environment...
    assert seen["env"]["DOCKER_HOST"] == "unix:///run/user/1000/docker.sock"
    # ...which never becomes part of the verifier's environment.
    inside = dict(item.split("=", 1) for item in options(seen["argv"], "--env"))
    assert "DOCKER_HOST" not in inside
    assert seen["timeout"] == task.timeout


def test_docker_image_is_built_from_the_dockerfile_alone_once(
    bench: Layout, task: Task, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[list[str], bytes]] = []

    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append((argv, kwargs["stdin"].read()))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    backend = DockerBackend(bench)
    assert backend.prepare(task, tmp_path / "logs") is None
    assert backend.prepare(task, tmp_path / "logs") is None
    # "-" sends the Dockerfile on stdin with no build context: nothing from the task
    # folder, tests and solution included, can be copied into the image.
    assert calls == [
        (
            ["docker", "build", "--tag", "evalbench-tiny-sum:local", "-"],
            task.dockerfile.read_bytes(),
        )
    ]


def test_a_failed_docker_build_is_reported_with_its_log(
    bench: Layout, task: Task, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 17)

    monkeypatch.setattr(subprocess, "run", fake_run)
    problem = DockerBackend(bench).prepare(task, tmp_path / "logs")
    assert problem == (
        f"docker build failed (exit code 17); see {tmp_path / 'logs' / 'docker-build.log'}"
    )


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError(2, "No such file or directory", "docker"),
        subprocess.TimeoutExpired(["docker", "build"], 1800),
    ],
)
def test_a_docker_build_that_cannot_run_is_reported(
    bench: Layout,
    task: Task,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        raise error

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert DockerBackend(bench).prepare(task, tmp_path / "logs") == f"docker build failed: {error}"


def test_a_container_that_times_out_is_removed(
    bench: Layout, task: Task, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[list[str]] = []
    commands: list[list[str]] = []

    def fake_run_logged(argv: list[str], **kwargs: Any) -> CommandResult:
        started.append(argv)
        kwargs["on_timeout"]()
        return CommandResult(tuple(argv), -9, True, 0.0, kwargs["log_path"])

    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        commands.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    sandbox = create_sandbox(task, parent=tmp_path)
    backend = DockerBackend(bench)
    monkeypatch.setattr(backends, "run_logged", fake_run_logged)
    monkeypatch.setattr(subprocess, "run", fake_run)
    result = backend.run_script(task, sandbox, sandbox.verifier / "run.sh", tmp_path / "log")
    assert result.timed_out
    # Killing the client does not stop the container; removing it does.
    assert commands == [["docker", "rm", "--force", *options(started[0], "--name")]]


def test_docker_toolchain_needs_only_bash_git_and_the_daemon(
    bench: Layout, task: Task, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backends, "docker_version", lambda: "27.3.1")
    statuses = DockerBackend(bench).toolchain(task)
    assert [status.tool for status in statuses] == ["bash", "git", "docker"]
    assert statuses[-1] == ToolStatus("docker", ">=20", "27.3.1")


@pytest.mark.parametrize(
    ("exit_code", "stdout", "version"),
    [(0, "27.3.1\n", "27.3.1"), (1, "", None), (0, "\n", None)],
    ids=["daemon-running", "daemon-down", "no-version"],
)
def test_docker_version_is_the_daemons(
    monkeypatch: pytest.MonkeyPatch, exit_code: int, stdout: str, version: str | None
) -> None:
    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert argv == ["docker", "version", "--format", "{{.Server.Version}}"]
        return subprocess.CompletedProcess(argv, exit_code, stdout=stdout, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert docker_version() == version


def test_docker_version_is_none_without_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert docker_version() is None


def test_local_path_puts_pinned_tools_first(bench: Layout) -> None:
    parts = LocalBackend(bench).host_path().split(os.pathsep)
    assert parts[:2] == [str(bench.toolchain_bin), str(Path(sys.executable).parent)]


def test_make_backend(bench: Layout) -> None:
    assert make_backend("local", bench).name == "local"
    assert make_backend("docker", bench).name == "docker"
