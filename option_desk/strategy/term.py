"""Constant-IV scenarios for long calendars and diagonals, through the front expiry."""
from datetime import date as Date
from functools import lru_cache
from math import isfinite

from pydantic import BaseModel
from scipy.optimize import brentq, minimize_scalar

from option_desk.schemas import LegSide, OptionLeg, PayoffPoint, StrategyKind
from option_desk.strategy.engine import CONTRACT_MULTIPLIER, value_pnl


class ScenarioCurve(BaseModel):
    """Numerical breakevens within the displayed price window only."""

    date: Date
    breakevens: list[float]
    points: list[PayoffPoint]


class TermCurves(BaseModel):
    # This is a model scenario. Never use the plot extrema as loss limits.
    kind: StrategyKind
    spot: float
    far_expiry: Date
    today: ScenarioCurve
    front: ScenarioCurve


def _roots(value, grid):
    """Bracket on the unrounded curve, refining local peaks between samples."""
    anchors = set(grid)
    for a, b, c in zip(grid, grid[1:], grid[2:]):
        left, mid, right = value(a), value(b), value(c)
        if not (mid > max(left, right) or mid < min(left, right)):
            continue
        # A narrow profitable interval may fit entirely between grid samples.
        sign = -1 if mid > left else 1
        result = minimize_scalar(lambda s: sign * value(s), bounds=(a, c), method="bounded")
        if result.success and result.fun < sign * mid:
            anchors.add(float(result.x))
    xs = sorted(anchors)
    roots = []
    for i, x in enumerate(xs):
        y = value(x)
        if y == 0:
            # A run of zero samples in a flat tail is not a set of isolated roots.
            if (i == 0 or value(xs[i-1]) != 0) and (i == len(xs)-1 or value(xs[i+1]) != 0):
                roots.append(x)
        elif i and value(xs[i-1]) * y < 0:
            roots.append(brentq(value, xs[i-1], x))
    return roots


def term_curves(
    legs: list[OptionLeg], *, as_of: Date, spot: float, contracts: int, x_min: float, x_max: float,
    multiplier: int = CONTRACT_MULTIPLIER, r: float = .04, q: float = 0.0,
) -> TermCurves:
    """Revalue a 1:1 short front and long back at entry and at first expiry.

    Use the same x-coordinates for both series, including strikes, spot and
    both sets of roots. Quotes, sizes and day counts are checked by value_pnl.
    """
    if len(legs) != 2:
        raise ValueError("Two option legs required")
    front, back = sorted(legs, key=lambda leg: leg.quote.expiry)
    near, far = front.quote, back.quote
    if (front.side is not LegSide.SHORT or back.side is not LegSide.LONG
            or front.ratio != 1 or back.ratio != 1 or front.right is not back.right
            or not near.contract_id.strip() or not far.contract_id.strip() or near.contract_id == far.contract_id
            or not as_of < near.expiry < far.expiry or (near.expiry - as_of).days != near.dte):
        raise ValueError("Invalid term spread")
    anchors = (spot, near.strike, far.strike)
    if (not isfinite(x_max) or not 0 <= x_min < x_max or spot <= 0
            or not all(x_min <= x <= x_max for x in anchors)):
        raise ValueError("Window must contain spot and both strikes")
    grid = sorted({*anchors, x_min, x_max, *(x_min + (x_max - x_min) * (i / 160) for i in range(1, 160))})

    @lru_cache(maxsize=None)
    def pnl(s, elapsed):
        return value_pnl(legs, s, elapsed, contracts=contracts, multiplier=multiplier, r=r, q=q,
                         round_to_cents=False)

    today_roots = _roots(lambda s: pnl(s, 0), grid)
    front_roots = _roots(lambda s: pnl(s, near.dte), grid)
    xs = sorted({*grid, *today_roots, *front_roots})

    def curve(day, roots):
        elapsed = (day - as_of).days
        points = [PayoffPoint(spot=x, pnl=round(pnl(x, elapsed), 2)) for x in xs]
        return ScenarioCurve(date=day, breakevens=roots, points=points)

    kind = StrategyKind.CALENDAR if near.strike == far.strike else StrategyKind.DIAGONAL
    return TermCurves(kind=kind, spot=spot, far_expiry=far.expiry, today=curve(as_of, today_roots),
                      front=curve(near.expiry, front_roots))
