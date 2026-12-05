from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

from evalbench.layout import Layout
from evalbench.sandbox import (
    SandboxView,
    apply_patch,
    create_sandbox,
    deterministic_env,
    open_sandbox,
    remove_tree,
)
from evalbench.taskspec import Task
from tests.helpers import write


def host_env(task: Task, root: Path) -> dict[str, str]:
    view = SandboxView(
        str(root / "work"), str(root / "verifier"), str(root / "results"), "/h", "/t"
    )
    return deterministic_env(
        task_id=task.id, view=view, path=os.environ["PATH"], python="python3", go_cache="/c"
    )


def test_sandbox_copies_task_with_modes(task: Task) -> None:
    sandbox = create_sandbox(task)
    try:
        assert (sandbox.work / "sum.sh").stat().st_mode & 0o111
        assert (sandbox.verifier / "run.sh").is_file()
        assert (sandbox.naive / "naive_check.sh").is_file()
        for directory in (sandbox.results, sandbox.home, sandbox.tmp):
            assert directory.is_dir()
            assert not any(directory.iterdir())
        assert not (sandbox.root / "solution").exists(), "the answer key never enters a sandbox"
    finally:
        remove_tree(sandbox.root)


def test_a_task_without_a_naive_check_gets_an_empty_naive_folder(task: Task) -> None:
    task.naive_check.unlink()
    sandbox = create_sandbox(task)
    try:
        assert sandbox.naive.is_dir()
        assert not any(sandbox.naive.iterdir())
    finally:
        remove_tree(sandbox.root)


def test_open_sandbox_cleans_up_unless_kept(task: Task) -> None:
    with open_sandbox(task) as sandbox:
        root = sandbox.root
    assert not root.exists()
    with open_sandbox(task, keep=True) as sandbox:
        kept = sandbox.root
    assert kept.exists()
    remove_tree(kept)


def test_apply_patch(task: Task, tmp_path: Path) -> None:
    with open_sandbox(task) as sandbox:
        result = apply_patch(
            sandbox, task.solution_patch, tmp_path / "patch.log", host_env(task, sandbox.root)
        )
        assert result.ok, (tmp_path / "patch.log").read_text()
        assert "shift" not in (sandbox.work / "sum.sh").read_text()


def test_apply_patch_is_all_or_nothing(task: Task, tmp_path: Path) -> None:
    good = task.solution_patch.read_text()
    bad = good + good.replace("sum.sh", "missing.sh")
    patch = write(tmp_path / "bad.patch", bad)
    with open_sandbox(task) as sandbox:
        result = apply_patch(sandbox, patch, tmp_path / "patch.log", host_env(task, sandbox.root))
        assert not result.ok
        assert "shift" in (sandbox.work / "sum.sh").read_text(), (
            "a failed patch must not half-apply"
        )
    assert "missing.sh" in (tmp_path / "patch.log").read_text()


def test_apply_patch_ignores_an_enclosing_repository(task: Task, tmp_path: Path) -> None:
    outer = tmp_path / "outer-repo"
    outer.mkdir()
    subprocess.run(["git", "init", "-q", str(outer)], check=True)
    sandbox = create_sandbox(task, parent=outer)
    try:
        result = apply_patch(
            sandbox, task.solution_patch, tmp_path / "patch.log", host_env(task, sandbox.root)
        )
        assert result.ok, (tmp_path / "patch.log").read_text()
        assert "shift" not in (sandbox.work / "sum.sh").read_text()
    finally:
        remove_tree(sandbox.root)


def test_deterministic_env_does_not_inherit(
    monkeypatch: pytest.MonkeyPatch, bench: Layout, task: Task
) -> None:
    monkeypatch.setenv("PYTHONPATH", "/somewhere/else")
    monkeypatch.setenv("GOFLAGS", "-race")
    env = host_env(task, bench.root)
    assert "PYTHONPATH" not in env
    assert env["GOFLAGS"] == "-count=1"
    assert env["TZ"] == "UTC"
    assert env["PYTHONHASHSEED"] == "0"
    assert env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert env["EVALBENCH_TASK"] == "tiny-sum"


def test_remove_tree_handles_read_only_directories(tmp_path: Path) -> None:
    locked = tmp_path / "cache" / "locked"
    write(locked / "file.txt", "data")
    locked.chmod(0o555)
    remove_tree(tmp_path / "cache")
    assert not (tmp_path / "cache").exists()
    remove_tree(tmp_path / "never-existed")


def test_remove_tree_handles_directories_without_any_permission(tmp_path: Path) -> None:
    sealed = tmp_path / "cache" / "sealed"
    write(sealed / "inner" / "file.txt", "data")
    (sealed / "inner").chmod(0)
    sealed.chmod(0)
    remove_tree(tmp_path / "cache")
    assert not (tmp_path / "cache").exists()


def test_remove_tree_never_touches_what_a_symlink_points_to(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    write(outside / "keep.txt", "not part of the tree")
    outside.chmod(0o500)
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "link").symlink_to(outside, target_is_directory=True)
    try:
        remove_tree(tree)
        assert not tree.exists()
        assert (outside / "keep.txt").is_file()
        assert stat.S_IMODE(outside.stat().st_mode) == 0o500
    finally:
        outside.chmod(0o700)
