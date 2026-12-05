import { strict as assert } from "node:assert";
import { test } from "node:test";

import { formatAmount, parseAmount } from "../src/amounts";

test("parses amounts with a decimal comma", () => {
  assert.equal(parseAmount("12,50"), 1250);
  assert.equal(parseAmount("3,95"), 395);
  assert.equal(parseAmount("-45,00"), -4500);
  assert.equal(parseAmount("7"), 700);
});

test("rejects text that is not an amount", () => {
  assert.throws(() => parseAmount("abc"));
});

test("formats cents with thousands separators", () => {
  assert.equal(formatAmount(123450), "1.234,50 €");
  assert.equal(formatAmount(5), "0,05 €");
  assert.equal(formatAmount(-4500), "-45,00 €");
});
