/** Amounts in the exports use the marketplace's European format ("1.234,50"). Internally, money is cents. */

export class AmountError extends Error {}

/** Parse an amount from the export into cents. */
export function parseAmount(text: string): number {
  const value = Number.parseFloat(text.replace(",", "."));
  if (Number.isNaN(value)) {
    throw new AmountError(`not an amount: "${text}"`);
  }
  return Math.round(value * 100);
}

/** Format cents the way accounting reads them: "1.234,50 €". */
export function formatAmount(cents: number): string {
  const sign = cents < 0 ? "-" : "";
  const absolute = Math.abs(cents);
  const euros = String(Math.floor(absolute / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return `${sign}${euros},${String(absolute % 100).padStart(2, "0")} €`;
}
