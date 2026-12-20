import { useMemo, useState } from "react";
import type { EndpointMetric } from "../schemas/api";
import { formatUsdcAtomic, toAtomicBigInt } from "../utils/usdc";
import { relativeTime } from "../utils/time";

export const SLO_MAX_P95_MS = 2000;
export const SLO_MAX_ERROR_RATE = 0.02;
export const SLO_MIN_SCHEMA_VALID_RATE = 0.99;

export interface SloEvaluation {
  breached: boolean;
  reasons: string[];
}

export function evaluateEndpointSlo(endpoint: EndpointMetric): SloEvaluation {
  const reasons: string[] = [];
  if (endpoint.p95_ms > SLO_MAX_P95_MS) {
    reasons.push(`P95 ${Math.round(endpoint.p95_ms)}ms > ${SLO_MAX_P95_MS}ms`);
  }
  if (endpoint.error_rate > SLO_MAX_ERROR_RATE) {
    reasons.push(`Error ${(endpoint.error_rate * 100).toFixed(2)}% > 2%`);
  }
  if (endpoint.schema_valid_rate < SLO_MIN_SCHEMA_VALID_RATE) {
    reasons.push(`Schema ${(endpoint.schema_valid_rate * 100).toFixed(2)}% < 99%`);
  }
  return { breached: reasons.length > 0, reasons };
}

type SortKey =
  | "route"
  | "calls"
  | "revenue"
  | "p95_ms"
  | "error_rate"
  | "schema_valid_rate"
  | "last_seen";

export interface EndpointPerformanceTableProps {
  endpoints: EndpointMetric[] | null;
  loading?: boolean;
}

export function EndpointPerformanceTable({
  endpoints,
  loading = false,
}: EndpointPerformanceTableProps) {
  const [search, setSearch] = useState("");
  const [kindFilter, setKindFilter] = useState<"all" | "http" | "mcp">("all");
  const [breachesOnly, setBreachesOnly] = useState(false);
  const [sortKey, setSortKey] = useState<SortKey>("revenue");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir(key === "route" ? "asc" : "desc");
    }
  };

  const breachCount = useMemo(
    () => (endpoints ?? []).filter((ep) => evaluateEndpointSlo(ep).breached).length,
    [endpoints],
  );

  const visibleRows = useMemo(() => {
    if (!endpoints) return [];
    const q = search.trim().toLowerCase();
    const filtered = endpoints.filter((ep) => {
      if (kindFilter !== "all" && ep.kind !== kindFilter) return false;
      if (breachesOnly && !evaluateEndpointSlo(ep).breached) return false;
      if (q && !ep.route.toLowerCase().includes(q) && !ep.id.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });

    const dir = sortDir === "asc" ? 1 : -1;
    return [...filtered].sort((a, b) => {
      switch (sortKey) {
        case "route":
          return a.route.localeCompare(b.route) * dir;
        case "calls":
          return (a.calls - b.calls) * dir;
        case "revenue": {
          const av = toAtomicBigInt(a.revenue_atomic) ?? 0n;
          const bv = toAtomicBigInt(b.revenue_atomic) ?? 0n;
          return (av === bv ? 0 : av > bv ? 1 : -1) * dir;
        }
        case "p95_ms":
          return (a.p95_ms - b.p95_ms) * dir;
        case "error_rate":
          return (a.error_rate - b.error_rate) * dir;
        case "schema_valid_rate":
          return (a.schema_valid_rate - b.schema_valid_rate) * dir;
        case "last_seen":
          return a.last_seen.localeCompare(b.last_seen) * dir;
      }
    });
  }, [endpoints, search, kindFilter, breachesOnly, sortKey, sortDir]);

  const ariaSort = (key: SortKey): "ascending" | "descending" | "none" =>
    sortKey === key ? (sortDir === "asc" ? "ascending" : "descending") : "none";

  const sortIndicator = (key: SortKey) =>
    sortKey === key ? (sortDir === "asc" ? " ↑" : " ↓") : "";

  return (
    <section
      id="panel-endpoint-performance"
      className="panel"
      aria-label="Endpoint and MCP tool performance"
      style={{ gridColumn: "span 12", display: "flex", flexDirection: "column", gap: 14 }}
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
          <h2 style={{ margin: 0, fontSize: 16, color: "var(--text)" }}>
            Endpoint &amp; MCP Tool Performance
          </h2>
          <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
            SLO thresholds: P95 ≤ 2,000 ms · Error rate ≤ 2.0% · Schema-valid ≥ 99.0%
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter route or MCP tool…"
            aria-label="Filter routes and MCP tools"
            style={{
              background: "var(--surface-inset)",
              color: "var(--text)",
              border: "1px solid var(--border)",
              borderRadius: 6,
              padding: "6px 10px",
              fontSize: 12,
              minWidth: 200,
            }}
          />
          <select
            value={kindFilter}
            onChange={(e) => setKindFilter(e.target.value as "all" | "http" | "mcp")}
            aria-label="Filter by surface kind"
            style={{
              background: "var(--surface-inset)",
              color: "var(--text)",
              border: "1px solid var(--border)",
              borderRadius: 6,
              padding: "6px 10px",
              fontSize: 12,
            }}
          >
            <option value="all">All surfaces</option>
            <option value="http">HTTP 402 routes</option>
            <option value="mcp">MCP tools</option>
          </select>
          <label
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              fontSize: 12,
              color: breachCount > 0 ? "var(--red)" : "var(--text-muted)",
              cursor: "pointer",
            }}
          >
            <input
              type="checkbox"
              checked={breachesOnly}
              onChange={(e) => setBreachesOnly(e.target.checked)}
            />
            SLO breaches only ({breachCount})
          </label>
        </div>
      </div>

      {endpoints == null ? (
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
          {loading
            ? "Loading endpoint metrics…"
            : "No endpoint performance data loaded (awaiting /telemetry/summary)."}
        </div>
      ) : visibleRows.length === 0 ? (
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
          No routes or MCP tools match the current filter.
        </div>
      ) : (
        <div className="mc-table-scroll">
          <table className="mc-data-table">
            <thead>
              <tr>
                <th aria-sort={ariaSort("route")}>
                  <button
                    type="button"
                    onClick={() => toggleSort("route")}
                    style={{
                      background: "none",
                      border: "none",
                      color: "inherit",
                      font: "inherit",
                      cursor: "pointer",
                      padding: 0,
                    }}
                  >
                    Route / Tool{sortIndicator("route")}
                  </button>
                </th>
                <th>Rail Mix</th>
                <th aria-sort={ariaSort("calls")}>
                  <button
                    type="button"
                    onClick={() => toggleSort("calls")}
                    style={{
                      background: "none",
                      border: "none",
                      color: "inherit",
                      font: "inherit",
                      cursor: "pointer",
                      padding: 0,
                    }}
                  >
                    Calls{sortIndicator("calls")}
                  </button>
                </th>
                <th aria-sort={ariaSort("revenue")}>
                  <button
                    type="button"
                    onClick={() => toggleSort("revenue")}
                    style={{
                      background: "none",
                      border: "none",
                      color: "inherit",
                      font: "inherit",
                      cursor: "pointer",
                      padding: 0,
                    }}
                  >
                    Revenue ($ USDC){sortIndicator("revenue")}
                  </button>
                </th>
                <th aria-sort={ariaSort("p95_ms")}>
                  <button
                    type="button"
                    onClick={() => toggleSort("p95_ms")}
                    style={{
                      background: "none",
                      border: "none",
                      color: "inherit",
                      font: "inherit",
                      cursor: "pointer",
                      padding: 0,
                    }}
                  >
                    P50 / P95 / P99{sortIndicator("p95_ms")}
                  </button>
                </th>
                <th aria-sort={ariaSort("error_rate")}>
                  <button
                    type="button"
                    onClick={() => toggleSort("error_rate")}
                    style={{
                      background: "none",
                      border: "none",
                      color: "inherit",
                      font: "inherit",
                      cursor: "pointer",
                      padding: 0,
                    }}
                  >
                    Error Rate{sortIndicator("error_rate")}
                  </button>
                </th>
                <th aria-sort={ariaSort("schema_valid_rate")}>
                  <button
                    type="button"
                    onClick={() => toggleSort("schema_valid_rate")}
                    style={{
                      background: "none",
                      border: "none",
                      color: "inherit",
                      font: "inherit",
                      cursor: "pointer",
                      padding: 0,
                    }}
                  >
                    Schema-Valid{sortIndicator("schema_valid_rate")}
                  </button>
                </th>
                <th aria-sort={ariaSort("last_seen")}>
                  <button
                    type="button"
                    onClick={() => toggleSort("last_seen")}
                    style={{
                      background: "none",
                      border: "none",
                      color: "inherit",
                      font: "inherit",
                      cursor: "pointer",
                      padding: 0,
                    }}
                  >
                    Last Seen{sortIndicator("last_seen")}
                  </button>
                </th>
              </tr>
            </thead>
            <tbody>
              {visibleRows.map((ep) => {
                const slo = evaluateEndpointSlo(ep);
                const railTotal = ep.rail_mix.eip3009_calls + ep.rail_mix.session_calls;
                const eipPct =
                  railTotal > 0 ? Math.round((ep.rail_mix.eip3009_calls / railTotal) * 100) : 0;
                const sessPct = railTotal > 0 ? 100 - eipPct : 0;

                return (
                  <tr
                    key={ep.id}
                    className={slo.breached ? "mc-slo-breach-row" : undefined}
                    data-slo-breach={slo.breached ? "true" : "false"}
                  >
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                        <span
                          className="mono"
                          style={{
                            fontSize: 10,
                            padding: "1px 6px",
                            borderRadius: 4,
                            background:
                              ep.kind === "mcp"
                                ? "hsla(var(--hsl-purple) / 0.18)"
                                : "hsla(var(--hsl-blue) / 0.18)",
                            color: ep.kind === "mcp" ? "var(--neon-purple)" : "var(--neon-cyan)",
                            textTransform: "uppercase",
                          }}
                        >
                          {ep.kind}
                        </span>
                        <code className="mono" style={{ fontSize: 12, color: "var(--text)" }}>
                          {ep.route}
                        </code>
                        {slo.breached && (
                          <span
                            className="mono"
                            title={slo.reasons.join(" · ")}
                            style={{
                              fontSize: 10,
                              fontWeight: 700,
                              padding: "1px 6px",
                              borderRadius: 4,
                              background: "var(--red)",
                              color: "#fff",
                            }}
                          >
                            SLO BREACH
                          </span>
                        )}
                      </div>
                      {slo.breached && (
                        <div className="mono" style={{ fontSize: 10, color: "var(--red)", marginTop: 3 }}>
                          {slo.reasons.join(" · ")}
                        </div>
                      )}
                    </td>
                    <td>
                      <div style={{ minWidth: 110 }}>
                        <div
                          style={{
                            display: "flex",
                            height: 6,
                            borderRadius: 3,
                            overflow: "hidden",
                            background: "var(--border)",
                            marginBottom: 3,
                          }}
                        >
                          <div style={{ width: `${eipPct}%`, background: "var(--rail-eip3009)" }} />
                          <div style={{ width: `${sessPct}%`, background: "var(--rail-session)" }} />
                        </div>
                        <div className="mono" style={{ fontSize: 10, color: "var(--text-muted)" }}>
                          {eipPct}% 3009 / {sessPct}% sess
                        </div>
                      </div>
                    </td>
                    <td className="mono">{ep.calls.toLocaleString()}</td>
                    <td className="mono" style={{ color: "var(--green)", fontWeight: 600 }}>
                      {formatUsdcAtomic(ep.revenue_atomic)}
                    </td>
                    <td className="mono">
                      <span>{Math.round(ep.p50_ms)}</span>
                      {" / "}
                      <span
                        style={{
                          color: ep.p95_ms > SLO_MAX_P95_MS ? "var(--red)" : "var(--text)",
                          fontWeight: ep.p95_ms > SLO_MAX_P95_MS ? 700 : 500,
                        }}
                      >
                        {Math.round(ep.p95_ms)}
                      </span>
                      {" / "}
                      <span>{Math.round(ep.p99_ms)}</span>
                      <span style={{ color: "var(--text-muted)", fontSize: 11 }}> ms</span>
                    </td>
                    <td
                      className="mono"
                      style={{
                        color: ep.error_rate > SLO_MAX_ERROR_RATE ? "var(--red)" : "var(--text)",
                        fontWeight: ep.error_rate > SLO_MAX_ERROR_RATE ? 700 : 400,
                      }}
                    >
                      {(ep.error_rate * 100).toFixed(2)}%
                    </td>
                    <td
                      className="mono"
                      style={{
                        color:
                          ep.schema_valid_rate < SLO_MIN_SCHEMA_VALID_RATE
                            ? "var(--red)"
                            : "var(--green)",
                        fontWeight:
                          ep.schema_valid_rate < SLO_MIN_SCHEMA_VALID_RATE ? 700 : 400,
                      }}
                    >
                      {(ep.schema_valid_rate * 100).toFixed(2)}%
                    </td>
                    <td className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }} title={ep.last_seen}>
                      {relativeTime(ep.last_seen)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
