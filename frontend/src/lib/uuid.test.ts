import { afterEach, describe, expect, it } from "vitest";

import { newUuid } from "./uuid";

const V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const original = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(crypto), "randomUUID");

describe("newUuid", () => {
  afterEach(() => {
    delete (crypto as { randomUUID?: unknown }).randomUUID;
    if (original) Object.defineProperty(Object.getPrototypeOf(crypto), "randomUUID", original);
  });

  it("returns a v4 uuid", () => {
    expect(newUuid()).toMatch(V4);
  });

  it("works without crypto.randomUUID (plain http on the LAN)", () => {
    Object.defineProperty(crypto, "randomUUID", { value: undefined, configurable: true });
    const ids = new Set(Array.from({ length: 50 }, () => newUuid()));
    expect(ids.size).toBe(50);
    for (const id of ids) expect(id).toMatch(V4);
  });
});
