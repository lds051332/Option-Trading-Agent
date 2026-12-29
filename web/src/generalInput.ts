import type { GeneralDirection } from "./types";

export function validGeneralTickers(value: unknown): value is string[] {
  return Array.isArray(value) && value.length >= 1 && value.length <= 3 &&
    value.every((s) => typeof s === "string" && /^[A-Z][A-Z.]{0,9}$/.test(s)) &&
    new Set(value).size === value.length;
}

export function isGeneralDirection(value: unknown): value is GeneralDirection {
  return value === "bullish" || value === "bearish" || value === "neutral" || value === "volatile";
}

export function validGeneralBudget(cash: unknown, budget: unknown): boolean {
  return typeof cash === "number" && Number.isFinite(cash) && cash >= 1000 && cash <= 10_000_000 &&
    typeof budget === "number" && Number.isFinite(budget) && budget >= 100 && budget <= cash;
}

export function validTargetPrice(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value > 0;
}
