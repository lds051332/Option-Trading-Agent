export type Example = { call: boolean; strike: number; premium: number; basis: number };

// One standard short put, or 100 shares plus one covered short call.
export function expiration(ex: Example, spot: number) {
  const { call, strike, premium, basis } = ex;
  const perShare = call ? Math.min(spot, strike) - basis + premium : premium - Math.max(strike - spot, 0);
  return Math.round(perShare * 10000) / 100;
}

export function totals(ex: Example) {
  return {
    best: expiration(ex, ex.strike),
    worst: expiration(ex, 0),
    be: Math.round(((ex.call ? ex.basis : ex.strike) - ex.premium) * 100) / 100,
  };
}
