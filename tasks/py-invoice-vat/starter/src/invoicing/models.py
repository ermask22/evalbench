"""Invoice data model and loading from JSON."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from invoicing.tax import VAT_RATES


class InvoiceError(ValueError):
    """The invoice data is incomplete or inconsistent."""


@dataclass(frozen=True)
class Line:
    description: str
    quantity: int
    unit_price: float
    vat_category: str
    discount_pct: float = 0.0


@dataclass(frozen=True)
class Invoice:
    number: str
    issue_date: str
    customer: str
    lines: tuple[Line, ...]


def _parse_line(raw: Any, position: int) -> Line:
    if not isinstance(raw, dict):
        raise InvoiceError(f"line {position}: expected an object")
    try:
        description = str(raw["description"])
        quantity = int(raw["quantity"])
        unit_price = float(raw["unit_price"])
        category = str(raw["vat_category"])
        discount = float(raw.get("discount_pct", 0))
    except KeyError as exc:
        raise InvoiceError(f"line {position}: missing field {exc.args[0]!r}") from exc
    except (TypeError, ValueError) as exc:
        raise InvoiceError(f"line {position}: {exc}") from exc
    if quantity <= 0:
        raise InvoiceError(f"line {position}: quantity must be positive")
    if unit_price < 0:
        raise InvoiceError(f"line {position}: unit price cannot be negative")
    if not 0 <= discount < 100:
        raise InvoiceError(f"line {position}: discount must be between 0 and 100")
    if category not in VAT_RATES:
        raise InvoiceError(f"line {position}: unknown VAT category {category!r}")
    return Line(description, quantity, unit_price, category, discount)


def parse_invoice(raw: Any) -> Invoice:
    """Build an invoice from decoded JSON, validating every line."""
    if not isinstance(raw, dict):
        raise InvoiceError("an invoice must be a JSON object")
    for field in ("number", "issue_date", "customer", "lines"):
        if field not in raw:
            raise InvoiceError(f"missing field {field!r}")
    if not isinstance(raw["lines"], list) or not raw["lines"]:
        raise InvoiceError("an invoice needs at least one line")
    lines = tuple(_parse_line(item, index) for index, item in enumerate(raw["lines"], start=1))
    return Invoice(str(raw["number"]), str(raw["issue_date"]), str(raw["customer"]), lines)


def load_invoice(path: Path) -> Invoice:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InvoiceError(f"{path}: not valid JSON ({exc})") from exc
    return parse_invoice(raw)
