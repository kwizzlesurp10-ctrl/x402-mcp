import { useCallback, useEffect, useMemo, useState } from "react";
import {
  api,
  extractApiFailure,
  type ApiEndpointFailure,
  type CityCatalogItem,
  type DemandReport,
  type DoctorCheck,
  type LedgerRow,
  type OsSnapshot,
  type OtelSummaryResponse,
  type PulseResponse,
  type SessionChannel,
  type StatsResponse,
  type SwarmAssessment,
  type SwarmProduct,
  type SwarmRevenue,
  type TelemetryResponse,
  type TimeWindow,
  type WalletResponse,
} from "./api/client";
import { ActiveStorefront } from "./components/ActiveStorefront";
import { BazaarResourceExplorer } from "./components/BazaarResourceExplorer";
import { ChainDistributionBar } from "./components/ChainDistributionBar";
import { CommandPalette } from "./components/CommandPalette";
import { DegradedStateBanner } from "./components/DegradedStateBanner";
import { EndpointPerformanceTable } from "./components/EndpointPerformanceTable";
import { ErrorCategoryBreakdown } from "./components/ErrorCategoryBreakdown";
import { ExecutiveKpiStrip } from "./components/ExecutiveKpiStrip";
import { FacilitatorLeaderboard } from "./components/FacilitatorLeaderboard";
import { FoundationTicker } from "./components/FoundationTicker";
import { Inspector402 } from "./components/Inspector402";
import { McpInstructions } from "./components/McpInstructions";
import { MissionProgress } from "./components/MissionProgress";
import { OnboardingTour } from "./components/OnboardingTour";
import { OperatorHeader } from "./components/OperatorHeader";
import { OsHealthPanel } from "./components/OsHealthPanel";
import { PanelHelp } from "./components/PanelHelp";
import { ParallaxProtocolHero } from "./components/ParallaxProtocolHero";
import { PulsePanel } from "./components/PulsePanel";
import { RateSparkline } from "./components/RateSparkline";
import { RevenueRailSplitChart } from "./components/RevenueRailSplitChart";
import { SellerWizard } from "./components/SellerWizard";
import { SessionChannelsInspector } from "./components/SessionChannelsInspector";
import { SwarmActivity } from "./components/SwarmActivity";
import { SwarmAssessmentPanel } from "./components/SwarmAssessmentPanel";
import { VirtualizedLedger } from "./components/VirtualizedLedger";
import { WalletPanel } from "./components/WalletPanel";
import { Bubble } from "./components/canvasui/Bubble";
import { explain } from "./glossary";
import { useSSE, type StreamEvent } from "./hooks/useSSE";
import { calculateFinances } from "./utils/finance";
import { downloadText, ledgerToCsv } from "./utils/ledger";
import { deriveMissionSteps } from "./utils/mission";
import { settledSlice } from "./utils/refreshLoad";
import { relativeTime } from "./utils/time";
import { formatUsdcAtomic } from "./utils/usdc";

const BUBBLE_COLOR_A: [number, number, number] = [0.2902, 0.4549, 0.7216];
const BUBBLE_COLOR_B: [number, number, number] = [0.4118, 0.4118, 0.4157];

type Density = "guided" | "standard" | "operator";
type ThemeMode = "dark" | "light";

function EmptyPanel({ title, action, command }: { title: string; action: string; command?: string }) {
  return (
    <div style={{ color: "var(--text-muted)", fontSize: 14 }}>
      <strong>{title}</strong>
      <p>{action}</p>
      {command && (
        <pre className="mono" style={{ background: "var(--surface-inset)", padding: 8, borderRadius: 8 }}>
          {command}
        </pre>
      )}
    </div>
  );
}

export default function App() {
  const [density, setDensity] = useState<Density>(() => (localStorage.getItem("density") as Density) || "standard");
  const [theme, setTheme] = useState<ThemeMode>(() =>
    localStorage.getItem("theme") === "light" ? "light" : "dark",
  );
  const [telemetryWindow, setTelemetryWindow] = useState<TimeWindow>("24h");
  const [otelSummary, setOtelSummary] = useState<OtelSummaryResponse | null>(null);
  const [sessionChannels, setSessionChannels] = useState<SessionChannel[] | null>(null);
  const [endpointFailures, setEndpointFailures] = useState<ApiEndpointFailure[]>([]);
  const [refreshing, setRefreshing] = useState(false);

  const [wizardOpen, setWizardOpen] = useState(false);
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [doctor, setDoctor] = useState<DoctorCheck[]>([]);
  const [spend, setSpend] = useState<LedgerRow[]>([]);
  const [revenue, setRevenue] = useState<LedgerRow[]>([]);
  const [wallet, setWallet] = useState<WalletResponse | null>(null);
  const [pulse, setPulse] = useState<PulseResponse | null>(null);
  const [os, setOs] = useState<OsSnapshot | null>(null);
  const [products, setProducts] = useState<SwarmProduct[]>([]);
  const [swarmRevenue, setSwarmRevenue] = useState<SwarmRevenue | null>(null);
  const [swarmAssessment, setSwarmAssessment] = useState<SwarmAssessment | null>(null);
  const [activity, setActivity] = useState<StreamEvent[]>([]);
  const [probeDone, setProbeDone] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [sellerOpen, setSellerOpen] = useState(false);
  const [prevCalls, setPrevCalls] = useState<number | null>(null);
  const [resetToast, setResetToast] = useState(false);
  const [rateHistory, setRateHistory] = useState<number[]>([]);
  const [missionOpen, setMissionOpen] = useState(false);
  const [ledgerFilterNetwork, setLedgerFilterNetwork] = useState("");
  const [ledgerFilterAgent, setLedgerFilterAgent] = useState("");
  const [tourOpen, setTourOpen] = useState(() => !localStorage.getItem("tourSeen"));
  const [telemetry, setTelemetry] = useState<TelemetryResponse | null>(null);
  const [storefrontCities, setStorefrontCities] = useState<CityCatalogItem[] | null>(null);
  const [storefrontDemand, setStorefrontDemand] = useState<DemandReport | null>(null);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const [
        otelRes,
        sessRes,
        sRes,
        dRes,
        spRes,
        revRes,
        wRes,
        prRes,
        srevRes,
        sassRes,
        telRes,
      ] = await Promise.allSettled([
        api.otelSummary(telemetryWindow),
        api.sessions(),
        api.stats(),
        api.doctor(),
        api.ledgerSpend(),
        api.ledgerRevenue(),
        api.wallet(),
        api.swarmProducts(),
        api.swarmRevenue(),
        api.swarmAssessment(),
        api.telemetry(),
      ]);

      const nextFailures: ApiEndpointFailure[] = [];

      if (otelRes.status === "fulfilled") {
        setOtelSummary(otelRes.value);
      } else {
        setOtelSummary(null);
        nextFailures.push(
          extractApiFailure(otelRes.reason, `/telemetry/summary?window=${telemetryWindow}`),
        );
      }

      if (sessRes.status === "fulfilled") {
        setSessionChannels(sessRes.value.channels);
      } else {
        setSessionChannels(null);
        nextFailures.push(extractApiFailure(sessRes.reason, "/sessions"));
      }

      const s = settledSlice(sRes);
      const d = settledSlice(dRes);
      const sp = settledSlice(spRes);
      const rev = settledSlice(revRes);
      const w = settledSlice(wRes);
      const pr = settledSlice(prRes);
      const srev = settledSlice(srevRes);
      const sass = settledSlice(sassRes);
      const tel = settledSlice(telRes);

      if (s.ok) setStats(s.value);
      else nextFailures.push(extractApiFailure(sRes.status === "rejected" ? sRes.reason : null, "/stats"));

      if (d.ok) setDoctor(d.value.checks);
      else nextFailures.push(extractApiFailure(dRes.status === "rejected" ? dRes.reason : null, "/doctor"));

      if (sp.ok) setSpend(sp.value);
      if (rev.ok) setRevenue(rev.value);
      if (w.ok) setWallet(w.value);
      if (pr.ok) setProducts(pr.value);
      if (srev.ok) setSwarmRevenue(srev.value);
      if (sass.ok) setSwarmAssessment(sass.value);

      if (tel.ok) setTelemetry(tel.value);
      else nextFailures.push(extractApiFailure(telRes.status === "rejected" ? telRes.reason : null, "/telemetry"));

      setEndpointFailures(nextFailures);

      api.pulse().then(setPulse).catch(() => {});
      api.os().then(setOs).catch(() => {});
      void Promise.allSettled([api.usCities(), api.demand()]).then(([cRes, demRes]) => {
        if (cRes.status === "fulfilled") setStorefrontCities(cRes.value.cities);
        if (demRes.status === "fulfilled") setStorefrontDemand(demRes.value);
      });

      if (s.ok) {
        const rateRemaining = s.value.agents.length
          ? Math.min(...s.value.agents.map((a) => a.rate_limit_remaining))
          : 10;
        setRateHistory((prev) => [...prev, rateRemaining].slice(-24));
        const totalCalls = s.value.agents.reduce((n, a) => n + a.calls_this_month, 0);
        if (prevCalls != null && totalCalls < prevCalls) {
          setResetToast(true);
          setTimeout(() => setResetToast(false), 5000);
        }
        setPrevCalls(totalCalls);
      }
      if (d.ok && !d.value.summary.ready) setWizardOpen(true);
    } finally {
      setRefreshing(false);
    }
  }, [telemetryWindow, prevCalls]);

  const onEvent = useCallback(
    (e: StreamEvent) => {
      setActivity((prev) => [e, ...prev].slice(0, 200));
      void refresh();
    },
    [refresh],
  );

  const { status: serverStatus, reconnect } = useSSE(true, onEvent);

  const handleRetryAll = useCallback(() => {
    reconnect();
    void refresh();
  }, [reconnect, refresh]);

  useEffect(() => {
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) void refresh();
    });
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  useEffect(() => {
    localStorage.setItem("density", density);
  }, [density]);

  useEffect(() => {
    localStorage.setItem("theme", theme);
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const finances = useMemo(() => calculateFinances(revenue, spend), [revenue, spend]);
  const netAtomic = finances.netMarginAtomic;
  const walletSepoliaAtomic = wallet?.balances.sepolia_usdc_atomic ?? null;

  const aggregatedErrorText = useMemo(
    () =>
      endpointFailures.length > 0
        ? endpointFailures.map((f) => `${f.endpoint} (${f.statusLabel})`).join("; ")
        : null,
    [endpointFailures],
  );

  const missionSteps = useMemo(
    () =>
      deriveMissionSteps({
        stats,
        spend,
        revenue,
        activity,
        apiError: aggregatedErrorText,
        liveOk: serverStatus === "connected" || serverStatus === "degraded",
        probeDone,
        walletSepoliaAtomic,
        doctor,
      }),
    [stats, spend, revenue, activity, aggregatedErrorText, serverStatus, probeDone, walletSepoliaAtomic, doctor],
  );

  const totalCalls = stats?.agents.reduce((n, a) => n + a.calls_this_month, 0) ?? 0;
  const quotaLimit = stats?.config.free_tier_monthly_quota ?? 500;
  const showPersistence = stats?.config.redis_mode === "memory";
  const actionsEnabled = import.meta.env.VITE_DASHBOARD_ACTIONS === "true";

  const scrollTo = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const paletteActions = useMemo(
    () => [
      { id: "kpis", label: "Go to executive KPI strip", run: () => scrollTo("panel-executive-kpis") },
      { id: "endpoints", label: "Go to endpoint & MCP performance", run: () => scrollTo("panel-endpoint-performance") },
      { id: "sessions", label: "Go to session channels inspector", run: () => scrollTo("panel-session-channels") },
      { id: "revenue-split", label: "Go to revenue & rail split chart", run: () => scrollTo("panel-revenue-rail-split") },
      { id: "errors", label: "Go to error category breakdown", run: () => scrollTo("panel-error-breakdown") },
      { id: "hero", label: "Go to net position", run: () => scrollTo("panel-hero") },
      { id: "wallet", label: "Go to wallet", run: () => scrollTo("panel-wallet") },
      { id: "os", label: "Go to host OS health", run: () => scrollTo("panel-os") },
      { id: "inspector", label: "Go to 402 Inspector", run: () => scrollTo("panel-inspector") },
      { id: "theme", label: "Toggle dark / light theme", run: () => setTheme((t) => (t === "dark" ? "light" : "dark")) },
      { id: "density-guided", label: "Density: Guided", run: () => setDensity("guided") },
      { id: "density-operator", label: "Density: Operator", run: () => setDensity("operator") },
      { id: "wizard", label: "Open setup wizard", run: () => setWizardOpen(true) },
      { id: "seller", label: "Open seller wizard", run: () => setSellerOpen(true) },
      { id: "filter-clear", label: "Clear ledger filters", run: () => { setLedgerFilterNetwork(""); setLedgerFilterAgent(""); } },
    ],
    [],
  );

  const finishTour = () => {
    localStorage.setItem("tourSeen", "1");
    setTourOpen(false);
    setWizardOpen(true);
  };

  const alerts: string[] = [];
  if (serverStatus === "disconnected") alerts.push("API disconnected");
  if (endpointFailures.length > 0) alerts.push(`${endpointFailures.length} degraded endpoint(s)`);
  if (os?.disk && os.disk.percent >= 70) alerts.push(`Disk at ${os.disk.percent.toFixed(0)}%`);

  return (
    <Bubble
      size={8}
      trail={2}
      follow={0.35}
      blend={2}
      speed={1.5}
      refraction={40}
      dispersion={1}
      frost={0}
      shine={0.05}
      rim={0.1}
      iridescence={0.3}
      intensity={0.15}
      colorA={BUBBLE_COLOR_A}
      colorB={BUBBLE_COLOR_B}
    >
      <div>
        {showPersistence && (
          <div
            style={{
              background: revenue.length ? "var(--red)" : "var(--amber)",
              color: "#000",
              padding: 8,
              textAlign: "center",
              fontWeight: 600,
              fontSize: 13,
            }}
          >
            In-memory store — replay &amp; quota state resets on restart. Set REDIS_URL before selling to real buyers.
          </div>
        )}
        {resetToast && (
          <div className="panel" style={{ margin: 8 }}>
            Server restarted — in-memory counters reset.
          </div>
        )}
        {serverStatus === "disconnected" && (
          <div className="panel" role="alert" style={{ margin: 8, borderColor: "var(--red)" }}>
            <strong style={{ color: "var(--red)" }}>Disconnected</strong>
            <p>
              Dashboard can&apos;t reach the server at {import.meta.env.VITE_PUBLIC_API_BASE_URL || "/api"}.
            </p>
            {aggregatedErrorText && (
              <p className="mono" style={{ color: "var(--text-muted)", fontSize: 12 }}>
                {aggregatedErrorText}
              </p>
            )}
            <button type="button" onClick={handleRetryAll} style={{ marginTop: 8 }}>
              Retry Connection
            </button>
          </div>
        )}

        <DegradedStateBanner
          failures={endpointFailures}
          onRetry={handleRetryAll}
          retrying={refreshing}
        />

        <OperatorHeader
          status={serverStatus}
          lastSync={otelSummary?.generated_at || pulse?.generated_at || null}
          netMarginAtomic={finances.netMarginAtomic}
          grossRevenueAtomic={finances.grossRevenueAtomic}
          spendAtomic={finances.spendAtomic}
          alerts={alerts}
          onRetry={handleRetryAll}
        />

        <div
          className="panel mc-header"
          style={{
            margin: "0 16px 16px 16px",
            display: "flex",
            gap: 16,
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            padding: "10px 24px",
          }}
        >
          <div className="mc-header-actions" style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <select
              value={density}
              onChange={(e) => setDensity(e.target.value as Density)}
              aria-label="Density mode"
              style={{
                background: "var(--surface-inset)",
                color: "var(--text)",
                border: "1px solid var(--border)",
                borderRadius: 6,
                padding: "5px 10px",
                fontSize: 12,
              }}
            >
              <option value="guided">Guided</option>
              <option value="standard">Standard</option>
              <option value="operator">Operator</option>
            </select>
            <button
              type="button"
              onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
              aria-label="Toggle color theme"
              style={{
                background: "var(--surface-inset)",
                border: "1px solid var(--border)",
                color: "var(--text)",
                padding: "6px 12px",
                borderRadius: 6,
                fontSize: 12,
                cursor: "pointer",
              }}
            >
              {theme === "dark" ? "Light mode" : "Dark mode"}
            </button>
            <button
              type="button"
              onClick={handleRetryAll}
              disabled={refreshing}
              style={{
                background: "var(--surface-inset)",
                border: "1px solid var(--border)",
                color: "var(--text)",
                padding: "6px 12px",
                borderRadius: 6,
                fontSize: 12,
                cursor: refreshing ? "wait" : "pointer",
              }}
            >
              {refreshing ? "Refreshing…" : "Refresh"}
            </button>
            <button
              type="button"
              onClick={() => setWizardOpen(true)}
              style={{
                background: "var(--surface-inset)",
                border: "1px solid var(--border)",
                color: "var(--text)",
                padding: "6px 14px",
                borderRadius: 6,
                fontSize: 12,
                cursor: "pointer",
              }}
            >
              Setup
            </button>
            <button
              type="button"
              onClick={() => setSellerOpen(true)}
              style={{
                background: "linear-gradient(135deg, var(--neon-cyan), var(--base))",
                border: "none",
                color: "#000",
                fontWeight: 700,
                padding: "6px 16px",
                borderRadius: 6,
                fontSize: 12,
                cursor: "pointer",
              }}
            >
              Sell
            </button>
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="mono hide-mobile"
              style={{
                background: "var(--surface-inset)",
                border: "1px solid var(--border)",
                color: "var(--text-muted)",
                padding: "6px 12px",
                borderRadius: 6,
                fontSize: 12,
                cursor: "pointer",
              }}
            >
              ⌘K
            </button>
            <button
              type="button"
              onClick={() => setMissionOpen((v) => !v)}
              style={{
                background: "var(--surface-inset)",
                border: "1px solid var(--border)",
                color: "var(--text)",
                padding: "6px 14px",
                borderRadius: 6,
                fontSize: 12,
                cursor: "pointer",
              }}
            >
              Mission
            </button>
            <button
              type="button"
              onClick={() => setTourOpen(true)}
              className="hide-mobile"
              style={{
                background: "var(--surface-inset)",
                border: "1px solid var(--border)",
                color: "var(--text)",
                padding: "6px 14px",
                borderRadius: 6,
                fontSize: 12,
                cursor: "pointer",
              }}
            >
              Tour
            </button>
          </div>
        </div>

        <MissionProgress
          steps={missionSteps}
          open={missionOpen}
          onToggle={() => setMissionOpen((v) => !v)}
        />

        {wizardOpen && (
          <div
            style={{
              position: "fixed",
              inset: 0,
              background: "rgba(0,0,0,0.7)",
              zIndex: 10,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
            role="dialog"
            aria-label="Setup wizard"
          >
            <div className="panel mc-modal-panel" style={{ width: 520, maxHeight: "80vh", overflow: "auto" }}>
              <h2>First-run setup</h2>
              <p style={{ color: "var(--text-muted)" }}>Complete these checks before going live.</p>
              <ul style={{ listStyle: "none", padding: 0 }}>
                {doctor.map((c) => (
                  <li key={c.id} style={{ marginBottom: 12 }}>
                    <span
                      style={{
                        color:
                          c.status === "pass"
                            ? "var(--green)"
                            : c.status === "fail"
                              ? "var(--red)"
                              : "var(--amber)",
                      }}
                    >
                      {c.status.toUpperCase()}
                    </span>{" "}
                    <strong>{c.name}</strong>: {c.message}
                    {c.fix && (
                      <pre className="mono" style={{ fontSize: 12 }}>
                        {c.fix}
                      </pre>
                    )}
                  </li>
                ))}
              </ul>
              <button type="button" onClick={() => setWizardOpen(false)}>
                Continue to dashboard
              </button>
            </div>
          </div>
        )}

        <div className="mc-ticker-wrap hide-mobile" style={{ padding: "0 16px" }}>
          <FoundationTicker />
        </div>

        <main className="grid-12">
          {/* 1. Executive KPI Strip (Dual-Rail Revenue, Release Rate, Invariant Health Pill) */}
          <ExecutiveKpiStrip
            window={telemetryWindow}
            onWindowChange={setTelemetryWindow}
            summary={otelSummary}
            loading={refreshing}
          />

          {/* 4. Revenue & Rail Split Visualization + 5. Error Category Breakdown */}
          <RevenueRailSplitChart
            points={otelSummary?.timeseries ?? null}
            window={telemetryWindow}
            loading={refreshing}
          />
          <ErrorCategoryBreakdown
            errors={otelSummary?.errors ?? null}
            window={telemetryWindow}
          />

          {/* 2. Endpoint & MCP Tool Performance Table (with SLO breach highlights) */}
          <EndpointPerformanceTable
            endpoints={otelSummary?.endpoints ?? null}
            loading={refreshing}
          />

          {/* 3. Session Channels Inspector (with safe read-only receipt drawer) */}
          <SessionChannelsInspector
            channels={sessionChannels}
            loading={refreshing}
            onLoadDetail={(channelId) => api.sessionDetail(channelId)}
          />

          {/* Secondary Operational Surfaces */}
          <div className="hide-mobile" style={{ gridColumn: "span 12" }}>
            <ParallaxProtocolHero telemetry={telemetry} />
          </div>

          <div className="hide-mobile" style={{ display: "contents" }}>
            <ChainDistributionBar density={density} revenueRows={revenue} />
            <BazaarResourceExplorer
              density={density}
              products={products}
              revenueRows={revenue}
              payTo={stats?.config.pay_to_address}
            />
            <FacilitatorLeaderboard density={density} telemetry={telemetry} />
          </div>

          <section id="panel-hero" className="panel" style={{ gridColumn: "span 3" }}>
            <h3>
              {density === "guided" ? "Money left after costs" : "Net position"}
              <PanelHelp term="net" title="Net position" />
            </h3>
            <div
              className="mono"
              style={{ fontSize: 32, color: netAtomic >= 0 ? "var(--green)" : "var(--usdc)" }}
            >
              {formatUsdcAtomic(netAtomic)}
            </div>
            {netAtomic < 0 && (
              <div style={{ marginTop: 8 }}>
                <div style={{ height: 6, background: "var(--border)", borderRadius: 4 }}>
                  <div
                    style={{
                      width: `${Math.min(100, Math.abs(netAtomic) / 100_000)}%`,
                      height: "100%",
                      background: "var(--amber)",
                    }}
                  />
                </div>
                <small>
                  Break-even: sell ~{Math.ceil(Math.abs(netAtomic) / 850_000)} calls at $0.85 (or ~
                  {Math.ceil(Math.abs(netAtomic) / 10_000)} at $0.01)
                </small>
              </div>
            )}
            {netAtomic >= 0 && revenue.length > 0 && (
              <small style={{ color: "var(--green)" }}>Self-sustaining</small>
            )}
          </section>

          <section className="panel" style={{ gridColumn: "span 3" }}>
            <h3>
              Quota <PanelHelp term="quota" title="Quota" />
            </h3>
            {totalCalls === 0 ? (
              <EmptyPanel
                title="No calls yet"
                action="Run your first free discovery."
                command="discover_services via MCP"
              />
            ) : (
              <>
                <div className="mono">
                  {totalCalls} / {quotaLimit}
                </div>
                <div style={{ height: 8, background: "var(--border)", borderRadius: 4, marginTop: 8 }}>
                  <div
                    style={{
                      width: `${Math.min(100, (totalCalls / quotaLimit) * 100)}%`,
                      height: "100%",
                      background: totalCalls / quotaLimit >= 0.8 ? "var(--amber)" : "var(--usdc)",
                    }}
                  />
                </div>
              </>
            )}
          </section>

          <section id="panel-wallet" className="panel hide-mobile" style={{ gridColumn: "span 3" }}>
            <h3>
              Wallet <PanelHelp term="atomic units" title="Wallet" />
            </h3>
            <WalletPanel wallet={wallet} density={density} />
          </section>

          <section className="panel hide-mobile" style={{ gridColumn: "span 3" }}>
            <h3>
              Rate <PanelHelp term="quota" title="Rate limit" />
            </h3>
            <RateSparkline series={rateHistory} />
            <div className="mono">{stats?.agents[0]?.rate_limit_remaining ?? "—"} / min left</div>
          </section>

          <div className="hide-mobile" style={{ display: "contents" }}>
            <OsHealthPanel os={os} />
            <McpInstructions />
            <ActiveStorefront
              products={products}
              revenueRows={revenue}
              activityEvents={activity}
              cities={storefrontCities}
              demand={storefrontDemand}
            />
          </div>

          <SwarmAssessmentPanel assessment={swarmAssessment} density={density} />

          <section id="panel-activity" className="panel" style={{ gridColumn: "span 8" }}>
            <h3>Activity</h3>
            {activity.length === 0 ? (
              <EmptyPanel title="Quiet" action="Tool calls appear here via SSE." />
            ) : (
              <ul style={{ listStyle: "none", padding: 0, maxHeight: 240, overflow: "auto" }}>
                {activity.map((e, i) => (
                  <li key={i} className="mono" style={{ fontSize: 12, marginBottom: 4 }}>
                    <span title={e.ts}>{relativeTime(e.ts)}</span> [{e.agent_id}] {e.tool} →{" "}
                    {String((e.meta as { quota_remaining?: number })?.quota_remaining ?? "—")}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="panel hide-mobile" style={{ gridColumn: "span 4" }}>
            <h3>Agent lanes</h3>
            {["scout", "warden", "treasurer", "archivist", "merchant", "sovereign"].map((lane) => {
              const agent = stats?.agents.find((a) => a.agent_id.startsWith(lane));
              return (
                <div key={lane} style={{ marginBottom: 8 }}>
                  <strong>{lane}</strong>{" "}
                  <span className="mono">{agent?.calls_this_month ?? 0} calls</span>
                </div>
              );
            })}
          </section>

          {density === "operator" && (
            <>
              <div className="hide-mobile" style={{ display: "contents" }}>
                <PulsePanel pulse={pulse} />
                <SwarmActivity events={activity} products={products} revenue={swarmRevenue ?? undefined} />
              </div>
              <section id="panel-spend" className="panel hide-mobile" style={{ gridColumn: "span 6" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <h3 style={{ margin: 0 }}>Spend ledger</h3>
                  {spend.length > 0 && (
                    <button
                      type="button"
                      onClick={() => downloadText("spend.csv", ledgerToCsv(spend), "text/csv")}
                    >
                      CSV
                    </button>
                  )}
                </div>
                {spend.length === 0 ? (
                  <EmptyPanel
                    title="Nothing spent"
                    action="Good. Try a $0 testnet fetch first."
                    command="pay_and_fetch on Sepolia"
                  />
                ) : (
                  <VirtualizedLedger
                    rows={spend}
                    kind="spend"
                    filterNetwork={ledgerFilterNetwork || undefined}
                    filterAgent={ledgerFilterAgent || undefined}
                  />
                )}
              </section>
              <section id="panel-revenue" className="panel hide-mobile" style={{ gridColumn: "span 6" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <h3 style={{ margin: 0 }}>Revenue ledger</h3>
                  {revenue.length > 0 && (
                    <button
                      type="button"
                      onClick={() =>
                        downloadText("revenue.jsonl", revenue.map((r) => JSON.stringify(r)).join("\n"), "application/jsonl")
                      }
                    >
                      JSONL
                    </button>
                  )}
                </div>
                {revenue.length === 0 ? (
                  <EmptyPanel title="No revenue yet" action="Build seller requirements and verify a payment." />
                ) : (
                  <VirtualizedLedger
                    rows={revenue}
                    kind="revenue"
                    filterNetwork={ledgerFilterNetwork || undefined}
                    filterAgent={ledgerFilterAgent || undefined}
                  />
                )}
              </section>
              <section id="panel-inspector" className="panel hide-mobile" style={{ gridColumn: "span 12" }}>
                <Inspector402 onProbed={(r) => setProbeDone(r != null && !("error" in (r ?? {})))} />
              </section>
            </>
          )}
        </main>

        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          actions={paletteActions}
          receiveAddress={wallet?.receive_address}
          vaultAddress={wallet?.vault_address}
        />

        <SellerWizard
          open={sellerOpen}
          onClose={() => setSellerOpen(false)}
          netAtomic={netAtomic}
          actionsEnabled={actionsEnabled}
        />

        {tourOpen && <OnboardingTour onDone={finishTour} />}

        {density !== "operator" && (
          <footer style={{ padding: 16, color: "var(--text-muted)", fontSize: 12 }}>
            <span>
              Listed on{" "}
              <a
                href="https://24klabs.ai/listing/us-city-open-data-compliance-network"
                target="_blank"
                rel="noopener noreferrer"
                style={{ color: "var(--neon-cyan)" }}
              >
                24K Labs
              </a>
              .
            </span>{" "}
            Glossary: {explain("402")}
          </footer>
        )}
      </div>
    </Bubble>
  );
}
