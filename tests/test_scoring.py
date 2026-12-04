from __future__ import annotations

from pathlib import Path

import pytest

from evalbench.checks import Check, Outcome
from evalbench.process import CommandResult
from evalbench.scoring import Status, judge

PASSED = Check("a", Outcome.PASSED)
FAILED = Check("b", Outcome.FAILED, "boom")
SKIPPED = Check("c", Outcome.SKIPPED)


def command(exit_code: int = 0, timed_out: bool = False) -> CommandResult:
    return CommandResult(("bash", "run.sh"), exit_code, timed_out, 1.0, Path("verifier.log"))


def test_pass_needs_exit_zero_and_all_checks_passed() -> None:
    verdict = judge(command(0), [PASSED, Check("d", Outcome.PASSED)], [])
    assert verdict.status is Status.PASS
    assert verdict.score == 1.0
    assert (verdict.passed, verdict.total) == (2, 2)


@pytest.mark.parametrize(
    ("exit_code", "checks", "reason"),
    [
        (0, [], "verifier reported no checks (exit code 0)"),
        (1, [], "verifier reported no checks (exit code 1)"),
        (1, [PASSED, FAILED], "verifier failed (exit code 1); 1 of 2 checks did not pass"),
        (1, [PASSED], "verifier failed (exit code 1)"),
        (0, [PASSED, FAILED], "1 of 2 checks did not pass although the verifier exited 0"),
        (0, [PASSED, SKIPPED], "1 of 2 checks did not pass although the verifier exited 0"),
        (-9, [PASSED], "verifier failed (killed by SIGKILL)"),
    ],
)
def test_failures(exit_code: int, checks: list[Check], reason: str) -> None:
    verdict = judge(command(exit_code), checks, [])
    assert verdict.status is Status.FAIL
    assert verdict.reason == reason
    assert verdict.score == 0.0


def test_timeout_wins_over_everything() -> None:
    verdict = judge(command(-15, timed_out=True), [PASSED], [])
    assert verdict.status is Status.TIMEOUT


def test_unreadable_results_fail() -> None:
    verdict = judge(command(0), [PASSED], ["junit.xml: not well-formed"])
    assert verdict.status is Status.FAIL
    assert "unreadable results" in verdict.reason


def test_signature_ignores_order() -> None:
    first = judge(command(1), [PASSED, FAILED], [])
    second = judge(command(1), [FAILED, PASSED], [])
    assert first.signature() == second.signature()
    assert first.not_passed() == [FAILED]
