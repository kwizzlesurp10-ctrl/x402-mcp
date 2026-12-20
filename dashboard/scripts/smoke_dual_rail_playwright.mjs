import { spawn } from "node:child_process";
import { chromium } from "playwright";

const PORT = 4179;
const BASE_URL = `http://127.0.0.1:${PORT}`;
const CANONICAL_PAY_TO = "0x0d25A44f74868eCE53B305C97139CF4B62963410";

const LIVE_SUMMARY = {
  window: "24h",
  generated_at: "2026-12-19T18:00:00Z",
  kpis: {
    total_revenue_atomic: "15760000",
    eip3009_revenue_atomic: "10760000",
    session_revenue_atomic: "5000000",
    total_calls: 1576,
    eip3009_calls: 1076,
    session_calls: 500,
    request_success_rate: 0.994,
    reservation_release_rate: 1.0,
    active_session_channels: 6,
    p95_verification_latency_ms: 142,
  },
  invariants: {
    pay_to_address: CANONICAL_PAY_TO,
    pay_to_matches: true,
    replay_store_status: "healthy",
    chain_id: "eip155:8453",
    checked_at: "2026-12-19T18:00:00Z",
  },
  endpoints: [
    {
      id: "city-mn",
      route: "/us/mn/property-check",
      kind: "http",
      rail_mix: { eip3009_calls: 80, session_calls: 20 },
      calls: 100,
      revenue_atomic: "1000000",
      p50_ms: 112,
      p95_ms: 340,
      p99_ms: 580,
      error_rate: 0.005,
      schema_valid_rate: 0.999,
      last_seen: "2026-12-19T17:58:00Z",
    },
    {
      id: "mcp-city-check",
      route: "mcp:city.check",
      kind: "mcp",
      rail_mix: { eip3009_calls: 15, session_calls: 85 },
      calls: 100,
      revenue_atomic: "2500000",
      p50_ms: 820,
      p95_ms: 2350,
      p99_ms: 3100,
      error_rate: 0.031,
      schema_valid_rate: 0.975,
      last_seen: "2026-12-19T17:59:00Z",
    },
  ],
  timeseries: [
    {
      bucket_start: "2026-12-19T14:00:00Z",
      label: "14:00",
      eip3009_calls: 42,
      session_calls: 18,
      eip3009_revenue_atomic: "420000",
      session_revenue_atomic: "180000",
    },
    {
      bucket_start: "2026-12-19T16:00:00Z",
      label: "16:00",
      eip3009_calls: 58,
      session_calls: 35,
      eip3009_revenue_atomic: "580000",
      session_revenue_atomic: "350000",
    },
    {
      bucket_start: "2026-12-19T18:00:00Z",
      label: "18:00",
      eip3009_calls: 70,
      session_calls: 50,
      eip3009_revenue_atomic: "700000",
      session_revenue_atomic: "500000",
    },
  ],
  errors: [
    { category: "payment_invalid", count: 7 },
    { category: "replay_detected", count: 2 },
    { category: "upstream_timeout", count: 4 },
    { category: "schema_mismatch", count: 1 },
  ],
};

const LIVE_SESSIONS = {
  generated_at: "2026-12-19T18:00:00Z",
  channels: [
    {
      channel_id: "ch_smoke_001",
      payer: "0x1234567890abcdef1234567890abcdef12345678",
      status: "active",
      network: "eip155:8453",
      deposit_atomic: "10000000",
      spent_atomic: "3500000",
      reserved_atomic: "500000",
      remaining_atomic: "6000000",
      expires_at: "2026-12-20T18:00:00Z",
      scopes: ["city.check", "/us/mn/property-check"],
    },
  ],
};

const LIVE_CHANNEL_DETAIL = {
  channel: {
    ...LIVE_SESSIONS.channels[0],
    bearer_token: "SHOULD_BE_STRIPPED_BY_ZOD",
  },
  receipts: [
    {
      receipt_id: "rcpt_smoke_101",
      sequence: 101,
      endpoint: "/us/mn/property-check",
      amount_atomic: "10000",
      status: "settled",
      created_at: "2026-12-19T17:56:00Z",
      raw_signature: "0xSHOULD_BE_STRIPPED",
    },
  ],
};

async function waitForServer(url, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      /* retry */
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function runScenario(browser, { name, viewport, mode }) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();

  // Suppress onboarding tour modal for smoke assertions
  await page.addInitScript(() => {
    window.localStorage.setItem("tourSeen", "1");
  });

  const consoleErrors = [];
  const pageErrors = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });

  await page.route("**/*", async (route) => {
    const reqUrl = new URL(route.request().url());
    if (reqUrl.origin !== BASE_URL && !reqUrl.hostname.includes("onrender.com")) {
      return route.fulfill({ status: 200, contentType: "text/css", body: "" });
    }
    if (reqUrl.origin === BASE_URL && (reqUrl.pathname === "/" || reqUrl.pathname.startsWith("/assets/"))) {
      return route.continue();
    }
    const p = reqUrl.pathname;
    if (p === "/favicon.ico") {
      return route.fulfill({ status: 204, body: "" });
    }
    if (p.endsWith("/events")) {
      return route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: 'data: {"type":"heartbeat","ts":"2026-12-19T18:00:00Z"}\n\n',
      });
    }
    if (mode === "degraded") {
      if (p.includes("/sessions")) {
        return route.fulfill({ status: 401, contentType: "application/json", body: '{"detail":"Unauthorized"}' });
      }
      return route.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"Gateway telemetry unavailable"}' });
    }
    if (p.includes("/telemetry/summary")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(LIVE_SUMMARY) });
    }
    if (p.includes("/sessions/ch_smoke_001")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(LIVE_CHANNEL_DETAIL) });
    }
    if (p.endsWith("/sessions")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(LIVE_SESSIONS) });
    }
    if (p.endsWith("/stats")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          agents: [],
          config: {
            has_pay_to: true,
            has_buyer_key: true,
            redis_mode: "redis",
            network: "eip155:8453",
            free_tier_monthly_quota: 500,
            pro_tier_price: "$5",
            x402_default_network: "eip155:8453",
            pay_to_address: CANONICAL_PAY_TO,
          },
        }),
      });
    }
    if (p.endsWith("/doctor")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ checks: [], summary: { ready: true, fail: 0 } }),
      });
    }
    if (p.endsWith("/telemetry")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ total_volume_usdc: 15.76, total_transactions: 1576, facilitators: [], uptime_pct: 100 }),
      });
    }
    if (p.endsWith("/wallet")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          receive_address: CANONICAL_PAY_TO,
          vault_address: null,
          balances: { sepolia_usdc_atomic: 0, mainnet_usdc_atomic: 15760000 },
          faucet_url: "https://faucet.circle.com",
          network: "eip155:8453",
          note: "live",
        }),
      });
    }
    if (p.includes("/ledger/") || p.endsWith("/swarm/products")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    }
    if (p.endsWith("/us/cities")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: '{"network":"eip155:8453","price":"$0.01","cities":[]}' });
    }
    if (p.endsWith("/demand")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: '{"resources":[]}' });
    }
    if (p.endsWith("/pulse")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          generated_at: "2026-12-19T18:00:00Z",
          chain: { name: "Base", network: "eip155:8453" },
          latest_block: 24500000,
          eth_price_usd: 3120,
          network: { block_time_s: 2, tps_est: 40, gas_limit: 240000000, gas_target: 120000000 },
          fees: { base_fee_gwei: 0.02, priority_fee_gwei: 0.001, next_base_fee_gwei: 0.02, next_base_fee_change_pct: 0 },
          utilization: { now_pct: 40, avg_pct: 42, trend: "flat", headroom_x: 2.5, series_pct: [40, 42] },
          settlement_cost: { eth_transfer: { usd: 0.001 }, erc20_usdc_transfer: { usd: 0.003 }, x402_settle: { usd: 0.004 } },
          assessment: { congestion: "low", verdict: "SETTLE_NOW", rationale: "Normal", window: "Now" },
        }),
      });
    }
    if (p.endsWith("/os")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ts: "2026-12-19T18:00:00Z",
          status: "ok",
          concerns: [],
          cpu: { percent: 12, cores_logical: 4, cores_physical: 2, load_avg: [0.2, 0.2, 0.2] },
          memory: { total_mb: 2048, available_mb: 1400, percent: 31.6 },
          swap: { total_mb: 0, used_mb: 0, percent: 0 },
          disk: { path: "/", total_gb: 20, free_gb: 15, percent: 25 },
          network: null,
          process: null,
          system: { platform: "Linux", python: "3.13", process_count: 10, uptime_seconds: 3600 },
        }),
      });
    }
    if (p.endsWith("/swarm/revenue")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          total_spend_usdc: 0,
          total_revenue_usdc: 15.76,
          realized_margin_usdc: 15.76,
          ltv_cac: null,
          target_ltv_cac: 3,
          listed_count: 0,
          sold_count: 0,
          products: [],
          source_scores: [],
          recommendations: [],
        }),
      });
    }
    if (p.endsWith("/swarm/assessment")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          generated_at: "2026-12-19T18:00:00Z",
          signals: {},
          profit_routes: [],
          recommended_route: { id: "none", name: "Live", priority_score: 0, why: "", next_action: "" },
          backlog: [],
          immediate_technical_actions: [],
          human_gates: [],
          scoring_model: { weights: {}, note: "" },
        }),
      });
    }
    return route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
  });

  await page.goto(BASE_URL, { waitUntil: "networkidle" });

  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));

  if (mode === "live") {
    await page.getByTestId("kpi-total-revenue").waitFor({ state: "visible" });
    const revText = await page.getByTestId("kpi-total-revenue").textContent();
    const pillText = await page.getByTestId("invariant-health-pill").textContent();
    if (revText !== "$15.76 USDC") throw new Error(`[${name}] unexpected revenue: ${revText}`);
    if (!pillText?.includes("INVARIANTS: VERIFIED")) throw new Error(`[${name}] unexpected invariant pill: ${pillText}`);

    // Verify SLO breach badge visible
    const sloVisible = await page.getByText("SLO BREACH").first().isVisible();
    if (!sloVisible) throw new Error(`[${name}] SLO BREACH badge not visible`);

    // Open session channel read-only drawer & confirm secret stripping
    await page.getByRole("button", { name: "Inspect" }).first().click();
    await page.getByText("rcpt_smoke_101").waitFor({ state: "visible" });
    const bodyText = await page.locator("body").textContent();
    if (bodyText?.includes("SHOULD_BE_STRIPPED")) {
      throw new Error(`[${name}] secret field leaked into DOM!`);
    }
    await page.getByRole("button", { name: "Close channel detail drawer" }).click();
  } else {
    const banner = page.getByTestId("degraded-state-banner");
    await banner.waitFor({ state: "visible" });
    const bannerText = await banner.textContent();
    if (!bannerText?.includes("HTTP 503") || !bannerText?.includes("HTTP 401")) {
      throw new Error(`[${name}] degraded banner missing expected HTTP 503/401: ${bannerText}`);
    }
    const revText = await page.getByTestId("kpi-total-revenue").textContent();
    if (revText !== "—") throw new Error(`[${name}] expected '—' on degraded revenue, got: ${revText}`);
  }

  // Filter out expected browser network 401/503 resource-load logs during degraded mode
  const unexpectedConsoleErrors = consoleErrors.filter(
    (msg) => !(mode === "degraded" && msg.includes("Failed to load resource")),
  );
  if (unexpectedConsoleErrors.length > 0 || pageErrors.length > 0) {
    throw new Error(
      `[${name}] consoleErrors=${JSON.stringify(unexpectedConsoleErrors)} pageErrors=${JSON.stringify(pageErrors)}`,
    );
  }
  if (metrics.scrollWidth > metrics.clientWidth + 2) {
    throw new Error(`[${name}] horizontal overflow detected: scrollWidth=${metrics.scrollWidth} > clientWidth=${metrics.clientWidth}`);
  }

  console.log(
    `PASS ${name}: viewport=${viewport.width}x${viewport.height}, overflow=0px (${metrics.scrollWidth}/${metrics.clientWidth}), consoleErrors=0, pageErrors=0`,
  );
  await context.close();
}

const preview = spawn("pnpm", ["preview", "--port", String(PORT), "--strictPort", "--host", "127.0.0.1"], {
  stdio: "ignore",
});

try {
  await waitForServer(BASE_URL);
  const browser = await chromium.launch({ headless: true });
  try {
    await runScenario(browser, { name: "desktop-live", viewport: { width: 1440, height: 900 }, mode: "live" });
    await runScenario(browser, { name: "mobile-live", viewport: { width: 390, height: 844 }, mode: "live" });
    await runScenario(browser, { name: "desktop-degraded", viewport: { width: 1440, height: 900 }, mode: "degraded" });
    await runScenario(browser, { name: "mobile-degraded", viewport: { width: 390, height: 844 }, mode: "degraded" });
  } finally {
    await browser.close();
  }
} finally {
  preview.kill("SIGTERM");
}
