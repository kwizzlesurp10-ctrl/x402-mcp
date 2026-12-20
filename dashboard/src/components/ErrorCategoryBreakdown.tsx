import { useMemo } from "react";
import {
  ERROR_CATEGORIES,
  type ErrorCategory,
  type ErrorCategoryCount,
  type TimeWindow,
} from "../schemas/api";

const CATEGORY_META: Record<ErrorCategory, { label: string; color: string; summary: string }> = {
  payment_invalid: {
    label: "payment_invalid",
    color: "#f59e0b",
    summary: "Invalid signature, underpayment, or malformed 402 header",
  },
  replay_detected: {
    label: "replay_detected",
    color: "#ef4444",
    summary: "Duplicate nonce or proof fingerprint blocked by replay guard",
  },
  scope_denied: {
    label: "scope_denied",
    color: "#a855f7",
    summary: "Session channel scope mismatch or expired authorization",
  },
  upstream_timeout: {
    label: "upstream_timeout",
    color: "#38bdf8",
    summary: "Upstream municipal/provider timeout (reservation released)",
  },
  schema_mismatch: {
    label: "schema_mismatch",
    color: "#fb7185",
    summary: "Payload failed runtime Pydantic/Zod schema contract",
  },
  internal_error: {
    label: "internal_error",
    color: "#dc2626",
    summary: "Unhandled gateway exception",
  },
};

export interface ErrorCategoryBreakdownProps {
  errors: ErrorCategoryCount[] | null;
  window: TimeWindow;
  logsBaseUrl?: string;
  runbookBaseUrl?: string;
}

export function ErrorCategoryBreakdown({
  errors,
  window: activeWindow,
  logsBaseUrl = "/logs",
  runbookBaseUrl = "https://github.com/kwizzlesurp10-ctrl/x402-mcp/blob/master/docs/ARCHITECTURE_BASELINE_2026-12.md",
}: ErrorCategoryBreakdownProps) {
  const normalized = useMemo(() => {
    if (!errors) return null;
    const byCat = new Map<ErrorCategory, ErrorCategoryCount>();
    for (const item of errors) {
      byCat.set(item.category, item);
    }
    return ERROR_CATEGORIES.map((category) => {
      const found = byCat.get(category);
      return {
        category,
        count: found?.count ?? 0,
        last_seen: found?.last_seen ?? null,
        logs_url:
          found?.logs_url ??
          `${logsBaseUrl}?category=${encodeURIComponent(category)}&window=${encodeURIComponent(activeWindow)}`,
        runbook_url: found?.runbook_url ?? `${runbookBaseUrl}#runbook-${category}`,
      };
    }).sort((a, b) => b.count - a.count);
  }, [errors, activeWindow, logsBaseUrl, runbookBaseUrl]);

  const totalErrors = useMemo(
    () => (normalized ?? []).reduce((acc, item) => acc + item.count, 0),
    [normalized],
  );

  return (
    <section
      id="panel-error-breakdown"
      className="panel"
      aria-label="Error category breakdown"
      style={{ gridColumn: "span 5", display: "flex", flexDirection: "column", gap: 12 }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 16, color: "var(--text)" }}>
            Error Category Breakdown
          </h2>
          <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
            Failure taxonomy ({activeWindow}) with filtered logs &amp; runbooks
          </div>
        </div>
        <span
          className="mono"
          style={{
            fontSize: 12,
            fontWeight: 700,
            color: totalErrors > 0 ? "var(--amber)" : "var(--green)",
          }}
        >
          {normalized ? `${totalErrors.toLocaleString()} total` : "—"}
        </span>
      </div>

      {normalized == null ? (
        <div
          style={{
            padding: 20,
            borderRadius: 8,
            background: "var(--surface-inset)",
            border: "1px dashed var(--border)",
            color: "var(--text-muted)",
            fontSize: 13,
          }}
        >
          Error breakdown unavailable (awaiting /telemetry/summary).
        </div>
      ) : (
        <>
          {/* Compact horizontal stacked distribution bar */}
          <div
            style={{
              display: "flex",
              height: 10,
              width: "100%",
              borderRadius: 5,
              overflow: "hidden",
              background: "var(--surface-inset)",
              border: "1px solid var(--border)",
            }}
            aria-label="Horizontal error category distribution"
          >
            {totalErrors === 0 ? (
              <div style={{ width: "100%", background: "hsla(var(--hsl-green) / 0.3)" }} />
            ) : (
              normalized
                .filter((item) => item.count > 0)
                .map((item) => {
                  const pct = (item.count / totalErrors) * 100;
                  return (
                    <div
                      key={item.category}
                      style={{
                        width: `${pct.toFixed(2)}%`,
                        background: CATEGORY_META[item.category].color,
                      }}
                      title={`${item.category}: ${item.count} (${pct.toFixed(1)}%)`}
                    />
                  );
                })
            )}
          </div>

          {/* Per-category rows */}
          <ul
            style={{
              listStyle: "none",
              margin: 0,
              padding: 0,
              display: "flex",
              flexDirection: "column",
              gap: 8,
            }}
          >
            {normalized.map((item) => {
              const meta = CATEGORY_META[item.category];
              const pct = totalErrors > 0 ? (item.count / totalErrors) * 100 : 0;
              return (
                <li
                  key={item.category}
                  style={{
                    padding: "8px 10px",
                    borderRadius: 8,
                    background: "var(--surface-inset)",
                    border: "1px solid var(--border)",
                    display: "flex",
                    flexDirection: "column",
                    gap: 5,
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                      flexWrap: "wrap",
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <span
                        style={{
                          width: 8,
                          height: 8,
                          borderRadius: "50%",
                          background: meta.color,
                          display: "inline-block",
                          flexShrink: 0,
                        }}
                      />
                      <code className="mono" style={{ fontSize: 12, fontWeight: 600, color: "var(--text)" }}>
                        {meta.label}
                      </code>
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <span className="mono" style={{ fontSize: 12, color: "var(--text)" }}>
                        {item.count.toLocaleString()}{" "}
                        <span style={{ color: "var(--text-muted)", fontSize: 11 }}>
                          ({pct.toFixed(1)}%)
                        </span>
                      </span>
                      <a
                        href={item.logs_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mono"
                        style={{ fontSize: 11, color: "var(--neon-cyan)" }}
                      >
                        Logs
                      </a>
                      <a
                        href={item.runbook_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mono"
                        style={{ fontSize: 11, color: "var(--text-muted)" }}
                      >
                        Runbook
                      </a>
                    </div>
                  </div>
                  <div
                    style={{
                      height: 4,
                      borderRadius: 2,
                      background: "var(--border)",
                      overflow: "hidden",
                    }}
                  >
                    <div
                      style={{
                        width: `${pct.toFixed(1)}%`,
                        height: "100%",
                        background: meta.color,
                      }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </section>
  );
}
