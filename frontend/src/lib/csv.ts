/**
 * Quote a CSV cell (Excel opens UTF-8 when a BOM is added on download). Text
 * that starts like a formula (= + - @, tab, CR) gets a leading apostrophe so a
 * value such as a customer named "=HYPERLINK(...)" can't run in a spreadsheet.
 */
export function csvCell(v: string | number): string {
  const s = typeof v === "string" && /^[=+\-@\t\r]/.test(v) ? `'${v}` : String(v);
  return /[",\n;]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
}
