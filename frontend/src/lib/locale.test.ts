import { describe, expect, it } from "vitest";

import { DEFAULT_LOCALE, resolveLocale } from "./locale";

describe("resolveLocale", () => {
  it("defaults to es-MX", () => {
    expect(DEFAULT_LOCALE).toBe("es-MX");
    expect(resolveLocale(undefined)).toBe("es-MX");
    expect(resolveLocale("fr-FR")).toBe("es-MX");
  });
  it("honours a supported cookie value", () => {
    expect(resolveLocale("en-US")).toBe("en-US");
  });
});
