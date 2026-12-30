import type { LedgerRow } from "../api/client";

interface ChainShare {
  id: string;
  name: string;
  count: number;
  share: number;
  color: string;
}

const CHAIN_META: Record<string, { name: string; color: string }> = {
  "eip155:8453": { name: "Base Mainnet", color: "#0052FF" },
  "eip155:84532": { name: "Base Sepolia", color: "#F59E0B" },
  "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp": { name: "Solana Mainnet", color: "#14F195" },
  "eip155:1": { name: "Ethereum Mainnet", color: "#627EEA" },
  "eip155:42161": { name: "Arbitrum One", color: "#28A0F0" },
};

function deriveChainShares(revenueRows: LedgerRow[]): ChainShare[] {
  const counts = new Map<string, number>();
  for (const row of revenueRows) {
    const net = typeof row.network === "string" && row.network.trim() ? row.network.trim() : null;
    if (!net) continue;
    counts.set(net, (counts.get(net) ?? 0) + 1);
  }
  const total = Array.from(counts.values()).reduce((a, b) => a + b, 0);
  if (total === 0) return [];

  return Array.from(counts.entries())
    .sort((a, b) => b[1] - a[1])
    .map(([id, count]) => {
      const meta = CHAIN_META[id] ?? { name: id, color: "#00F0FF" };
      return {
        id,
        name: meta.name,
        count,
        share: Math.round((count / total) * 1000) / 10,
        color: meta.color,
      };
    });
}

export function ChainDistributionBar({
  density,
  revenueRows = [],
}: {
  density: string;
  revenueRows?: LedgerRow[];
}) {
  const chains = deriveChainShares(revenueRows);

  return (
    <div
      style={{
        gridColumn: density === "compact" ? "span 6" : "span 12",
        borderRadius: "12px",
        background: "var(--bg-panel)",
        backdropFilter: "blur(16px)",
        border: "1px solid var(--border)",
        padding: "16px 20px",
        display: "flex",
        flexDirection: "column",
        gap: "12px",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
          <span style={{ fontSize: "14px", fontWeight: 600, color: "var(--text)" }}>
            Chain Settlement Distribution
          </span>
          <span
            className="mono"
            style={{
              fontSize: "11px",
              padding: "2px 8px",
              borderRadius: "4px",
              background:
                chains.length > 0
                  ? "hsla(var(--hsl-green) / 0.15)"
                  : "hsla(var(--hsl-amber) / 0.15)",
              color: chains.length > 0 ? "var(--green)" : "var(--amber)",
            }}
          >
            {chains.length > 0 ? `${revenueRows.length} live settlements` : "No live settlements"}
          </span>
        </div>
        <span style={{ fontSize: "12px", color: "var(--text-muted)" }}>
          Primary Asset: <strong style={{ color: "var(--usdc)" }}>USDC (6 dec)</strong>
        </span>
      </div>

      {chains.length === 0 ? (
        <div
          style={{
            padding: "14px",
            borderRadius: "8px",
            background: "var(--surface-inset)",
            border: "1px dashed var(--border)",
            fontSize: "12px",
            color: "var(--text-muted)",
          }}
        >
          No settled revenue rows with chain identifiers available from /ledger/revenue.
        </div>
      ) : (
        <>
          <div
            style={{
              display: "flex",
              height: "10px",
              width: "100%",
              borderRadius: "5px",
              overflow: "hidden",
              background: "var(--surface-inset)",
            }}
          >
            {chains.map((chain) => (
              <div
                key={chain.id}
                style={{
                  width: `${chain.share}%`,
                  background: chain.color,
                  transition: "width 0.4s ease-out",
                }}
                title={`${chain.name}: ${chain.share}% (${chain.count} settlements)`}
              />
            ))}
          </div>

          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
              gap: "12px",
              marginTop: "4px",
            }}
          >
            {chains.map((chain) => (
              <div
                key={chain.id}
                style={{
                  padding: "10px 12px",
                  borderRadius: "8px",
                  background: "var(--surface-inset)",
                  border: `1px solid ${chain.color}44`,
                  display: "flex",
                  flexDirection: "column",
                  gap: "4px",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                  <div
                    style={{
                      width: "8px",
                      height: "8px",
                      borderRadius: "50%",
                      background: chain.color,
                    }}
                  />
                  <span style={{ fontSize: "12px", fontWeight: 600, color: "var(--text)" }}>
                    {chain.name}
                  </span>
                </div>
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "baseline",
                    marginTop: "2px",
                  }}
                >
                  <span className="mono" style={{ fontSize: "18px", fontWeight: 700, color: "var(--text)" }}>
                    {chain.share}%
                  </span>
                  <span className="mono" style={{ fontSize: "11px", color: "var(--text-muted)" }}>
                    {chain.count} tx
                  </span>
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
