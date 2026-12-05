# Invoicing rules

These rules come from our tax advisor and apply to every invoice we issue.

1. **Currency and precision.** All amounts are in euros with exactly two decimals.
2. **Rounding.** Whenever an amount is rounded to cents, round to the nearest cent. An
   amount exactly halfway between two cents rounds away from zero (0.125 becomes 0.13).
3. **Line amount.** Quantity times unit price, minus the line discount (a percentage of
   that product), rounded to cents once at the end. The discount is not rounded on its
   own.
4. **VAT is calculated per rate, never per line.** Group the lines by VAT rate. The taxable
   base of a rate is the sum of its line amounts. The VAT of a rate is its taxable base
   times the rate, rounded to cents once.
5. **Totals.** The taxable base total is the sum of the bases of all rates. The VAT total
   is the sum of the VAT of all rates. The invoice total is the taxable base total plus
   the VAT total.
6. **Rates.** Standard 21 %, reduced 10 %, super-reduced 4 %, exempt 0 %. Exempt lines
   still appear in the breakdown, with 0.00 of VAT.
7. **Breakdown order.** Highest rate first.
