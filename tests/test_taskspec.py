from __future__ import annotations

from pathlib import Path

import pytest

from evalbench.taskspec import TaskSpecError, discover_tasks, find_task, load_task
from tests.helpers import write

VALID = """\
id = "demo-task"
title = "A demo"
language = "python"
category = "debugging"
difficulty = "easy"
timeout = 60
tags = ["demo"]

[requires]
python = ">=3.11"

[[fixtures]]
path = "starter/data.csv"
sha256 = "{digest}"
"""
DIGEST = "a" * 64


def make_task(tmp_path: Path, text: str, name: str = "demo-task") -> Path:
    folder = tmp_path / name
    write(folder / "task.toml", text)
    return folder


def test_loads_a_valid_task(tmp_path: Path) -> None:
    task = load_task(make_task(tmp_path, VALID.format(digest=DIGEST)))
    assert task.id == "demo-task"
    assert task.timeout == 60
    assert task.tags == ("demo",)
    assert task.requires == {"python": ">=3.11"}
    assert task.fixtures[0].path == "starter/data.csv"
    assert task.verifier_script == tmp_path / "demo-task" / "tests" / "run.sh"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('id = "demo-task"', 'id = "other"', "must match the folder name"),
        ('id = "demo-task"', 'id = "Demo_Task"', "lowercase kebab-case"),
        ('language = "python"', 'language = "cobol"', "'language' must be one of"),
        ('category = "debugging"', 'category = "misc"', "'category' must be one of"),
        ("timeout = 60", "timeout = 1", "between 5 and 1800"),
        ("timeout = 60", 'timeout = "60"', "integer number of seconds"),
        ('tags = ["demo"]', "tags = []", "non-empty list"),
        ('tags = ["demo"]', 'tags = ["Demo Tag"]', "kebab-case"),
        ('python = ">=3.11"', 'python = "3.11+"', "invalid version clause"),
        ('python = ">=3.11"', 'perl = ">=5"', "unknown tool"),
        (f'sha256 = "{DIGEST}"', 'sha256 = "abc"', "invalid sha256"),
        ('path = "starter/data.csv"', 'path = "../escape.csv"', "relative to the task folder"),
        ('title = "A demo"', 'title = "A demo"\nowner = "me"', "unknown keys: owner"),
    ],
)
def test_rejects_invalid_fields(tmp_path: Path, old: str, new: str, message: str) -> None:
    text = VALID.format(digest=DIGEST).replace(old, new)
    with pytest.raises(TaskSpecError, match=message):
        load_task(make_task(tmp_path, text))


def test_reports_every_problem_at_once(tmp_path: Path) -> None:
    text = VALID.format(digest=DIGEST).replace("timeout = 60", "timeout = 0")
    text = text.replace('difficulty = "easy"', 'difficulty = "trivial"')
    with pytest.raises(TaskSpecError) as excinfo:
        load_task(make_task(tmp_path, text))
    assert "timeout" in str(excinfo.value)
    assert "difficulty" in str(excinfo.value)


def test_rejects_invalid_toml(tmp_path: Path) -> None:
    with pytest.raises(TaskSpecError, match=r"task\.toml"):
        load_task(make_task(tmp_path, "id = "))


def test_missing_task_toml(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    with pytest.raises(TaskSpecError, match=r"missing task\.toml"):
        load_task(tmp_path / "empty")


def test_discover_requires_every_folder_to_be_a_task(tmp_path: Path) -> None:
    make_task(tmp_path, VALID.format(digest=DIGEST))
    (tmp_path / "stray").mkdir()
    (tmp_path / ".hidden").mkdir()
    with pytest.raises(TaskSpecError, match=r"stray: missing task\.toml"):
        discover_tasks(tmp_path)


def test_find_task_lists_known_tasks(tmp_path: Path) -> None:
    make_task(tmp_path, VALID.format(digest=DIGEST))
    (tmp_path / ".cache").mkdir()
    assert find_task(tmp_path, "demo-task").id == "demo-task"
    with pytest.raises(TaskSpecError, match=r"available: demo-task$"):
        find_task(tmp_path, "nope")
    with pytest.raises(TaskSpecError, match=r"unknown task '\.cache'"):
        find_task(tmp_path, ".cache")
    with pytest.raises(TaskSpecError, match="unknown task"):
        find_task(tmp_path, "../demo-task")
