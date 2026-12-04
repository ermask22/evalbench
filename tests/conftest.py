"""Shared fixtures: a throwaway benchmark root holding the tiny-sum fixture task."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from evalbench.layout import Layout
from evalbench.taskspec import Task, load_task
from tests.helpers import FIXTURE_TASK


@pytest.fixture
def bench(tmp_path: Path) -> Layout:
    """A benchmark root with one valid task, ``tiny-sum``."""
    root = tmp_path / "bench"
    shutil.copytree(FIXTURE_TASK, root / "tasks" / "tiny-sum")
    (root / "pyproject.toml").write_text('[project]\nname = "bench"\n', encoding="utf-8")
    return Layout(root)


@pytest.fixture
def task(bench: Layout) -> Task:
    return load_task(bench.tasks_dir / "tiny-sum")
