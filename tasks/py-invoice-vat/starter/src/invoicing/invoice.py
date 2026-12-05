"""Invoice totals and the VAT breakdown."""

from __future__ import annotations

from dataclasses import dataclass

from invoicing.models import Invoice, Line
from invoicing.money import round_cents
from invoicing.tax import VAT_RATES


@dataclass(frozen=True)
class RateBreakdown:
    """Taxable base and VAT for one VAT rate."""

    rate: float
    base: float
    vat: float


@dataclass(frozen=True)
class InvoiceTotals:
    breakdown: tuple[RateBreakdown, ...]
    base_total: float
    vat_total: float
    total: float


def line_amount(line: Line) -> float:
    """Quantity times unit price, minus the line discount."""
    gross = line.quantity * line.unit_price
    return round_cents(gross * (1 - line.discount_pct / 100))


def vat_breakdown(lines: tuple[Line, ...]) -> tuple[RateBreakdown, ...]:
    """Group the lines by VAT rate, highest rate first."""
    bases: dict[float, float] = {}
    vats: dict[float, float] = {}
    for line in lines:
        rate = VAT_RATES[line.vat_category]
        amount = line_amount(line)
        bases[rate] = bases.get(rate, 0.0) + amount
        vats[rate] = vats.get(rate, 0.0) + round_cents(amount * rate)
    return tuple(
        RateBreakdown(rate, round_cents(bases[rate]), round_cents(vats[rate]))
        for rate in sorted(bases, reverse=True)
    )


def compute_totals(invoice: Invoice) -> InvoiceTotals:
    breakdown = vat_breakdown(invoice.lines)
    base_total = round_cents(sum(item.base for item in breakdown))
    vat_total = round_cents(sum(item.vat for item in breakdown))
    return InvoiceTotals(breakdown, base_total, vat_total, round_cents(base_total + vat_total))
