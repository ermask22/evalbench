import pytest

from invoicing.models import InvoiceError, parse_invoice


def invoice_with(**line_fields: object) -> dict[str, object]:
    line = {"description": "Mug", "quantity": 1, "unit_price": "4.15", "vat_category": "standard"}
    line.update(line_fields)
    return {"number": "INV-1", "issue_date": "2024-01-02", "customer": "Test Customer", "lines": [line]}


def test_parses_a_valid_invoice() -> None:
    invoice = parse_invoice(invoice_with(discount_pct="10"))
    assert invoice.number == "INV-1"
    assert len(invoice.lines) == 1
    assert invoice.lines[0].vat_category == "standard"


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("quantity", 0, "quantity must be positive"),
        ("unit_price", "-1", "unit price cannot be negative"),
        ("discount_pct", "100", "discount must be between 0 and 100"),
        ("vat_category", "luxury", "unknown VAT category"),
        ("unit_price", "cheap", "line 1"),
    ],
)
def test_rejects_invalid_lines(field: str, value: object, message: str) -> None:
    with pytest.raises(InvoiceError, match=message):
        parse_invoice(invoice_with(**{field: value}))


def test_rejects_an_invoice_without_lines() -> None:
    raw = invoice_with()
    raw["lines"] = []
    with pytest.raises(InvoiceError, match="at least one line"):
        parse_invoice(raw)
