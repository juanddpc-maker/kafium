import { describe, expect, it } from "vitest";

import { STATES, formatAddress, formatPhone } from "./branch-address";

describe("branch address", () => {
  it("joins the parts that are there", () => {
    expect(
      formatAddress({
        street: "Av. Revolución 1234",
        neighborhood: "Zona Centro",
        postal_code: "22000",
        city: "Tijuana",
        state: "Baja California",
      }),
    ).toBe("Av. Revolución 1234, Zona Centro, 22000 Tijuana, Baja California");
    expect(formatAddress({ city: "Rosarito" })).toBe("Rosarito");
    expect(formatAddress(undefined)).toBe("");
  });

  it("has the 32 states with a time zone each", () => {
    expect(Object.keys(STATES)).toHaveLength(32);
    expect(STATES["Baja California"]).toBe("America/Tijuana");
    expect(STATES["Sonora"]).toBe("America/Hermosillo");
  });

  it("spaces a 10-digit phone", () => {
    expect(formatPhone("6641234567")).toBe("664 123 4567");
    expect(formatPhone(null)).toBe("");
  });
});
