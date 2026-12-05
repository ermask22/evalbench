/** Plain-text report the operations team reads each morning. */

export function renderReport(day: string, summaries: any[]): string {
  const lines = [`Dock telemetry ${day}`, ""];
  for (const s of summaries) {
    const average = s.averageTripMinutes === null ? "-" : `${s.averageTripMinutes.toFixed(1)} min`;
    lines.push(
      `${s.station.padEnd(4)} docks ${s.docks}  out ${s.departures}  in ${s.arrivals}` +
        `  trips ${s.tripsCompleted}  avg ${average}`,
    );
    for (const low of s.lowBattery) {
      lines.push(`  low battery: ${low.dockId} ${low.batteryMv} mV`);
    }
    for (const fault of s.faults) {
      lines.push(`  fault: ${fault.dockId} ${fault.code} (${fault.severity})`);
    }
  }
  return lines.join("\n") + "\n";
}
