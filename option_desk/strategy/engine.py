"""Expiration P/L, breakevens, Greeks and T+n value for any set of legs on one underlying.

Expiration math is European and treats every leg as expiring together, so it is exact
for single-expiry structures. Use value_pnl for calendars and diagonals.
"""

from __future__ import annotations

from datetime import date
from math import exp, inf, isfinite, log, sqrt

from scipy.stats import norm

from option_desk.chain.greeks import option_greeks, option_price, years_from_dte
from option_desk.schemas import (
    ContractScore,
    LegSide,
    OptionLeg,
    OptionRight,
    PositionGreeks,
    StockLeg,
    StrategyCandidate,
    StrategyKind,
    Variant,
)

CONTRACT_MULTIPLIER = 100


def make_candidate_id(ticker: str, kind: StrategyKind, variant: Variant, expiry: date) -> str:
    return f"{ticker}-{kind.value}-{variant.value}-{expiry:%Y%m%d}"


def _intrinsic(leg: OptionLeg, spot: float) -> float:
    strike = leg.quote.strike
    if leg.right is OptionRight.PUT:
        return max(strike - spot, 0.0)
    return max(spot - strike, 0.0)


def net_premium(legs: list[OptionLeg]) -> float:
    """Per share, positive when the legs collect more than they pay."""
    net = 0.0
    for leg in legs:
        cash = leg.quote.mid * leg.ratio
        net = net + cash if leg.side is LegSide.SHORT else net - cash
    return net


def _require_common_expiry(legs: list[OptionLeg]) -> None:
    if len({leg.quote.expiry for leg in legs}) > 1:
        raise ValueError("Expiration math requires a single expiry. Use value_pnl for mixed dates.")


def option_pnl_per_share(legs: list[OptionLeg], net: float, spot: float) -> float:
    _require_common_expiry(legs)
    value = net
    for leg in legs:
        owed = _intrinsic(leg, spot) * leg.ratio
        value = value - owed if leg.side is LegSide.SHORT else value + owed
    return value


def expiration_pnl(
    legs: list[OptionLeg],
    net: float,
    spot: float,
    *,
    contracts: int,
    multiplier: int = CONTRACT_MULTIPLIER,
    stock: StockLeg | None = None,
) -> float:
    """Dollars at expiry. Stock P/L is measured against its cost basis."""
    option = option_pnl_per_share(legs, net, spot) * multiplier * contracts
    if stock is None:
        return round(option, 2)
    held = (spot - stock.cost_basis) * multiplier * contracts
    return round(held + option, 2)


def _piece(legs: list[OptionLeg], net: float, spot: float, stock: StockLeg | None) -> tuple[float, float]:
    """(c, m) such that per-share P/L is c + m * S on the linear piece containing spot."""
    c, m = net, 0.0
    if stock is not None:
        c -= stock.cost_basis
        m += 1.0
    for leg in legs:
        strike = leg.quote.strike
        sign = -1.0 if leg.side is LegSide.SHORT else 1.0
        if leg.right is OptionRight.PUT and spot < strike:
            c += sign * strike * leg.ratio
            m -= sign * leg.ratio
        elif leg.right is OptionRight.CALL and spot > strike:
            c -= sign * strike * leg.ratio
            m += sign * leg.ratio
    return c, m


def _strikes(legs: list[OptionLeg]) -> list[float]:
    _require_common_expiry(legs)
    return sorted({leg.quote.strike for leg in legs})


def _pieces(legs: list[OptionLeg]) -> list[tuple[float, float, float]]:
    """(lo, hi, probe) for each linear piece between 0, the strikes, and infinity."""
    bounds = [0.0, *_strikes(legs), inf]
    out: list[tuple[float, float, float]] = []
    for lo, hi in zip(bounds, bounds[1:]):
        if hi <= lo:
            continue
        probe = lo + 1.0 if hi == inf else (lo + hi) / 2
        out.append((lo, hi, probe))
    return out


def breakevens(legs: list[OptionLeg], net: float, stock: StockLeg | None = None) -> list[float]:
    roots: list[float] = []
    for lo, hi, probe in _pieces(legs):
        c, m = _piece(legs, net, probe, stock)
        if m == 0:
            continue
        x = -c / m
        if lo - 1e-9 <= x <= hi + 1e-9 and (not roots or abs(x - roots[-1]) > 1e-9):
            roots.append(x)
    return roots


def nominal_breakeven(legs: list[OptionLeg], net: float, stock: StockLeg | None = None) -> float | None:
    """First real breakeven; if the payoff never crosses zero, where the first sloped piece would."""
    roots = breakevens(legs, net, stock)
    if roots:
        return roots[0]
    for _, _, probe in _pieces(legs):
        c, m = _piece(legs, net, probe, stock)
        if m != 0:
            return -c / m
    return None


def tail_slopes(legs: list[OptionLeg], net: float, stock: StockLeg | None = None) -> tuple[float, float]:
    """P/L slope near zero and beyond the highest strike, per share of underlying."""
    pieces = _pieces(legs)
    _, left = _piece(legs, net, pieces[0][2], stock)
    _, right = _piece(legs, net, pieces[-1][2], stock)
    return left, right


def payoff_extremes(
    legs: list[OptionLeg],
    net: float,
    *,
    contracts: int,
    multiplier: int = CONTRACT_MULTIPLIER,
    stock: StockLeg | None = None,
) -> tuple[float | None, float | None]:
    """(max_profit, max_loss) in dollars; None where the payoff is unbounded."""
    values = [
        expiration_pnl(legs, net, spot, contracts=contracts, multiplier=multiplier, stock=stock)
        for spot in (0.0, *_strikes(legs))
    ]
    _, right = tail_slopes(legs, net, stock)
    best = None if right > 0 and contracts > 0 else max(values)
    worst = None if right < 0 and contracts > 0 else min(values)
    max_loss = None if worst is None else round(max(-worst, 0.0), 2)
    return best, max_loss


def value_pnl(
    legs: list[OptionLeg],
    spot: float,
    days_forward: int,
    *,
    contracts: int,
    multiplier: int = CONTRACT_MULTIPLIER,
    stock: StockLeg | None = None,
    r: float = 0.04,
    q: float = 0.0,
    round_to_cents: bool = True,
) -> float:
    """Model P/L through the first expiry, measured against entry mids.

    A later date requires the settlement path of the expired legs. Keep full
    precision when finding roots, and round only the displayed position total.
    """
    if (not legs or type(days_forward) is not int or days_forward < 0
            or type(contracts) is not int or contracts <= 0
            or type(multiplier) is not int or multiplier <= 0
            or not all(isfinite(v) for v in (spot, r, q)) or spot < 0
            or (stock is not None and (not isfinite(stock.cost_basis) or stock.cost_basis < 0))):
        raise ValueError("Invalid valuation inputs")
    first = legs[0].quote
    total = 0.0
    for leg in legs:
        quote = leg.quote
        if (not quote.ticker or quote.ticker != first.ticker
                or (quote.right is not None and quote.right is not leg.right)
                or type(leg.ratio) is not int or leg.ratio <= 0
                or not isfinite(quote.strike) or quote.strike <= 0
                or not isfinite(quote.mid) or quote.mid < 0):
            raise ValueError("Inconsistent option leg")
        if (type(quote.dte) is not int or quote.dte < days_forward
                or (quote.expiry - first.expiry).days != quote.dte - first.dte):
            raise ValueError("Inconsistent quote dates or valuation past the first expiry")

        t_years = years_from_dte(quote.dte - days_forward)
        if t_years == 0:
            price = _intrinsic(leg, spot)
        else:
            if not isfinite(quote.iv) or quote.iv <= 0:
                raise ValueError("A live leg requires positive finite IV")
            if spot == 0:
                # At zero the logarithm in d1 is undefined. Use the BS limit.
                price = quote.strike * exp(-r * t_years) if leg.right is OptionRight.PUT else 0.0
            else:
                price = option_price(leg.right.value, spot, quote.strike, t_years, quote.iv, r, q)
            if price is None or not isfinite(price):
                raise ValueError("Cannot value live option leg")
        change = (price - leg.quote.mid) * leg.ratio
        total += -change if leg.side is LegSide.SHORT else change
    dollars = total * multiplier * contracts
    if stock is not None:
        dollars += (spot - stock.cost_basis) * multiplier * contracts
    if not isfinite(dollars):
        raise ValueError("Non-finite position value")
    return round(dollars, 2) if round_to_cents else dollars


def probability_of_profit(
    legs: list[OptionLeg],
    net: float,
    spot: float,
    stock: StockLeg | None = None,
) -> float | None:
    """Chance expiry P/L > 0 under a driftless lognormal at the legs' mean IV. Not a forecast."""
    _require_common_expiry(legs)
    if not legs or spot <= 0:
        return None
    iv = sum(leg.quote.iv for leg in legs) / len(legs)
    t_years = years_from_dte(max(leg.quote.dte for leg in legs))
    if iv <= 0 or t_years <= 0:
        return None
    sd = iv * sqrt(t_years)
    mu = log(spot) - 0.5 * sd * sd

    def cdf(x: float) -> float:
        if x <= 0:
            return 0.0
        if x == inf:
            return 1.0
        return float(norm.cdf((log(x) - mu) / sd))

    cuts = sorted({0.0, *_strikes(legs), *breakevens(legs, net, stock)})
    cuts.append(inf)
    held = 0.0 if stock is None else 1.0
    basis = 0.0 if stock is None else stock.cost_basis
    chance = 0.0
    for lo, hi in zip(cuts, cuts[1:]):
        probe = lo + 1.0 if hi == inf else (lo + hi) / 2
        if option_pnl_per_share(legs, net, probe) + held * (probe - basis) > 0:
            chance += cdf(hi) - cdf(lo)
    return round(min(max(chance, 0.0), 1.0), 4)


def position_greeks(
    legs: list[OptionLeg],
    spot: float,
    *,
    contracts: int,
    multiplier: int = CONTRACT_MULTIPLIER,
    stock: StockLeg | None = None,
    r: float = 0.04,
    q: float = 0.0,
) -> PositionGreeks | None:
    delta = gamma = theta = vega = 0.0
    for leg in legs:
        quote = leg.quote
        greeks = option_greeks(leg.right.value, spot, quote.strike, years_from_dte(quote.dte), quote.iv, r, q)
        if greeks is None:
            return None
        weight = (-1.0 if leg.side is LegSide.SHORT else 1.0) * leg.ratio * multiplier * contracts
        delta += weight * greeks.delta
        gamma += weight * greeks.gamma
        theta += weight * greeks.theta
        vega += weight * greeks.vega
    if stock is not None:
        delta += multiplier * contracts
    return PositionGreeks(
        delta=round(delta, 2),
        gamma=round(gamma, 4),
        theta=round(theta, 2),
        vega=round(vega, 2),
    )


def build_candidate(
    *,
    ticker: str,
    kind: StrategyKind,
    variant: Variant,
    legs: list[OptionLeg],
    contracts: int,
    spot: float,
    capital_required: float,
    stock: StockLeg | None = None,
    assignment_cash: float | None = None,
    score: ContractScore | None = None,
    multiplier: int = CONTRACT_MULTIPLIER,
    r: float = 0.04,
    q: float = 0.0,
) -> StrategyCandidate:
    if kind in (StrategyKind.CALENDAR, StrategyKind.DIAGONAL) or len({leg.quote.expiry for leg in legs}) != 1:
        raise ValueError("build_candidate requires a single expiry and a matching strategy")
    net = net_premium(legs)
    max_profit, max_loss = payoff_extremes(legs, net, contracts=contracts, multiplier=multiplier, stock=stock)
    return StrategyCandidate(
        candidate_id=make_candidate_id(ticker, kind, variant, min(leg.quote.expiry for leg in legs)),
        ticker=ticker,
        kind=kind,
        variant=variant,
        legs=legs,
        stock=stock,
        contracts=contracts,
        multiplier=multiplier,
        net_premium=round(net, 4),
        max_profit=max_profit,
        max_loss=max_loss,
        breakevens=[round(x, 4) for x in breakevens(legs, net, stock)],
        capital_required=round(capital_required, 2),
        shares_required=multiplier * contracts if stock is not None else 0,
        assignment_cash=assignment_cash,
        pop=probability_of_profit(legs, net, spot, stock),
        greeks=position_greeks(legs, spot, contracts=contracts, multiplier=multiplier, stock=stock, r=r, q=q),
        score=score,
    )
