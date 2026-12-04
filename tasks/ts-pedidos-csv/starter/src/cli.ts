import { readFileSync } from "node:fs";

import { ImportError, importOrders } from "./orders";
import { renderReport } from "./report";

export function main(argv: string[]): number {
  if (argv.length !== 1) {
    process.stderr.write("usage: import <export.csv>\n");
    return 2;
  }
  try {
    process.stdout.write(renderReport(importOrders(readFileSync(argv[0], "utf8"))));
  } catch (error) {
    if (error instanceof ImportError) {
      process.stderr.write(`error: ${error.message}\n`);
      return 1;
    }
    throw error;
  }
  return 0;
}

if (require.main === module) {
  process.exitCode = main(process.argv.slice(2));
}
