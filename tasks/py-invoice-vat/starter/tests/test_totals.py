from invoicing.invoice import compute_totals
from invoicing.models import parse_invoice
from invoicing.money import format_eur


def make_invoice(*lines: tuple[int, str, str]) -> dict[str, object]:
    return {
        "number": "INV-T",
        "issue_date": "2024-02-01",
        "customer": "Test Customer",
        "lines": [
            {"description": f"Item {i}", "quantity": q, "unit_price": p, "vat_category": c}
            for i, (q, p, c) in enumerate(lines, start=1)
        ],
    }


def test_single_standard_line() -> None:
    totals = compute_totals(parse_invoice(make_invoice((2, "10.00", "standard"))))
    assert format_eur(totals.base_total) == "20,00 €"
    assert format_eur(totals.vat_total) == "4,20 €"
    assert format_eur(totals.total) == "24,20 €"


def test_breakdown_has_one_entry_per_rate() -> None:
    invoice = make_invoice((1, "100.00", "standard"), (3, "10.00", "reduced"), (2, "5.00", "standard"))
    totals = compute_totals(parse_invoice(invoice))
    assert [format_eur(item.base) for item in totals.breakdown] == ["110,00 €", "30,00 €"]
    assert [format_eur(item.vat) for item in totals.breakdown] == ["23,10 €", "3,00 €"]
    assert format_eur(totals.total) == "166,10 €"
