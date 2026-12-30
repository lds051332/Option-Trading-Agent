import type { GeneralKind, GeneralDirection, Holdings } from "./types";

export function validGeneralTickers(value: unknown): value is string[] {
  return (
    Array.isArray(value) &&
    value.length >= 1 &&
    value.length <= 3 &&
    value.every((s) => typeof s === "string" && /^[A-Z][A-Z.]{0,9}$/.test(s)) &&
    new Set(value).size === value.length
  );
}

export function isGeneralDirection(value: unknown): value is GeneralDirection {
  return (
    value === "bullish" ||
    value === "bearish" ||
    value === "neutral" ||
    value === "volatile" ||
    value === "hedge"
  );
}

export function validGeneralBudget(cash: unknown, budget: unknown): boolean {
  return (
    typeof cash === "number" &&
    Number.isFinite(cash) &&
    cash >= 1000 &&
    cash <= 10_000_000 &&
    typeof budget === "number" &&
    Number.isFinite(budget) &&
    budget >= 100 &&
    budget <= cash
  );
}

// Share the same direction constraints between filters and result validation.
const strategies: Record<GeneralDirection, readonly GeneralKind[]> = {
  bullish: ["LONG_CALL", "BULL_CALL_SPREAD", "BULL_PUT_SPREAD", "LEAPS_CALL", "DIAGONAL"],
  bearish: ["LONG_PUT", "BEAR_PUT_SPREAD", "BEAR_CALL_SPREAD", "DIAGONAL"],
  neutral: ["IRON_CONDOR", "IRON_BUTTERFLY", "CALENDAR"],
  volatile: ["LONG_STRADDLE", "LONG_STRANGLE"],
  hedge: ["PROTECTIVE_PUT", "COLLAR"],
};

export function strategyChoices(direction?: GeneralDirection): readonly GeneralKind[] {
  return direction ? strategies[direction] : [];
}

export function validHoldings(symbols: string[], values?: Holdings): boolean {
  return (
    !!values &&
    Object.keys(values).length === symbols.length &&
    symbols.every((symbol) => {
      const h = values[symbol];
      return (
        !!h &&
        Number.isInteger(h.shares) &&
        h.shares >= 100 &&
        h.shares <= 5000 &&
        h.shares % 100 === 0 &&
        Number.isFinite(h.cost_basis) &&
        h.cost_basis > 0
      );
    })
  );
}

export function validTargetPrice(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value > 0;
}
