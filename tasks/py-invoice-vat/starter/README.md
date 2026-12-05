# invoicing

Computes invoice totals and the VAT breakdown for the pottery workshop's billing, and
prints invoices as plain text for the accounts team.

```
PYTHONPATH=src python -m invoicing data/INV-2024-0042.json
python -m pytest
```

Invoices are JSON files with a number, an issue date, a customer and a list of lines.
Each line has a description, a quantity, a unit price in euros, a VAT category
(`standard`, `reduced`, `super_reduced` or `exempt`) and an optional discount percentage.

The rules every invoice must follow are in [docs/invoicing-rules.md](docs/invoicing-rules.md).
