import { describe, expect, it } from "vitest";
import {
  ApiValidationError,
  AtomicUsdcSchema,
  CANONICAL_CHAIN_ID,
  CANONICAL_PAY_TO,
  OtelSummaryResponseSchema,
  RailKindSchema,
  SessionChannelDetailResponseSchema,
  parseWithSchema,
} from "./api";

const validOtelPayload = {
  window: "24h",
  generated_at: "2026-12-19T18:00:00Z",
  kpis: {
    total_revenue_atomic: 15_760_000,
    eip3009_revenue_atomic: "10760000",
    session_revenue_atomic: 5_000_000,
    total_calls: 1576,
    eip3009_calls: 1076,
    session_calls: 500,
    request_success_rate: 0.994,
    reservation_release_rate: 1.0,
    active_session_channels: 12,
    p95_verification_latency_ms: 142,
  },
  invariants: {
    pay_to_address: CANONICAL_PAY_TO,
    pay_to_matches: true,
    replay_store_status: "healthy",
    chain_id: CANONICAL_CHAIN_ID,
    checked_at: "2026-12-19T18:00:00Z",
  },
  endpoints: [
    {
      id: "city-mn",
      route: "/us/mn/property-check",
      kind: "http",
      rail_mix: { eip3009_calls: 80, session_calls: 20 },
      calls: 100,
      revenue_atomic: 1_000_000,
      p50_ms: 120,
      p95_ms: 340,
      p99_ms: 610,
      error_rate: 0.01,
      schema_valid_rate: 0.999,
      last_seen: "2026-12-19T17:59:00Z",
    },
  ],
  timeseries: [
    {
      bucket_start: "2026-12-19T17:00:00Z",
      label: "17:00",
      eip3009_calls: 40,
      session_calls: 20,
      eip3009_revenue_atomic: 400_000,
      session_revenue_atomic: 200_000,
    },
  ],
  errors: [
    { category: "payment_invalid", count: 3 },
    { category: "replay_detected", count: 1 },
  ],
};

describe("Zod runtime schemas & drift detection", () => {
  it("parses valid OtelSummaryResponse and normalizes atomic integers to decimal strings", () => {
    const parsed = parseWithSchema(
      OtelSummaryResponseSchema,
      validOtelPayload,
      "/telemetry/summary?window=24h",
    );
    expect(parsed.kpis.total_revenue_atomic).toBe("15760000");
    expect(parsed.kpis.eip3009_revenue_atomic).toBe("10760000");
    expect(parsed.invariants.chain_id).toBe("eip155:8453");
  });

  it("normalizes backend rail aliases to canonical rail names", () => {
    expect(RailKindSchema.parse("eip3009_per_request")).toBe("x402-eip3009");
    expect(RailKindSchema.parse("session_channel")).toBe("x402-session");
    expect(RailKindSchema.parse("x402-eip3009")).toBe("x402-eip3009");
    expect(() => RailKindSchema.parse("stripe")).toThrow();
  });

  it("rejects floats, negative numbers, and non-numeric strings in AtomicUsdcSchema", () => {
    expect(AtomicUsdcSchema.parse(0)).toBe("0");
    expect(AtomicUsdcSchema.parse(1)).toBe("1");
    expect(AtomicUsdcSchema.parse(10_000)).toBe("10000");
    expect(AtomicUsdcSchema.parse("1000000000")).toBe("1000000000");
    expect(() => AtomicUsdcSchema.parse(10.5)).toThrow();
    expect(() => AtomicUsdcSchema.parse(-1)).toThrow();
    expect(() => AtomicUsdcSchema.parse("10.00")).toThrow();
    expect(() => AtomicUsdcSchema.parse(Number.NaN)).toThrow();
  });

  it("fails explicitly with ApiValidationError(SCHEMA_DRIFT) when backend schema drifts", () => {
    const drifted = {
      ...validOtelPayload,
      kpis: {
        ...validOtelPayload.kpis,
        total_revenue_atomic: "15.76", // float string instead of integer micro-USDC
        request_success_rate: 1.5, // out-of-range > 1
      },
      invariants: {
        ...validOtelPayload.invariants,
        pay_to_address: "not-an-evm-address",
      },
    };

    try {
      parseWithSchema(OtelSummaryResponseSchema, drifted, "/telemetry/summary?window=24h");
      expect.unreachable("Should throw ApiValidationError on schema drift");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiValidationError);
      const apiErr = err as ApiValidationError;
      expect(apiErr.failure.kind).toBe("schema_drift");
      expect(apiErr.failure.statusLabel).toBe("SCHEMA_DRIFT");
      expect(apiErr.failure.endpoint).toBe("/telemetry/summary?window=24h");
      expect(apiErr.failure.issues?.length).toBeGreaterThanOrEqual(3);
      expect(apiErr.failure.timestamp).toMatch(/^\d{4}-\d{2}-\d{2}T/);
    }
  });

  it("strips sensitive bearer tokens and raw signatures from session detail payloads", () => {
    const unsafeBackendPayload = {
      channel: {
        channel_id: "ch_01abc",
        payer: "0x1111222233334444555566667777888899990000",
        status: "active",
        network: "eip155:8453",
        deposit_atomic: 1_000_000,
        spent_atomic: 200_000,
        reserved_atomic: 50_000,
        expires_at: "2026-12-20T18:00:00Z",
        scopes: ["city.check"],
        bearer_token: "SECRET_BEARER_TOKEN_NEVER_RENDER",
        raw_signature: "0xdeadbeefrawsignature",
      },
      receipts: [
        {
          receipt_id: "rcpt_001",
          sequence: 1,
          endpoint: "/us/mn/property-check",
          amount_atomic: 10_000,
          status: "settled",
          created_at: "2026-12-19T17:55:00Z",
          raw_signature: "0xsecretreceiptsig",
          bearer_token: "SECRET_RECEIPT_TOKEN",
        },
      ],
    };

    const parsed = parseWithSchema(
      SessionChannelDetailResponseSchema,
      unsafeBackendPayload,
      "/sessions/ch_01abc",
    );
    const serialized = JSON.stringify(parsed);
    expect(serialized).not.toContain("SECRET_BEARER_TOKEN");
    expect(serialized).not.toContain("0xdeadbeefrawsignature");
    expect(serialized).not.toContain("0xsecretreceiptsig");
    expect(serialized).not.toContain("SECRET_RECEIPT_TOKEN");
    expect(parsed.receipts[0].receipt_id).toBe("rcpt_001");
    expect(parsed.receipts[0].sequence).toBe(1);
  });
});
