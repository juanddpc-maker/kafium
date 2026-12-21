import { describe, expect, it } from "vitest";

import { readCookie, safeNext } from "./session";

describe("readCookie", () => {
  it("finds a cookie among others", () => {
    expect(readCookie("kf_csrf", "a=1; kf_csrf=abc%3D; b=2")).toBe("abc=");
  });
  it("returns null when absent", () => {
    expect(readCookie("kf_csrf", "a=1")).toBeNull();
  });
});

describe("safeNext", () => {
  const area = "/t/casacafe";
  it("keeps a path inside the same cafeteria", () => {
    expect(safeNext("/t/casacafe/pos", area, "/t/casacafe/admin")).toBe("/t/casacafe/pos");
  });
  it.each([
    "https://evil.example/t/casacafe/pos",
    "//evil.example",
    "/t/cafeorigen/admin",
    "/t/casacafe-evil/admin",
    "/t/casacafe/\\evil",
    "",
    null,
  ])("rejects %s", (next) => {
    expect(safeNext(next, area, "/t/casacafe/admin")).toBe("/t/casacafe/admin");
  });
});
