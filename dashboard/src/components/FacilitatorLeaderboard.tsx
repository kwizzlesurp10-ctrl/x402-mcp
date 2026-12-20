import type { TelemetryResponse } from "../api/client";

export function FacilitatorLeaderboard({
  density,
  telemetry,
}: {
  density: string;
  telemetry: TelemetryResponse | null;
}) {
  const activeFacs = telemetry?.facilitators ?? [];

  return (
    <div
      style={{
        gridColumn: density === "compact" ? "span 12" : "span 6",
        borderRadius: "12px",
        background: "var(--bg-panel)",
        backdropFilter: "blur(16px)",
        border: "1px solid var(--border)",
        padding: "16px 20px",
        display: "flex",
        flexDirection: "column",
        gap: "14px",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            <div style={{ fontSize: "15px", fontWeight: 600, color: "var(--text)" }}>
              Facilitator Network Leaderboard
            </div>
            <span
              style={{
                fontSize: "10px",
                padding: "2px 6px",
                borderRadius: "4px",
                background: telemetry
                  ? "hsla(var(--hsl-green) / 0.15)"
                  : "hsla(var(--hsl-amber) / 0.15)",
                color: telemetry ? "var(--green)" : "var(--amber)",
                border: telemetry
                  ? "1px solid hsla(var(--hsl-green) / 0.35)"
                  : "1px solid hsla(var(--hsl-amber) / 0.35)",
              }}
            >
              {telemetry ? "Live Nodes" : "Unavailable"}
            </span>
          </div>
          <div style={{ fontSize: "12px", color: "var(--text-muted)" }}>
            Verified payment facilitators reported by live gateway telemetry
          </div>
        </div>
        <span
          className="mono"
          style={{
            fontSize: "11px",
            padding: "4px 8px",
            borderRadius: "6px",
            background: "hsla(var(--hsl-cyan) / 0.1)",
            border: "1px solid hsla(var(--hsl-cyan) / 0.25)",
            color: "var(--neon-cyan)",
          }}
        >
          {telemetry ? `${activeFacs.length} Active` : "—"}
        </span>
      </div>

      {activeFacs.length === 0 ? (
        <div
          style={{
            padding: "20px 14px",
            borderRadius: "8px",
            background: "var(--surface-inset)",
            border: "1px dashed var(--border)",
            color: "var(--text-muted)",
            fontSize: "12px",
            textAlign: "center",
          }}
        >
          {telemetry
            ? "No active facilitators reported by /telemetry."
            : "Awaiting live /telemetry response — no fallback mock data shown."}
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
          {activeFacs.map((fac) => (
            <div
              key={fac.id}
              style={{
                padding: "12px 14px",
                borderRadius: "8px",
                background: "var(--surface-inset)",
                border: "1px solid var(--border)",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "12px",
                flexWrap: "wrap",
              }}
            >
              <div style={{ display: "flex", flexDirection: "column", gap: "2px" }}>
                <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                  <span
                    className={`dot ${fac.status === "active" ? "dot-green" : "dot-amber"}`}
                    aria-hidden="true"
                  />
                  <span style={{ fontSize: "13px", fontWeight: 600, color: "var(--text)" }}>
                    {fac.name}
                  </span>
                </div>
                <span className="mono" style={{ fontSize: "11px", color: "var(--text-muted)" }}>
                  {fac.url}
                </span>
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: "16px" }}>
                <div style={{ textAlign: "right" }}>
                  <div className="mono" style={{ fontSize: "12px", fontWeight: 600, color: "var(--green)" }}>
                    {fac.avgLatencyMs}ms
                  </div>
                  <div style={{ fontSize: "10px", color: "var(--text-muted)" }}>{fac.uptime} Uptime</div>
                </div>

                <div style={{ display: "flex", gap: "4px", flexWrap: "wrap", maxWidth: "160px" }}>
                  {fac.supportedSchemes.map((scheme) => (
                    <span
                      key={scheme}
                      className="mono"
                      style={{
                        fontSize: "10px",
                        padding: "2px 6px",
                        borderRadius: "4px",
                        background: "hsla(var(--hsl-purple) / 0.16)",
                        color: "var(--neon-purple)",
                      }}
                    >
                      {scheme}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
