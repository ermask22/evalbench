"""evalbench export-harbor: what it writes, what it refuses, and where it never writes."""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import json
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from evalbench import __version__, harbor_export
from evalbench.backends import DockerBackend, container_env
from evalbench.canary import CANARY, CANARY_GUID
from evalbench.cli import main
from evalbench.harbor_export import (
    HARBOR_VERSION,
    JUDGE_COMMAND,
    JUDGE_MODULES,
    VERIFIER_MEMORY_MB,
    agent_dockerfile,
    export_problems,
    export_tasks,
    task_toml,
    verifier_dockerfile,
)
from evalbench.layout import Layout
from evalbench.taskspec import Task, discover_tasks
from tests.helpers import REPO_ROOT, write


def export_cli(bench: Layout, *args: str) -> int:
    return main(["--root", str(bench.root), "export-harbor", *args])


def files_under(folder: Path) -> dict[str, Path]:
    return {
        path.relative_to(folder).as_posix(): path
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def snapshot(folder: Path) -> dict[str, str]:
    """Every file under ``folder`` with a digest of its bytes."""
    return {
        name: hashlib.sha256(path.read_bytes()).hexdigest()
        for name, path in files_under(folder).items()
    }


def test_an_export_holds_the_files_of_a_harbor_task(task: Task, tmp_path: Path) -> None:
    [dest] = export_tasks([task], tmp_path)
    assert dest == tmp_path / "tiny-sum"
    files = files_under(dest)
    assert sorted(files) == sorted(
        [
            "task.toml",
            "instruction.md",
            "environment/Dockerfile",
            "environment/starter/sum.sh",
            "solution/solve.sh",
            "solution/solution.patch",
            "tests/Dockerfile",
            "tests/test.sh",
            "tests/verifier/run.sh",
            "tests/harness/config.json",
            *(f"tests/harness/evalbench/{name}" for name in JUDGE_MODULES),
        ]
    )
    copies = {
        "instruction.md": task.instruction,
        "environment/starter/sum.sh": task.starter_dir / "sum.sh",
        "solution/solution.patch": task.solution_patch,
        "tests/verifier/run.sh": task.verifier_script,
    }
    package = Path(harbor_export.__file__).parent
    copies.update({f"tests/harness/evalbench/{name}": package / name for name in JUDGE_MODULES})
    for name, source in copies.items():
        assert files[name].read_bytes() == source.read_bytes(), name
    # The files the export writes itself: only the two scripts are executable.
    for name in ("task.toml", "environment/Dockerfile", "tests/Dockerfile", "tests/test.sh"):
        assert files[name].read_bytes().endswith(b"\n")
        assert b"\r" not in files[name].read_bytes()
    written = [name for name in files if name not in copies or name.startswith("tests/harness")]
    modes = {name: files[name].stat().st_mode & 0o777 for name in written}
    assert modes == {
        name: 0o755 if name in ("solution/solve.sh", "tests/test.sh") else 0o644 for name in written
    }
    for name, source in copies.items():
        if not name.startswith("tests/harness"):
            assert files[name].stat().st_mode == source.stat().st_mode, name


def test_task_toml_reads_back_as_harbor_reads_it(task: Task, tmp_path: Path) -> None:
    [dest] = export_tasks([task], tmp_path, agent_timeout=900)
    data = tomllib.loads((dest / "task.toml").read_text(encoding="utf-8"))
    assert data == {
        "schema_version": "1.4",
        "source": "evalbench",
        "artifacts": ["/task/work"],
        "task": {
            "name": "evalbench/tiny-sum",
            "version": __version__,
            "description": "Sum script ignores its first argument",
            "keywords": ["fixture"],
        },
        "metadata": {
            "language": "bash",
            "category": "debugging",
            "difficulty": "easy",
            "tags": ["fixture"],
        },
        "verifier": {
            "timeout_sec": 90.0,
            "environment_mode": "separate",
            "environment": {
                "network_mode": "no-network",
                "memory_mb": 2048,
                "build_timeout_sec": 1800.0,
                "os": "linux",
            },
        },
        "agent": {"timeout_sec": 900.0},
        "environment": {"network_mode": "public", "build_timeout_sec": 1800.0, "os": "linux"},
    }


def test_any_title_reads_back_exactly(task: Task) -> None:
    title = 'A "quoted" \\ back\tslash, a DEL \x7f and a naïve café'
    data = tomllib.loads(task_toml(dataclasses.replace(task, title=title, tags=("a-b",))))
    assert data["task"]["description"] == title
    assert data["task"]["keywords"] == ["a-b"]


def test_the_verifier_uses_the_memory_cap_of_the_docker_backend(bench: Layout) -> None:
    assert DockerBackend(bench).memory == f"{VERIFIER_MEMORY_MB // 1024}g"


def test_the_judge_gets_the_environment_of_the_docker_backend(task: Task, tmp_path: Path) -> None:
    [dest] = export_tasks([task], tmp_path)
    config = json.loads((dest / "tests" / "harness" / "config.json").read_text(encoding="utf-8"))
    assert config == {
        "task": "tiny-sum",
        "timeout": 30,
        "root": "/task",
        "uid": 1000,
        "gid": 1000,
        "env": container_env(task),
    }
    assert (config["env"]["EVALBENCH_WORKSPACE"], config["env"]["HOME"]) == (
        "/task/work",
        "/task/home",
    )


def test_the_agents_build_context_holds_the_starter_and_nothing_hidden(
    task: Task, tmp_path: Path
) -> None:
    [dest] = export_tasks([task], tmp_path)
    context = dest / "environment"
    assert sorted(files_under(context)) == ["Dockerfile", "starter/sum.sh"]
    hidden = {
        digest
        for folder in (task.tests_dir, task.solution_patch.parent, task.candidates_dir)
        for digest in snapshot(folder).values()
    }
    assert [name for name, digest in snapshot(context).items() if digest in hidden] == []
    marked = [
        name
        for name, path in files_under(context).items()
        if CANARY_GUID.encode() in path.read_bytes()
    ]
    assert marked == []
    dockerfile = (context / "Dockerfile").read_text(encoding="utf-8").splitlines()
    copied = [line for line in dockerfile if line.startswith(("COPY", "ADD"))]
    assert copied == ["COPY starter/ /task/work/"]


def test_no_real_task_puts_anything_but_its_starter_in_the_agents_image(tmp_path: Path) -> None:
    tasks = discover_tasks(REPO_ROOT / "tasks")
    for task, dest in zip(tasks, export_tasks(tasks, tmp_path), strict=True):
        context = files_under(dest / "environment")
        starter = files_under(task.starter_dir)
        assert sorted(context) == sorted(["Dockerfile", *(f"starter/{n}" for n in starter)])
        marked = [
            name for name, path in context.items() if CANARY_GUID.encode() in path.read_bytes()
        ]
        assert marked == [], task.id


def test_the_images_build_on_the_tasks_toolchain_image(task: Task) -> None:
    write(
        task.dockerfile,
        "# How the Docker backend uses this image.\n\n# More of the same.\n"
        "FROM debian:bookworm-slim\nRUN true\nWORKDIR /task/work\n\n",
    )
    agent = agent_dockerfile(task).splitlines()
    verifier = verifier_dockerfile(task).splitlines()
    for lines in (agent, verifier):
        assert [line for line in lines if line.startswith("FROM ")] == ["FROM debian:bookworm-slim"]
        assert lines[lines.index("FROM debian:bookworm-slim") + 1] == "RUN true"
        assert [line for line in lines if line.startswith("WORKDIR")] == ["WORKDIR /task/work"]
        assert lines[-1] == "WORKDIR /task/work"
        assert "Docker backend uses this image" not in "\n".join(lines)
    assert "COPY starter/ /task/work/" in agent
    assert "      && apt-get install -y --no-install-recommends git \\" in agent
    assert CANARY_GUID not in "\n".join(agent)
    assert f"# {CANARY}" in verifier
    assert "      && apt-get install -y --no-install-recommends python3 \\" in verifier
    assert verifier[-3:] == [
        "# the harness's variables (docker run --env).",
        "RUN env -0 > /tests/harness/image-env",
        "WORKDIR /task/work",
    ]
    assert "COPY . /tests/" in verifier


def test_a_dockerfile_without_a_final_workdir_keeps_its_last_line(task: Task) -> None:
    write(task.dockerfile, "FROM debian:bookworm-slim\nRUN true\n")
    lines = agent_dockerfile(task).splitlines()
    assert lines[lines.index("RUN true") + 1].startswith("# git, for solution/solve.sh")


def test_test_sh_starts_the_judge_from_its_copy(task: Task, tmp_path: Path) -> None:
    [dest] = export_tasks([task], tmp_path)
    lines = (dest / "tests" / "test.sh").read_text(encoding="utf-8").splitlines()
    assert lines[:2] == ["#!/bin/bash", f"# {CANARY}"]
    assert lines[-2:] == [
        "cd /tests/harness",
        f"exec {' '.join(JUDGE_COMMAND)} --tests /tests --logs /logs/verifier",
    ]


def run_solve(script: Path, work: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(script), str(work)], capture_output=True, text=True, check=False
    )


def test_solve_sh_applies_the_solution_as_the_harness_does(task: Task, tmp_path: Path) -> None:
    [dest] = export_tasks([task], tmp_path / "export")
    # A repository above the workspace would make git apply skip every path: the
    # workspace is not at its top. solve.sh stops git from looking for one.
    trial = tmp_path / "trial"
    subprocess.run(["git", "init", "--quiet", str(trial)], check=True)
    work = trial / "work"
    shutil.copytree(task.starter_dir, work)
    script = dest / "solution" / "solve.sh"
    done = run_solve(script, work)
    assert done.returncode == 0, done.stderr
    assert "Applied patch sum.sh cleanly." in done.stderr
    starter = (task.starter_dir / "sum.sh").read_text(encoding="utf-8")
    assert (work / "sum.sh").read_text(encoding="utf-8") == starter.replace("shift\n", "", 1)
    # All or nothing: applied twice, the patch no longer fits and nothing changes.
    solved = snapshot(work)
    again = run_solve(script, work)
    assert again.returncode != 0
    assert "patch does not apply" in again.stderr
    assert snapshot(work) == solved


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ("notes", "missing candidates/NOTES.md"),
        ("crlf", "starter/sum.sh has CRLF line endings"),
        ("canary", "starter/notes.txt contains the canary GUID that marks hidden files"),
        ("no-from", "Dockerfile: the first instruction after its comments must be FROM"),
        ("no-dockerfile", "missing Dockerfile"),
    ],
)
def test_a_task_that_validate_would_reject_is_not_exported(
    bench: Layout,
    task: Task,
    tmp_path: Path,
    change: str,
    problem: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if change == "notes":
        (task.candidates_dir / "NOTES.md").unlink()
    elif change == "crlf":
        (task.starter_dir / "sum.sh").write_bytes(b"#!/usr/bin/env bash\r\necho 0\r\n")
    elif change == "canary":
        write(task.starter_dir / "notes.txt", f"{CANARY}\n")
    elif change == "no-from":
        write(task.dockerfile, "# A comment and nothing else.\n")
    else:
        task.dockerfile.unlink()
    assert problem in export_problems(task)
    out = tmp_path / "out"
    assert export_cli(bench, "tiny-sum", "--out", str(out)) == 1
    err = capsys.readouterr().err
    assert err.startswith("refused   tiny-sum: ")
    assert problem in err
    assert err.endswith("error: 1 of 1 tasks cannot be exported; nothing was written\n")
    assert not out.exists()


def test_the_cli_exports_and_says_where(
    bench: Layout,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    assert export_cli(bench, "--all", "--out", "harbor") == 0
    assert capsys.readouterr().out.splitlines() == [
        "exported  tiny-sum  harbor/tiny-sum",
        "1 task in Harbor's task format (schema 1.4) in harbor",
    ]
    data = tomllib.loads((tmp_path / "harbor" / "tiny-sum" / "task.toml").read_text())
    assert data["agent"]["timeout_sec"] == 1800.0


def test_each_task_is_exported_once_in_the_order_given(
    bench: Layout,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    second = bench.tasks_dir / "tiny-sum-2"
    shutil.copytree(bench.tasks_dir / "tiny-sum", second)
    toml = second / "task.toml"
    toml.write_text(toml.read_text().replace('id = "tiny-sum"', 'id = "tiny-sum-2"', 1))
    monkeypatch.chdir(tmp_path)
    assert export_cli(bench, "tiny-sum-2", "tiny-sum", "tiny-sum-2", "--out", "harbor") == 0
    assert capsys.readouterr().out.splitlines() == [
        "exported  tiny-sum-2  harbor/tiny-sum-2",
        "exported  tiny-sum    harbor/tiny-sum",
        "2 tasks in Harbor's task format (schema 1.4) in harbor",
    ]
    assert sorted(path.name for path in (tmp_path / "harbor").iterdir()) == [
        "tiny-sum",
        "tiny-sum-2",
    ]


@pytest.mark.parametrize("args", [[], ["tiny-sum", "--all"]])
def test_name_the_tasks_or_give_all(
    bench: Layout, tmp_path: Path, args: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert export_cli(bench, *args, "--out", str(tmp_path / "out")) == 2
    assert capsys.readouterr().err == "error: name the tasks to export, or give --all\n"
    assert not (tmp_path / "out").exists()


def test_the_agent_timeout_is_a_positive_number_of_seconds(
    bench: Layout, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        export_cli(bench, "--all", "--out", str(tmp_path), "--agent-timeout", "0")
    assert exit_info.value.code == 2
    assert "--agent-timeout: must be at least 1, got 0" in capsys.readouterr().err


@pytest.mark.parametrize("where", ["tasks", "tasks/tiny-sum", "tasks/tiny-sum/starter/harbor"])
def test_it_never_writes_inside_the_tasks(
    bench: Layout, where: str, capsys: pytest.CaptureFixture[str]
) -> None:
    before = snapshot(bench.tasks_dir)
    assert export_cli(bench, "--all", "--out", str(bench.root / where)) == 2
    tasks = bench.tasks_dir.resolve()
    assert capsys.readouterr().err == (
        f"error: --out {bench.root / where} is inside {tasks}, which the export reads from\n"
    )
    assert snapshot(bench.tasks_dir) == before


def test_out_must_be_a_folder(
    bench: Layout, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = write(tmp_path / "out", "a file\n")
    assert export_cli(bench, "--all", "--out", str(out)) == 2
    assert capsys.readouterr().err == f"error: --out {out} is not a folder\n"
    assert out.read_text() == "a file\n"


def test_an_earlier_export_is_replaced_and_nothing_else_is_touched(
    bench: Layout, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    assert export_cli(bench, "--all", "--out", str(out)) == 0
    write(out / "tiny-sum" / "stale.txt", "left from an earlier export\n")
    (out / "tiny-sum" / "tests" / "verifier").chmod(0o555)
    mine = {
        "README.md": "notes of my own\n",
        "other-task/task.toml": 'source = "someone else"\n',
        "results/job.log": "a log\n",
    }
    for name, text in mine.items():
        write(out / name, text)
    assert export_cli(bench, "--all", "--out", str(out)) == 0
    assert not (out / "tiny-sum" / "stale.txt").exists()
    assert (out / "tiny-sum" / "tests" / "verifier" / "run.sh").is_file()
    assert {name: (out / name).read_text() for name in mine} == mine


@pytest.mark.parametrize("kind", ["folder", "file", "symlink"])
def test_it_never_replaces_what_it_did_not_export(
    bench: Layout, tmp_path: Path, kind: str, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    dest = out / "tiny-sum"
    if kind == "folder":
        write(dest / "task.toml", 'source = "someone else"\n')
    elif kind == "file":
        write(dest, "a file of the same name\n")
    else:
        # Even an earlier export is not replaced through a symlink.
        assert export_cli(bench, "--all", "--out", str(tmp_path / "elsewhere")) == 0
        out.mkdir()
        dest.symlink_to(tmp_path / "elsewhere" / "tiny-sum")
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert export_cli(bench, "--all", "--out", str(out)) == 2
    assert capsys.readouterr().err == (
        f"error: {dest} exists and is not a task that evalbench exported; "
        "move it away or choose another --out\n"
    )
    assert snapshot(tmp_path) == before


def test_the_judge_needs_no_harness_module_that_is_not_shipped_with_it() -> None:
    package = Path(harbor_export.__file__).parent
    needed: set[str] = set()
    for name in JUDGE_MODULES:
        for node in ast.walk(ast.parse((package / name).read_text(encoding="utf-8"))):
            modules: list[str] = []
            if isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            for module in modules:
                parts = module.split(".")
                if parts[0] == "evalbench":
                    needed.add(f"{parts[1]}.py" if len(parts) > 1 else "__init__.py")
    assert needed <= set(JUDGE_MODULES)


def test_harbor_is_pinned_to_the_release_the_export_follows() -> None:
    text = (REPO_ROOT / "requirements-harbor.txt").read_text(encoding="utf-8")
    pins = [line for line in text.splitlines() if line and not line.startswith("#")]
    assert pins == [f"harbor=={HARBOR_VERSION}"]
