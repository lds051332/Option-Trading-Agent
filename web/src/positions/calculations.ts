// Preserve the decimal fill as entered, including exponent notation and legacy fills
// with more than eight decimals. Round the signed total only after fees.
function decimal(value: number) {
  const [mantissa, power = "0"] = value.toString().split("e");
  const [whole, fraction = ""] = mantissa.split(".");
  return { digits: BigInt(whole + fraction), scale: fraction.length - Number(power) };
}

export function roundedDollars(amount: bigint, scale: number) {
  const cent = 10n ** BigInt(scale - 2);
  const half = cent / 2n;
  return Number((amount + (amount < 0n ? -half : half)) / cent) / 100;
}

export function realizedOptionPnl(
  entryPremium: number,
  closePrice: number,
  contracts: number,
  fees = 0,
): number {
  const parts = [entryPremium, closePrice, fees].map(decimal);
  const scale = Math.max(2, ...parts.map((p) => p.scale));
  const [entry, exit, cost] = parts.map((p) => p.digits * 10n ** BigInt(scale - p.scale));
  return roundedDollars((entry - exit) * BigInt(contracts) * 100n - cost, scale);
}

export function markOptionPnl(entryPremium: number, mark: number, contracts: number): number {
  return realizedOptionPnl(entryPremium, mark, contracts);
}

export function profitCapture(entryPremium: number, mark: number): number | null {
  if (entryPremium <= 0) return null;
  return (entryPremium - mark) / entryPremium;
}
