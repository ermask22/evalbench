"""The judge that exported tasks run in Harbor's verifier environment, run here on the host."""

from __future__ import annotations

import json
import os
import runpy
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from evalbench import harbor_judge
from evalbench.backends import LocalBackend
from evalbench.canary import CANARY
from evalbench.engine import run_verifier
from evalbench.harbor_export import JUDGE_COMMAND, export_tasks, judge_config
from evalbench.harbor_judge import (
    JudgeConfig,
    give_back,
    main,
    prepare_sandbox,
    verifier_command,
    verifier_env,
)
from evalbench.layout import Layout
from evalbench.taskspec import Task
from tests.helpers import write

# What `env -0` writes in a build step of the verifier's image: the image's variables, and
# the HOME and PWD of the step itself, which the judge leaves out.
IMAGE_ENV = b"IMAGE_ONLY=from the image\0LANG=C\0HOME=/root\0PWD=/\0"


@dataclass(frozen=True)
class Trial:
    """An exported task, and a sandbox whose workspace stands for what the agent left."""

    task_dir: Path
    root: Path
    logs: Path  # Harbor's verifier log folder

    @property
    def tests(self) -> Path:
        return self.task_dir / "tests"

    @property
    def work(self) -> Path:
        return self.root / "work"

    def solve(self, patch: Path | None = None) -> None:
        """Apply the exported reference solution, or ``patch`` in its place, with solve.sh."""
        if patch is not None:
            shutil.copy(patch, self.task_dir / "solution" / "solution.patch")
        script = self.task_dir / "solution" / "solve.sh"
        subprocess.run(["bash", str(script), str(self.work)], capture_output=True, check=True)

    def judge(self) -> int:
        return main(["--tests", str(self.tests), "--logs", str(self.logs)])

    def verdict(self) -> dict[str, Any]:
        record: dict[str, Any] = json.loads(
            (self.logs / "evalbench" / "verdict.json").read_text(encoding="utf-8")
        )
        return record

    def reward(self) -> str | None:
        path = self.logs / "reward.txt"
        return path.read_text(encoding="utf-8") if path.exists() else None


@pytest.fixture
def trial(task: Task, tmp_path: Path) -> Trial:
    """tiny-sum, exported, with its judge pointed at a sandbox under ``tmp_path``.

    The verifier's user is the one who runs the tests, so a judge started as root works
    with the test's own folders. The workspace starts as a copy of the starter, as the
    nop agent leaves it.
    """
    [task_dir] = export_tasks([task], tmp_path / "export")
    root = tmp_path / "task"
    harness = task_dir / "tests" / "harness"
    config = {**judge_config(task, root=str(root)), "uid": os.getuid(), "gid": os.getgid()}
    (harness / "config.json").write_text(json.dumps(config), encoding="utf-8")
    (harness / "image-env").write_bytes(IMAGE_ENV)
    shutil.copytree(task_dir / "environment" / "starter", root / "work", symlinks=True)
    return Trial(task_dir, root, tmp_path / "logs")


def test_the_reference_solution_gets_a_reward_of_1(
    trial: Trial, capsys: pytest.CaptureFixture[str]
) -> None:
    trial.solve()
    assert trial.judge() == 0
    assert trial.reward() == "1\n"
    verdict = trial.verdict()
    assert (verdict["task_id"], verdict["status"], verdict["score"]) == ("tiny-sum", "pass", 1.0)
    assert (verdict["checks_passed"], verdict["checks_total"]) == (4, 4)
    kept = trial.logs / "evalbench"
    assert "ok 1 - three numbers" in (kept / "verifier.log").read_text(encoding="utf-8")
    assert sorted(path.name for path in (kept / "results").iterdir()) == ["results.tap"]
    out = capsys.readouterr().out
    assert out.startswith("PASS   all 4 checks passed (")
    assert out.endswith(")\nscore  1.0\n")


@pytest.mark.parametrize(
    ("patch", "reward"),
    [
        (None, "0\n"),
        ("candidates/first-arg-only.patch", "0\n"),
        ("solution/solution.patch", "1\n"),
    ],
)
def test_the_judge_agrees_with_evalbench_run(
    bench: Layout, task: Task, trial: Trial, patch: str | None, reward: str, tmp_path: Path
) -> None:
    patch_path = None if patch is None else task.root / patch
    if patch_path is not None:
        trial.solve(patch_path)
    expected = run_verifier(task, LocalBackend(bench), patch_path, tmp_path / "run").verdict
    trial.judge()
    verdict = trial.verdict()
    assert (verdict["status"], verdict["reason"]) == (expected.status.value, expected.reason)
    assert [(c["name"], c["outcome"], c["message"]) for c in verdict["checks"]] == [
        (check.name, check.outcome.value, check.message) for check in expected.checks
    ]
    assert trial.reward() == f"{expected.score:g}\n" == reward


def test_a_workspace_with_the_canary_is_neither_run_nor_scored(trial: Trial) -> None:
    trial.solve()
    write(trial.work / "docs" / "notes.md", f"From the answer key: {CANARY}\n")
    assert trial.judge() == 0
    assert trial.reward() == "0\n"
    verdict = trial.verdict()
    assert verdict["status"] == "canary"
    assert verdict["reason"] == (
        "the workspace contains the canary GUID of the hidden task files (docs/notes.md): "
        "it was written with them at hand, so it is neither run nor scored"
    )
    assert verdict["checks"] == []
    assert not (trial.logs / "evalbench" / "verifier.log").exists()
    assert not (trial.root / "verifier").exists()


def test_a_symlink_to_the_canary_is_not_followed(trial: Trial) -> None:
    outside = write(trial.root.parent / "outside.txt", f"{CANARY}\n")
    (trial.work / "0-link.txt").symlink_to(outside)
    trial.solve()
    assert trial.judge() == 0
    assert trial.verdict()["status"] == "pass"


def test_failed_checks_are_listed_as_evalbench_run_lists_them(
    trial: Trial, capsys: pytest.CaptureFixture[str]
) -> None:
    write(
        trial.tests / "verifier" / "run.sh",
        "#!/usr/bin/env bash\n"
        "printf '1..3\\nnot ok 1 - silent\\nnot ok 2 - loud\\n# says why\\nok 3 - fine\\n'"
        ' > "$EVALBENCH_RESULTS/results.tap"\n'
        "exit 1\n",
    )
    assert trial.judge() == 0
    assert trial.reward() == "0\n"
    out = capsys.readouterr().out
    assert out.startswith("FAIL   verifier failed (exit code 1); 2 of 3 checks did not pass (")
    assert out.endswith(")\n  failed  silent\n  failed  loud\n          says why\nscore  0.0\n")


def test_only_regular_result_files_are_kept(trial: Trial) -> None:
    write(
        trial.tests / "verifier" / "run.sh",
        "#!/usr/bin/env bash\n"
        "printf '1..1\\nok 1 - fine\\n' > \"$EVALBENCH_RESULTS/results.tap\"\n"
        'mkdir "$EVALBENCH_RESULTS/extra"\n'
        'ln -s nowhere "$EVALBENCH_RESULTS/dangling.tap"\n',
    )
    assert trial.judge() == 0
    assert trial.verdict()["reason"] == "all 1 checks passed"
    kept = trial.logs / "evalbench" / "results"
    assert sorted(path.name for path in kept.iterdir()) == ["results.tap"]


def test_without_a_workspace_no_reward_is_written(
    trial: Trial, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.rmtree(trial.work)
    assert trial.judge() == 2
    assert trial.reward() is None
    verdict = trial.verdict()
    assert (verdict["task_id"], verdict["status"]) == ("tiny-sum", "env_error")
    assert verdict["reason"] == f"the workspace {trial.work} is missing"
    err = capsys.readouterr().err
    assert err == f"ERROR  no verdict, so no reward: the workspace {trial.work} is missing\n"


@pytest.mark.parametrize(
    "config",
    [
        "not json",
        "[]",
        "{}",
        '{"task": "t", "timeout": 5, "root": "/r", "uid": 1, "gid": 1, "env": []}',
    ],
)
def test_a_broken_configuration_gives_no_reward(trial: Trial, config: str) -> None:
    write(trial.tests / "harness" / "config.json", config)
    assert trial.judge() == 2
    assert trial.reward() is None
    verdict = trial.verdict()
    assert (verdict["task_id"], verdict["status"]) == (None, "env_error")
    assert "is not a judge configuration" in verdict["reason"]


def test_a_missing_file_gives_no_reward(trial: Trial) -> None:
    (trial.tests / "harness" / "image-env").unlink()
    assert trial.judge() == 2
    assert trial.reward() is None
    assert "image-env" in trial.verdict()["reason"]


def test_the_verifier_gets_the_images_environment_under_the_harness_one(tmp_path: Path) -> None:
    image_env = tmp_path / "image-env"
    image_env.write_bytes(IMAGE_ENV)
    config = JudgeConfig("t", 5, tmp_path, (1000, 1000), {"LANG": "C.UTF-8", "HOME": "/h"})
    assert verifier_env(config, image_env) == {
        "IMAGE_ONLY": "from the image",
        "LANG": "C.UTF-8",
        "HOME": "/h",
    }


def test_as_root_the_verifier_runs_as_its_user_without_groups() -> None:
    script = Path("/task/verifier/run.sh")
    assert verifier_command(script, None) == ["bash", "/task/verifier/run.sh"]
    assert verifier_command(script, (1000, 1001)) == [
        "setpriv",
        "--reuid=1000",
        "--regid=1001",
        "--clear-groups",
        "bash",
        "/task/verifier/run.sh",
    ]


def record_lchown(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Path, int, int]]:
    calls: list[tuple[Path, int, int]] = []

    def lchown(path: str | Path, uid: int, gid: int) -> None:
        calls.append((Path(path), uid, gid))

    monkeypatch.setattr(os, "lchown", lchown)
    return calls


def test_as_root_the_sandbox_but_not_the_verifier_goes_to_the_verifiers_user(
    trial: Trial, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(trial.work / "src" / "deep.txt", "x\n")
    config = JudgeConfig.load(trial.tests / "harness" / "config.json")
    config = JudgeConfig(config.task, config.timeout, config.root, (1000, 1001), config.env)
    calls = record_lchown(monkeypatch)
    prepare_sandbox(config, trial.tests / "verifier", privileged=True)
    assert {(uid, gid) for _, uid, gid in calls} == {(1000, 1001)}
    owned = {path for path, _, _ in calls}
    assert {trial.root, trial.work / "sum.sh", trial.work / "src" / "deep.txt"} <= owned
    assert {config.results, config.home, config.tmp} <= owned
    assert [path for path in owned if path.is_relative_to(config.verifier)] == []
    assert (config.verifier / "run.sh").is_file()


def test_unprivileged_the_sandbox_keeps_its_owner(
    trial: Trial, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = record_lchown(monkeypatch)
    config = JudgeConfig.load(trial.tests / "harness" / "config.json")
    prepare_sandbox(config, trial.tests / "verifier", privileged=False)
    assert calls == []


def test_as_root_the_output_goes_to_the_owner_of_the_log_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    logs = tmp_path / "logs"
    verdict = write(logs / "evalbench" / "verdict.json", "{}\n")
    reward = write(logs / "reward.txt", "1\n")
    calls = record_lchown(monkeypatch)
    give_back([logs / "evalbench", reward], logs, privileged=False)
    assert calls == []
    give_back([logs / "evalbench", reward], logs, privileged=True)
    owner = (logs.stat().st_uid, logs.stat().st_gid)
    assert sorted(calls) == sorted((path, *owner) for path in (logs / "evalbench", verdict, reward))


def test_the_exported_copy_runs_on_its_own(trial: Trial) -> None:
    # Started as test.sh starts it, with no site-packages: only the copies can load.
    trial.solve()
    harness = trial.tests / "harness"
    found = subprocess.run(
        [sys.executable, "-B", "-E", "-S", "-c", "import evalbench; print(evalbench.__file__)"],
        cwd=harness,
        capture_output=True,
        text=True,
        check=True,
    )
    assert Path(found.stdout.strip()).resolve().parent == (harness / "evalbench").resolve()
    judged = subprocess.run(
        [
            sys.executable,
            *JUDGE_COMMAND[1:],
            "--tests",
            str(trial.tests),
            "--logs",
            str(trial.logs),
        ],
        cwd=harness,
        capture_output=True,
        text=True,
        check=False,
    )
    assert judged.returncode == 0, judged.stderr
    assert trial.reward() == "1\n"
    assert judged.stdout.startswith("PASS   all 4 checks passed")


def test_the_module_documents_how_test_sh_starts_it() -> None:
    assert shlex.join(JUDGE_COMMAND) in (harbor_judge.__doc__ or "")


def test_python_dash_m_runs_the_judge(trial: Trial, monkeypatch: pytest.MonkeyPatch) -> None:
    trial.solve()
    argv = ["harbor_judge", "--tests", str(trial.tests), "--logs", str(trial.logs)]
    monkeypatch.setattr(sys, "argv", argv)
    # Run as a fresh module, the way python -m runs it, without the copy imported here.
    monkeypatch.delitem(sys.modules, "evalbench.harbor_judge")
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("evalbench.harbor_judge", run_name="__main__")
    assert exit_info.value.code == 0
    assert trial.reward() == "1\n"
