"""``python -m facturas INVOICE.json`` prints an invoice with its VAT breakdown."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from facturas.invoice import compute_totals
from facturas.models import InvoiceError, load_invoice
from facturas.render import render_invoice


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="facturas", description=__doc__)
    parser.add_argument("invoice", type=Path, help="invoice JSON file")
    args = parser.parse_args(argv)
    try:
        invoice = load_invoice(args.invoice)
    except (OSError, InvoiceError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(render_invoice(invoice, compute_totals(invoice)))
    return 0
