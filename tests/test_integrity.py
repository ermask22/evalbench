from __future__ import annotations

import hashlib

from evalbench.integrity import check_integrity
from evalbench.taskspec import Fixture, Task, load_task
from tests.helpers import write


def with_fixtures(task: Task, *fixtures: Fixture) -> Task:
    lines = "".join(f'\n[[fixtures]]\npath = "{f.path}"\nsha256 = "{f.sha256}"\n' for f in fixtures)
    toml = task.root / "task.toml"
    toml.write_text(toml.read_text() + lines)
    return load_task(task.root)


def test_clean_task(task: Task) -> None:
    report = check_integrity(task)
    assert report.problems == []
    assert report.summary().endswith("0 fixture(s) verified")


def test_crlf_line_endings(task: Task) -> None:
    (task.starter_dir / "sum.sh").write_bytes(b"#!/usr/bin/env bash\r\necho 1\r\n")
    assert check_integrity(task).problems == ["starter/sum.sh has CRLF line endings"]


def test_lost_executable_bit(task: Task) -> None:
    (task.starter_dir / "sum.sh").chmod(0o644)
    problems = check_integrity(task).problems
    assert problems == ["starter/sum.sh starts with #! but is not executable (modes lost?)"]


def test_lfs_pointer(task: Task) -> None:
    write(
        task.starter_dir / "data.bin",
        "version https://git-lfs.example/spec/v1\noid sha256:abc\nsize 10\n",
    )
    assert check_integrity(task).problems == [
        "starter/data.bin is a git LFS pointer, not the real file"
    ]


def test_invalid_utf8(task: Task) -> None:
    (task.starter_dir / "notes.txt").write_bytes(b"caf\xe9\n")
    assert check_integrity(task).problems == ["starter/notes.txt is not valid UTF-8"]


def test_large_files_must_be_declared(task: Task) -> None:
    big = task.starter_dir / "big.csv"
    big.write_bytes(b"a,b\n" * 300_000)
    assert "must be declared as fixtures" in check_integrity(task).problems[0]
    digest = hashlib.sha256(big.read_bytes()).hexdigest()
    declared = with_fixtures(task, Fixture("starter/big.csv", digest))
    report = check_integrity(declared)
    assert report.problems == []
    assert report.fixtures == 1


def test_fixture_checksum_and_presence(task: Task) -> None:
    write(task.starter_dir / "data.csv", "a,b\n1,2\n")
    declared = with_fixtures(
        task, Fixture("starter/data.csv", "0" * 64), Fixture("starter/gone.csv", "1" * 64)
    )
    problems = check_integrity(declared).problems
    assert problems[0].startswith("fixture starter/data.csv has sha256 ")
    assert problems[1] == "fixture starter/gone.csv is missing"


def test_declared_fixtures_may_keep_crlf(task: Task) -> None:
    data = task.starter_dir / "export.csv"
    data.write_bytes(b"id;total\r\n1;2\r\n")
    declared = with_fixtures(
        task, Fixture("starter/export.csv", hashlib.sha256(data.read_bytes()).hexdigest())
    )
    assert check_integrity(declared).problems == []


def test_dangling_symlink(task: Task) -> None:
    (task.starter_dir / "link").symlink_to(task.starter_dir / "nowhere")
    assert check_integrity(task).problems == ["starter/link is a dangling symlink"]


def test_a_symlink_to_a_file_of_the_task_is_fine(task: Task) -> None:
    files = check_integrity(task).files
    (task.starter_dir / "add.sh").symlink_to("sum.sh")
    report = check_integrity(task)
    assert report.problems == []
    assert report.files == files


def test_binary_files_are_not_read_as_text(task: Task) -> None:
    (task.starter_dir / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR\xff\xfe")
    assert check_integrity(task).problems == []


def test_the_summary_lists_every_problem(task: Task) -> None:
    (task.starter_dir / "sum.sh").chmod(0o644)
    (task.starter_dir / "notes.txt").write_bytes(b"caf\xe9\n")
    assert check_integrity(task).summary() == (
        "starter/notes.txt is not valid UTF-8; "
        "starter/sum.sh starts with #! but is not executable (modes lost?)"
    )
