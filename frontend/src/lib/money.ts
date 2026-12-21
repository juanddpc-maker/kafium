/** Money helpers. Amounts are integer minor units (centavos); no floats. */

export function formatMoney(minor: number, currency: string, locale: string): string {
  return new Intl.NumberFormat(locale, { style: "currency", currency }).format(minor / 100);
}

/**
 * "45", "45.5", "45.50", "$1,234.50" -> centavos. Returns null for anything
 * that isn't a non-negative amount with at most two decimals.
 */
export function parseToMinor(input: string): number | null {
  const cleaned = input.trim().replace(/^\$/, "").replace(/,/g, "").trim();
  const match = /^(\d{1,7})(?:\.(\d{0,2}))?$/.exec(cleaned);
  if (!match) return null;
  const pesos = Number(match[1]);
  const cents = Number((match[2] ?? "").padEnd(2, "0") || "0");
  return pesos * 100 + cents;
}

/** Centavos -> "45.50" for an input field. */
export function minorToInput(minor: number): string {
  const pesos = Math.floor(minor / 100);
  const cents = String(minor % 100).padStart(2, "0");
  return `${pesos}.${cents}`;
}
