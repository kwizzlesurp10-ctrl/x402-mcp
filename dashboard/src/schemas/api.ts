import { z } from "zod";

/** Canonical Base mainnet USDC receive address & CAIP-2 chain ID invariants. */
export const CANONICAL_PAY_TO = "0x0d25A44f74868eCE53B305C97139CF4B62963410";
export const CANONICAL_CHAIN_ID = "eip155:8453";

export const TimeWindowSchema = z.enum(["24h", "7d", "30d"]);
export type TimeWindow = z.infer<typeof TimeWindowSchema>;

/**
 * Strict integer micro-USDC atomic unit validator.
 * Accepts non-negative safe integers or canonical unsigned integer decimal strings
 * (e.g. 0, 1, 10000, "1000000000") and normalizes to canonical decimal string for BigInt safety.
 * Rejects floats, NaN, negative values, and non-numeric strings.
 */
export const AtomicUsdcSchema = z.union([
  z
    .number()
    .int("Atomic USDC must be an integer")
    .nonnegative("Atomic USDC must be non-negative")
    .refine((n) => Number.isSafeInteger(n), "Atomic USDC integer exceeds safe number range; pass string")
    .transform((n) => String(n)),
  z
    .string()
    .trim()
    .regex(/^\d+$/, "Atomic USDC string must be a non-negative integer"),
]);
export type AtomicUsdcString = z.infer<typeof AtomicUsdcSchema>;

export const RailKindSchema = z
  .enum(["x402-eip3009", "x402-session", "eip3009_per_request", "session_channel"])
  .transform((val): "x402-eip3009" | "x402-session" => {
    if (val === "eip3009_per_request" || val === "x402-eip3009") return "x402-eip3009";
    return "x402-session";
  });
export type RailKind = z.infer<typeof RailKindSchema>;

export const ERROR_CATEGORIES = [
  "payment_invalid",
  "replay_detected",
  "scope_denied",
  "upstream_timeout",
  "schema_mismatch",
  "internal_error",
] as const;

export const ErrorCategorySchema = z.enum(ERROR_CATEGORIES);
export type ErrorCategory = z.infer<typeof ErrorCategorySchema>;

export const InvariantHealthSchema = z.object({
  pay_to_address: z
    .string()
    .regex(/^0x[a-fA-F0-9]{40}$/, "pay_to_address must be a valid 20-byte EVM hex address"),
  expected_pay_to_address: z
    .string()
    .regex(/^0x[a-fA-F0-9]{40}$/)
    .optional(),
  pay_to_matches: z.boolean(),
  replay_store_status: z.enum(["healthy", "degraded", "memory", "unavailable"]),
  replay_store_backend: z.enum(["redis", "memory", "unknown"]).optional(),
  chain_id: z.string().min(1),
  checked_at: z.string().min(1),
});
export type InvariantHealth = z.infer<typeof InvariantHealthSchema>;

export const EndpointMetricSchema = z.object({
  id: z.string().min(1),
  route: z.string().min(1),
  kind: z.enum(["http", "mcp"]),
  rail_mix: z.object({
    eip3009_calls: z.number().int().nonnegative(),
    session_calls: z.number().int().nonnegative(),
  }),
  calls: z.number().int().nonnegative(),
  revenue_atomic: AtomicUsdcSchema,
  p50_ms: z.number().finite().nonnegative(),
  p95_ms: z.number().finite().nonnegative(),
  p99_ms: z.number().finite().nonnegative(),
  error_rate: z.number().finite().min(0).max(1),
  schema_valid_rate: z.number().finite().min(0).max(1),
  last_seen: z.string().min(1),
});
export type EndpointMetric = z.infer<typeof EndpointMetricSchema>;

export const RevenueTimeseriesPointSchema = z.object({
  bucket_start: z.string().min(1),
  label: z.string().min(1),
  eip3009_calls: z.number().int().nonnegative(),
  session_calls: z.number().int().nonnegative(),
  eip3009_revenue_atomic: AtomicUsdcSchema,
  session_revenue_atomic: AtomicUsdcSchema,
});
export type RevenueTimeseriesPoint = z.infer<typeof RevenueTimeseriesPointSchema>;

export const ErrorCategoryCountSchema = z.object({
  category: ErrorCategorySchema,
  count: z.number().int().nonnegative(),
  last_seen: z.string().nullable().optional(),
  logs_url: z.string().min(1).optional(),
  runbook_url: z.string().min(1).optional(),
});
export type ErrorCategoryCount = z.infer<typeof ErrorCategoryCountSchema>;

export const OtelSummaryKpisSchema = z.object({
  total_revenue_atomic: AtomicUsdcSchema,
  eip3009_revenue_atomic: AtomicUsdcSchema,
  session_revenue_atomic: AtomicUsdcSchema,
  total_calls: z.number().int().nonnegative(),
  eip3009_calls: z.number().int().nonnegative(),
  session_calls: z.number().int().nonnegative(),
  request_success_rate: z.number().finite().min(0).max(1),
  reservation_release_rate: z.number().finite().min(0).max(1),
  active_session_channels: z.number().int().nonnegative(),
  p95_verification_latency_ms: z.number().finite().nonnegative(),
});
export type OtelSummaryKpis = z.infer<typeof OtelSummaryKpisSchema>;

export const OtelSummaryResponseSchema = z.object({
  window: TimeWindowSchema,
  generated_at: z.string().min(1),
  kpis: OtelSummaryKpisSchema,
  invariants: InvariantHealthSchema,
  endpoints: z.array(EndpointMetricSchema),
  timeseries: z.array(RevenueTimeseriesPointSchema),
  errors: z.array(ErrorCategoryCountSchema),
});
export type OtelSummaryResponse = z.infer<typeof OtelSummaryResponseSchema>;

/**
 * Read-only receipt record. Unknown keys (such as bearer_token or raw_signature)
 * are stripped at parse time so sensitive credentials can never enter UI state.
 */
export const SessionReceiptSchema = z.object({
  receipt_id: z.string().min(1),
  sequence: z.number().int().nonnegative(),
  endpoint: z.string().min(1),
  amount_atomic: AtomicUsdcSchema,
  status: z.enum(["settled", "released", "reserved", "failed"]),
  created_at: z.string().min(1),
});
export type SessionReceipt = z.infer<typeof SessionReceiptSchema>;

/**
 * Session channel summary. Sensitive fields (bearer_token, session_token,
 * raw_signature, private_key) are never modeled and are stripped on parse.
 */
export const SessionChannelSchema = z.object({
  channel_id: z.string().min(1),
  payer: z.string().min(1),
  status: z.enum(["open", "active", "closing", "closed", "expired", "revoked"]),
  network: z.string().min(1),
  deposit_atomic: AtomicUsdcSchema,
  spent_atomic: AtomicUsdcSchema,
  reserved_atomic: AtomicUsdcSchema,
  remaining_atomic: AtomicUsdcSchema.optional(),
  expires_at: z.string().min(1),
  scopes: z.array(z.string()),
  sequence: z.number().int().nonnegative().optional(),
  created_at: z.string().optional(),
});
export type SessionChannel = z.infer<typeof SessionChannelSchema>;

export const SessionChannelsResponseSchema = z.object({
  generated_at: z.string().min(1),
  channels: z.array(SessionChannelSchema),
});
export type SessionChannelsResponse = z.infer<typeof SessionChannelsResponseSchema>;

export const SessionChannelDetailResponseSchema = z.object({
  channel: SessionChannelSchema,
  receipts: z.array(SessionReceiptSchema),
});
export type SessionChannelDetailResponse = z.infer<typeof SessionChannelDetailResponseSchema>;

/** Existing backend endpoint schemas validated strictly at runtime. */
export const FacilitatorInfoSchema = z.object({
  id: z.string().min(1),
  name: z.string().min(1),
  url: z.string().min(1),
  uptime: z.string().min(1),
  avgLatencyMs: z.number().finite().nonnegative(),
  feeRate: z.string().optional(),
  supportedSchemes: z.array(z.string()),
  chains: z.array(z.string()),
  status: z.enum(["active", "degraded", "syncing"]),
});

export const TelemetryResponseSchema = z.object({
  total_volume_usdc: z.number().finite().nonnegative(),
  total_transactions: z.number().int().nonnegative(),
  facilitators: z.array(FacilitatorInfoSchema),
  uptime_pct: z.number().finite().min(0).max(100),
});

export const StatsResponseSchema = z.object({
  agents: z.array(
    z.object({
      agent_id: z.string(),
      tier: z.string(),
      calls_this_month: z.number().int().nonnegative(),
      quota_remaining: z.number().int().nonnegative(),
      quota_warning: z.boolean(),
      rate_limit_remaining: z.number().int().nonnegative(),
      tool_credits_remaining: z.number().int().nonnegative(),
    }),
  ),
  config: z.object({
    has_pay_to: z.boolean(),
    has_buyer_key: z.boolean(),
    redis_mode: z.string(),
    network: z.string(),
    free_tier_monthly_quota: z.number().int().nonnegative(),
    pro_tier_price: z.string(),
    x402_default_network: z.string(),
    has_ownership_proofs: z.boolean().optional(),
    ownership_proofs_count: z.number().int().nonnegative().optional(),
    pay_to_address: z.string().optional(),
  }),
});

export const HealthResponseSchema = z.object({
  status: z.string(),
  service: z.string(),
  x402_facilitator: z.string(),
  x402_facilitator_network: z.string(),
  wallet_configured: z.boolean(),
  pay_to_configured: z.boolean(),
  ownership_proofs_configured: z.boolean().optional(),
});

export const DoctorResponseSchema = z.object({
  checks: z.array(
    z.object({
      id: z.string(),
      name: z.string(),
      status: z.enum(["pass", "fail", "warn", "skip"]),
      message: z.string(),
      fix: z.string().optional(),
    }),
  ),
  summary: z.object({
    ready: z.boolean(),
    fail: z.number().int().nonnegative().optional(),
  }),
});

export const WalletResponseSchema = z.object({
  receive_address: z.string().nullable(),
  vault_address: z.string().nullable(),
  balances: z.object({
    sepolia_usdc_atomic: z.number().int().nonnegative().nullable(),
    mainnet_usdc_atomic: z.number().int().nonnegative().nullable(),
  }),
  faucet_url: z.string(),
  network: z.string(),
  note: z.string(),
});

export const LedgerRowSchema = z.record(z.string(), z.unknown());
export const LedgerListSchema = z.array(LedgerRowSchema);

export type ApiFailureKind = "http" | "network" | "schema_drift";

export interface ApiEndpointFailure {
  endpoint: string;
  kind: ApiFailureKind;
  /** Exact HTTP status code when available, or null on network / schema failures. */
  httpStatus: number | null;
  statusLabel: string;
  message: string;
  timestamp: string;
  issues?: string[];
}

export class ApiValidationError extends Error {
  readonly failure: ApiEndpointFailure;

  constructor(failure: ApiEndpointFailure) {
    super(`${failure.endpoint} [${failure.statusLabel}]: ${failure.message}`);
    this.name = "ApiValidationError";
    this.failure = failure;
  }
}

export function formatZodIssues(error: z.ZodError): string[] {
  return error.issues.map((issue) => {
    const path = issue.path.length > 0 ? issue.path.join(".") : "<root>";
    return `${path}: ${issue.message}`;
  });
}

export function parseWithSchema<T>(
  schema: z.ZodType<T>,
  payload: unknown,
  endpoint: string,
): T {
  const result = schema.safeParse(payload);
  if (result.success) return result.data;
  const issues = formatZodIssues(result.error);
  throw new ApiValidationError({
    endpoint,
    kind: "schema_drift",
    httpStatus: null,
    statusLabel: "SCHEMA_DRIFT",
    message: `Response failed runtime schema validation (${issues.slice(0, 3).join("; ")})`,
    timestamp: new Date().toISOString(),
    issues,
  });
}
