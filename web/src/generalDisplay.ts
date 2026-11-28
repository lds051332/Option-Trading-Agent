import type { MsgKey } from "./i18n";
import type { GeneralKind, StrategyCandidate, TickerDecision, TickerSnapshot } from "./types";

type Translate = (key: MsgKey) => string;
const kinds: Record<GeneralKind, MsgKey> = {
  BULL_PUT_SPREAD: "kind.BULL_PUT_SPREAD", BEAR_CALL_SPREAD: "kind.BEAR_CALL_SPREAD",
  BULL_CALL_SPREAD: "kind.BULL_CALL_SPREAD", BEAR_PUT_SPREAD: "kind.BEAR_PUT_SPREAD",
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
  return snapshot.candidates?.find((c) => c.candidate_id === decision.candidate_id &&
    c.ticker === decision.ticker && Object.hasOwn(kinds, c.kind) && c.contracts > 0 &&
    c.legs.length > 0 && !c.blocked_reasons?.length);
}
