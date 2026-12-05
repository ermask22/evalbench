from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from evalbench.report import build_report, render_markdown, write_report
from evalbench.store import FailedCheck, RunRecord, load_records, new_run_id, save_record, slug
from tests.helpers import write


def record(
    run_id: str, status: str = "pass", task_id: str = "task-a", failed: int = 0
) -> RunRecord:
    total = max(4, failed)
    return RunRecord(
        run_id=run_id,
        task_id=task_id,
        label="candidate",
        patch="candidate.patch",
        patch_sha256="0" * 64,
        backend="local",
        status=status,
        score=1.0 if status == "pass" else 0.0,
        checks_passed=total - failed,
        checks_total=total,
        duration_seconds=1.25,
        reason="all checks passed"
        if status == "pass"
        else f"{failed} of {total} checks did not pass",
        failed_checks=[
            FailedCheck(f"check | {i}", "failed", "got 1 | want 2") for i in range(failed)
        ],
    )


def test_run_ids_sort_by_time_and_never_collide(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    first = new_run_id(runs, "task-a", "Float Sum.First!", now)
    assert first == "20260102T030405Z-task-a-float-sum-first"
    # The id is claimed by creating its folder, so the next caller gets another one.
    assert (runs / first).is_dir()
    assert new_run_id(runs, "task-a", "Float Sum.First!", now) == f"{first}-2"
    assert new_run_id(runs, "task-a", "Float Sum.First!", now) == f"{first}-3"


def test_slug() -> None:
    assert slug("  ") == "patch"
    assert slug("My Patch (v2)") == "my-patch-v2"


def test_records_round_trip_and_bad_files_are_reported(tmp_path: Path) -> None:
    original = record("20260102T030405Z-task-a-x", status="fail", failed=2)
    save_record(tmp_path, original)
    write(tmp_path / "broken" / "result.json", "{not json")
    write(tmp_path / "list" / "result.json", "[]")
    write(
        tmp_path / "unknown" / "result.json",
        json.dumps({**original.to_json(), "run_id": "u", "status": "odd"}),
    )
    write(
        tmp_path / "wrong-checks" / "result.json",
        json.dumps({**original.to_json(), "run_id": "w", "failed_checks": ["not a check"]}),
    )
    # A run that was interrupted has claimed its folder and never wrote a record.
    (tmp_path / "interrupted").mkdir()
    records, unreadable = load_records(tmp_path)
    assert records == [original]
    assert sorted(p.parent.name for p in unreadable) == [
        "broken",
        "list",
        "unknown",
        "wrong-checks",
    ]


def test_without_a_runs_folder_there_are_no_records(tmp_path: Path) -> None:
    assert load_records(tmp_path / "runs") == ([], [])


def test_report_uses_the_latest_runs() -> None:
    records = [
        record("1-a"),
        record("2-b", status="fail", failed=1),
        record("3-c", task_id="task-b"),
    ]
    report = build_report(records, last=2)
    assert report["runs_available"] == 3
    assert [run["run_id"] for run in report["runs"]] == ["2-b", "3-c"]
    assert report["summary"] == {
        "runs": 2,
        "passed": 1,
        "pass_rate": 0.5,
        "by_task": {"task-a": {"runs": 1, "passed": 0}, "task-b": {"runs": 1, "passed": 1}},
    }
    assert build_report(records, last=0)["runs_considered"] == 3


def test_markdown_explains_failures_and_escapes_tables() -> None:
    report = build_report([record("1-a", status="fail", failed=7)], last=0, unreadable=1)
    text = render_markdown(report)
    assert "0 of 1 runs passed (0.0%)" in text
    assert "| 1-a | task-a | candidate | fail | 0/7 | 1.2s |" in text
    assert "- `1-a`: 7 of 7 checks did not pass" in text
    assert "- failed `check \\| 0`: got 1 \\| want 2" in text
    assert "  - and 2 more" in text
    assert "1 unreadable run record(s) were skipped." in text


def test_empty_report() -> None:
    assert "No runs recorded yet" in render_markdown(build_report([], last=20))


def test_write_report(tmp_path: Path) -> None:
    json_path, md_path = write_report(build_report([record("1-a")], last=0), tmp_path / "out")
    assert json.loads(json_path.read_text())["summary"]["passed"] == 1
    assert "| 1-a | task-a | candidate | pass | 4/4 | 1.2s |" in md_path.read_text()
