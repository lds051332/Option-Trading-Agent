import type { GeneralKind, ScoutedEvent, StrategyCandidate, TickerSnapshot } from "./types";

// Mirror eligible_kinds() and profile DTE limits for cached and streamed OPENs.
// Unknown IV is treated as normal, with the same two-sided fallbacks.
const allowed: Record<GeneralKind, [number, number, string[]]> = {
  LONG_CALL: [30, 120, ["low"]],
  LONG_PUT: [30, 120, ["low"]],
  LEAPS_CALL: [270, 800, ["low", "normal"]],
  BULL_CALL_SPREAD: [30, 90, ["low", "normal", "high"]],
  BEAR_PUT_SPREAD: [30, 90, ["low", "normal", "high"]],
  BULL_PUT_SPREAD: [21, 60, ["normal", "high"]],
  BEAR_CALL_SPREAD: [21, 60, ["normal", "high"]],
  IRON_CONDOR: [21, 60, ["normal", "high"]],
  IRON_BUTTERFLY: [21, 60, ["high"]],
  LONG_STRADDLE: [7, 60, ["low"]],
  LONG_STRANGLE: [7, 60, ["low", "normal"]],
  CALENDAR: [21, 60, ["low", "normal", "high"]],
  DIAGONAL: [21, 60, ["low", "normal", "high"]],
  PROTECTIVE_PUT: [21, 60, ["low"]],
  COLLAR: [21, 60, ["normal", "high"]],
};

function day(d: unknown): d is string {
  return (
    typeof d === "string" &&
    /^\d{4}-\d\d-\d\d$/.test(d) &&
    Number.isFinite(Date.parse(d)) &&
    new Date(d).toISOString().slice(0, 10) === d
  );
}

export function eligibleOpen(
  s: TickerSnapshot,
  c: StrategyCandidate,
  events: ScoutedEvent[],
  requireEarnings = false,
) {
  const { as_of: asOf, calendar: gate } = s;
  const { dte, expiry } = c.legs[0].quote;
  const iv = s.iv_context?.regime ?? "unknown";
  const regime = iv === "rich" ? "high" : iv === "unknown" ? "normal" : iv;
  const [min, max, regimes] = allowed[c.kind as GeneralKind];
  if (
    !regimes.includes(regime) ||
    !day(asOf) ||
    !day(expiry) ||
    dte < (requireEarnings ? min : Math.max(21, min)) ||
    dte > max
  )
    return false;

  const term = c.kind === "CALENDAR" || c.kind === "DIAGONAL";
  const iron = c.kind.startsWith("IRON_");
  const credit = c.kind === "BULL_PUT_SPREAD" || c.kind === "BEAR_CALL_SPREAD";
  const start = gate.next_earnings_start,
    end = gate.next_earnings_end;
  const sources = gate.earnings_sources ?? [];
  const known =
    gate.earnings_status === "known" &&
    day(start) &&
    day(end) &&
    asOf < start &&
    start <= end &&
    gate.holding_start === asOf &&
    sources.some((source) => source === "calendar" || source === "earnings_dates");
  const missing = gate.earnings_status === "not_reported";
  if (requireEarnings && (!known || !day(gate.holding_end) || end >= expiry || expiry > gate.holding_end))
    return false;
  if (
    term &&
    (gate.holding_start !== asOf ||
      !day(gate.holding_end) ||
      gate.holding_end < expiry ||
      (!known && !(missing && sources.includes("calendar") && sources.includes("earnings_dates"))))
  )
    return false;
  if (iron && !known && !missing) return false;
  if ((term || iron) && known && start <= expiry) return false;
  if ((term || iron || credit) && gate.earnings_dates.some((d) => !day(d) || (asOf <= d && d <= expiry)))
    return false;

  // The pipeline normalizes event dates to New York's ISO calendar day.
  // A missing or uncertain date does not disqualify a veto.
  const spread = iron || c.kind.endsWith("_SPREAD");
  return events.every((e) => {
    if (e.tickers.length && !e.tickers.includes(s.ticker)) return true;
    const d = e.expected_time;
    if (day(d) && (d < asOf || d > expiry)) return true;
    return e.action === "ignore" || e.action === "reduce" || (spread && e.action === "spread_only");
  });
}
