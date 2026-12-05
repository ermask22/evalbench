/** Per-station summary of one day of dock telemetry. */

export const LOW_BATTERY_MV = 3400;

export function stationOf(dockId: string): string {
  const dash = dockId.indexOf("-");
  return dash === -1 ? dockId : dockId.slice(0, dash);
}

function byKey(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}

function round1(value: number): number {
  return Math.round(value * 10) / 10;
}

export function summarize(messages: any[]): any[] {
  const stations = new Map<string, any>();
  const openTrips = new Map<string, any>();
  const latestBattery = new Map<string, number>();

  const stationFor = (dockId: string): any => {
    const id = stationOf(dockId);
    let station = stations.get(id);
    if (station === undefined) {
      station = { station: id, docks: new Set(), departures: 0, arrivals: 0, tripMinutes: [], faults: [] };
      stations.set(id, station);
    }
    station.docks.add(dockId);
    return station;
  };

  const ordered = [...messages].sort((a, b) => a.at - b.at);
  for (const msg of ordered) {
    const station = stationFor(msg.dockId);
    switch (msg.kind) {
      case "heartbeat":
        latestBattery.set(msg.dockId, msg.battery);
        break;
      case "undock":
        station.departures += 1;
        openTrips.set(msg.trip, msg);
        break;
      case "dock": {
        station.arrivals += 1;
        const start = openTrips.get(msg.trip);
        if (start !== undefined) {
          openTrips.delete(msg.trip);
          stationFor(start.dockId).tripMinutes.push((msg.at - start.at) / 60_000);
        }
        break;
      }
      case "fault":
        station.faults.push({ dockId: msg.dockId, code: msg.code, severity: msg.severity });
        break;
    }
  }

  return [...stations.values()]
    .sort((a, b) => byKey(a.station, b.station))
    .map((s) => {
      const minutes: number[] = s.tripMinutes;
      const total = minutes.reduce((sum, value) => sum + value, 0);
      const lowBattery = [...latestBattery]
        .filter(([dockId, mv]) => stationOf(dockId) === s.station && mv < LOW_BATTERY_MV)
        .map(([dockId, mv]) => ({ dockId, batteryMv: mv }))
        .sort((a, b) => byKey(a.dockId, b.dockId));
      return {
        station: s.station,
        docks: s.docks.size,
        departures: s.departures,
        arrivals: s.arrivals,
        tripsCompleted: minutes.length,
        averageTripMinutes: minutes.length === 0 ? null : round1(total / minutes.length),
        lowBattery,
        faults: s.faults,
      };
    });
}
