import shutil
from pathlib import Path

import pytest

from reservas.cli import main
from reservas.store import load_state, save_state

DATA = Path(__file__).resolve().parents[1] / "data" / "centro.json"


def test_state_round_trip(tmp_path: Path) -> None:
    service = load_state(DATA)
    service.book("S-0142", "T1", "2024-05-16", "18:00", "19:00")
    path = tmp_path / "state.json"
    save_state(service, path)
    again = load_state(path)
    assert again.bookings == service.bookings
    assert again.next_booking == 8


def test_cli_cancel_updates_the_agenda(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    state = tmp_path / "state.json"
    shutil.copy(DATA, state)
    assert main(["--state", str(state), "cancel", "B-0003"]) == 0
    assert main(["--state", str(state), "agenda", "2024-05-14"]) == 0
    out = capsys.readouterr().out
    assert "cancelled B-0003: P2 2024-05-14 19:00-20:30" in out
    assert "Diego Navarro" not in out.split("2024-05-14\n", 1)[1]
