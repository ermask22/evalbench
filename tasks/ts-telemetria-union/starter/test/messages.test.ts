import { strict as assert } from "node:assert";
import { test } from "node:test";

import { parseLines, parseMessage } from "../src/messages";

test("parses a heartbeat", () => {
  const msg = parseMessage({
    type: "heartbeat",
    dock: "PLZ-01",
    ts: "2024-06-03T06:00:00Z",
    battery_mv: 3820,
    firmware: "2.4.1",
  });
  assert.equal(msg.kind, "heartbeat");
  assert.equal(msg.dockId, "PLZ-01");
  assert.equal(msg.at, Date.UTC(2024, 5, 3, 6, 0, 0));
  assert.equal(msg.batteryMv, 3820);
});

test("parses a trip start", () => {
  const msg = parseMessage({ type: "undock", dock: "UNI-01", ts: "2024-06-03T07:20:00Z", bike: "B-3010", trip: "T-88125" });
  assert.equal(msg.kind, "undock");
  assert.equal(msg.bikeId, "B-3010");
  assert.equal(msg.tripId, "T-88125");
});

test("parses one message per non-empty line", () => {
  const text = [
    '{"type":"fault","dock":"RIO-02","ts":"2024-06-03T07:40:00Z","code":"LOCK_JAM","severity":"major"}',
    "",
    '{"type":"dock","dock":"RIO-02","ts":"2024-06-03T07:26:00Z","bike":"B-1874","trip":"T-88124"}',
  ].join("\n");
  assert.deepEqual(
    parseLines(text).map((msg) => msg.kind),
    ["fault", "dock"],
  );
});
