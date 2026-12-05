from __future__ import annotations

from pathlib import Path

from evalbench.checks import Check, Outcome, collect_checks, parse_junit, parse_tap
from tests.helpers import write

PYTEST_JUNIT = """\
<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="4">
  <testcase classname="test_rules" name="test_ok" time="0.01"/>
  <testcase classname="test_rules" name="test_bad" time="0.01">
    <failure message="assert 10 == 11">long traceback</failure>
  </testcase>
  <testcase classname="" name="tests.test_broken" time="0.0">
    <error message="collection failure">ImportError</error>
  </testcase>
  <testcase classname="test_rules" name="test_later" time="0.0">
    <skipped message="not ready"/>
  </testcase>
</testsuite></testsuites>
"""

NODE_JUNIT = """\
<testsuites>
  <testsuite name="parser">
    <testsuite name="nested">
      <testcase name="rejects unknown kinds" classname="test"/>
      <testcase name="reads battery" classname="test">
        <failure type="testCodeFailure"
                 message="Expected values to be strictly equal:&#10;&#10;14 !== 15">
        </failure>
      </testcase>
    </testsuite>
  </testsuite>
</testsuites>
"""


def test_parse_pytest_junit(tmp_path: Path) -> None:
    checks = parse_junit(write(tmp_path / "junit.xml", PYTEST_JUNIT))
    assert checks == [
        Check("test_rules::test_ok", Outcome.PASSED),
        Check("test_rules::test_bad", Outcome.FAILED, "assert 10 == 11"),
        Check("tests.test_broken", Outcome.ERROR, "collection failure"),
        Check("test_rules::test_later", Outcome.SKIPPED, "not ready"),
    ]


def test_parse_nested_node_junit(tmp_path: Path) -> None:
    checks = parse_junit(write(tmp_path / "junit.xml", NODE_JUNIT))
    assert [check.outcome for check in checks] == [Outcome.PASSED, Outcome.FAILED]
    assert checks[1].message == "Expected values to be strictly equal:"


def test_junit_output_elements_and_bare_failures(tmp_path: Path) -> None:
    junit = f"""\
<testsuite>
  <testcase name="prints first"><system-out>noise</system-out><failure/></testcase>
  <testcase name="quiet"><system-err>warning</system-err></testcase>
  <testcase name="long">
    <failure>   \n\n  first line of the trace\nsecond line</failure>
  </testcase>
  <testcase><error message="{"x" * 400}"/></testcase>
</testsuite>
"""
    checks = parse_junit(write(tmp_path / "junit.xml", junit))
    assert checks == [
        Check("prints first", Outcome.FAILED, ""),
        Check("quiet", Outcome.PASSED),
        Check("long", Outcome.FAILED, "first line of the trace"),
        Check("unnamed", Outcome.ERROR, "x" * 297 + "..."),
    ]


def test_parse_tap_with_diagnostics_and_skips(tmp_path: Path) -> None:
    tap = (
        "TAP version 13\n"
        "1..4\n"
        "ok 1 - adds numbers\n"
        "not ok 2 - handles no arguments\n"
        "# expected '0', got ''\n"
        "# second diagnostic line\n"
        "ok 3 - slow path # SKIP needs network\n"
        "    ok 1 - an indented subtest is ignored\n"
        "ok 4\n"
    )
    checks = parse_tap(write(tmp_path / "results.tap", tap))
    assert checks == [
        Check("adds numbers", Outcome.PASSED),
        Check("handles no arguments", Outcome.FAILED, "expected '0', got ''"),
        Check("slow path", Outcome.SKIPPED, "SKIP needs network"),
        Check("check 4", Outcome.PASSED),
    ]


def test_tap_plan_shortfall_is_an_error(tmp_path: Path) -> None:
    checks = parse_tap(write(tmp_path / "results.tap", "1..3\nok 1 - first\n"))
    assert checks[-1] == Check("plan", Outcome.ERROR, "2 planned check(s) never reported a result")


def test_tap_bail_out(tmp_path: Path) -> None:
    checks = parse_tap(write(tmp_path / "results.tap", "1..2\nBail out! compiler crashed\n"))
    assert checks[0] == Check("bail out", Outcome.ERROR, "compiler crashed")


def test_collect_reads_top_level_results_only(tmp_path: Path) -> None:
    write(tmp_path / "a.tap", "ok 1 - from tap\n")
    write(tmp_path / "b.xml", PYTEST_JUNIT)
    write(tmp_path / "notes.txt", "ignored")
    write(tmp_path / "build" / "nested.tap", "not ok 1 - ignored because nested\n")
    checks, problems = collect_checks(tmp_path)
    assert problems == []
    assert [check.name for check in checks][:2] == ["from tap", "test_rules::test_ok"]
    assert len(checks) == 5


def test_collect_reports_unreadable_xml(tmp_path: Path) -> None:
    write(tmp_path / "junit.xml", "<testsuite><testcase")
    checks, problems = collect_checks(tmp_path)
    assert checks == []
    assert len(problems) == 1
    assert problems[0].startswith("junit.xml")


def test_collect_on_missing_directory(tmp_path: Path) -> None:
    assert collect_checks(tmp_path / "absent") == ([], [])
