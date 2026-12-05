from __future__ import annotations

import sys
from pathlib import Path

import pytest

from evalbench.toolchain import ToolProber, ToolStatus, parse_version, satisfies, validate_spec
from tests.helpers import write


@pytest.mark.parametrize(
    ("text", "version"),
    [
        ("go version go1.26.11 linux/amd64", (1, 26, 11)),
        ("v22.23.5", (22, 23, 5)),
        ("GNU bash, version 5.2.37(1)-release (x86_64-pc-linux-gnu)", (5, 2, 37)),
        ("Version 5.9.3", (5, 9, 3)),
        ("pytest 9.2.0", (9, 2, 0)),
        ("tar (GNU tar) 1.35", (1, 35)),
        ("10.9.4", (10, 9, 4)),
    ],
)
def test_parse_version(text: str, version: tuple[int, ...]) -> None:
    assert parse_version(text) == version


def test_parse_version_without_number() -> None:
    with pytest.raises(ValueError, match="no version number"):
        parse_version("unknown")


@pytest.mark.parametrize(
    ("version", "spec", "expected"),
    [
        ("22.23.5", ">=22", True),
        ("21.9.0", ">=22", False),
        ("22.0.0", ">=22,<23", True),
        ("23.1.0", ">=22,<23", False),
        ("5.9.3", "==5.9.3", True),
        ("5.9.2", "==5.9.3", False),
        ("1.26.11", ">1.26", True),
        ("3.11", "<=3.11.0", True),
    ],
)
def test_satisfies(version: str, spec: str, expected: bool) -> None:
    assert satisfies(version, spec) is expected


@pytest.mark.parametrize("spec", ["22", "~=1.2", ">=", ">=1.x", ">=1,"])
def test_invalid_specs(spec: str) -> None:
    with pytest.raises(ValueError, match="invalid version clause"):
        validate_spec(spec)


def test_prober_reads_versions_from_path(tmp_path: Path) -> None:
    write(tmp_path / "node", "#!/bin/sh\necho v22.4.1\n", executable=True)
    write(tmp_path / "npm", "#!/bin/sh\necho 10.9.4\n", executable=True)
    write(tmp_path / "go", "#!/bin/sh\nexit 1\n", executable=True)
    prober = ToolProber({"PATH": f"{tmp_path}:/usr/bin:/bin"}, sys.executable)
    assert prober.version("node") == "22.4.1"
    assert prober.version("npm") == "10.9.4"
    assert prober.version("go") is None
    assert prober.version("tsc") is None
    statuses = {status.tool: status for status in prober.check({"node": ">=22", "go": ">=1.22"})}
    assert statuses["node"].ok
    assert not statuses["go"].ok
    assert {"bash", "git"} <= set(statuses), "bash and git are always required"


@pytest.mark.parametrize(
    ("banner", "version"),
    [
        ("tar (GNU tar) 1.35", "1.35"),
        ("bsdtar 3.7.2 - libarchive 3.7.2 zlib/1.3.1", None),
        ("tar (busybox) 1.36.1", None),
    ],
)
def test_only_gnu_tar_counts_as_tar(tmp_path: Path, banner: str, version: str | None) -> None:
    write(tmp_path / "tar", f"#!/bin/sh\necho '{banner}'\n", executable=True)
    prober = ToolProber({"PATH": f"{tmp_path}:/usr/bin:/bin"}, sys.executable)
    assert prober.version("tar") == version


def test_python_and_pytest_use_the_given_interpreter() -> None:
    prober = ToolProber({"PATH": "/usr/bin:/bin"}, sys.executable)
    assert prober.version("python") == ".".join(map(str, sys.version_info[:3]))
    assert prober.version("pytest") is not None


def test_tool_status_descriptions() -> None:
    assert ToolStatus("node", ">=22", None).describe() == "node not found (requires >=22)"
    assert ToolStatus("node", ">=22", "20.1.0").describe() == "node 20.1.0 does not satisfy >=22"
    assert ToolStatus("node", ">=22", "22.1.0").describe() == "node 22.1.0"
    # Another tar may well be installed; what is missing is the GNU one.
    assert ToolStatus("tar", ">=1.28", None).describe() == "GNU tar not found (requires >=1.28)"
    assert ToolStatus("tar", ">=1.28", "1.35").describe() == "tar 1.35"
