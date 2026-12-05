"""Persist run records under ``.evalbench/runs/<run-id>/result.json``."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evalbench import __version__
from evalbench.scoring import Status, Verdict

_SLUG_RE = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class FailedCheck:
    name: str
    outcome: str
    message: str


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    task_id: str
    label: str
    patch: str
    patch_sha256: str
    backend: str
    status: str
    score: float
    checks_passed: int
    checks_total: int
    duration_seconds: float
    reason: str
    failed_checks: list[FailedCheck] = field(default_factory=list)
    harness_version: str = __version__

    @classmethod
    def from_verdict(
        cls,
        *,
        run_id: str,
        task_id: str,
        label: str,
        patch: Path,
        backend: str,
        verdict: Verdict,
        duration: float,
    ) -> RunRecord:
        return cls(
            run_id=run_id,
            task_id=task_id,
            label=label,
            patch=str(patch),
            patch_sha256=hashlib.sha256(patch.read_bytes()).hexdigest(),
            backend=backend,
            status=verdict.status.value,
            score=verdict.score,
            checks_passed=verdict.passed,
            checks_total=verdict.total,
            duration_seconds=round(duration, 2),
            reason=verdict.reason,
            failed_checks=[
                FailedCheck(check.name, check.outcome.value, check.message)
                for check in verdict.not_passed()
            ],
        )

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> RunRecord:
        failed = [FailedCheck(**item) for item in data.get("failed_checks", [])]
        fields = {key: value for key, value in data.items() if key != "failed_checks"}
        record = cls(**fields, failed_checks=failed)
        Status(record.status)  # reject records with an unknown status
        return record

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def slug(text: str) -> str:
    return _SLUG_RE.sub("-", text.lower()).strip("-") or "patch"


def new_run_id(runs_dir: Path, task_id: str, label: str, now: datetime | None = None) -> str:
    """Reserve a sortable, unique id, ``<UTC timestamp>-<task>-<label>``, and its folder.

    Creating the folder is what claims the id, so two runs started in the same second,
    even from separate processes, never share a folder.
    """
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    base = f"{stamp}-{task_id}-{slug(label)}"
    runs_dir.mkdir(parents=True, exist_ok=True)
    candidate, counter = base, 2
    while True:
        try:
            (runs_dir / candidate).mkdir()
        except FileExistsError:
            candidate = f"{base}-{counter}"
            counter += 1
        else:
            return candidate


def save_record(runs_dir: Path, record: RunRecord) -> Path:
    path = runs_dir / record.run_id / "result.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record.to_json(), indent=2) + "\n", encoding="utf-8")
    return path


def _read_record(path: Path) -> RunRecord | None:
    """The record stored in ``path``, or None when the file does not hold one."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return RunRecord.from_json(data) if isinstance(data, dict) else None
    except (OSError, ValueError, TypeError, KeyError):
        return None


def load_records(runs_dir: Path) -> tuple[list[RunRecord], list[Path]]:
    """Readable run records (oldest first) and the paths of records that could not be read."""
    records: list[RunRecord] = []
    unreadable: list[Path] = []
    if not runs_dir.is_dir():
        return records, unreadable
    for path in sorted(runs_dir.glob("*/result.json")):
        record = _read_record(path)
        if record is None:
            unreadable.append(path)
        else:
            records.append(record)
    return sorted(records, key=lambda record: record.run_id), unreadable
