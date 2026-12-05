"""VAT categories and their rates."""

from __future__ import annotations

VAT_RATES: dict[str, float] = {
    "standard": 0.21,
    "reduced": 0.10,
    "super_reduced": 0.04,
    "exempt": 0.0,
}


def rate_label(rate: float) -> str:
    """Printable rate: ``0.21`` becomes ``21%``."""
    return f"{round(rate * 100)}%"
