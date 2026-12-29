import type { MsgKey } from "./i18n";
import type { GeneralKind, StrategyCandidate, TickerDecision, TickerSnapshot } from "./types";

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

function validTerm(c: StrategyCandidate, d: TickerDecision, snap: TickerSnapshot): boolean {
  const curves = d.term_curves;
  if (d.payoff || !curves || curves.candidate_id !== c.candidate_id || curves.kind !== c.kind ||
      curves.spot !== snap.spot || curves.contracts !== c.contracts || c.legs.length !== 2 || c.stock || c.hedge ||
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
      !Number.isFinite(c.assignment_cash) || Math.abs(c.assignment_cash! - reserve) >= .01 ||
      Math.abs(c.capital_required - Math.ceil((reserve + (far.ask - near.bid) * size) * 100 - 1e-7) / 100) > 1e-6 ||
      curves.today?.date !== snap.as_of || curves.front?.date !== near.expiry || curves.far_expiry !== far.expiry ||
      curves.today.points?.length !== curves.front.points?.length) return false;
  return [curves.today, curves.front].every(series =>
    Array.isArray(series.points) && series.points.length >= 2 && series.points.length <= 1000 &&
    series.points.every((p,i) => Number.isFinite(p?.spot) && Number.isFinite(p?.pnl) &&
      p.spot === curves.today.points[i].spot && (!i || p.spot > series.points[i-1].spot)) &&
    series.points.some(p => p.spot === snap.spot) && Array.isArray(series.breakevens) &&
    series.breakevens.every(root => series.points.some(p => p.spot === root && p.pnl === 0)));
}

function validHedge(c: StrategyCandidate, snap: TickerSnapshot): boolean {
  const shares = c.contracts * c.multiplier, h = c.hedge;
  if (!h || c.shares_required !== shares || snap.shares !== shares || snap.cost_basis !== h.cost_basis ||
      !Number.isFinite(h.cost_basis) || h.cost_basis <= 0 || c.stock?.cost_basis !== snap.spot) return false;
  const [put, call] = c.legs.map(l => l.quote);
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
  if (c.kind === "CALENDAR" || c.kind === "DIAGONAL") return validTerm(c, decision, snapshot) ? c : undefined;
  const hedge = c.kind === "PROTECTIVE_PUT" || c.kind === "COLLAR";
  if (decision.term_curves || !p || p.kind !== c.kind || p.contracts !== c.contracts ||
      p.spot !== snapshot.spot ||
      !p.expiry || Date.parse(p.expiry) - Date.parse(snapshot.as_of) !== p.dte * 86400000 ||
      !p.loss_limited || !Number.isFinite(p.max_loss) || p.max_loss <= 0 || p.max_loss !== c.max_loss ||
      (hedge ? p.cost_basis !== snapshot.spot : c.max_loss !== c.capital_required || !!c.hedge || c.risk_required != null) || p.credit_per_share !== c.net_premium ||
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
  if (hedge && !validHedge(c, snapshot)) return;
  const k = c.legs.map(l => l.quote.strike);
  if (k.length === 4 && !(k[0] < k[1] && k[2] < k[3] &&
      (c.kind === "IRON_CONDOR" ? k[1] < snapshot.spot && snapshot.spot < k[2] : k[1] === k[2]))) return;
  if (c.kind === "LONG_STRADDLE" && k[0] !== k[1]) return;
  if (c.kind === "LONG_STRANGLE" && !(k[0] < snapshot.spot && snapshot.spot < k[1])) return;
  if (JSON.stringify(p.breakevens) !== JSON.stringify(c.breakevens)) return;
  return c;
}
