/** Turn the records of an export into orders, rejecting the records that break a rule. */

import { AmountError, formatAmount, parseAmount } from "./amounts";
import { parseCsv } from "./csv";

export const COLUMNS = ["order", "date", "customer", "tax_id", "product", "quantity", "price", "line_total", "notes"] as const;

export type Column = (typeof COLUMNS)[number];

export interface OrderLine {
  product: string;
  units: number;
  unitPrice: number;
  total: number;
}

export interface Order {
  id: string;
  /** ISO date, yyyy-mm-dd. */
  date: string;
  customer: string;
  taxId: string;
  lines: OrderLine[];
  total: number;
  notes: string[];
}

export interface RejectedRecord {
  /** 1 is the first record after the header. */
  record: number;
  order: string;
  reason: string;
}

export interface ImportResult {
  orders: Order[];
  rejected: RejectedRecord[];
}

export class ImportError extends Error {}

export function parseDate(text: string): string {
  const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(text);
  if (match === null) {
    throw new ImportError(`date "${text}" is not dd/mm/yyyy`);
  }
  const [, day, month, year] = match;
  const date = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)));
  if (date.getUTCDate() !== Number(day) || date.getUTCMonth() !== Number(month) - 1) {
    throw new ImportError(`date "${text}" is not a real date`);
  }
  return `${year}-${month}-${day}`;
}

function columnIndexes(header: string[]): Record<Column, number> {
  const indexes = {} as Record<Column, number>;
  for (const column of COLUMNS) {
    const index = header.indexOf(column);
    if (index === -1) {
      throw new ImportError(`the header has no column "${column}"`);
    }
    indexes[column] = index;
  }
  return indexes;
}

function amount(column: Column, text: string): number {
  try {
    return parseAmount(text);
  } catch (error) {
    if (error instanceof AmountError) {
      throw new ImportError(`${column}: ${error.message}`);
    }
    throw error;
  }
}

function parseLine(field: (column: Column) => string): OrderLine {
  const units = Number(field("quantity"));
  if (!Number.isInteger(units) || units === 0) {
    throw new ImportError(`quantity "${field("quantity")}" is not a non-zero integer`);
  }
  const unitPrice = amount("price", field("price"));
  const total = amount("line_total", field("line_total"));
  if (total !== units * unitPrice) {
    throw new ImportError(`line_total ${formatAmount(total)} is not ${units} × ${formatAmount(unitPrice)}`);
  }
  return { product: field("product"), units, unitPrice, total };
}

export function importOrders(text: string): ImportResult {
  const [header, ...records] = parseCsv(text);
  if (header === undefined) {
    return { orders: [], rejected: [] };
  }
  const indexes = columnIndexes(header);
  const orders = new Map<string, Order>();
  const rejected: RejectedRecord[] = [];

  records.forEach((values, position) => {
    const field = (column: Column): string => values[indexes[column]] ?? "";
    try {
      if (values.length !== header.length) {
        throw new ImportError(`expected ${header.length} fields, found ${values.length}`);
      }
      const line = parseLine(field);
      const id = field("order");
      let order = orders.get(id);
      if (order === undefined) {
        order = { id, date: parseDate(field("date")), customer: field("customer"), taxId: field("tax_id"), lines: [], total: 0, notes: [] };
        orders.set(id, order);
      } else if (order.taxId !== field("tax_id")) {
        throw new ImportError(`tax_id ${field("tax_id")} differs from ${order.taxId} earlier in the order`);
      }
      order.lines.push(line);
      order.total += line.total;
      if (field("notes") !== "") {
        order.notes.push(field("notes"));
      }
    } catch (error) {
      if (!(error instanceof ImportError)) {
        throw error;
      }
      rejected.push({ record: position + 1, order: field("order"), reason: error.message });
    }
  });
  return { orders: [...orders.values()], rejected };
}
