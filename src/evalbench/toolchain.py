"""Detect tool versions and check them against the requirements declared by tasks.

A requirement spec is a comma-separated list of clauses such as ``>=22`` or ``==5.9.3``.
Missing or too-old tools are reported as environment errors, never as task failures.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass

# Tools every task needs: bash runs verifiers and git applies patches.
IMPLICIT_REQUIREMENTS: Mapping[str, str] = {"bash": ">=4", "git": ">=2.25"}

_PROBES: Mapping[str, tuple[str, ...]] = {
    "bash": ("bash", "--version"),
    "git": ("git", "--version"),
    "go": ("go", "version"),
    "node": ("node", "--version"),
    "npm": ("npm", "--version"),
    "tar": ("tar", "--version"),
    "tsc": ("tsc", "--version"),
}
PYTHON_TOOLS = ("python", "pytest")
KNOWN_TOOLS = tuple(sorted((*_PROBES, *PYTHON_TOOLS)))
# A different implementation can answer to the same name with a version number that
# satisfies the requirement by accident: BSD tar and BusyBox tar both print one for
# ``tar --version`` and lack GNU options. These tools count only when their version
# output contains the given text.
_IDENTITIES: Mapping[str, str] = {"tar": "GNU tar"}

_VERSION_RE = re.compile(r"(\d+(?:\.\d+)+)")
_CLAUSE_RE = re.compile(r"^\s*(>=|<=|==|>|<)\s*(\d+(?:\.\d+)*)\s*$")


def parse_version(text: str) -> tuple[int, ...]:
    """First dotted version number in tool output: ``go1.26.11`` gives (1, 26, 11)."""
    match = _VERSION_RE.search(text)
    if match is None:
        raise ValueError(f"no version number in {text!r}")
    return tuple(int(part) for part in match.group(1).split("."))


def _clauses(spec: str) -> list[tuple[str, tuple[int, ...]]]:
    clauses = []
    for raw in spec.split(","):
        match = _CLAUSE_RE.match(raw)
        if match is None:
            raise ValueError(f"invalid version clause {raw.strip()!r} in {spec!r}")
        clauses.append((match.group(1), tuple(int(p) for p in match.group(2).split("."))))
    return clauses


def validate_spec(spec: str) -> None:
    """Raise ``ValueError`` if ``spec`` is not a valid requirement spec."""
    _clauses(spec)


def satisfies(version: str, spec: str) -> bool:
    """Return True if the dotted ``version`` meets every clause of ``spec``."""
    found = parse_version(version)
    for op, wanted in _clauses(spec):
        width = max(len(found), len(wanted))
        left = found + (0,) * (width - len(found))
        right = wanted + (0,) * (width - len(wanted))
        ok = {
            ">=": left >= right,
            "<=": left <= right,
            "==": left == right,
            ">": left > right,
            "<": left < right,
        }[op]
        if not ok:
            return False
    return True


def probe_argv(tool: str, python: str) -> tuple[str, ...]:
    """Command that prints the version of ``tool``."""
    if tool == "python":
        return (python, "--version")
    if tool == "pytest":
        return (python, "-m", "pytest", "--version")
    return _PROBES[tool]


def detect_version(tool: str, env: Mapping[str, str], python: str) -> str | None:
    """Return the dotted version of ``tool`` as seen with ``env``, or None if unavailable.

    A tool that must be a particular implementation (see ``_IDENTITIES``) is unavailable
    when another implementation answers to its name.
    """
    try:
        completed = subprocess.run(
            probe_argv(tool, python),
            env=dict(env),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    output = completed.stdout + completed.stderr
    if _IDENTITIES.get(tool, "") not in output:
        return None
    match = _VERSION_RE.search(output)
    return match.group(1) if match else None


@dataclass(frozen=True)
class ToolStatus:
    tool: str
    spec: str
    found: str | None

    @property
    def ok(self) -> bool:
        return self.found is not None and satisfies(self.found, self.spec)

    def describe(self) -> str:
        if self.found is None:
            name = _IDENTITIES.get(self.tool, self.tool)
            return f"{name} not found (requires {self.spec})"
        if not self.ok:
            return f"{self.tool} {self.found} does not satisfy {self.spec}"
        return f"{self.tool} {self.found}"


class ToolProber:
    """Detects tool versions once per process for a given environment."""

    def __init__(self, env: Mapping[str, str], python: str) -> None:
        self._env = dict(env)
        self._python = python
        self._cache: dict[str, str | None] = {}

    def version(self, tool: str) -> str | None:
        if tool not in self._cache:
            self._cache[tool] = detect_version(tool, self._env, self._python)
        return self._cache[tool]

    def check(self, requirements: Mapping[str, str]) -> list[ToolStatus]:
        merged = {**IMPLICIT_REQUIREMENTS, **requirements}
        return [ToolStatus(tool, merged[tool], self.version(tool)) for tool in sorted(merged)]
