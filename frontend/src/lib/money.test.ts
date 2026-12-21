import { describe, expect, it } from "vitest";

import { formatMoney, minorToInput, parseToMinor } from "./money";

describe("parseToMinor", () => {
  it.each([
    ["45", 4500],
    ["45.5", 4550],
    ["45.50", 4550],
    ["0.07", 7],
    ["$1,234.50", 123450],
    [" 62 ", 6200],
  ])("%s -> %d", (input, expected) => {
    expect(parseToMinor(input)).toBe(expected);
  });
  it.each(["", "-5", "4.555", "abc", "1e3", "12.3.4"])("rejects %s", (input) => {
    expect(parseToMinor(input)).toBeNull();
  });
});

describe("formatting", () => {
  it("formats pesos", () => {
    expect(formatMoney(4550, "MXN", "es-MX")).toBe("$45.50");
  });
  it("round-trips to an input value", () => {
    expect(minorToInput(4550)).toBe("45.50");
    expect(minorToInput(7)).toBe("0.07");
    expect(parseToMinor(minorToInput(123456))).toBe(123456);
  });
});
