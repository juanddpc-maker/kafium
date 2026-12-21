import { contrastRatio, palette, tenantCssVariables } from "@kafium/branding";
import { describe, expect, it } from "vitest";

import esMX from "../messages/es-MX.json";
import enUS from "../messages/en-US.json";

describe("tenantCssVariables", () => {
  it("keeps valid hex colours and picks a readable foreground", () => {
    const vars = tenantCssVariables({ primary: "#29221D", accent: "#C69C6D" });
    expect(vars["--tenant-primary"]).toBe("#29221D");
    expect(vars["--tenant-primary-foreground"]).toBe(palette.cream);
    expect(vars["--tenant-accent-foreground"]).toBe(palette.charcoal);
  });
  it("drops anything that is not #RRGGBB (no CSS injection)", () => {
    const vars = tenantCssVariables({
      primary: "red; background: url(https://evil)",
      accent: "#FFF",
      background: "var(--x)",
    });
    expect(vars).toEqual({});
  });
});

describe("brand palette", () => {
  it("espresso on cream meets WCAG AA for text", () => {
    expect(contrastRatio(palette.espresso, palette.cream)).toBeGreaterThan(4.5);
  });
});

describe("messages", () => {
  const keys = (o: object, p = ""): string[] =>
    Object.entries(o).flatMap(([k, v]) =>
      typeof v === "object" && v ? keys(v, `${p}${k}.`) : [`${p}${k}`],
    );
  it("en-US has exactly the same keys as es-MX", () => {
    expect(keys(enUS).sort()).toEqual(keys(esMX).sort());
  });
});
