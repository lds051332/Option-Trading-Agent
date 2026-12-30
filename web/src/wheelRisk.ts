import type { ContractQuote, ScoutedEvent, TickerDecision, TickerSnapshot } from "./types";

export type WheelInputs = {
  ticker: string;
  mode: "put" | "call";
  cash: number;
  shares: number;
  costBasis: number;
  language: string;
};
const positive = (v: number) => Number.isFinite(v) && v > 0;
const same = (a: number | null | undefined, b: number, tolerance = 1e-7) =>
  typeof a === "number" && Number.isFinite(a) && Math.abs(a - b) <= tolerance;
const money = (a: number | null | undefined, b: number) => same(a, b, 0.0050001);

function validQuote(q: ContractQuote, ticker: string, right: "P" | "C") {
  if (
    !q?.contract_id ||
    q.ticker !== ticker ||
    (q.right != null && q.right !== right) ||
    !positive(q.strike) ||
    !positive(q.mid) ||
    !Number.isInteger(q.dte) ||
    q.dte <= 0 ||
    !/^\d{4}-\d{2}-\d{2}$/.test(q.expiry)
  )
    return false;
  if (q.quote_source === "last") return same(q.last, q.mid, 0.00005001);
  return positive(q.bid) && q.ask >= q.bid && same(q.mid, (q.bid + q.ask) / 2, 0.00005001);
}

// Check the terminal Wheel decision against the selected bucket, independently of the chart.
export function validWheelOpen(
  d: TickerDecision,
  input: WheelInputs,
  s: TickerSnapshot,
  events: ScoutedEvent[],
) {
  const p = d?.payoff,
    call = input.mode === "call",
    spread = d.structure === "BULL_PUT_SPREAD";
  const bucket = d.delta_bucket;
  if (
    !p ||
    !s ||
    s.ticker !== input.ticker ||
    s.mode !== input.mode ||
    !positive(s.spot) ||
    s.calendar?.ticker !== s.ticker ||
    s.calendar.hard_skip !== false ||
    (bucket !== "standard" && bucket !== "conservative") ||
    !Array.isArray(events)
  )
    return false;
  if (call ? d.structure !== "COVERED_CALL" : !spread && d.structure !== "CSP") return false;
  for (const e of events) {
    if (!Array.isArray(e?.tickers) || !["skip", "spread_only", "reduce", "ignore"].includes(e.action))
      return false;
    if (e.tickers.length && !e.tickers.includes(input.ticker)) continue;
    if (e.action === "skip" || (!call && !spread && e.action === "spread_only")) return false;
  }
  const b = s.buckets?.[bucket],
    q = b?.csp;
  if (
    b?.bucket !== bucket ||
    !validQuote(q, s.ticker, call ? "C" : "P") ||
    q.contract_id !== d.contract_id ||
    p.structure !== d.structure ||
    p.kind !== d.structure ||
    p.spot !== s.spot ||
    p.expiry !== q.expiry ||
    p.dte !== q.dte ||
    p.short_strike !== q.strike ||
    d.candidate_id !== [s.ticker, d.structure, bucket, q.expiry.replaceAll("-", "")].join("-") ||
    !money(b.premium_per_contract, q.mid * 100) ||
    p.max_profit_unbounded ||
    p.loss_limited !== spread ||
    !Number.isSafeInteger(p.contracts) ||
    p.contracts < 1
  )
    return false;

  let premium = q.mid,
    lower = 0;
  const units = p.contracts * 100,
    strike = q.strike;
  if (spread) {
    const pair = b.spread;
    if (
      !pair ||
      pair.contracts !== p.contracts ||
      pair.short?.contract_id !== q.contract_id ||
      pair.short.mid !== q.mid ||
      pair.short.strike !== strike ||
      pair.short.expiry !== q.expiry ||
      !validQuote(pair.long, s.ticker, "P") ||
      pair.long.expiry !== q.expiry ||
      pair.long.dte !== q.dte ||
      pair.long.contract_id === q.contract_id ||
      p.assignment_cash != null
    )
      return false;
    lower = pair.long.strike;
    premium -= pair.long.mid;
    if (
      p.long_strike !== lower ||
      premium <= 0 ||
      premium >= strike - lower ||
      !same(pair.width, strike - lower) ||
      !money(pair.max_loss_per_contract, (strike - lower - premium) * 100)
    )
      return false;
  } else if (
    p.long_strike != null ||
    b.csp_contracts !== p.contracts ||
    !money(p.assignment_cash, strike * units) ||
    !money(b.assignment_cash, strike * units)
  )
    return false;

  if (call) {
    if (
      s.shares !== input.shares ||
      !positive(input.shares) ||
      units > input.shares ||
      s.cost_basis !== input.costBasis ||
      p.cost_basis !== input.costBasis ||
      !Number.isFinite(input.costBasis) ||
      input.costBasis < 0 ||
      d.assignment_ok !== (strike + premium >= input.costBasis)
    )
      return false;
  } else {
    const required = (spread ? strike - lower - premium : strike) * units;
    if (p.cost_basis != null || !positive(input.cash) || required > input.cash + 1e-7) return false;
  }

  const root = (call ? input.costBasis : strike) - premium;
  const pnl = (x: number) => (Math.min(x, strike) - root + Math.max(lower - x, 0)) * units;
  const reachable = root >= -1e-9 && root <= strike + 1e-9;
  if (
    !same(p.credit_per_share, premium) ||
    !same(p.breakeven, root, 0.00005001) ||
    !Array.isArray(p.breakevens) ||
    p.breakevens.length !== (reachable ? 1 : 0) ||
    (reachable && !same(p.breakevens[0], root, 0.00005001)) ||
    !money(p.max_profit, pnl(strike)) ||
    !money(p.max_loss, Math.max(0, -pnl(0))) ||
    !money(p.pnl_at_spot, pnl(s.spot))
  )
    return false;
  const points = p.points;
  if (
    !Array.isArray(points) ||
    points.length < 2 ||
    !same(points[0]?.spot, p.x_min) ||
    !same(points.at(-1)?.spot, p.x_max) ||
    p.x_min < 0 ||
    p.x_min > s.spot ||
    p.x_max < s.spot
  )
    return false;
  const anchors = [strike, Math.max(0,p.breakeven), ...(spread ? [lower] : []), ...(call ? [input.costBasis] : [])];
  return (
    anchors.every((x) => points.some((pt) => same(pt?.spot, x, 0.00005001))) &&
    points.every(
      (pt, i) =>
        Number.isFinite(pt?.spot) && (i === 0 || pt.spot > points[i - 1].spot) && money(pt.pnl, pnl(pt.spot)),
    )
  );
}
