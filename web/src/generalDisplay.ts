import { verifyTermValues } from "./termValues";
import type { MsgKey } from "./i18n";
import type { ExpirationPayoff, GeneralKind, StrategyCandidate, TickerDecision, TickerSnapshot } from "./types";

type Translate = (key: MsgKey) => string;
const kinds: Record<GeneralKind, MsgKey> = {
  CALENDAR: "kind.CALENDAR", DIAGONAL: "kind.DIAGONAL", PROTECTIVE_PUT: "kind.PROTECTIVE_PUT", COLLAR: "kind.COLLAR",
  BULL_PUT_SPREAD: "kind.BULL_PUT_SPREAD", BEAR_CALL_SPREAD: "kind.BEAR_CALL_SPREAD",
  BULL_CALL_SPREAD: "kind.BULL_CALL_SPREAD", BEAR_PUT_SPREAD: "kind.BEAR_PUT_SPREAD",
  IRON_CONDOR: "kind.IRON_CONDOR", IRON_BUTTERFLY: "kind.IRON_BUTTERFLY",
  LONG_STRADDLE: "kind.LONG_STRADDLE", LONG_STRANGLE: "kind.LONG_STRANGLE",
  LONG_CALL: "kind.LONG_CALL", LONG_PUT: "kind.LONG_PUT", LEAPS_CALL: "kind.LEAPS_CALL",
};

export function generalKind(kind: string, t: Translate): string {
  return Object.hasOwn(kinds, kind) ? t(kinds[kind as GeneralKind]) : kind;
}

export function usd(value: number, digits = 2): string {
  return value.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: digits,
    minimumFractionDigits: 0 });
}

export function netPerShare(value: number, t: Translate): string {
  return `${t(value < 0 ? "general.debit" : "general.credit")} ${usd(Math.abs(value), 4)}`;
}

export function probability(pop: number | null | undefined): string {
  return pop == null ? "—" : `${(pop * 100).toFixed(1)}%`;
}

function validBudgetRisk(c: StrategyCandidate, atBook: number): boolean {
  const charge = Math.max(c.max_loss!, Math.ceil(atBook * 100 - 1e-7) / 100);
  return Number.isFinite(c.risk_required) && c.risk_required === charge;
}

function inStrikeBand(strike: number, spot: number, low: number, high: number): boolean {
  const pct = strike * 100 / spot;
  return pct >= low - 1e-12 && pct <= high + 1e-12;
}

function validAdvancedLegs(c: StrategyCandidate): boolean {
  return ["standard", "conservative"].includes(c.variant) &&
    c.legs.every(({quote: q}) => {
      const mid = q.bid + (q.ask - q.bid) / 2;
      return q.contract_id.trim().length > 0 && q.quote_source === "nbbo" &&
        (q.iv_source === "chain" || q.iv_source === "implied") && Number.isFinite(q.iv) && q.iv > 0 &&
        Number.isFinite(q.delta) && q.delta >= 0 && q.delta <= 1 && q.strike > 0 &&
        q.bid > 0 && q.ask >= q.bid && q.mid > 0 && Math.abs(mid - q.mid) <= Math.max(.0000500001, mid * 1e-12) &&
        Number.isFinite(q.spread_pct) && q.spread_pct >= 0 && q.spread_pct <= .2 &&
        (q.ask - q.bid) / mid <= .2 + 1e-12;
    });
}

function validTerm(c: StrategyCandidate, d: TickerDecision, snap: TickerSnapshot): boolean {
  const curves = d.term_curves;
  if (d.payoff || !curves || curves.candidate_id !== c.candidate_id || curves.kind !== c.kind ||
      curves.spot !== snap.spot || !!c.shares_required || curves.contracts !== c.contracts || c.legs.length !== 2 || c.stock || c.hedge ||
      c.legs[0].side !== "short" || c.legs[1].side !== "long" || c.legs[0].right !== c.legs[1].right ||
      c.max_profit !== null || c.pop != null || c.breakevens.length || !Number.isFinite(c.term_iv_ratio) ||
      !(c.term_iv_ratio! > 0) || !(c.net_premium < 0)) return false;
  const [near, far] = c.legs.map(l => l.quote);
  if (c.candidate_id !== [c.ticker,c.kind,c.variant,near.contract_id,far.contract_id].join("-") ||
      !inStrikeBand(far.strike, snap.spot, 97.5, 102.5) || !inStrikeBand(near.strike, snap.spot, 90, 110) ||
      (c.kind === "DIAGONAL" && (near.right === "C" ? near.strike <= snap.spot : near.strike >= snap.spot))) return false;
  const size = c.contracts * 100;
  const reserve = (near.right === "C" ? far.strike : near.strike) * size;
  if (!validBudgetRisk(c, (far.ask - near.bid) * size) || near.dte < 21 || near.dte > 60 || far.dte < 61 || far.dte > 120 ||
      (near.strike === far.strike) !== (c.kind === "CALENDAR") ||
      (near.right === "C" ? near.strike < far.strike : near.strike > far.strike) ||
      Math.abs(c.net_premium - (near.mid - far.mid)) > 1e-7 ||
      Math.abs(c.max_loss! - Math.ceil(-c.net_premium * size * 100 - 1e-7) / 100) > 1e-6 ||
      !Number.isFinite(c.assignment_cash) || Math.abs(c.assignment_cash! - Math.ceil(reserve * 100 - 1e-7) / 100) > 1e-6 ||
      Math.abs(c.capital_required - Math.ceil((reserve + (far.ask - near.bid) * size) * 100 - 1e-7) / 100) > 1e-6 ||
      curves.today?.date !== snap.as_of || curves.front?.date !== near.expiry || curves.far_expiry !== far.expiry ||
      curves.today.points?.length !== curves.front.points?.length) return false;
  return [curves.today, curves.front].every(series =>
    Array.isArray(series.points) && series.points.length >= 2 && series.points.length <= 1000 &&
    series.points.every((p,i) => Number.isFinite(p?.spot) && Number.isFinite(p?.pnl) &&
      p.spot >= 0 && p.spot === curves.today.points[i].spot &&
      (!i || (p.spot > series.points[i-1].spot && p.pnl * series.points[i-1].pnl >= 0))) &&
    [snap.spot, near.strike, far.strike].every(x => series.points.some(p => p.spot === x)) &&
    Array.isArray(series.breakevens) && series.breakevens.every((root, i, roots) =>
      (!i || root > roots[i-1]) && series.points.some(p => p.spot === root && p.pnl === 0))) && verifyTermValues(c, curves);
}

function validHedge(c: StrategyCandidate, snap: TickerSnapshot, p: ExpirationPayoff): boolean {
  const shares = c.contracts * c.multiplier, h = c.hedge;
  if (!h || c.shares_required !== shares || snap.shares !== shares || snap.cost_basis !== h.cost_basis ||
      !Number.isFinite(h.cost_basis) || h.cost_basis <= 0 || c.stock?.cost_basis !== snap.spot) return false;
  const [put, call] = c.legs.map(l => l.quote);
  if (c.term_iv_ratio != null || c.assignment_cash != null || put.dte < 21 || put.dte > 60 ||
      c.candidate_id !== [c.ticker,c.kind,c.variant,put.expiry.replaceAll("-", "")].join("-")) return false;
  // Rebuild the stock plus option payoff from the strikes. P/L uses spot as
  // its starting value, while the separate floor and cap use stock cost.
  const pnl = (s: number) =>
    (Math.min(call?.strike ?? Infinity, Math.max(s, put.strike)) - snap.spot + c.net_premium) * shares;
  if (![p.x_min, p.x_max, p.pnl_at_spot, p.breakeven].every(Number.isFinite) ||
      Math.abs(p.pnl_at_spot - pnl(snap.spot)) > .005001 || c.breakevens.length !== 1 ||
      c.breakevens[0] !== p.breakeven || Math.abs(p.breakeven - (snap.spot - c.net_premium)) > .00005001 ||
      p.points[0].spot !== p.x_min || p.points[p.points.length - 1].spot !== p.x_max ||
      ![snap.spot, p.breakeven, ...c.legs.map(l => l.quote.strike)].every(x =>
        p.points.some(pt => Math.abs(pt.spot - x) <= .000051)) ||
      p.points.some((pt,i) => Math.abs(pt.pnl - pnl(pt.spot)) > .005001 || (i && pt.spot < p.points[i-1].spot))) return false;
  const natural = Math.max(0, put.ask - (call?.bid ?? 0));
  const expected = (strike: number, basis: number) => (strike - basis + c.net_premium) * shares;
  return validBudgetRisk(c, (snap.spot - put.strike + put.ask - (call?.bid ?? 0)) * shares) &&
    inStrikeBand(put.strike, snap.spot, 90, 100) &&
    (!call || (call.strike > snap.spot && inStrikeBand(call.strike, snap.spot, 100, 115))) &&
    Math.abs(c.net_premium - ((call?.mid ?? 0) - put.mid)) < 1e-6 &&
    Math.abs(c.capital_required - Math.ceil(natural * shares * 100 - 1e-7) / 100) < 1e-6 &&
    Math.abs(c.max_loss! + expected(put.strike, snap.spot)) <= .005001 &&
    Number.isFinite(h.floor_pnl) && Math.abs(h.floor_pnl - expected(put.strike, h.cost_basis)) <= .005001 &&
    (call ? h.cap_pnl != null && Math.abs(h.cap_pnl - expected(call.strike, h.cost_basis)) <= .005001 &&
      c.max_profit != null && Math.abs(c.max_profit - expected(call.strike, snap.spot)) <= .005001 :
      h.cap_pnl === null && c.max_profit === null);
}

// Only display executable details for the exact, permitted candidate returned for this ticker.
// Revalue single-expiry option legs independently of the cached summary and chart.
// The desk rounds each displayed dollar result to cents and grid prices to 4 decimals.
function validOptionPayoff(c: StrategyCandidate, p: ExpirationPayoff): boolean {
  const anchor = c.legs.find(l => l.side === "short") ?? c.legs[0];
  const long = c.legs.find(l => l.side === "long");
  if (c.stock || c.shares_required || p.cost_basis != null || c.assignment_cash != null ||
      c.term_iv_ratio != null || p.short_strike !== anchor.quote.strike || p.long_strike !== long?.quote.strike ||
      !["standard", "conservative"].includes(c.variant) ||
      c.candidate_id !== [c.ticker, c.kind, c.variant, p.expiry.replaceAll("-", "")].join("-") ||
      ![p.breakeven, p.pnl_at_spot, p.x_min, p.x_max].every(Number.isFinite) ||
      p.breakeven !== c.breakevens[0] || p.x_min < 0 || p.points.length > 1000 ||
      p.points[0].spot !== p.x_min || p.points.at(-1)?.spot !== p.x_max) return false;
  const sign = c.legs.map(l => l.side === "long" ? 1 : -1);
  const strikes = c.legs.map(l => l.quote.strike);
  const net = c.legs.reduce((v, l, i) => v - sign[i] * l.quote.mid, 0);
  const size = c.multiplier * c.contracts;
  const pnl = (s: number) => size * c.legs.reduce((v, l, i) =>
    v + sign[i] * Math.max(0, (s - strikes[i]) * (l.right === "C" ? 1 : -1)), net);
  const creditSpread = c.kind === "BULL_PUT_SPREAD" || c.kind === "BEAR_CALL_SPREAD";
  const iron = strikes.length === 4;
  const volatility = iron || c.kind === "LONG_STRADDLE" || c.kind === "LONG_STRANGLE";
  if (c.legs.some(({quote: q, side}) => {
    const mid = q.bid + (q.ask - q.bid) / 2;
    const limit = (creditSpread || iron) && side === "long" ? .35 : .2;
    return q.quote_source !== "nbbo" || q.strike <= 0 || q.bid <= 0 || q.ask < q.bid || q.mid <= 0 ||
      Math.abs(mid - q.mid) > Math.max(.0000500001, mid * 1e-12) || (q.ask - q.bid) / mid > limit + 1e-12;
  })) return false;
  const callSlope = c.legs.reduce((n, l, i) => n + (l.right === "C" ? sign[i] : 0), 0);
  const unlimited = callSlope > 0;
  const extrema = [0, ...strikes].map(pnl);
  // Reprice all legs at the entry sides. The chart remains at midpoint.
  const bookNet = c.legs.reduce((v, l) => v + (l.side === "long" ? -l.quote.ask : l.quote.bid), 0);
  const cost = (net - bookNet) * size;
  const bookLoss = cost - Math.min(...extrema);
  if (callSlope < 0 || !(bookLoss > 0) || (!unlimited && Math.max(...extrema) <= cost + 1e-9) ||
      c.capital_required !== c.risk_required || !validBudgetRisk(c, bookLoss)) return false;
  return (creditSpread || iron ? net > 0 : net < 0) && Math.abs(net - c.net_premium) <= .00005001 &&
    Math.abs(pnl(p.spot) - p.pnl_at_spot) <= .005001 &&
    Math.abs(-Math.min(...extrema) - p.max_loss) <= .005001 &&
    (unlimited ? p.max_profit === null : p.max_profit != null && Math.abs(Math.max(...extrema) - p.max_profit) <= .005001) &&
    c.breakevens.length === (volatility ? 2 : 1) &&
    c.breakevens.every((x, i, xs) => x >= 0 && (!i || x > xs[i-1]) && Math.abs(pnl(x)) <= .00005001 * size) &&
    [...strikes, ...c.breakevens].every(x => p.points.some(pt => Math.abs(pt.spot - x) <= .000051)) &&
    p.points.every((pt, i) => (!i || pt.spot > p.points[i-1].spot) && Math.abs(pt.pnl - pnl(pt.spot)) <= .005001);
}

export function selectedCandidate(decision: TickerDecision, snapshot?: TickerSnapshot): StrategyCandidate | undefined {
  if (decision.action !== "OPEN" || !decision.candidate_id || snapshot?.mode !== "general" ||
      decision.ticker !== snapshot.ticker) return undefined;
  const matches = snapshot.candidates?.filter(c => c.candidate_id === decision.candidate_id);
  if (matches?.length !== 1) return;
  const c = matches[0], p = decision.payoff;
  if (!Object.hasOwn(kinds, c.kind) || c.ticker !== decision.ticker || !c.legs?.length || c.blocked_reasons?.length ||
      !Number.isInteger(c.contracts) || c.multiplier !== 100 || c.contracts < 1 || c.contracts > 50 ||
      !Number.isFinite(c.capital_required) || c.capital_required < 0 || !Number.isFinite(c.max_loss) || !(c.max_loss! > 0) ||
      !Number.isFinite(c.net_premium) || !Array.isArray(c.breakevens) ||
      c.legs.some(l => !l.quote?.contract_id || l.quote.ticker !== c.ticker || l.ratio !== 1 ||
        !["P","C"].includes(l.right) || l.quote.right !== l.right ||
        ![l.quote.bid, l.quote.ask, l.quote.mid, l.quote.strike].every(Number.isFinite) ||
        Date.parse(l.quote.expiry) - Date.parse(snapshot.as_of) !== l.quote.dte * 86400000) ||
      new Set(c.legs.map(l => l.quote.contract_id)).size !== c.legs.length) return;
  const term = c.kind === "CALENDAR" || c.kind === "DIAGONAL";
  const hedge = c.kind === "PROTECTIVE_PUT" || c.kind === "COLLAR";
  const anchor = c.legs.find(l => l.side === "short") ?? c.legs[0];
  if (decision.contract_id !== anchor.quote.contract_id || !Number.isFinite(snapshot.spot) || snapshot.spot <= 0 ||
      snapshot.calendar?.ticker !== snapshot.ticker || ((term || hedge) && !validAdvancedLegs(c))) return;
  if (term) return validTerm(c, decision, snapshot) ? c : undefined;
  if (decision.term_curves || !p || p.kind !== c.kind || p.contracts !== c.contracts ||
      p.spot !== snapshot.spot ||
      !p.expiry || Date.parse(p.expiry) - Date.parse(snapshot.as_of) !== p.dte * 86400000 ||
      !p.loss_limited || !Number.isFinite(p.max_loss) || p.max_loss <= 0 || p.max_loss !== c.max_loss ||
      (hedge ? p.cost_basis !== snapshot.spot : !!c.hedge) || p.credit_per_share !== c.net_premium ||
      p.max_profit !== c.max_profit || p.max_profit_unbounded !== (c.max_profit === null) ||
      !Array.isArray(p.points) || p.points.length < 2 || !(p.x_min < p.x_max) ||
      p.points.some(pt => !Number.isFinite(pt?.spot) || !Number.isFinite(pt?.pnl)) ||
      c.legs.some(l => !["long", "short"].includes(l.side) || !l.quote?.contract_id || l.quote.ticker !== c.ticker || l.quote.expiry !== p.expiry ||
        l.quote.dte !== p.dte)) return;
  const shape: Record<GeneralKind, string> = {
    PROTECTIVE_PUT: "+P", COLLAR: "+P-C", CALENDAR: "", DIAGONAL: "",
    IRON_CONDOR: "+P-P-C+C", IRON_BUTTERFLY: "+P-P-C+C", LONG_STRADDLE: "+P+C", LONG_STRANGLE: "+P+C",
    BULL_PUT_SPREAD: "-P+P", BEAR_CALL_SPREAD: "-C+C", BULL_CALL_SPREAD: "+C-C", BEAR_PUT_SPREAD: "+P-P",
    LONG_CALL: "+C", LEAPS_CALL: "+C", LONG_PUT: "+P",
  };
  if (c.legs.map(l => (l.side === "long" ? "+" : "-") + l.right).join("") !== shape[c.kind as GeneralKind]) return;
  if (!(hedge ? validHedge(c, snapshot, p) : validOptionPayoff(c, p))) return;
  const k = c.legs.map(l => l.quote.strike);
  if (k.length === 4 && !(k[0] < k[1] && k[2] < k[3] &&
      (c.kind === "IRON_CONDOR" ? k[1] < snapshot.spot && snapshot.spot < k[2] : k[1] === k[2]))) return;
  if (c.kind === "LONG_STRADDLE" && k[0] !== k[1]) return;
  if (c.kind === "LONG_STRANGLE" && !(k[0] < snapshot.spot && snapshot.spot < k[1])) return;
  if (JSON.stringify(p.breakevens) !== JSON.stringify(c.breakevens)) return;
  return c;
}
