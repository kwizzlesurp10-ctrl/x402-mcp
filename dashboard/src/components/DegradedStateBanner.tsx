import type { ApiEndpointFailure } from "../schemas/api";

export interface DegradedStateBannerProps {
  failures: ApiEndpointFailure[];
  onRetry: () => void;
  retrying?: boolean;
  title?: string;
}

export function DegradedStateBanner({
  failures,
  onRetry,
  retrying = false,
  title = "Degraded telemetry state — live endpoint error",
}: DegradedStateBannerProps) {
  if (failures.length === 0) return null;

  const hasAuthError = failures.some((f) => f.httpStatus === 401 || f.httpStatus === 403);
  const hasSchemaDrift = failures.some((f) => f.kind === "schema_drift");
  const accent = hasSchemaDrift || hasAuthError ? "var(--red)" : "var(--amber)";
  const latestTimestamp = failures
    .map((f) => f.timestamp)
    .sort()
    .at(-1);

  return (
    <div
      role="alert"
      aria-live="assertive"
      data-testid="degraded-state-banner"
      className="panel mc-degraded-banner"
      style={{
        margin: "8px 16px",
        borderColor: accent,
        background:
          hasSchemaDrift || hasAuthError
            ? "hsla(var(--hsl-red) / 0.12)"
            : "hsla(var(--hsl-amber) / 0.1)",
        display: "flex",
        flexDirection: "column",
        gap: 10,
      }}
    >
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 12,
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <span
            className="mono"
            style={{
              fontSize: 11,
              fontWeight: 700,
              padding: "2px 8px",
              borderRadius: 4,
              background: accent,
              color: "#000",
              textTransform: "uppercase",
            }}
          >
            DEGRADED
          </span>
          <strong style={{ color: "var(--text)", fontSize: 14 }}>{title}</strong>
          {latestTimestamp && (
            <time
              dateTime={latestTimestamp}
              className="mono"
              style={{ fontSize: 11, color: "var(--text-muted)" }}
            >
              {latestTimestamp}
            </time>
          )}
        </div>
        <button
          type="button"
          onClick={onRetry}
          disabled={retrying}
          style={{
            background: accent,
            color: "#000",
            border: "none",
            borderRadius: 6,
            padding: "6px 14px",
            fontWeight: 700,
            fontSize: 12,
            cursor: retrying ? "wait" : "pointer",
            opacity: retrying ? 0.7 : 1,
          }}
        >
          {retrying ? "Retrying…" : "Retry"}
        </button>
      </div>

      <p style={{ margin: 0, fontSize: 12, color: "var(--text-muted)" }}>
        Zero-mock policy active: fallback demo numbers are disabled. Inspect the exact upstream
        status below and retry once the gateway recovers.
      </p>

      <ul
        style={{
          listStyle: "none",
          margin: 0,
          padding: 0,
          display: "flex",
          flexDirection: "column",
          gap: 6,
        }}
      >
        {failures.map((failure) => (
          <li
            key={`${failure.endpoint}-${failure.statusLabel}-${failure.timestamp}`}
            className="mono"
            style={{
              fontSize: 12,
              padding: "8px 10px",
              borderRadius: 6,
              background: "var(--surface-inset)",
              border: "1px solid var(--border)",
              display: "flex",
              flexDirection: "column",
              gap: 4,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <span
                style={{
                  fontWeight: 700,
                  color:
                    failure.kind === "schema_drift" ||
                    failure.httpStatus === 401 ||
                    failure.httpStatus === 503
                      ? "var(--red)"
                      : "var(--amber)",
                }}
              >
                {failure.statusLabel}
              </span>
              <span style={{ color: "var(--neon-cyan)" }}>{failure.endpoint}</span>
              <span style={{ color: "var(--text-muted)", fontSize: 11 }}>
                @ {failure.timestamp}
              </span>
            </div>
            <div style={{ color: "var(--text-muted)", fontSize: 11, wordBreak: "break-word" }}>
              {failure.message}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
