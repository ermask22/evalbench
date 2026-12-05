"""Plain-text rendering of an invoice for the accounts team."""

from __future__ import annotations

from invoicing.invoice import InvoiceTotals, line_amount
from invoicing.models import Invoice
from invoicing.money import format_eur
from invoicing.tax import rate_label

WIDTH = 68


def render_invoice(invoice: Invoice, totals: InvoiceTotals) -> str:
    out = [
        f"Invoice {invoice.number}".ljust(WIDTH - len(invoice.issue_date)) + invoice.issue_date,
        f"Customer: {invoice.customer}",
        "-" * WIDTH,
        f"{'Qty':>4}  {'Description':<30} {'Unit':>10} {'Disc':>5} {'Amount':>13}",
    ]
    for line in invoice.lines:
        discount = f"{line.discount_pct:g}%" if line.discount_pct else ""
        out.append(
            f"{line.quantity:>4}  {line.description:<30.30} {format_eur(line.unit_price):>10} "
            f"{discount:>5} {format_eur(line_amount(line)):>13}"
        )
    out.append("-" * WIDTH)
    for item in totals.breakdown:
        label = f"VAT {rate_label(item.rate)}"
        out.append(f"{label:<9} base {format_eur(item.base):>13}   VAT {format_eur(item.vat):>11}")
    out.append("-" * WIDTH)
    out.append(f"{'Taxable base':<54}{format_eur(totals.base_total):>14}")
    out.append(f"{'VAT':<54}{format_eur(totals.vat_total):>14}")
    out.append(f"{'TOTAL':<54}{format_eur(totals.total):>14}")
    return "\n".join(out)
