/**
 * USDC amounts stored as integer atomic units (micro-USDC, 6 decimals).
 * All arithmetic uses BigInt to avoid IEEE-754 float drift on large values.
 */

const MICRO_PER_USDC = 1_000_000n;

export type AtomicUsdcInput = bigint | number | string | null | undefined;

export function toAtomicBigInt(atomic: AtomicUsdcInput): bigint | null {
  if (atomic == null) return null;
  if (typeof atomic === "bigint") return atomic;
  if (typeof atomic === "number") {
    if (!Number.isFinite(atomic) || !Number.isInteger(atomic)) return null;
    return BigInt(atomic);
  }
  if (typeof atomic === "string") {
    const trimmed = atomic.trim();
    if (!/^-?\d+$/.test(trimmed)) return null;
    return BigInt(trimmed);
  }
  return null;
}

function groupThousands(digits: string): string {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

export interface FormatUsdcOptions {
  /** Always render all 6 fractional digits (e.g. $0.010000). Default: false (trim trailing zeros to min 2 decimals). */
  fixedSixDecimals?: boolean;
  /** Include explicit "+" sign for positive values. Default: false. */
  showPlusSign?: boolean;
  /** Append " USDC" suffix. Default: false. */
  withSuffix?: boolean;
}

/**
 * Formats integer micro-USDC atomic units into human-readable USD/USDC string.
 * Examples (default):
 *   0           -> "$0.00"
 *   1           -> "$0.000001"
 *   10000       -> "$0.01"
 *   1000000000  -> "$1,000.00"
 */
export function formatUsdcAtomic(
  atomic: AtomicUsdcInput,
  options: FormatUsdcOptions = {},
): string {
  const value = toAtomicBigInt(atomic);
  if (value === null) return "—";

  const sign = value < 0n ? "-" : options.showPlusSign && value > 0n ? "+" : "";
  const abs = value < 0n ? -value : value;
  const whole = abs / MICRO_PER_USDC;
  const frac = abs % MICRO_PER_USDC;
  const rawFrac = frac.toString().padStart(6, "0");
  const formattedFrac = options.fixedSixDecimals
    ? rawFrac
    : rawFrac.replace(/0+$/, "").padEnd(2, "0");
  const suffix = options.withSuffix ? " USDC" : "";

  return `${sign}$${groupThousands(whole.toString())}.${formattedFrac}${suffix}`;
}

/** Always formats integer micro-USDC with full 6-decimal precision (e.g., 10000 -> "$0.010000"). */
export function formatUsdcAtomicExact(atomic: AtomicUsdcInput): string {
  return formatUsdcAtomic(atomic, { fixedSixDecimals: true });
}

/** Sums an array of atomic inputs safely using BigInt (skips invalid/null values). */
export function sumAtomic(values: AtomicUsdcInput[]): bigint {
  let total = 0n;
  for (const v of values) {
    const parsed = toAtomicBigInt(v);
    if (parsed !== null) total += parsed;
  }
  return total;
}

/** Computes ratio numerator / denominator in [0, 1] safely from BigInt atomic values. */
export function atomicRatio(numerator: AtomicUsdcInput, denominator: AtomicUsdcInput): number {
  const num = toAtomicBigInt(numerator);
  const den = toAtomicBigInt(denominator);
  if (num === null || den === null || den <= 0n) return 0;
  if (num <= 0n) return 0;
  if (num >= den) return 1;
  // Scale by 10_000 for 0.01% precision before converting to Number
  return Number((num * 10_000n) / den) / 10_000;
}

export function parseUsdcToAtomic(human: string): number | null {
  const cleaned = human.replace(/[$,\s]/g, "");
  if (!/^\d+(\.\d+)?$/.test(cleaned)) return null;
  const [whole, frac = ""] = cleaned.split(".");
  const padded = (frac + "000000").slice(0, 6);
  return Number(whole) * 1_000_000 + Number(padded);
}

export function extractAtomicFrom402(obj: unknown): number | null {
  if (!obj || typeof obj !== "object") return null;
  const record = obj as Record<string, unknown>;
  const candidates = [
    record.maxAmountRequired,
    record.amount,
    record.maxAmount,
  ];
  for (const c of candidates) {
    if (typeof c === "string" && /^\d+$/.test(c)) return Number(c);
    if (typeof c === "number" && Number.isFinite(c)) return Math.round(c);
  }
  return null;
}
