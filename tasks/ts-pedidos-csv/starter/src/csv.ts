/** Reading the marketplace's CSV exports. */

export const DELIMITER = ";";

/** Split an export into records, each a list of fields. Blank lines are skipped. */
export function parseCsv(text: string, delimiter: string = DELIMITER): string[][] {
  const records: string[][] = [];
  for (const line of text.split("\n")) {
    const content = line.endsWith("\r") ? line.slice(0, -1) : line;
    if (content === "") {
      continue;
    }
    records.push(content.split(delimiter).map(unquote));
  }
  return records;
}

function unquote(field: string): string {
  return field.length >= 2 && field.startsWith('"') && field.endsWith('"') ? field.slice(1, -1) : field;
}
