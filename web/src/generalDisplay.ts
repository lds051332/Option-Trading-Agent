import type { MsgKey } from "./i18n";
import type { GeneralKind, StrategyCandidate, TickerDecision, TickerSnapshot } from "./types";

type Translate = (key: MsgKey) => string;
const kinds: Record<GeneralKind, MsgKey> = {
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

// Only display executable details for the exact, permitted candidate returned for this ticker.
export function selectedCandidate(decision: TickerDecision, snapshot?: TickerSnapshot): StrategyCandidate | undefined {
  if (decision.action !== "OPEN" || !decision.candidate_id || snapshot?.mode !== "general" ||
      decision.ticker !== snapshot.ticker) return undefined;
  const matches = snapshot.candidates?.filter(c => c.candidate_id === decision.candidate_id);
  if (matches?.length !== 1) return;
  const c = matches[0], p = decision.payoff;
  if (!Object.hasOwn(kinds, c.kind) || c.ticker !== decision.ticker || !c.legs?.length || c.blocked_reasons?.length ||
      !p || p.kind !== c.kind || p.contracts !== c.contracts || !Number.isInteger(c.contracts) ||
      c.contracts < 1 || c.contracts > 50 || c.multiplier !== 100 || p.spot !== snapshot.spot ||
      !p.expiry || Date.parse(p.expiry) - Date.parse(snapshot.as_of) !== p.dte * 86400000 ||
      !p.loss_limited || !Number.isFinite(p.max_loss) || p.max_loss <= 0 || p.max_loss !== c.max_loss ||
      c.max_loss !== c.capital_required || p.credit_per_share !== c.net_premium ||
      p.max_profit !== c.max_profit || p.max_profit_unbounded !== (c.max_profit === null) ||
      !Array.isArray(p.points) || p.points.length < 2 || !(p.x_min < p.x_max) ||
      p.points.some(pt => !Number.isFinite(pt?.spot) || !Number.isFinite(pt?.pnl)) ||
      c.legs.some(l => !["long", "short"].includes(l.side) || !l.quote?.contract_id || l.quote.ticker !== c.ticker || l.quote.expiry !== p.expiry ||
        l.right !== l.quote.right || l.ratio !== 1 || l.quote.dte !== p.dte) ||
      new Set(c.legs.map(l => l.quote.contract_id)).size !== c.legs.length) return;
  const shape: Record<GeneralKind, string> = {
    IRON_CONDOR: "+P-P-C+C", IRON_BUTTERFLY: "+P-P-C+C", LONG_STRADDLE: "+P+C", LONG_STRANGLE: "+P+C",
    BULL_PUT_SPREAD: "-P+P", BEAR_CALL_SPREAD: "-C+C", BULL_CALL_SPREAD: "+C-C", BEAR_PUT_SPREAD: "+P-P",
    LONG_CALL: "+C", LEAPS_CALL: "+C", LONG_PUT: "+P",
  };
  if (c.legs.map(l => (l.side === "long" ? "+" : "-") + l.right).join("") !== shape[c.kind as GeneralKind]) return;
  const k = c.legs.map(l => l.quote.strike);
  if (k.length === 4 && !(k[0] < k[1] && k[2] < k[3] &&
      (c.kind === "IRON_CONDOR" ? k[1] < snapshot.spot && snapshot.spot < k[2] : k[1] === k[2]))) return;
  if (c.kind === "LONG_STRADDLE" && k[0] !== k[1]) return;
  if (c.kind === "LONG_STRANGLE" && !(k[0] < snapshot.spot && snapshot.spot < k[1])) return;
  if (JSON.stringify(p.breakevens) !== JSON.stringify(c.breakevens)) return;
  return c;
}
