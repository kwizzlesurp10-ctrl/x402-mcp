/**
 * @vitest-environment jsdom
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiValidationError,
  CANONICAL_CHAIN_ID,
  CANONICAL_PAY_TO,
  type OtelSummaryResponse,
  type SessionChannel,
  type SessionChannelDetailResponse,
} from "../schemas/api";
import { DegradedStateBanner } from "./DegradedStateBanner";
import { EndpointPerformanceTable, evaluateEndpointSlo } from "./EndpointPerformanceTable";
import { ErrorCategoryBreakdown } from "./ErrorCategoryBreakdown";
import { ExecutiveKpiStrip } from "./ExecutiveKpiStrip";
import { RevenueRailSplitChart } from "./RevenueRailSplitChart";
import {
  SessionChannelsInspector,
  formatExpirationCountdown,
  truncateAddress,
} from "./SessionChannelsInspector";

const sampleSummary: OtelSummaryResponse = {
  window: "24h",
  generated_at: "2026-12-19T18:00:00Z",
  kpis: {
    total_revenue_atomic: "15760000",
    eip3009_revenue_atomic: "10760000",
    session_revenue_atomic: "5000000",
    total_calls: 1576,
    eip3009_calls: 1076,
    session_calls: 500,
    request_success_rate: 0.992,
    reservation_release_rate: 1.0,
    active_session_channels: 7,
    p95_verification_latency_ms: 145,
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
      id: "ep-ok",
      route: "/us/mn/property-check",
      kind: "http",
      rail_mix: { eip3009_calls: 75, session_calls: 25 },
      calls: 100,
      revenue_atomic: "1000000",
      p50_ms: 110,
      p95_ms: 350,
      p99_ms: 520,
      error_rate: 0.005,
      schema_valid_rate: 0.999,
      last_seen: "2026-12-19T17:58:00Z",
    },
    {
      id: "ep-slo-breach",
      route: "mcp:city.check",
      kind: "mcp",
      rail_mix: { eip3009_calls: 10, session_calls: 90 },
      calls: 100,
      revenue_atomic: "2500000",
      p50_ms: 800,
      p95_ms: 2450, // > 2000ms SLO breach
      p99_ms: 3200,
      error_rate: 0.035, // > 2% SLO breach
      schema_valid_rate: 0.975, // < 99% SLO breach
      last_seen: "2026-12-19T17:59:00Z",
    },
  ],
  timeseries: [
    {
      bucket_start: "2026-12-19T16:00:00Z",
      label: "16:00",
      eip3009_calls: 50,
      session_calls: 30,
      eip3009_revenue_atomic: "500000",
      session_revenue_atomic: "300000",
    },
    {
      bucket_start: "2026-12-19T17:00:00Z",
      label: "17:00",
      eip3009_calls: 60,
      session_calls: 45,
      eip3009_revenue_atomic: "600000",
      session_revenue_atomic: "450000",
    },
  ],
  errors: [
    { category: "payment_invalid", count: 8 },
    { category: "replay_detected", count: 2 },
    { category: "upstream_timeout", count: 5 },
  ],
};

const sampleChannel: SessionChannel = {
  channel_id: "ch_live_987",
  payer: "0x1234567890abcdef1234567890abcdef12345678",
  status: "active",
  network: "eip155:8453",
  deposit_atomic: "10000000",
  spent_atomic: "3500000",
  reserved_atomic: "500000",
  remaining_atomic: "6000000",
  expires_at: "2026-12-20T18:00:00Z",
  scopes: ["city.check", "/us/mn/property-check"],
};

describe("Dual-Rail & OpenTelemetry Dashboard Components", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("renders DegradedStateBanner with exact HTTP status, timestamp, and Retry action", () => {
    const onRetry = vi.fn();
    render(
      <DegradedStateBanner
        failures={[
          {
            endpoint: "/telemetry/summary?window=24h",
            kind: "http",
            httpStatus: 503,
            statusLabel: "HTTP 503 Service Unavailable",
            message: "Upstream telemetry exporter unreachable",
            timestamp: "2026-12-19T18:05:00.000Z",
          },
          {
            endpoint: "/sessions",
            kind: "http",
            httpStatus: 401,
            statusLabel: "HTTP 401 Unauthorized",
            message: "Operator token required",
            timestamp: "2026-12-19T18:05:01.000Z",
          },
        ]}
        onRetry={onRetry}
      />,
    );

    expect(screen.getByRole("alert")).toBeDefined();
    expect(screen.getByText("HTTP 503 Service Unavailable")).toBeDefined();
    expect(screen.getByText("HTTP 401 Unauthorized")).toBeDefined();
    expect(screen.getByText("2026-12-19T18:05:01.000Z")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("renders ExecutiveKpiStrip with dual-rail revenue split, window toggle, and verified invariant pill", () => {
    const onWindowChange = vi.fn();
    render(
      <ExecutiveKpiStrip
        window="24h"
        onWindowChange={onWindowChange}
        summary={sampleSummary}
      />,
    );

    expect(screen.getByTestId("kpi-total-revenue").textContent).toBe("$15.76 USDC");
    expect(screen.getByText("$10.76")).toBeDefined();
    expect(screen.getByText("$5.00")).toBeDefined();
    expect(screen.getByTestId("kpi-success-rate").textContent).toBe("99.20%");
    expect(screen.getByTestId("kpi-release-rate").textContent).toBe("100.00%");
    expect(screen.getByTestId("kpi-active-sessions").textContent).toBe("7");
    expect(screen.getByTestId("kpi-p95-latency").textContent).toBe("145 ms");
    expect(screen.getByTestId("invariant-health-pill").textContent).toContain("INVARIANTS: VERIFIED");

    fireEvent.click(screen.getByRole("button", { name: "7d" }));
    expect(onWindowChange).toHaveBeenCalledWith("7d");
  });

  it("flags invariant drift when payTo, replay store, or chain ID fails", () => {
    render(
      <ExecutiveKpiStrip
        window="24h"
        onWindowChange={vi.fn()}
        summary={{
          ...sampleSummary,
          invariants: {
            ...sampleSummary.invariants,
            pay_to_matches: false,
            replay_store_status: "memory",
            chain_id: "eip155:84532",
          },
        }}
      />,
    );

    expect(screen.getByTestId("invariant-health-pill").textContent).toContain("INVARIANTS: DRIFT DETECTED");
    expect(screen.getByText(/MISMATCH/)).toBeDefined();
    expect(screen.getByText(/NON-CANONICAL/)).toBeDefined();
  });

  it("highlights SLO breaches and supports filtering/sorting in EndpointPerformanceTable", () => {
    const evalOk = evaluateEndpointSlo(sampleSummary.endpoints[0]);
    const evalBad = evaluateEndpointSlo(sampleSummary.endpoints[1]);
    expect(evalOk.breached).toBe(false);
    expect(evalBad.breached).toBe(true);
    expect(evalBad.reasons).toHaveLength(3);

    const { container } = render(
      <EndpointPerformanceTable endpoints={sampleSummary.endpoints} />,
    );

    expect(screen.getByText("SLO BREACH")).toBeDefined();
    expect(container.querySelectorAll('tr[data-slo-breach="true"]')).toHaveLength(1);

    fireEvent.click(screen.getByLabelText(/SLO breaches only/i));
    expect(screen.queryByText("/us/mn/property-check")).toBeNull();
    expect(screen.getByText("mcp:city.check")).toBeDefined();
  });

  it("renders SessionChannelsInspector and opens safe read-only detail drawer with receipts", async () => {
    expect(truncateAddress(sampleChannel.payer)).toBe("0x1234…5678");
    expect(formatExpirationCountdown("2020-01-01T00:00:00Z", Date.parse("2026-12-19T18:00:00Z"))).toBe("Expired");

    const onLoadDetail = vi.fn(async (): Promise<SessionChannelDetailResponse> => ({
      channel: sampleChannel,
      receipts: [
        {
          receipt_id: "rcpt_seq_42",
          sequence: 42,
          endpoint: "/us/mn/property-check",
          amount_atomic: "10000",
          status: "settled",
          created_at: "2026-12-19T17:50:00Z",
        },
      ],
    }));

    render(
      <SessionChannelsInspector channels={[sampleChannel]} onLoadDetail={onLoadDetail} />,
    );

    expect(screen.getByText("0x1234…5678")).toBeDefined();
    expect(screen.getByText("city.check")).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Inspect" }));

    await waitFor(() => {
      expect(screen.getByText("rcpt_seq_42")).toBeDefined();
    });
    expect(screen.getByText("#42")).toBeDefined();
    expect(screen.getByText(/bearer tokens and raw cryptographic signatures are stripped/i)).toBeDefined();
  });

  it("renders degraded banner inside SessionChannelsInspector drawer on 401 failure", async () => {
    const onLoadDetail = vi.fn(async () => {
      throw new ApiValidationError({
        endpoint: "/sessions/ch_live_987",
        kind: "http",
        httpStatus: 401,
        statusLabel: "HTTP 401 Unauthorized",
        message: "Missing operator auth",
        timestamp: "2026-12-19T18:10:00Z",
      });
    });

    render(
      <SessionChannelsInspector channels={[sampleChannel]} onLoadDetail={onLoadDetail} />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Inspect" }));
    await waitFor(() => {
      expect(screen.getByText("HTTP 401 Unauthorized")).toBeDefined();
    });
  });

  it("renders RevenueRailSplitChart and switches between Revenue and Calls modes", () => {
    render(
      <RevenueRailSplitChart points={sampleSummary.timeseries} window="24h" />,
    );

    expect(screen.getByText("$1.10")).toBeDefined();
    expect(screen.getByText("$0.75")).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Calls" }));
    expect(screen.getByText("110 calls")).toBeDefined();
    expect(screen.getByText("75 calls")).toBeDefined();
  });

  it("renders all 6 error categories with filtered log and runbook links", () => {
    render(<ErrorCategoryBreakdown errors={sampleSummary.errors} window="7d" />);

    for (const cat of [
      "payment_invalid",
      "replay_detected",
      "scope_denied",
      "upstream_timeout",
      "schema_mismatch",
      "internal_error",
    ]) {
      expect(screen.getByText(cat)).toBeDefined();
    }

    const logLinks = screen.getAllByRole("link", { name: "Logs" });
    expect(logLinks).toHaveLength(6);
    expect(logLinks[0].getAttribute("href")).toContain("window=7d");
  });
});
