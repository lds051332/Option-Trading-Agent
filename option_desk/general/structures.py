"""Deterministic, bounded construction and validation of same-expiry two-sided trades."""
from datetime import date
from decimal import Decimal, ROUND_CEILING
from itertools import product
from math import isfinite

from option_desk.general.books import _tradable, liquidity_key, usable_quote
from option_desk.general.profiles import (
    CREDIT_WING_PCT, DIRECTIONAL, MAX_CONTRACTS, MAX_LEG_SPREAD_PCT, MAX_WING_SPREAD_PCT,
    TWO_SIDED, is_short_premium,
)
from option_desk.schemas import (
    ContractQuote, LegSide, OptionLeg, OptionRight, StrategyCandidate, StrategyKind as K, Variant,
)
from option_desk.strategy import engine

P, C = OptionRight.PUT, OptionRight.CALL
BUY, SELL = LegSide.LONG, LegSide.SHORT
IRON = ((BUY, P), (SELL, P), (SELL, C), (BUY, C))
LONG_VOL = ((BUY, P), (BUY, C))


def entry_loss(legs: list[OptionLeg]) -> Decimal | None:
    """Unrounded USD risk for one validated same-expiry option group at the quoted sides."""
    signed = [(1 if leg.side == BUY else -1, leg.quote) for leg in legs]
    cash = -sum(sign * Decimal(str(q.ask if sign > 0 else q.bid)) for sign, q in signed)
    slope = sum(sign for sign, q in signed if q.right == C)
    # Between adjacent strikes the payoff is linear. Beyond the final knot
    # only calls contribute to the slope. Reject unbounded loss and a
    # nonpositive best outcome even when the midpoint trade looks viable.
    values = [
        cash + sum(sign * max(0, (price - Decimal(str(q.strike))) * (1 if q.right == C else -1))
                   for sign, q in signed)
        for price in [Decimal(0), *(Decimal(str(q.strike)) for _, q in signed)]
    ]
    if slope < 0 or (slope == 0 and max(values) <= 0) or min(values) >= 0:
        return None
    return -min(values) * 100


def entry_charge(unit: Decimal, contracts: int, mid_loss: float) -> float:
    """Round the total up once, retaining the midpoint floor for rounded books."""
    return float(max(unit * contracts, Decimal(str(mid_loss))).quantize(Decimal(".01"), rounding=ROUND_CEILING))


def _entry_matches(c: StrategyCandidate) -> bool:
    unit = entry_loss(c.legs)
    return unit is not None and c.risk_required == c.capital_required == entry_charge(unit, c.contracts, c.max_loss)


def _in_band(q, spot, target):
    if target is None:
        return abs(q.strike - spot) <= .025 * spot
    otm = q.strike < spot if q.right == P else q.strike > spot
    return otm and abs(abs(q.delta) - target.delta) <= target.band + 1e-12


def _wing(wing, main, spot):
    width = main.strike - wing.strike if main.right == P else wing.strike - main.strike
    return .025 * spot <= width <= .075 * spot


def leg_error(kind, legs, ticker, spot, as_of, expiry) -> str | None:
    if kind not in TWO_SIDED or not isfinite(spot) or spot <= 0:
        return "shape"
    iron = is_short_premium(kind)
    shape = IRON if iron else LONG_VOL
    if len(legs) != len(shape) or len({leg.quote.contract_id for leg in legs}) != len(shape):
        return "shape"
    for leg, (side, right) in zip(legs, shape):
        q = leg.quote
        if (leg.side is not side or leg.right is not right or q.right is not right or leg.ratio != 1
                or not q.contract_id.strip() or q.ticker != ticker or q.expiry != expiry
                or not 7 <= q.dte <= 60 or (as_of and q.dte != (expiry - as_of).days)
                or q.dte != legs[0].quote.dte):
            return "shape"
        limit = MAX_WING_SPREAD_PCT if iron and side == BUY else MAX_LEG_SPREAD_PCT
        if not usable_quote(q, limit):
            return "quote"
    put, call = [leg.quote for leg in (legs[1:3] if iron else legs)]
    target = TWO_SIDED[kind].primary
    if not all(_in_band(q, spot, target) for q in (put, call)) or (not target and put.strike != call.strike):
        return "shape"
    net = engine.net_premium(legs)
    if iron:
        left, right = legs[0].quote, legs[-1].quote
        if not _wing(left, put, spot) or not _wing(right, call, spot):
            return "shape"
        # Subtract quoted decimal prices before comparing. E.g. 90 - 87.10
        # as floats exceeds 2.90, admitting a zero-P/L plateau as a crossing.
        sides = ((put, left), (call, right))
        credits = [Decimal(str(main.mid)) - Decimal(str(wing.mid)) for main, wing in sides]
        widths = [abs(Decimal(str(main.strike)) - Decimal(str(wing.strike))) for main, wing in sides]
        if min(credits) <= 0 or sum(credits) >= min(widths):
            return "credit"
        executable = sum(Decimal(str(q.bid)) for q in (put, call)) - sum(
            Decimal(str(q.ask)) for q in (left, right))
        if executable <= 0:
            return "executable"
    elif net >= 0:
        return "debit"
    roots = engine.breakevens(legs, net)
    if len(roots) != 2 or not 0 < roots[0] < spot < roots[1]:
        return "roots"
    pnl = engine.option_pnl_per_share(legs, net, spot)
    if (pnl <= 0 if iron else pnl >= 0):
        return "spot"
    return None


def valid_candidate(c: StrategyCandidate, spot: float, as_of: date | None = None) -> bool:
    if (not c.legs or c.stock or c.shares_required or c.multiplier != 100
            or type(c.contracts) is not int or not 1 <= c.contracts <= MAX_CONTRACTS
            or c.variant not in (Variant.STANDARD, Variant.CONSERVATIVE)):
        return False
    if leg_error(c.kind, c.legs, c.ticker, spot, as_of, c.legs[0].quote.expiry):
        return False
    net = engine.net_premium(c.legs)
    profit, loss = engine.payoff_extremes(c.legs, net, contracts=c.contracts)
    return (loss is not None and isfinite(loss) and loss > 0
            and c.max_loss == loss and _entry_matches(c) and c.max_profit == profit
            and c.net_premium == round(net, 4)
            and c.breakevens == [round(x, 4) for x in engine.breakevens(c.legs, net)])


def valid_directional_candidate(c: StrategyCandidate, as_of: date) -> bool:
    """Validate actual legs independently of the strategy name and reported totals."""
    profile = DIRECTIONAL[c.kind]
    single = profile.family == "long"
    if (c.stock or c.shares_required or c.multiplier != 100 or type(c.contracts) is not int
            or not 1 <= c.contracts <= MAX_CONTRACTS or c.variant not in profile.primary
            or len(c.legs) != (1 if single else 2)
            or len({leg.quote.contract_id for leg in c.legs}) != len(c.legs)):
        return False
    expiry = c.legs[0].quote.expiry
    dte = (expiry - as_of).days
    if not profile.min_dte <= dte <= profile.max_dte:
        return False
    credit = profile.family == "credit"
    for leg in c.legs:
        q = leg.quote
        limit = MAX_WING_SPREAD_PCT if credit and leg.side is BUY else MAX_LEG_SPREAD_PCT
        if (leg.right is not profile.right or q.right is not leg.right or leg.ratio != 1
                or not q.contract_id.strip() or q.ticker != c.ticker or q.expiry != expiry or q.dte != dte
                or not _tradable(q, limit)):
            return False
    legs = sorted(c.legs, key=lambda l: l.quote.strike, reverse=profile.right is P)
    if legs[0].side is not (SELL if credit else BUY):
        return False
    if not single:
        if legs[1].side is not (BUY if credit else SELL):
            return False
        a, b = (leg.quote for leg in legs)
        width = abs(Decimal(str(a.strike)) - Decimal(str(b.strike)))
        if not 0 < Decimal(str(a.mid)) - Decimal(str(b.mid)) < width:
            return False
    net = engine.net_premium(c.legs)
    profit, loss = engine.payoff_extremes(c.legs, net, contracts=c.contracts)
    roots = [round(x, 4) for x in engine.breakevens(c.legs, net)]
    return (c.net_premium == round(net, 4) and c.max_loss == loss and _entry_matches(c)
            and c.max_profit == profit and (profit is None or profit > 0)
            and len(roots) == 1 and roots == c.breakevens)


def _primaries(pool, spot, target):
    mains = [q for q in pool if usable_quote(q) and _in_band(q, spot, target)]
    if target:
        def best(right):
            return sorted((q for q in mains if q.right == right),
                          key=lambda q: (abs(q.delta - target.delta), liquidity_key(q)))[:3]
        return product(best(P), best(C))
    books = {P: {}, C: {}}
    for q in sorted(mains, key=liquidity_key):
        books[q.right].setdefault(q.strike, q)
    both = books[P].keys() & books[C].keys()
    keys = sorted(both, key=lambda k: (abs(k - spot), liquidity_key(books[P][k]), liquidity_key(books[C][k])))
    return [(books[P][k], books[C][k]) for k in keys[:3]]


def select_legs(kind: K, quotes: list[ContractQuote], ticker: str, spot: float,
                as_of: date, expiry: date) -> tuple[list[OptionLeg], str | None]:
    pool = [q for q in quotes if q.ticker == ticker and q.expiry == expiry and q.right in (P, C)
            and q.dte == (expiry - as_of).days and usable_quote(q, MAX_WING_SPREAD_PCT)]

    def wings(main):
        choices = (q for q in pool if q.right == main.right and _wing(q, main, spot))
        return sorted(choices, key=lambda q: (abs(abs(q.strike - main.strike) - CREDIT_WING_PCT * spot),
                                              liquidity_key(q)))[:3]

    iron = is_short_premium(kind)
    reason = "legs"
    for put, call in _primaries(pool, spot, TWO_SIDED[kind].primary):
        combos = ((l, put, call, r) for l, r in product(wings(put), wings(call))) if iron else [(put, call)]
        for combo in combos:
            legs = [OptionLeg(side=side, right=right, quote=q)
                    for (side, right), q in zip(IRON if iron else LONG_VOL, combo, strict=True)]
            error = leg_error(kind, legs, ticker, spot, as_of, expiry)
            if error is None:
                return legs, None
            if reason != "executable":
                reason = error
    return [], reason
