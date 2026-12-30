import {
  CANONICAL_CHAIN_ID,
  CANONICAL_PAY_TO,
  type OtelSummaryResponse,
  type TimeWindow,
} from "../schemas/api";
import { atomicRatio, formatUsdcAtomic, formatUsdcAtomicExact } from "../utils/usdc";

export interface ExecutiveKpiStripProps {
  window: TimeWindow;
  onWindowChange: (window: TimeWindow) => void;
  summary: OtelSummaryResponse | null;
  loading?: boolean;
}

const WINDOWS: TimeWindow[] = ["24h", "7d", "30d"];

function formatPct(ratio: number | null | undefined): string {
  if (ratio == null || !Number.isFinite(ratio)) return "—";
  return `${(ratio * 100).toFixed(2)}%`;
}

function formatMs(ms: number | null | undefined): string {
  if (ms == null || !Number.isFinite(ms)) return "—";
  return `${Math.round(ms).toLocaleString()} ms`;
}

export function ExecutiveKpiStrip({
  window: activeWindow,
  onWindowChange,
  summary,
  loading = false,
}: ExecutiveKpiStripProps) {
  const kpis = summary?.kpis ?? null;
  const inv = summary?.invariants ?? null;

  const payToVerified = inv
    ? inv.pay_to_matches && inv.pay_to_address.toLowerCase() === CANONICAL_PAY_TO.toLowerCase()
    : null;
  const replayHealthy = inv ? inv.replay_store_status === "healthy" : null;
  const chainVerified = inv ? inv.chain_id === CANONICAL_CHAIN_ID : null;
  const allInvariantsOk = Boolean(payToVerified && replayHealthy && chainVerified);

  const eip3009RevShare = kpis
    ? atomicRatio(kpis.eip3009_revenue_atomic, kpis.total_revenue_atomic)
    : 0;
  const sessionRevShare = kpis
    ? atomicRatio(kpis.session_revenue_atomic, kpis.total_revenue_atomic)
    : 0;

  return (
    <section
      id="panel-executive-kpis"
      className="panel"
      aria-label="Executive KPI strip"
      style={{ gridColumn: "span 12", display: "flex", flexDirection: "column", gap: 16 }}
    >
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 12,
        }}
      >
        <div>
          <h2 style={{ margin: 0, fontSize: 18, color: "var(--text)" }}>
            Dual-Rail Gateway Telemetry &amp; Unit Economics
          </h2>
          <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
            {summary
              ? `Live OpenTelemetry snapshot (${summary.window}) · generated ${summary.generated_at}`
              : loading
                ? "Fetching live OpenTelemetry summary…"
                : "Telemetry summary unavailable — zero mock fallback"}
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          {/* Invariant Health Pill */}
          <div
            data-testid="invariant-health-pill"
            role="status"
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              padding: "6px 12px",
              borderRadius: 999,
              fontSize: 11,
              fontWeight: 600,
              border: `1px solid ${
                inv == null
                  ? "var(--border)"
                  : allInvariantsOk
                    ? "var(--green)"
                    : "var(--red)"
              }`,
              background:
                inv == null
                  ? "var(--surface-inset)"
                  : allInvariantsOk
                    ? "hsla(var(--hsl-green) / 0.14)"
                    : "hsla(var(--hsl-red) / 0.14)",
              color:
                inv == null ? "var(--text-muted)" : allInvariantsOk ? "var(--green)" : "var(--red)",
            }}
          >
            <span
              className={`dot ${
                inv == null ? "dot-amber" : allInvariantsOk ? "dot-green" : "dot-red"
              }`}
              aria-hidden="true"
            />
            <span className="mono">
              {inv == null
                ? "INVARIANTS: UNKNOWN"
                : allInvariantsOk
                  ? "INVARIANTS: VERIFIED"
                  : "INVARIANTS: DRIFT DETECTED"}
            </span>
          </div>

          {/* 24h / 7d / 30d Window Selector */}
          <div
            role="group"
            aria-label="Telemetry time window"
            style={{
              display: "inline-flex",
              borderRadius: 8,
              border: "1px solid var(--border)",
              background: "var(--surface-inset)",
              padding: 2,
              gap: 2,
            }}
          >
            {WINDOWS.map((w) => {
              const selected = activeWindow === w;
              return (
                <button
                  key={w}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => onWindowChange(w)}
                  className="mono"
                  style={{
                    padding: "5px 12px",
                    borderRadius: 6,
                    border: "none",
                    fontSize: 12,
                    fontWeight: selected ? 700 : 500,
                    cursor: "pointer",
                    background: selected ? "var(--neon-cyan)" : "transparent",
                    color: selected ? "#000" : "var(--text-muted)",
                  }}
                >
                  {w}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Live Invariant Verification Details Bar */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          gap: 10,
          padding: "8px 12px",
          borderRadius: 8,
          background: "var(--surface-inset)",
          border: "1px solid var(--border)",
          fontSize: 11,
        }}
        className="mono"
      >
        <span>
          payTo:{" "}
          <strong
            style={{
              color:
                payToVerified == null
                  ? "var(--text-muted)"
                  : payToVerified
                    ? "var(--green)"
                    : "var(--red)",
            }}
          >
            {inv
              ? `${inv.pay_to_address.slice(0, 6)}…${inv.pay_to_address.slice(-4)} (${
                  payToVerified ? "MATCH" : "MISMATCH"
                })`
              : "—"}
          </strong>
        </span>
        <span style={{ color: "var(--border)" }}>|</span>
        <span>
          replay-store:{" "}
          <strong
            style={{
              color:
                replayHealthy == null
                  ? "var(--text-muted)"
                  : replayHealthy
                    ? "var(--green)"
                    : inv?.replay_store_status === "memory"
                      ? "var(--amber)"
                      : "var(--red)",
            }}
          >
            {inv ? inv.replay_store_status.toUpperCase() : "—"}
          </strong>
        </span>
        <span style={{ color: "var(--border)" }}>|</span>
        <span>
          chain:{" "}
          <strong
            style={{
              color:
                chainVerified == null
                  ? "var(--text-muted)"
                  : chainVerified
                    ? "var(--green)"
                    : "var(--red)",
            }}
          >
            {inv ? `${inv.chain_id} (${chainVerified ? "BASE MAINNET" : "NON-CANONICAL"})` : "—"}
          </strong>
        </span>
      </div>

      {/* KPI Cards */}
      <div className="mc-kpi-grid">
        {/* Total Revenue + Rail Split */}
        <div className="mc-kpi-card" style={{ gridColumn: "span 2" }}>
          <div style={{ fontSize: 11, color: "var(--text-muted)", textTransform: "uppercase" }}>
            Total Revenue ({activeWindow})
          </div>
          <div
            className="mono"
            data-testid="kpi-total-revenue"
            title={kpis ? formatUsdcAtomicExact(kpis.total_revenue_atomic) : undefined}
            style={{ fontSize: 28, fontWeight: 700, color: "var(--green)" }}
          >
            {kpis ? formatUsdcAtomic(kpis.total_revenue_atomic, { withSuffix: true }) : "—"}
          </div>
          <div
            style={{
              display: "flex",
              height: 6,
              borderRadius: 3,
              overflow: "hidden",
              background: "var(--border)",
            }}
            aria-label="Revenue rail split bar"
          >
            <div
              style={{
                width: `${(eip3009RevShare * 100).toFixed(1)}%`,
                background: "var(--rail-eip3009)",
              }}
            />
            <div
              style={{
                width: `${(sessionRevShare * 100).toFixed(1)}%`,
                background: "var(--rail-session)",
              }}
            />
          </div>
          <div
            className="mono"
            style={{
              display: "flex",
              justifyContent: "space-between",
              gap: 8,
              flexWrap: "wrap",
              fontSize: 11,
              color: "var(--text-muted)",
            }}
          >
            <span>
              <span style={{ color: "var(--rail-eip3009)", fontWeight: 700 }}>●</span>{" "}
              x402-eip3009:{" "}
              <strong style={{ color: "var(--text)" }}>
                {kpis ? formatUsdcAtomic(kpis.eip3009_revenue_atomic) : "—"}
              </strong>{" "}
              {kpis ? `(${kpis.eip3009_calls.toLocaleString()} calls)` : ""}
            </span>
            <span>
              <span style={{ color: "var(--rail-session)", fontWeight: 700 }}>●</span>{" "}
              x402-session:{" "}
              <strong style={{ color: "var(--text)" }}>
                {kpis ? formatUsdcAtomic(kpis.session_revenue_atomic) : "—"}
              </strong>{" "}
              {kpis ? `(${kpis.session_calls.toLocaleString()} calls)` : ""}
            </span>
          </div>
        </div>

        {/* Request Success Rate */}
        <div className="mc-kpi-card">
          <div style={{ fontSize: 11, color: "var(--text-muted)", textTransform: "uppercase" }}>
            Request Success Rate
          </div>
          <div
            className="mono"
            data-testid="kpi-success-rate"
            style={{
              fontSize: 24,
              fontWeight: 700,
              color:
                kpis == null
                  ? "var(--text-muted)"
                  : kpis.request_success_rate >= 0.98
                    ? "var(--green)"
                    : kpis.request_success_rate >= 0.95
                      ? "var(--amber)"
                      : "var(--red)",
            }}
          >
            {formatPct(kpis?.request_success_rate)}
          </div>
          <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
            {kpis ? `${kpis.total_calls.toLocaleString()} total calls` : "SLO target ≥ 98.00%"}
          </div>
        </div>

        {/* Reservation Release Rate */}
        <div className="mc-kpi-card">
          <div style={{ fontSize: 11, color: "var(--text-muted)", textTransform: "uppercase" }}>
            Reservation Release Rate
          </div>
          <div
            className="mono"
            data-testid="kpi-release-rate"
            style={{
              fontSize: 24,
              fontWeight: 700,
              color:
                kpis == null
                  ? "var(--text-muted)"
                  : kpis.reservation_release_rate >= 0.99
                    ? "var(--green)"
                    : "var(--amber)",
            }}
          >
            {formatPct(kpis?.reservation_release_rate)}
          </div>
          <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
            Failed calls automatically released (not charged)
          </div>
        </div>

        {/* Active Session Channels */}
        <div className="mc-kpi-card">
          <div style={{ fontSize: 11, color: "var(--text-muted)", textTransform: "uppercase" }}>
            Active Session Channels
          </div>
          <div
            className="mono"
            data-testid="kpi-active-sessions"
            style={{ fontSize: 24, fontWeight: 700, color: "var(--neon-cyan)" }}
          >
            {kpis ? kpis.active_session_channels.toLocaleString() : "—"}
          </div>
          <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
            Prepaid x402-session channels open
          </div>
        </div>

        {/* P95 Verification Latency */}
        <div className="mc-kpi-card">
          <div style={{ fontSize: 11, color: "var(--text-muted)", textTransform: "uppercase" }}>
            P95 Verification Latency
          </div>
          <div
            className="mono"
            data-testid="kpi-p95-latency"
            style={{
              fontSize: 24,
              fontWeight: 700,
              color:
                kpis == null
                  ? "var(--text-muted)"
                  : kpis.p95_verification_latency_ms > 2000
                    ? "var(--red)"
                    : kpis.p95_verification_latency_ms > 500
                      ? "var(--amber)"
                      : "var(--green)",
            }}
          >
            {formatMs(kpis?.p95_verification_latency_ms)}
          </div>
          <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
            Cryptographic &amp; replay check SLO ≤ 2,000 ms
          </div>
        </div>
      </div>
    </section>
  );
}
