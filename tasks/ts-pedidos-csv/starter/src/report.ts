/** The summary accounting compares with the marketplace's payout. */

import { formatAmount } from "./amounts";
import type { ImportResult } from "./orders";

export interface CustomerTotal {
  nif: string;
  customer: string;
  orders: number;
  total: number;
}

/** Totals per customer, ordered by tax id. */
export function customerTotals(result: ImportResult): CustomerTotal[] {
  const totals = new Map<string, CustomerTotal>();
  for (const order of result.orders) {
    const entry = totals.get(order.nif) ?? { nif: order.nif, customer: order.customer, orders: 0, total: 0 };
    entry.orders += 1;
    entry.total += order.total;
    totals.set(order.nif, entry);
  }
  return [...totals.values()].sort((a, b) => (a.nif < b.nif ? -1 : a.nif > b.nif ? 1 : 0));
}

function ordersLabel(count: number): string {
  return `${count} ${count === 1 ? "order" : "orders"}`.padEnd(10);
}

export function renderReport(result: ImportResult): string {
  const lineCount = result.orders.reduce((sum, order) => sum + order.lines.length, 0);
  const lines = [
    `Orders imported: ${result.orders.length} (${lineCount} lines), records rejected: ${result.rejected.length}`,
    "",
  ];
  let grandTotal = 0;
  for (const entry of customerTotals(result)) {
    grandTotal += entry.total;
    lines.push(`${entry.nif.padEnd(10)} ${entry.customer.padEnd(30)} ${ordersLabel(entry.orders)} ${formatAmount(entry.total).padStart(14)}`);
  }
  lines.push(`${"TOTAL".padEnd(41)} ${ordersLabel(result.orders.length)} ${formatAmount(grandTotal).padStart(14)}`);
  if (result.rejected.length > 0) {
    lines.push("", "Rejected records:");
    for (const rejected of result.rejected) {
      lines.push(`  record ${rejected.record} (${rejected.order || "no order id"}): ${rejected.reason}`);
    }
  }
  return lines.join("\n") + "\n";
}
