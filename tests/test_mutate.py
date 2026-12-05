"""Mutation testing: which lines get mutants, what each one changes, and a run end to end."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from evalbench.backends import LocalBackend
from evalbench.engine import Attempt
from evalbench.layout import Layout
from evalbench.mutate import (
    CodeScanner,
    MutantResult,
    MutationError,
    MutationRun,
    generate_mutants,
    mutant_patch,
    source_language,
)
from evalbench.sandbox import apply_patch, open_sandbox
from evalbench.scoring import Status
from evalbench.taskspec import Task, load_task
from tests.helpers import MUTABLE_SOLUTION, write


def added(path: str, *lines: str) -> str:
    """A patch that creates ``path`` holding ``lines``."""
    body = "".join(f"+{line}\n" for line in lines)
    return f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{body}"


def mutated(path: str, *lines: str) -> list[str]:
    """The changed line of each mutant of a new file holding ``lines``."""
    return [mutant.after for mutant in generate_mutants(added(path, *lines))]


@pytest.mark.parametrize(
    ("path", "line", "mutants"),
    [
        ("calc.py", "if a < b:", ["if a <= b:"]),
        ("calc.py", "if a <= b:", ["if a < b:"]),
        ("calc.py", "if a > b:", ["if a >= b:"]),
        ("calc.py", "if a >= b:", ["if a > b:"]),
        ("calc.py", "same = a == b", ["same = a != b"]),
        ("calc.py", "same = a != b", ["same = a == b"]),
        ("calc.ts", "const same = a === b;", ["const same = a !== b;"]),
        ("calc.ts", "const same = a !== b;", ["const same = a === b;"]),
        ("calc.py", "both = a and b", ["both = a or b"]),
        ("calc.py", "either = a or b", ["either = a and b"]),
        ("calc.go", "both := a && b", ["both := a || b"]),
        ("calc.go", "either := a || b", ["either := a && b"]),
        ("calc.py", "total = a + b", ["total = a - b"]),
        ("calc.py", "rest = a - b", ["rest = a + b"]),
        ("calc.py", "total = a + b + c", ["total = a - b + c", "total = a + b - c"]),
        ("calc.py", "if not ready:", ["if ready:"]),
        ("calc.ts", "if (!ready) {", ["if (ready) {"]),
        ("calc.go", "if !(a && b) {", ["if (a && b) {", "if !(a || b) {"]),
        ("calc.go", "if a != b {", ["if a == b {"]),
        ("calc.py", "ready = True", ["ready = False"]),
        ("calc.py", "ready = False", ["ready = True"]),
        ("calc.ts", "let ready = true;", ["let ready = false;"]),
        ("calc.go", "ready := false", ["ready := true"]),
        ("calc.py", "limit = 99", ["limit = 100"]),
        ("calc.sh", '[ "$n" -lt "$max" ]', ['[ "$n" -le "$max" ]']),
        ("calc.sh", '[ "$n" -le "$max" ]', ['[ "$n" -lt "$max" ]']),
        ("calc.sh", '[ "$n" -gt "$max" ]', ['[ "$n" -ge "$max" ]']),
        ("calc.sh", '[ "$n" -ge "$max" ]', ['[ "$n" -gt "$max" ]']),
        ("calc.sh", '[ "$n" -eq "$max" ]', ['[ "$n" -ne "$max" ]']),
        ("calc.sh", '[ "$n" -ne "$max" ]', ['[ "$n" -eq "$max" ]']),
        ("calc.sh", '[ -n "$name" ] || exit', ['[ -z "$name" ] || exit', '[ -n "$name" ] && exit']),
        ("calc.sh", '[ -z "$name" ] && exit', ['[ -n "$name" ] && exit', '[ -z "$name" ] || exit']),
        ("calc.sh", "if ! grep -q x list; then", ["if grep -q x list; then"]),
    ],
)
def test_each_operator_changes_one_place(path: str, line: str, mutants: list[str]) -> None:
    assert mutated(path, line) == mutants


@pytest.mark.parametrize(
    ("path", "line"),
    [
        ("calc.py", 'label = "a < b and not c"'),
        ("calc.py", 'label = "say \\"a < b\\" twice"'),
        ("calc.py", "label = f(x)  # a < b, not c, True"),
        ("calc.py", "    # if a < b: return None"),
        ("calc.py", ""),
        ("calc.py", "def label(a: int) -> str:"),
        ("calc.py", "rate = 0.21 * scale"),
        ("calc.py", "mask = 0x1F | flags"),
        ("calc.py", "text = utf8(data)"),
        ("calc.ts", "const names: Array<string> = [];"),
        ("calc.ts", "const seen: Map<string, Set<string>> = new Map();"),
        ("calc.ts", "const same = (x: number): number => x;"),
        ("calc.ts", "const note = `a < ${b}`;"),
        ("calc.ts", "call(a); // a < b"),
        ("calc.ts", "call(a); /* a < b */ call(b);"),
        ("calc.ts", "const name = user!.name;"),
        ("calc.go", "ch <- value"),
        ("calc.go", "value := <-ch"),
        ("calc.go", "mask := a << b"),
        ("calc.go", "mask := a >> b"),
        ("calc.sh", "echo 'a && b' \"c || d\""),
        ("calc.sh", 'echo "$x" # not a -lt b'),
        ("calc.sh", 'printf "%s" "$v" > "$out"'),
    ],
)
def test_strings_comments_and_lookalikes_are_left_alone(path: str, line: str) -> None:
    assert mutated(path, line) == []


def test_quotes_follow_the_rules_of_each_language() -> None:
    # A backslash keeps a quote from closing a string...
    assert mutated("name.ts", "const s = 'it\\'s' + name;") == ["const s = 'it\\'s' - name;"]
    # ...except in a shell's single quotes and Go's backticks, which have no escapes.
    assert mutated("run.sh", "echo 'C:\\' && echo done") == ["echo 'C:\\' || echo done"]
    assert mutated("path.go", "p := `C:\\` + dir") == ["p := `C:\\` - dir"]


def test_a_shell_comment_starts_a_word() -> None:
    assert mutated("args.sh", "[ $# -gt 0 ] && n=${#list[@]} # 1 + 2") == [
        "[ $# -ge 0 ] && n=${#list[@]} # 1 + 2",
        "[ $# -gt 1 ] && n=${#list[@]} # 1 + 2",
        "[ $# -gt 0 ] || n=${#list[@]} # 1 + 2",
    ]


def test_the_scanner_hides_literals_and_keeps_the_columns() -> None:
    code = CodeScanner("python").code('x = "a < b" + y  # z')
    assert code.replace("\0", "_") == "x = _______ + y  ___"


def test_docstrings_block_comments_and_raw_strings_can_span_lines() -> None:
    python = added(
        "calc.py",
        "def lower(a, b):",
        '    """Whether a < b.',
        "",
        "    not 1 + 2, and never True.",
        '    """',
        "    return a < b",
    )
    assert [(m.line, m.after) for m in generate_mutants(python)] == [(6, "    return a <= b")]
    typescript = added(
        "calc.ts",
        "/**",
        " * Whether a < b, or 1 + 2.",
        " */",
        "const note = `a < b",
        "and 1 + 2`;",
        "const lower = a < b;",
    )
    assert [(m.line, m.after) for m in generate_mutants(typescript)] == [
        (6, "const lower = a <= b;")
    ]
    go = added("calc.go", "const usage = `a < b", "1 + 2`", "/* a < b", "1 + 2 */", "n := a + b")
    assert [(m.line, m.after) for m in generate_mutants(go)] == [(5, "n := a - b")]


def test_a_quote_left_open_ends_with_its_line() -> None:
    assert mutated("calc.py", "text = 'unfinished", "total = a + b") == ["total = a - b"]


@pytest.mark.parametrize(
    "path",
    [
        "tests/test_calc.py",
        "test/calc.ts",
        "pkg/testdata/gen.go",
        "src/test_calc.py",
        "src/calc_test.py",
        "pkg/calc_test.go",
        "src/calc.test.ts",
        "src/calc.spec.ts",
        "src/calc.js",
        "README.md",
        "Makefile",
    ],
)
def test_tests_and_other_files_get_no_mutants(path: str) -> None:
    assert source_language(path) is None
    assert mutated(path, "total = a + b") == []


@pytest.mark.parametrize(
    ("path", "language"),
    [
        ("src/calc.py", "python"),
        ("src/contest.py", "python"),
        ("src/calc.ts", "typescript"),
        ("cmd/calc/main.go", "go"),
        ("scripts/release.sh", "bash"),
    ],
)
def test_source_files_get_mutants(path: str, language: str) -> None:
    assert source_language(path) == language


SEVERAL_HUNKS = """\
diff --git a/src/calc.py b/src/calc.py
--- a/src/calc.py
+++ b/src/calc.py
@@ -1,3 +1,3 @@
 def add(a, b):
-    return a
+    return a + b

@@ -20,2 +20,4 @@ def add(a, b):
 def clamp(x):
-    return x
+    if x < 0:
+        return 0
+    return x
diff --git a/src/limits.ts b/src/limits.ts
new file mode 100644
--- /dev/null
+++ b/src/limits.ts
@@ -0,0 +1,2 @@
+// Tuned by hand.
+export const LIMIT = 10;
"""


def test_line_numbers_follow_the_hunks_of_each_file() -> None:
    assert [(m.location, m.change) for m in generate_mutants(SEVERAL_HUNKS)] == [
        ("src/calc.py:2", "' + ' -> ' - '"),
        ("src/calc.py:21", "' < ' -> ' <= '"),
        ("src/calc.py:21", "'0' -> '1'"),
        ("src/calc.py:22", "'0' -> '1'"),
        ("src/limits.ts:2", "'10' -> '11'"),
    ]


def test_mutants_come_by_file_line_column_and_operator() -> None:
    patch = added("src/z.py", "x = a + 1") + added("src/a.py", "if not a < b:", "y = 2")
    assert [(m.location, m.column, m.change) for m in generate_mutants(patch)] == [
        ("src/a.py:1", 4, "'not ' -> ''"),
        ("src/a.py:1", 9, "' < ' -> ' <= '"),
        ("src/a.py:2", 5, "'2' -> '3'"),
        ("src/z.py:1", 6, "' + ' -> ' - '"),
        ("src/z.py:1", 9, "'1' -> '2'"),
    ]


def test_changes_that_give_the_same_line_are_one_mutant() -> None:
    assert mutated("calc.py", "ok = not not ready") == ["ok = not ready"]


def test_a_mutant_rewrites_one_line_and_keeps_the_line_endings() -> None:
    crlf = SEVERAL_HUNKS.replace("\n", "\r\n")
    mutant = generate_mutants(crlf)[1]
    assert mutant_patch(crlf, mutant) == crlf.replace("+    if x < 0:\r\n", "+    if x <= 0:\r\n")


def test_lines_end_at_line_feeds_only() -> None:
    # As git counts them: a form feed or a Unicode line separator belongs to its line.
    separator = chr(0x2028)
    patch = added("calc.py", "\f", "x = 1") + added("calc.ts", f"const s = 'a{separator}b' + c;")
    assert [(m.location, m.after) for m in generate_mutants(patch)] == [
        ("calc.py:2", "x = 2"),
        ("calc.ts:1", f"const s = 'a{separator}b' - c;"),
    ]
    crlf = patch.replace("\n", "\r\n")
    first = generate_mutants(crlf)[0]
    assert mutant_patch(crlf, first) == crlf.replace("+x = 1\r\n", "+x = 2\r\n")


def test_a_mutant_only_rewrites_the_patch_it_came_from() -> None:
    mutant = generate_mutants(SEVERAL_HUNKS)[0]
    with pytest.raises(ValueError, match=r"line 7 of the patch does not add '    return a \+ b'"):
        mutant_patch(SEVERAL_HUNKS.replace("return a + b", "return b + a"), mutant)
    with pytest.raises(ValueError, match="does not add"):
        mutant_patch(added("src/calc.py", "pass"), mutant)


def test_every_mutant_applies_to_the_starter_like_the_solution(
    bench: Layout, task: Task, tmp_path: Path
) -> None:
    mutants = generate_mutants(MUTABLE_SOLUTION)
    assert [(m.location, m.change) for m in mutants] == [
        ("sum.sh:3", "'0' -> '1'"),
        ("sum.sh:8", "'0' -> '1'"),
    ]
    for number, mutant in enumerate(mutants):
        patch = write(tmp_path / f"{number}.patch", mutant_patch(MUTABLE_SOLUTION, mutant))
        log = tmp_path / f"{number}.log"
        with open_sandbox(task) as sandbox:
            result = apply_patch(sandbox, patch, log, LocalBackend(bench).host_env(task, sandbox))
            assert result.ok, log.read_text(encoding="utf-8")
            lines = (sandbox.work / "sum.sh").read_text(encoding="utf-8").splitlines()
        assert lines[mutant.line - 1] == mutant.after


def test_the_verifier_runs_on_each_mutant_and_survivors_are_reported(
    bench: Layout, task: Task
) -> None:
    write(task.solution_patch, MUTABLE_SOLUTION)
    solutions: list[Attempt] = []
    results: list[MutantResult] = []
    run = MutationRun(
        bench, LocalBackend(bench), task, on_solution=solutions.append, on_result=results.append
    )
    report = run.run()
    assert [attempt.verdict.status for attempt in solutions] == [Status.PASS]
    assert [(r.name, r.mutant.location, r.verdict.status, r.killed) for r in results] == [
        ("001", "sum.sh:3", Status.FAIL, True),
        ("002", "sum.sh:8", Status.PASS, False),
    ]
    assert report.results == tuple(results)
    assert report.summary() == "2 mutants: 1 killed, 1 survived (mutation score 50.0%)"

    out = bench.mutate_dir / "tiny-sum"
    assert sorted(path.name for path in out.iterdir()) == [
        "001",
        "001.patch",
        "002",
        "002.patch",
        "report.json",
        "solution",
    ]
    assert (out / "002.patch").read_text(encoding="utf-8").endswith("+exit 1\n")
    assert (out / "002" / "verifier.log").is_file()
    saved = json.loads(run.report_path.read_text(encoding="utf-8"))
    survivor = saved["mutants"][1]
    assert isinstance(survivor.pop("duration_seconds"), float)
    assert survivor == {
        "name": "002",
        "file": "sum.sh",
        "line": 8,
        "column": 6,
        "change": "'0' -> '1'",
        "status": "survived",
        "verdict": "pass",
        "reason": "all 4 checks passed",
        "before": "exit 0",
        "after": "exit 1",
    }
    assert {key: saved[key] for key in ("task", "generated", "run", "killed", "score")} == {
        "task": "tiny-sum",
        "generated": 2,
        "run": 2,
        "killed": 1,
        "score": 0.5,
    }
    assert saved["mutants"][0]["status"] == "killed"


def test_a_limit_runs_the_first_mutants_only(bench: Layout, task: Task) -> None:
    write(task.solution_patch, MUTABLE_SOLUTION)
    run = MutationRun(bench, LocalBackend(bench), task, limit=1)
    assert (len(run.mutants), len(run.selected)) == (2, 1)
    report = run.run()
    assert report.generated == 2
    assert report.summary() == "1 mutant: 1 killed, 0 survived (mutation score 100.0%)"


def test_a_solution_with_nothing_to_mutate_runs_nothing(bench: Layout, task: Task) -> None:
    # The fixture's own solution only removes a line.
    run = MutationRun(bench, LocalBackend(bench), task)
    report = run.run()
    assert run.mutants == []
    assert report.summary() == "0 mutants: 0 killed, 0 survived"
    assert [path.name for path in run.out_dir.iterdir()] == ["report.json"]
    assert json.loads(run.report_path.read_text(encoding="utf-8"))["score"] is None


def test_a_solution_that_fails_its_verifier_stops_the_run(bench: Layout, task: Task) -> None:
    shutil.copy(task.candidates_dir / "first-arg-only.patch", task.solution_patch)
    run = MutationRun(bench, LocalBackend(bench), task)
    assert run.mutants, "total=$1 has a mutant"
    with pytest.raises(MutationError, match=r"does not pass the verifier \(fail: verifier failed"):
        run.run()
    assert [path.name for path in run.out_dir.iterdir()] == ["solution"]


def test_a_missing_tool_stops_the_run(bench: Layout, task: Task) -> None:
    write(task.solution_patch, MUTABLE_SOLUTION)
    toml = task.root / "task.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + 'node = ">=999"\n', encoding="utf-8")
    run = MutationRun(bench, LocalBackend(bench), load_task(task.root))
    with pytest.raises(MutationError, match="node"):
        run.run()
    assert list(run.out_dir.iterdir()) == []


class BreaksAfterTheSolution(LocalBackend):
    """A backend whose environment fails once the reference solution has run."""

    def __init__(self, layout: Layout) -> None:
        super().__init__(layout)
        self.prepared = 0

    def prepare(self, task: Task, log_dir: Path) -> str | None:
        self.prepared += 1
        return None if self.prepared == 1 else "docker build failed (exit code 1)"


def test_an_environment_error_stops_the_run(bench: Layout, task: Task) -> None:
    write(task.solution_patch, MUTABLE_SOLUTION)
    results: list[MutantResult] = []
    run = MutationRun(bench, BreaksAfterTheSolution(bench), task, on_result=results.append)
    with pytest.raises(MutationError, match=r"^mutant 001 \(sum.sh:3\): docker build failed"):
        run.run()
    assert results == []
    assert not run.report_path.exists()


def test_the_solution_must_be_readable_text(bench: Layout, task: Task) -> None:
    task.solution_patch.write_bytes(b"--- a/sum.sh\n+++ b/sum.sh\n\xff\n")
    with pytest.raises(MutationError, match="cannot read the reference solution: 'utf-8'"):
        MutationRun(bench, LocalBackend(bench), task)
    task.solution_patch.unlink()
    with pytest.raises(MutationError, match=r"cannot read the reference solution: .*No such file"):
        MutationRun(bench, LocalBackend(bench), task)
