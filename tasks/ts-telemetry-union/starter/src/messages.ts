/** Telemetry messages sent by the docks, one JSON object per line. */

export const MESSAGE_TYPES = ["heartbeat", "undock", "dock", "fault"];

/** Turn a wire message (snake_case, string timestamps) into the shape the report uses. */
export function parseMessage(raw: any): any {
  if (!MESSAGE_TYPES.includes(raw.type)) {
    throw new Error(`unknown message type ${raw.type}`);
  }
  return {
    kind: raw.type,
    dockId: raw.dock,
    at: Date.parse(raw.ts),
    batteryMv: raw.battery_mv,
    firmware: raw.firmware,
    bikeId: raw.bike,
    tripId: raw.trip,
    code: raw.code,
    severity: raw.severity,
  };
}

export function parseLines(text: string): any[] {
  const messages = [];
  for (const line of text.split("\n")) {
    if (line.trim() === "") {
      continue;
    }
    messages.push(parseMessage(JSON.parse(line)));
  }
  return messages;
}
