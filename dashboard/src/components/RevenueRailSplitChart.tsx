import { useMemo, useState } from "react";
import type { RevenueTimeseriesPoint, TimeWindow } from "../schemas/api";
import { formatUsdcAtomic, sumAtomic, toAtomicBigInt } from "../utils/usdc";

export interface RevenueRailSplitChartProps {
  points: RevenueTimeseriesPoint[] | null;
  window: TimeWindow;
  loading?: boolean;
}

type ChartMetric = "revenue" | "calls";

export function RevenueRailSplitChart({
  points,
  window: activeWindow,
  loading = false,
}: RevenueRailSplitChartProps) {
  const [metric, setMetric] = useState<ChartMetric>("revenue");
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const totals = useMemo(() => {
    if (!points) {
      return {
        eip3009Rev: 0n,
        sessionRev: 0n,
        eip3009Calls: 0,
        sessionCalls: 0,
      };
    }
    return {
      eip3009Rev: sumAtomic(points.map((p) => p.eip3009_revenue_atomic)),
      sessionRev: sumAtomic(points.map((p) => p.session_revenue_atomic)),
      eip3009Calls: points.reduce((sum, p) => sum + p.eip3009_calls, 0),
      sessionCalls: points.reduce((sum, p) => sum + p.session_calls, 0),
    };
  }, [points]);

  const seriesValues = useMemo(() => {
    if (!points) return [];
    return points.map((p) => {
      if (metric === "calls") {
        return {
          eip: p.eip3009_calls,
          session: p.session_calls,
          total: p.eip3009_calls + p.session_calls,
        };
      }
      const eip = Number(toAtomicBigInt(p.eip3009_revenue_atomic) ?? 0n);
      const session = Number(toAtomicBigInt(p.session_revenue_atomic) ?? 0n);
      return {
        eip,
        session,
        total: eip + session,
      };
    });
  }, [points, metric]);

  const maxTotal = useMemo(
    () => Math.max(1, ...seriesValues.map((v) => v.total)),
    [seriesValues],
  );

  const activePoint =
    points && hoveredIdx != null && points[hoveredIdx] ? points[hoveredIdx] : null;

  const chartHeight = 190;
  const chartWidth = Math.max(420, (points?.length ?? 1) * 44);
  const padX = 20;
  const padTop = 16;
  const padBottom = 34;
  const plotHeight = chartHeight - padTop - padBottom;

  return (
    <section
      id="panel-revenue-rail-split"
      className="panel"
      aria-label="Revenue and rail split visualization"
      style={{ gridColumn: "span 7", display: "flex", flexDirection: "column", gap: 14 }}
    >
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 10,
        }}
      >
        <div>
          <h2 style={{ margin: 0, fontSize: 16, color: "var(--text)" }}>
            Revenue &amp; Rail Split ({activeWindow})
          </h2>
          <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
            Stacked comparison of per-request x402-eip3009 vs prepaid x402-session
          </div>
        </div>

        <div
          role="group"
          aria-label="Chart metric mode"
          style={{
            display: "inline-flex",
            borderRadius: 8,
            border: "1px solid var(--border)",
            background: "var(--surface-inset)",
            padding: 2,
            gap: 2,
          }}
        >
          {(
            [
              { id: "revenue", label: "Revenue ($)" },
              { id: "calls", label: "Calls" },
            ] as const
          ).map((item) => {
            const active = metric === item.id;
            return (
              <button
                key={item.id}
                type="button"
                aria-pressed={active}
                onClick={() => setMetric(item.id)}
                style={{
                  border: "none",
                  borderRadius: 6,
                  padding: "4px 10px",
                  fontSize: 12,
                  fontWeight: active ? 700 : 500,
                  cursor: "pointer",
                  background: active ? "var(--neon-cyan)" : "transparent",
                  color: active ? "#000" : "var(--text-muted)",
                }}
              >
                {item.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Legend Summary */}
      <div
        className="mono"
        style={{
          display: "flex",
          gap: 16,
          flexWrap: "wrap",
          fontSize: 12,
          color: "var(--text-muted)",
        }}
      >
        <span>
          <span style={{ color: "var(--rail-eip3009)", fontWeight: 700 }}>■</span> x402-eip3009:{" "}
          <strong style={{ color: "var(--text)" }}>
            {points
              ? metric === "revenue"
                ? formatUsdcAtomic(totals.eip3009Rev)
                : `${totals.eip3009Calls.toLocaleString()} calls`
              : "—"}
          </strong>
        </span>
        <span>
          <span style={{ color: "var(--rail-session)", fontWeight: 700 }}>■</span> x402-session:{" "}
          <strong style={{ color: "var(--text)" }}>
            {points
              ? metric === "revenue"
                ? formatUsdcAtomic(totals.sessionRev)
                : `${totals.sessionCalls.toLocaleString()} calls`
              : "—"}
          </strong>
        </span>
      </div>

      {points == null ? (
        <div
          style={{
            padding: 24,
            borderRadius: 8,
            background: "var(--surface-inset)",
            border: "1px dashed var(--border)",
            color: "var(--text-muted)",
            fontSize: 13,
          }}
        >
          {loading
            ? "Loading time-series telemetry…"
            : "Time-series breakdown unavailable (awaiting /telemetry/summary)."}
        </div>
      ) : points.length === 0 ? (
        <div
          style={{
            padding: 24,
            borderRadius: 8,
            background: "var(--surface-inset)",
            border: "1px dashed var(--border)",
            color: "var(--text-muted)",
            fontSize: 13,
          }}
        >
          No time-series buckets recorded in the {activeWindow} window.
        </div>
      ) : (
        <div style={{ width: "100%", overflowX: "auto" }}>
          <svg
            role="img"
            aria-label={`Stacked bar chart comparing x402-eip3009 and x402-session ${metric} across ${activeWindow}`}
            viewBox={`0 0 ${chartWidth} ${chartHeight}`}
            style={{ width: "100%", minWidth: 320, height: "auto", display: "block" }}
          >
            {/* Horizontal grid lines */}
            {[0, 0.5, 1].map((step) => {
              const y = padTop + plotHeight * (1 - step);
              return (
                <line
                  key={step}
                  x1={padX}
                  x2={chartWidth - padX}
                  y1={y}
                  y2={y}
                  stroke="var(--border)"
                  strokeDasharray="3 3"
                />
              );
            })}

            {points.map((pt, idx) => {
              const val = seriesValues[idx];
              const slotWidth = (chartWidth - padX * 2) / points.length;
              const barWidth = Math.max(10, Math.min(34, slotWidth * 0.62));
              const x = padX + idx * slotWidth + (slotWidth - barWidth) / 2;

              const eipHeight = (val.eip / maxTotal) * plotHeight;
              const sessHeight = (val.session / maxTotal) * plotHeight;
              const eipY = padTop + plotHeight - eipHeight;
              const sessY = eipY - sessHeight;

              return (
                <g
                  key={pt.bucket_start}
                  tabIndex={0}
                  onMouseEnter={() => setHoveredIdx(idx)}
                  onMouseLeave={() => setHoveredIdx(null)}
                  onFocus={() => setHoveredIdx(idx)}
                  onBlur={() => setHoveredIdx(null)}
                  style={{ cursor: "pointer" }}
                >
                  {/* Base bar: x402-eip3009 */}
                  <rect
                    x={x}
                    y={eipY}
                    width={barWidth}
                    height={Math.max(0, eipHeight)}
                    rx={2}
                    fill="var(--rail-eip3009)"
                    opacity={hoveredIdx == null || hoveredIdx === idx ? 0.92 : 0.45}
                  />
                  {/* Top stack: x402-session */}
                  <rect
                    x={x}
                    y={sessY}
                    width={barWidth}
                    height={Math.max(0, sessHeight)}
                    rx={2}
                    fill="var(--rail-session)"
                    opacity={hoveredIdx == null || hoveredIdx === idx ? 0.95 : 0.45}
                  />
                  {/* Label */}
                  <text
                    x={x + barWidth / 2}
                    y={chartHeight - 10}
                    textAnchor="middle"
                    fontSize={10}
                    fill="var(--text-muted)"
                    fontFamily="var(--font-mono)"
                  >
                    {pt.label}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      )}

      {/* Bucket Inspection Strip */}
      <div
        className="mono"
        style={{
          fontSize: 11,
          color: "var(--text-muted)",
          padding: "6px 10px",
          borderRadius: 6,
          background: "var(--surface-inset)",
          border: "1px solid var(--border)",
          minHeight: 28,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: 8,
        }}
      >
        {activePoint ? (
          <>
            <strong style={{ color: "var(--text)" }}>{activePoint.label}</strong>
            <span>
              eip3009: {formatUsdcAtomic(activePoint.eip3009_revenue_atomic)} ({activePoint.eip3009_calls} calls)
            </span>
            <span>
              session: {formatUsdcAtomic(activePoint.session_revenue_atomic)} ({activePoint.session_calls} calls)
            </span>
          </>
        ) : (
          <span>Hover or focus any bucket bar to inspect exact per-rail volume and USDC revenue.</span>
        )}
      </div>
    </section>
  );
}
