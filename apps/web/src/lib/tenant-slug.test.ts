import { describe, expect, it } from "vitest";

import { isValidTenantSlug, slugFromHost } from "./tenant-slug";

describe("isValidTenantSlug", () => {
  it.each(["casacafe", "cafe-origen", "abc", "a1b"])("accepts %s", (s) => {
    expect(isValidTenantSlug(s)).toBe(true);
  });
  it.each(["", "ab", "-abc", "abc-", "Casa", "casa_cafe", "../x", "a".repeat(41)])(
    "rejects %s",
    (s) => expect(isValidTenantSlug(s)).toBe(false),
  );
});

describe("slugFromHost", () => {
  it("is disabled without a root domain (local paths)", () => {
    expect(slugFromHost("localhost:3000", undefined)).toBeNull();
  });
  it("maps tenant and control subdomains", () => {
    expect(slugFromHost("casacafe.kafium.com", "kafium.com")).toBe("casacafe");
    expect(slugFromHost("CONTROL.kafium.com:443", "kafium.com")).toBe("control");
  });
  it("ignores foreign and nested hosts", () => {
    expect(slugFromHost("casacafe.evil.com", "kafium.com")).toBeNull();
    expect(slugFromHost("a.b.kafium.com", "kafium.com")).toBeNull();
    expect(slugFromHost("kafium.com", "kafium.com")).toBeNull();
  });
});
