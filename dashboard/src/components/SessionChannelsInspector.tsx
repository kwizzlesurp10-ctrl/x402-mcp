import { useCallback, useEffect, useState } from "react";
import {
  extractApiFailure,
  type ApiEndpointFailure,
  type SessionChannel,
  type SessionChannelDetailResponse,
} from "../api/client";
import { atomicRatio, formatUsdcAtomic, toAtomicBigInt } from "../utils/usdc";
import { DegradedStateBanner } from "./DegradedStateBanner";

export function truncateAddress(address: string): string {
  const trimmed = address.trim();
  if (trimmed.length <= 14) return trimmed;
  return `${trimmed.slice(0, 6)}…${trimmed.slice(-4)}`;
}

export function formatExpirationCountdown(expiresAt: string, nowMs = Date.now()): string {
  const target = Date.parse(expiresAt);
  if (Number.isNaN(target)) return "Invalid date";
  const diffSec = Math.floor((target - nowMs) / 1000);
  if (diffSec <= 0) return "Expired";
  const days = Math.floor(diffSec / 86400);
  const hours = Math.floor((diffSec % 86400) / 3600);
  const mins = Math.floor((diffSec % 3600) / 60);
  const secs = diffSec % 60;
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${mins}m`;
  if (mins > 0) return `${mins}m ${secs}s`;
  return `${secs}s`;
}

function statusBadgeStyle(status: SessionChannel["status"]) {
  switch (status) {
    case "open":
    case "active":
      return { bg: "hsla(var(--hsl-green) / 0.16)", color: "var(--green)" };
    case "closing":
      return { bg: "hsla(var(--hsl-amber) / 0.16)", color: "var(--amber)" };
    case "revoked":
      return { bg: "hsla(var(--hsl-red) / 0.16)", color: "var(--red)" };
    default:
      return { bg: "var(--surface-inset)", color: "var(--text-muted)" };
  }
}

export interface SessionChannelsInspectorProps {
  channels: SessionChannel[] | null;
  loading?: boolean;
  onLoadDetail: (channelId: string) => Promise<SessionChannelDetailResponse>;
}

export function SessionChannelsInspector({
  channels,
  loading = false,
  onLoadDetail,
}: SessionChannelsInspectorProps) {
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [selectedChannel, setSelectedChannel] = useState<SessionChannel | null>(null);
  const [detail, setDetail] = useState<SessionChannelDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailFailure, setDetailFailure] = useState<ApiEndpointFailure | null>(null);

  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const fetchDetail = useCallback(
    async (channel: SessionChannel) => {
      setDetailLoading(true);
      setDetailFailure(null);
      try {
        const res = await onLoadDetail(channel.channel_id);
        setDetail(res);
      } catch (err) {
        setDetail(null);
        setDetailFailure(extractApiFailure(err, `/sessions/${channel.channel_id}`));
      } finally {
        setDetailLoading(false);
      }
    },
    [onLoadDetail],
  );

  const openDrawer = (channel: SessionChannel) => {
    setSelectedChannel(channel);
    setDetail(null);
    void fetchDetail(channel);
  };

  const closeDrawer = useCallback(() => {
    setSelectedChannel(null);
    setDetail(null);
    setDetailFailure(null);
  }, []);

  useEffect(() => {
    if (!selectedChannel) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeDrawer();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedChannel, closeDrawer]);

  return (
    <section
      id="panel-session-channels"
      className="panel"
      aria-label="Session channels inspector"
      style={{ gridColumn: "span 12", display: "flex", flexDirection: "column", gap: 14 }}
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
            Session Channels Inspector
          </h2>
          <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
            Prepaid x402-session channels · click a channel to audit read-only receipts and sequence numbers
          </div>
        </div>
        <span className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
          {channels ? `${channels.length} channel(s)` : "—"}
        </span>
      </div>

      {channels == null ? (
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
            ? "Loading session channels…"
            : "Session channel list unavailable (awaiting /sessions)."}
        </div>
      ) : channels.length === 0 ? (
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
          No active or recent prepaid session channels recorded.
        </div>
      ) : (
        <div className="mc-table-scroll">
          <table className="mc-data-table">
            <thead>
              <tr>
                <th>Payer</th>
                <th>Status</th>
                <th>Deposit / Spent / Reserved</th>
                <th>Expires In</th>
                <th>Scopes</th>
                <th>Receipts</th>
              </tr>
            </thead>
            <tbody>
              {channels.map((ch) => {
                const badge = statusBadgeStyle(ch.status);
                const spentPct = atomicRatio(ch.spent_atomic, ch.deposit_atomic) * 100;
                const reservedPct = Math.min(
                  100 - spentPct,
                  atomicRatio(ch.reserved_atomic, ch.deposit_atomic) * 100,
                );
                const depositBig = toAtomicBigInt(ch.deposit_atomic) ?? 0n;
                const spentBig = toAtomicBigInt(ch.spent_atomic) ?? 0n;
                const reservedBig = toAtomicBigInt(ch.reserved_atomic) ?? 0n;
                const remainingBig =
                  ch.remaining_atomic != null
                    ? (toAtomicBigInt(ch.remaining_atomic) ?? 0n)
                    : depositBig - spentBig - reservedBig;
                const countdown = formatExpirationCountdown(ch.expires_at, nowMs);

                return (
                  <tr key={ch.channel_id}>
                    <td className="mono" title={ch.payer}>
                      <div style={{ fontWeight: 600 }}>{truncateAddress(ch.payer)}</div>
                      <div style={{ fontSize: 10, color: "var(--text-muted)" }}>
                        {ch.channel_id}
                      </div>
                    </td>
                    <td>
                      <span
                        className="mono"
                        style={{
                          fontSize: 11,
                          fontWeight: 700,
                          padding: "2px 8px",
                          borderRadius: 4,
                          textTransform: "uppercase",
                          background: badge.bg,
                          color: badge.color,
                        }}
                      >
                        {ch.status}
                      </span>
                    </td>
                    <td style={{ minWidth: 230 }}>
                      <div
                        role="progressbar"
                        aria-label={`Channel ${ch.channel_id} balance utilization`}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={Math.round(spentPct + reservedPct)}
                        style={{
                          display: "flex",
                          height: 8,
                          borderRadius: 4,
                          overflow: "hidden",
                          background: "var(--border)",
                          marginBottom: 4,
                        }}
                      >
                        <div
                          style={{ width: `${spentPct.toFixed(1)}%`, background: "var(--green)" }}
                          title={`Spent: ${formatUsdcAtomic(ch.spent_atomic)}`}
                        />
                        <div
                          style={{ width: `${reservedPct.toFixed(1)}%`, background: "var(--amber)" }}
                          title={`Reserved: ${formatUsdcAtomic(ch.reserved_atomic)}`}
                        />
                      </div>
                      <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                        Dep <strong style={{ color: "var(--text)" }}>{formatUsdcAtomic(ch.deposit_atomic)}</strong>
                        {" · "}Spent <strong style={{ color: "var(--green)" }}>{formatUsdcAtomic(ch.spent_atomic)}</strong>
                        {" · "}Res <strong style={{ color: "var(--amber)" }}>{formatUsdcAtomic(ch.reserved_atomic)}</strong>
                        {" · "}Avail <strong style={{ color: "var(--neon-cyan)" }}>{formatUsdcAtomic(remainingBig < 0n ? 0n : remainingBig)}</strong>
                      </div>
                    </td>
                    <td
                      className="mono"
                      title={ch.expires_at}
                      style={{
                        color: countdown === "Expired" ? "var(--red)" : "var(--text)",
                        fontSize: 12,
                      }}
                    >
                      {countdown}
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: 4, flexWrap: "wrap", maxWidth: 240 }}>
                        {ch.scopes.length === 0 ? (
                          <span style={{ fontSize: 11, color: "var(--text-muted)" }}>none</span>
                        ) : (
                          ch.scopes.map((scope) => (
                            <span
                              key={scope}
                              className="mono"
                              style={{
                                fontSize: 10,
                                padding: "2px 6px",
                                borderRadius: 4,
                                background: "var(--surface-inset)",
                                border: "1px solid var(--border)",
                                color: "var(--text-muted)",
                              }}
                            >
                              {scope}
                            </span>
                          ))
                        )}
                      </div>
                    </td>
                    <td>
                      <button
                        type="button"
                        onClick={() => openDrawer(ch)}
                        style={{
                          background: "hsla(var(--hsl-cyan) / 0.14)",
                          border: "1px solid hsla(var(--hsl-cyan) / 0.35)",
                          color: "var(--neon-cyan)",
                          padding: "5px 10px",
                          borderRadius: 6,
                          fontSize: 12,
                          fontWeight: 600,
                          cursor: "pointer",
                        }}
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Read-only Channel Receipt Drawer */}
      {selectedChannel && (
        <div
          className="mc-drawer-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={`Session channel ${selectedChannel.channel_id} details`}
          onClick={(e) => {
            if (e.target === e.currentTarget) closeDrawer();
          }}
        >
          <div className="mc-drawer-panel" data-testid="session-detail-drawer">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 17, color: "var(--text)" }}>
                  Channel Receipt Audit
                </h3>
                <div className="mono" style={{ fontSize: 12, color: "var(--neon-cyan)", marginTop: 4 }}>
                  {selectedChannel.channel_id}
                </div>
              </div>
              <button
                type="button"
                onClick={closeDrawer}
                aria-label="Close channel detail drawer"
                style={{
                  background: "var(--surface-inset)",
                  border: "1px solid var(--border)",
                  color: "var(--text)",
                  padding: "6px 12px",
                  borderRadius: 6,
                  cursor: "pointer",
                  fontSize: 12,
                }}
              >
                Close
              </button>
            </div>

            <div
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                background: "hsla(var(--hsl-green) / 0.1)",
                border: "1px solid hsla(var(--hsl-green) / 0.3)",
                fontSize: 11,
                color: "var(--text-muted)",
              }}
            >
              Read-only audit drawer: bearer tokens and raw cryptographic signatures are stripped at
              validation and never displayed.
            </div>

            <div
              className="mono"
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                gap: 10,
                padding: 12,
                borderRadius: 8,
                background: "var(--surface-inset)",
                border: "1px solid var(--border)",
                fontSize: 12,
              }}
            >
              <div>
                <div style={{ fontSize: 10, color: "var(--text-muted)" }}>PAYER</div>
                <div title={selectedChannel.payer}>{truncateAddress(selectedChannel.payer)}</div>
              </div>
              <div>
                <div style={{ fontSize: 10, color: "var(--text-muted)" }}>NETWORK</div>
                <div>{selectedChannel.network}</div>
              </div>
              <div>
                <div style={{ fontSize: 10, color: "var(--text-muted)" }}>DEPOSIT</div>
                <div>{formatUsdcAtomic(selectedChannel.deposit_atomic, { withSuffix: true })}</div>
              </div>
              <div>
                <div style={{ fontSize: 10, color: "var(--text-muted)" }}>SPENT / RESERVED</div>
                <div>
                  {formatUsdcAtomic(selectedChannel.spent_atomic)} /{" "}
                  {formatUsdcAtomic(selectedChannel.reserved_atomic)}
                </div>
              </div>
            </div>

            {detailFailure && (
              <DegradedStateBanner
                failures={[detailFailure]}
                onRetry={() => void fetchDetail(selectedChannel)}
                retrying={detailLoading}
                title="Unable to load channel receipts"
              />
            )}

            {detailLoading && !detail && (
              <div style={{ color: "var(--text-muted)", fontSize: 13 }}>Loading receipts…</div>
            )}

            {detail && (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <h4 style={{ margin: 0, fontSize: 13, color: "var(--text)" }}>
                  Recent Receipts ({detail.receipts.length})
                </h4>
                {detail.receipts.length === 0 ? (
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    No receipts recorded for this channel yet.
                  </div>
                ) : (
                  <div className="mc-table-scroll">
                    <table className="mc-data-table">
                      <thead>
                        <tr>
                          <th>Seq</th>
                          <th>Receipt ID</th>
                          <th>Endpoint</th>
                          <th>Amount</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.receipts.map((receipt) => (
                          <tr key={receipt.receipt_id}>
                            <td className="mono">#{receipt.sequence}</td>
                            <td className="mono" style={{ fontSize: 11 }}>
                              {receipt.receipt_id}
                            </td>
                            <td className="mono" style={{ fontSize: 11 }}>
                              {receipt.endpoint}
                            </td>
                            <td className="mono" style={{ color: "var(--green)" }}>
                              {formatUsdcAtomic(receipt.amount_atomic)}
                            </td>
                            <td className="mono" style={{ fontSize: 11, textTransform: "uppercase" }}>
                              {receipt.status}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
