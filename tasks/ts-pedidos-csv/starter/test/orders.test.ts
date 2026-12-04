import { strict as assert } from "node:assert";
import { test } from "node:test";

import { parseCsv } from "../src/csv";
import { importOrders, parseDate } from "../src/orders";
import { renderReport } from "../src/report";

const HEADER = "pedido;fecha;cliente;nif;producto;unidades;precio;total_linea;notas";

test("splits records and fields", () => {
  assert.deepEqual(parseCsv("a;b;c\r\n1;2;3\r\n"), [
    ["a", "b", "c"],
    ["1", "2", "3"],
  ]);
});

test("parses dates", () => {
  assert.equal(parseDate("03/05/2024"), "2024-05-03");
  assert.throws(() => parseDate("31/04/2024"));
});

test("groups records into orders and rejects wrong line totals", () => {
  const text = [
    HEADER,
    "PED-1;02/05/2024;Ferretería Olmos S.L.;B45127788;Tornillo M6 (caja 100);4;3,95;15,80;",
    "PED-1;02/05/2024;Ferretería Olmos S.L.;B45127788;Taladro percutor 800 W;1;89,90;89,90;",
    "PED-2;03/05/2024;Lucía Ferrer Gil;12345678Z;Lámpara de pie;2;45,00;95,00;",
  ].join("\r\n");
  const result = importOrders(text);
  assert.equal(result.orders.length, 1);
  assert.equal(result.orders[0].total, 10570);
  assert.deepEqual(result.rejected, [
    { record: 3, order: "PED-2", reason: "total_linea 95,00 € is not 2 × 45,00 €" },
  ]);
});

test("renders the report", () => {
  const text = [HEADER, "PED-1;02/05/2024;Ferretería Olmos S.L.;B45127788;Tornillo M6 (caja 100);4;3,95;15,80;"].join("\n");
  assert.equal(
    renderReport(importOrders(text)),
    [
      "Orders imported: 1 (1 lines), records rejected: 0",
      "",
      "B45127788  Ferretería Olmos S.L.          1 order           15,80 €",
      "TOTAL                                     1 order           15,80 €",
      "",
    ].join("\n"),
  );
});
