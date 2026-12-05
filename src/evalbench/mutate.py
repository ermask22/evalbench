"""Mutation testing of a task's verifier.

A verifier should fail every fix that is not quite right. ``evalbench mutate`` checks
that it does: it makes mutants of the reference solution, each the solution with one
small change to one line it adds (``<`` for ``<=``, ``and`` for ``or``, a number one
higher), and runs the verifier on each. A mutant that the verifier still passes has
survived: either the change makes no difference any input could show (an equivalent
mutant) or the verifier is missing a check, and only a person can tell which.

Mutants are made from the text of the solution patch alone. A mutant is the patch with
one added line rewritten, so it applies to the starter exactly like the solution. Only
lines added to source files change, never tests, and never inside a string literal or
a comment.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from evalbench import __version__
from evalbench.backends import Backend
from evalbench.engine import Attempt, run_verifier
from evalbench.layout import Layout
from evalbench.leaks import HunkLine, PatchFile, git_lines, parse_patch
from evalbench.sandbox import remove_tree
from evalbench.scoring import Status, Verdict
from evalbench.taskspec import Task

PYTHON = "python"
TYPESCRIPT = "typescript"
GO = "go"
BASH = "bash"
LANGUAGE_OF_SUFFIX = {".py": PYTHON, ".ts": TYPESCRIPT, ".go": GO, ".sh": BASH}
TEST_FOLDERS = frozenset({"test", "tests", "testdata"})
TEST_FILE_SUFFIXES = ("_test.py", "_test.go", ".test.ts", ".spec.ts")


def source_language(path: str) -> str | None:
    """The language of a source file whose added lines get mutants, or None.

    Tests get none: a mutant of the solution's own tests says nothing about the verifier.
    """
    file = PurePosixPath(path)
    if TEST_FOLDERS.intersection(file.parts) or file.name.endswith(TEST_FILE_SUFFIXES):
        return None
    if file.name.startswith("test_") and file.suffix == ".py":
        return None
    return LANGUAGE_OF_SUFFIX.get(file.suffix)


# --- What is code ---------------------------------------------------------------------

HIDDEN = "\0"  # stands in for each character of a string literal or a comment
_SHELL_WORD_BREAKS = " \t|&;()<>"  # a new shell word starts after any of these


@dataclass(frozen=True)
class _Literal:
    """A kind of text that mutants leave alone: a string literal or a comment."""

    opener: str
    closer: str = ""  # empty for a comment, which ends with its line
    escapes: bool = True  # a backslash keeps the character after it from closing it
    multiline: bool = False  # still open at the end of a line, it goes on in the next
    word_start: bool = False  # opens only where a shell word starts


# In the order they are tried, so that a longer opener wins over its prefix.
_LITERALS: dict[str, tuple[_Literal, ...]] = {
    PYTHON: (
        _Literal('"""', '"""', multiline=True),
        _Literal("'''", "'''", multiline=True),
        _Literal('"', '"'),
        _Literal("'", "'"),
        _Literal("`", "`"),
        _Literal("#"),
    ),
    TYPESCRIPT: (
        _Literal("//"),
        _Literal("/*", "*/", escapes=False, multiline=True),
        _Literal("`", "`", multiline=True),
        _Literal('"', '"'),
        _Literal("'", "'"),
    ),
    GO: (
        _Literal("//"),
        _Literal("/*", "*/", escapes=False, multiline=True),
        _Literal("`", "`", escapes=False, multiline=True),
        _Literal('"', '"'),
        _Literal("'", "'"),
    ),
    BASH: (
        _Literal("#", word_start=True),
        _Literal('"', '"'),
        _Literal("'", "'", escapes=False),
        _Literal("`", "`"),
    ),
}


class CodeScanner:
    """Hides the string literals and comments of a file, one line at a time.

    Each hidden character becomes NUL, so the code keeps the columns of the line and no
    mutation can match inside a literal. Python triple-quoted strings, and block
    comments and backtick strings in TypeScript and Go, may span lines: one left open
    goes on in the next line. Any other literal left open ends with its line.
    """

    def __init__(self, language: str) -> None:
        self._literals = _LITERALS[language]
        self._open: _Literal | None = None

    def code(self, line: str) -> str:
        chars: list[str] = []
        i = 0
        while i < len(line):
            if self._open is None:
                opened = self._opening(line, i)
                if opened is None:
                    chars.append(line[i])
                    i += 1
                    continue
                if not opened.closer:  # a comment hides the rest of the line
                    break
                self._open = opened
                size = len(opened.opener)
            elif self._open.escapes and line[i] == "\\":
                size = len(line[i : i + 2])
            elif line.startswith(self._open.closer, i):
                size = len(self._open.closer)
                self._open = None
            else:
                size = 1
            chars.append(HIDDEN * size)
            i += size
        if self._open is not None and not self._open.multiline:
            self._open = None
        return "".join(chars).ljust(len(line), HIDDEN)

    def _opening(self, line: str, i: int) -> _Literal | None:
        for literal in self._literals:
            if line.startswith(literal.opener, i) and (
                not literal.word_start or i == 0 or line[i - 1] in _SHELL_WORD_BREAKS
            ):
                return literal
        return None


# --- What changes ---------------------------------------------------------------------


@dataclass(frozen=True)
class Operator:
    """A kind of change: each match of ``pattern`` in the code of a line is one mutant."""

    pattern: re.Pattern[str]
    replacement: Callable[[str], str]
    languages: frozenset[str]


def _always(text: str) -> Callable[[str], str]:
    return lambda _matched: text


def _swaps(
    languages: Iterable[str], *pairs: tuple[str, str], context: str = "{}"
) -> list[Operator]:
    """Operators that turn each text of a pair into the other, where ``context`` matches."""
    return [
        Operator(re.compile(context.format(re.escape(old))), _always(new), frozenset(languages))
        for left, right in pairs
        for old, new in ((left, right), (right, left))
    ]


_ALL = frozenset(LANGUAGE_OF_SUFFIX.values())

# Binary operators are written with the spaces around them, so that generics
# (Array<string>), arrows (=>, ->), channel operators (<-) and shifts (<<) never match.
OPERATORS: tuple[Operator, ...] = (
    # A shell script has no < or > to compare with: there they redirect.
    *_swaps({PYTHON, TYPESCRIPT, GO}, (" < ", " <= "), (" > ", " >= ")),
    *_swaps(_ALL, (" == ", " != ")),
    *_swaps({TYPESCRIPT}, (" === ", " !== ")),
    *_swaps({PYTHON}, (" and ", " or ")),
    *_swaps({TYPESCRIPT, GO, BASH}, (" && ", " || ")),
    *_swaps(_ALL, (" + ", " - ")),
    # Negations removed: Python's "not", "!" before a name or "(" in TypeScript and Go
    # (never the "!" of "!="), and the shell's "!" before a command or a test.
    Operator(re.compile(r"\bnot "), _always(""), frozenset({PYTHON})),
    Operator(re.compile(r"!(?=[^\W\d]|[$(])"), _always(""), frozenset({TYPESCRIPT, GO})),
    Operator(re.compile(r"(?<!\S)! "), _always(""), frozenset({BASH})),
    *_swaps({PYTHON}, ("True", "False"), context=r"\b{}\b"),
    *_swaps({TYPESCRIPT, GO, BASH}, ("true", "false"), context=r"\b{}\b"),
    # Whole numbers, one higher; never the digits of a name, a float or a version.
    Operator(re.compile(r"(?<![\w.])[0-9]+(?![\w.])"), lambda n: str(int(n) + 1), _ALL),
    *_swaps({BASH}, (" -lt ", " -le "), (" -gt ", " -ge "), (" -eq ", " -ne ")),
    *_swaps({BASH}, ("-n ", "-z "), context=r"(?<!\S){}"),
)


@dataclass(frozen=True)
class Mutant:
    """The reference solution with one small change to one line it adds."""

    path: str  # the file, relative to the starter
    line: int  # the line's number once the patch is applied
    column: int  # where the change starts, counted from 1
    old: str  # the text the change replaces
    new: str  # the text that replaces it
    before: str  # the line as the solution adds it
    after: str  # the line in this mutant
    index: int  # the line's position among the lines of the patch, counted from 0

    @property
    def location(self) -> str:
        return f"{self.path}:{self.line}"

    @property
    def change(self) -> str:
        """The change, written as ``' < ' -> ' <= '``."""
        return f"{self.old!r} -> {self.new!r}"


def _line_mutants(
    path: str, number: int, line: HunkLine, code: str, language: str
) -> Iterator[tuple[int, Mutant]]:
    """Each mutant of one added line, with the rank of its operator in OPERATORS."""
    for rank, operator in enumerate(OPERATORS):
        if language not in operator.languages:
            continue
        position = 0
        while (match := operator.pattern.search(code, position)) is not None:
            start, end = match.span()
            new = operator.replacement(match.group())
            mutant = Mutant(
                path=path,
                line=number,
                column=start + 1,
                old=match.group(),
                new=new,
                before=line.text,
                after=line.text[:start] + new + line.text[end:],
                index=line.index,
            )
            yield rank, mutant
            position = start + 1


def _file_mutants(patch_file: PatchFile) -> Iterator[tuple[int, Mutant]]:
    language = source_language(patch_file.path)
    if language is None:
        return
    for hunk in patch_file.hunks:
        # A hunk is read from its first line, taken to be outside any string or comment.
        scanner = CodeScanner(language)
        for number, line in hunk.new_lines():
            code = scanner.code(line.text)  # context lines too: a docstring may open there
            if line.kind == "+":
                yield from _line_mutants(patch_file.path, number, line, code, language)


def generate_mutants(patch_text: str) -> list[Mutant]:
    """The mutants of the source lines that ``patch_text`` adds.

    They come in a fixed order: by file, line, column and operator. Blank lines and
    comments have no code, so they get none. Changes that turn a line into the same text
    are one mutant.
    """
    ranked = [
        found for patch_file in parse_patch(patch_text) for found in _file_mutants(patch_file)
    ]
    ranked.sort(key=lambda found: (found[1].path, found[1].line, found[1].column, found[0]))
    unique: dict[tuple[str, int, str], Mutant] = {}
    for _rank, mutant in ranked:
        unique.setdefault((mutant.path, mutant.line, mutant.after), mutant)
    return list(unique.values())


def mutant_patch(patch_text: str, mutant: Mutant) -> str:
    """``patch_text`` with the line that ``mutant`` changes rewritten as the mutant has it.

    Nothing else changes, line endings included, so the mutant applies to the starter
    exactly like the solution.
    """
    lines = git_lines(patch_text)
    line = lines[mutant.index] if mutant.index < len(lines) else ""
    text = line.removesuffix("\r")
    if text != f"+{mutant.before}":
        raise ValueError(f"line {mutant.index + 1} of the patch does not add {mutant.before!r}")
    lines[mutant.index] = f"+{mutant.after}{line[len(text) :]}"
    return "\n".join(lines)


# --- Running them ---------------------------------------------------------------------


class MutationError(RuntimeError):
    """Mutation testing cannot start, or cannot go on."""


@dataclass(frozen=True)
class MutantResult:
    name: str  # the mutant is <name>.patch and the logs of its run are in <name>/
    mutant: Mutant
    verdict: Verdict
    duration: float

    @property
    def killed(self) -> bool:
        """The verifier failed the mutant, timed out on it or could not apply it."""
        return self.verdict.status is not Status.PASS

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "file": self.mutant.path,
            "line": self.mutant.line,
            "column": self.mutant.column,
            "change": self.mutant.change,
            "status": "killed" if self.killed else "survived",
            "verdict": self.verdict.status.value,
            "reason": self.verdict.reason,
            "duration_seconds": round(self.duration, 2),
            "before": self.mutant.before,
            "after": self.mutant.after,
        }


@dataclass(frozen=True)
class MutationReport:
    task_id: str
    backend: str
    generated: int
    results: tuple[MutantResult, ...]

    @property
    def killed(self) -> int:
        return sum(1 for result in self.results if result.killed)

    @property
    def survived(self) -> int:
        return len(self.results) - self.killed

    @property
    def score(self) -> float | None:
        """The share of the mutants run that the verifier killed."""
        return self.killed / len(self.results) if self.results else None

    def summary(self) -> str:
        count = len(self.results)
        text = f"{count} mutant{'' if count == 1 else 's'}: "
        text += f"{self.killed} killed, {self.survived} survived"
        if self.score is not None:
            text += f" (mutation score {self.score * 100:.1f}%)"
        return text

    def to_json(self) -> dict[str, Any]:
        return {
            "harness_version": __version__,
            "task": self.task_id,
            "backend": self.backend,
            "generated": self.generated,
            "run": len(self.results),
            "killed": self.killed,
            "survived": self.survived,
            "score": None if self.score is None else round(self.score, 3),
            "mutants": [result.to_json() for result in self.results],
        }


class MutationRun:
    """Runs a task's verifier on mutants of its reference solution.

    ``mutants`` holds every mutant and ``selected`` the ones ``run`` will try, the first
    ``limit`` of them. Each run's patch and logs stay in ``.evalbench/mutate/<task>/``.
    """

    def __init__(
        self,
        layout: Layout,
        backend: Backend,
        task: Task,
        *,
        limit: int | None = None,
        on_solution: Callable[[Attempt], None] | None = None,
        on_result: Callable[[MutantResult], None] | None = None,
    ) -> None:
        try:
            # Bytes, not text mode: the mutants must keep the patch's line endings.
            self.patch_text = task.solution_patch.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise MutationError(f"cannot read the reference solution: {exc}") from exc
        self.task = task
        self.backend = backend
        self.out_dir = layout.mutate_dir / task.id
        self.mutants = generate_mutants(self.patch_text)
        self.selected = self.mutants[:limit]
        self.on_solution = on_solution
        self.on_result = on_result

    @property
    def report_path(self) -> Path:
        return self.out_dir / "report.json"

    def run(self) -> MutationReport:
        """Run the selected mutants and write ``report.json``.

        Raises MutationError when a tool is missing, when the reference solution does not
        pass, and when a mutant meets an environment error.
        """
        remove_tree(self.out_dir)
        self.out_dir.mkdir(parents=True)
        results = self._run_selected() if self.selected else []
        report = MutationReport(self.task.id, self.backend.name, len(self.mutants), tuple(results))
        self.report_path.write_text(json.dumps(report.to_json(), indent=2) + "\n", encoding="utf-8")
        return report

    def _check_solution(self) -> None:
        """A mutant can only tell something if the solution it changes passes."""
        missing = [tool for tool in self.backend.toolchain(self.task) if not tool.ok]
        if missing:
            raise MutationError("; ".join(tool.describe() for tool in missing))
        attempt = run_verifier(
            self.task, self.backend, self.task.solution_patch, self.out_dir / "solution"
        )
        verdict = attempt.verdict
        if verdict.status is not Status.PASS:
            raise MutationError(
                f"the reference solution does not pass the verifier "
                f"({verdict.status.value}: {verdict.reason}), so its mutants would prove nothing"
            )
        if self.on_solution is not None:
            self.on_solution(attempt)

    def _run_selected(self) -> list[MutantResult]:
        self._check_solution()
        width = max(3, len(str(len(self.selected))))
        results = []
        for number, mutant in enumerate(self.selected, start=1):
            result = self._run_one(f"{number:0{width}d}", mutant)
            results.append(result)
            if self.on_result is not None:
                self.on_result(result)
        return results

    def _run_one(self, name: str, mutant: Mutant) -> MutantResult:
        patch = self.out_dir / f"{name}.patch"
        patch.write_bytes(mutant_patch(self.patch_text, mutant).encode("utf-8"))
        attempt = run_verifier(self.task, self.backend, patch, self.out_dir / name)
        if attempt.verdict.status is Status.ENV_ERROR:
            raise MutationError(f"mutant {name} ({mutant.location}): {attempt.verdict.reason}")
        return MutantResult(name, mutant, attempt.verdict, attempt.duration)
