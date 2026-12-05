import { readFileSync } from "node:fs";
import { basename } from "node:path";

import { parseLines } from "./messages";
import { renderReport } from "./report";
import { summarize } from "./stations";

export function main(argv: string[]): number {
  if (argv.length !== 1) {
    process.stderr.write("usage: report <telemetry.jsonl>\n");
    return 2;
  }
  const file = argv[0];
  const messages = parseLines(readFileSync(file, "utf8"));
  process.stdout.write(renderReport(basename(file, ".jsonl"), summarize(messages)));
  return 0;
}

if (require.main === module) {
  process.exitCode = main(process.argv.slice(2));
}
