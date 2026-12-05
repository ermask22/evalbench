"""Money helpers: rounding to cents and the format printed on invoices."""

from __future__ import annotations


def round_cents(amount: float) -> float:
    """Round an amount in euros to whole cents."""
    return round(amount, 2)


def format_eur(amount: float) -> str:
    """Format an amount the way invoices print it: ``1234.5`` becomes ``1.234,50 €``."""
    sign = "-" if amount < 0 else ""
    whole, _, cents = f"{abs(amount):.2f}".partition(".")
    groups = []
    while len(whole) > 3:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    groups.insert(0, whole)
    return f"{sign}{'.'.join(groups)},{cents} €"
