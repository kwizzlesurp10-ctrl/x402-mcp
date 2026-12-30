import { describe, expect, it } from "vitest";
import {
  atomicRatio,
  extractAtomicFrom402,
  formatUsdcAtomic,
  formatUsdcAtomicExact,
  parseUsdcToAtomic,
  sumAtomic,
  toAtomicBigInt,
} from "./usdc";

describe("formatUsdcAtomic", () => {
  it("formats required micro-USDC boundary values accurately (0, 1, 10000, 1000000000)", () => {
    expect(formatUsdcAtomic(0)).toBe("$0.00");
    expect(formatUsdcAtomic(1)).toBe("$0.000001");
    expect(formatUsdcAtomic(10_000)).toBe("$0.01");
    expect(formatUsdcAtomic(1_000_000)).toBe("$1.00");
    expect(formatUsdcAtomic(1_000_000_000)).toBe("$1,000.00");
  });

  it("formats exact 6-decimal representations without float loss", () => {
    expect(formatUsdcAtomicExact(0)).toBe("$0.000000");
    expect(formatUsdcAtomicExact(1)).toBe("$0.000001");
    expect(formatUsdcAtomicExact(10_000)).toBe("$0.010000");
    expect(formatUsdcAtomicExact(1_000_000_000)).toBe("$1,000.000000");
    expect(formatUsdcAtomicExact("9007199254740993000001")).toBe("$9,007,199,254,740,993.000001");
  });

  it("supports string and bigint inputs, signs, and suffixes", () => {
    expect(formatUsdcAtomic("10000", { withSuffix: true })).toBe("$0.01 USDC");
    expect(formatUsdcAtomic(1_000_000_000n, { showPlusSign: true })).toBe("+$1,000.00");
    expect(formatUsdcAtomic(-15_760_000)).toBe("-$15.76");
  });

  it("handles null, undefined, NaN, floats, and invalid strings safely", () => {
    expect(formatUsdcAtomic(null)).toBe("—");
    expect(formatUsdcAtomic(undefined)).toBe("—");
    expect(formatUsdcAtomic(Number.NaN)).toBe("—");
    expect(formatUsdcAtomic(12.34)).toBe("—");
    expect(formatUsdcAtomic("not-a-number")).toBe("—");
    expect(toAtomicBigInt("10000")).toBe(10_000n);
  });

  it("computes BigInt sums and ratios cleanly", () => {
    expect(sumAtomic([0, 1, "10000", 1_000_000_000n])).toBe(1_000_010_001n);
    expect(atomicRatio(250_000, 1_000_000)).toBe(0.25);
    expect(atomicRatio(10_000, 0)).toBe(0);
  });
});

describe("parseUsdcToAtomic", () => {
  it("parses human amounts", () => {
    expect(parseUsdcToAtomic("$0.01")).toBe(10_000);
    expect(parseUsdcToAtomic("1.5")).toBe(1_500_000);
  });
});

describe("extractAtomicFrom402", () => {
  it("reads maxAmountRequired string", () => {
    expect(extractAtomicFrom402({ maxAmountRequired: "10000" })).toBe(10_000);
  });
});
