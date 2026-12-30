import type { OptionLeg, StrategyCandidate, TermCurves } from "./types";

// Integral of the standard normal density via its convergent odd-power series.
// The ordinary short polynomial approximation loses cents on larger positions.
function normalCdf(x: number): number {
  if (Math.abs(x) >= 8.3) return x < 0 ? 0 : 1;
  let term = x;
  let sum = x;
  for (let n = 3; n <= 301; n += 2) {
    term *= (x * x) / n;
    const next = sum + term;
    if (next === sum) break;
    sum = next;
  }
  return 0.5 + (sum * Math.exp((-x * x) / 2)) / Math.sqrt(2 * Math.PI);
}

function value(leg: OptionLeg, spot: number, elapsed: number, r: number, q: number) {
  const { strike, iv, dte } = leg.quote;
  const sign = leg.right === "C" ? 1 : -1;
  const t = (dte - elapsed) / 365;
  if (t === 0) return Math.max(0, sign * (spot - strike));
  const discountedStrike = strike * Math.exp(-r * t);
  if (spot === 0) return sign < 0 ? discountedStrike : 0;
  const std = iv * Math.sqrt(t);
  const d1 = (Math.log(spot / strike) + (r - q + iv * iv * 0.5) * t) / std;
  return (
    sign * (spot * Math.exp(-q * t) * normalCdf(sign * d1) - discountedStrike * normalCdf(sign * (d1 - std)))
  );
}

// Validate both curves against the legs before a live or cached OPEN can be recorded.
export function verifyTermValues(c: StrategyCandidate, curves: TermCurves) {
  const { risk_free_rate: r, dividend_yield: q, today, front } = curves;
  if (!Number.isFinite(r) || !Number.isFinite(q)) return false;
  const [near, far] = c.legs;
  for (const series of [today, front]) {
    const elapsed = series === front ? near.quote.dte : 0;
    const roots = new Set(series.breakevens);
    let previous = 0;
    for (const pt of series.points) {
      const pnl =
        (value(far, pt.spot, elapsed, r, q) -
          far.quote.mid -
          (value(near, pt.spot, elapsed, r, q) - near.quote.mid)) *
        c.contracts *
        c.multiplier;
      if (!Number.isFinite(pnl) || Math.abs(pt.pnl - pnl) > 0.005001) return false;
      if (roots.has(pt.spot)) {
        if (Math.abs(pnl) > 0.000001) return false;
        previous = 0;
      } else if (Math.abs(pnl) > 0.000001) {
        if (pnl * previous < 0) return false;
        previous = pnl;
      }
    }
  }
  return true;
}
