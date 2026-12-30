from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP


def capture_ratio(entry_premium: float, mark: float) -> float | None:
    """Keep the unrounded ratio for rule comparisons, including exact decimal thresholds."""
    if entry_premium <= 0:
        return None
    entry = Decimal(str(entry_premium))
    return float((entry - Decimal(str(mark))) / entry)


def calculate_profit_capture(entry_premium: float, mark: float) -> float | None:
    ratio = capture_ratio(entry_premium, mark)
    return round(ratio, 4) if ratio is not None else None


def calculate_mark_pnl(entry_premium: float, mark: float, contracts: int) -> float:
    amount = (Decimal(str(entry_premium)) - Decimal(str(mark))) * contracts * 100
    return float(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_estimated_close_pnl(entry_premium: float, close_price: float, contracts: int) -> float:
    return calculate_mark_pnl(entry_premium, close_price, contracts)
