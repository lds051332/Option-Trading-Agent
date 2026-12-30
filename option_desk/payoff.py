from __future__ import annotations

from option_desk.schemas import (
    DeskAction,
    DeskMode,
    DeskOutput,
    ExpirationPayoff,
    LegSide,
    PayoffPoint,
    StrategyCandidate,
    Structure,
    TickerDecision,
    TickerSnapshot,
)
from option_desk.strategy.engine import (
    breakevens,
    expiration_pnl as legs_pnl,
    net_premium,
    nominal_breakeven,
    tail_slopes,
)
from option_desk.strategy.wheel import structure_for, wheel_candidate

_CONTRACT_MULT = 100.0


def expiration_pnl(
    spot_at_expiry: float,
    *,
    short_strike: float,
    credit_per_share: float,
    long_strike: float | None = None,
    contracts: int,
) -> float:
    """Expiration P/L in dollars for a short put or bull put spread, European-style."""
    short_intr = max(short_strike - spot_at_expiry, 0.0)
    long_intr = max((long_strike or 0.0) - spot_at_expiry, 0.0) if long_strike is not None else 0.0
    per_share = credit_per_share - short_intr + long_intr
    return round(per_share * _CONTRACT_MULT * contracts, 2)


def expiration_pnl_covered_call(
    spot_at_expiry: float,
    *,
    short_strike: float,
    credit_per_share: float,
    cost_basis: float,
    contracts: int,
) -> float:
    """Stock + short call expiration P/L versus cost basis, in dollars."""
    stock = (spot_at_expiry - cost_basis) * _CONTRACT_MULT * contracts
    call_opt = (credit_per_share - max(spot_at_expiry - short_strike, 0.0)) * _CONTRACT_MULT * contracts
    return round(stock + call_opt, 2)


def _window(spot: float, anchors: list[float], ref_strike: float) -> tuple[float, float]:
    lo = min(spot, *anchors)
    hi = max(spot, *anchors)
    span = max(hi - lo, max(ref_strike * 0.08, 8.0))
    pad = span * 0.35
    x_min = max(0.0, lo - pad)
    x_max = hi + pad
    if x_max <= x_min:
        x_max = x_min + 10.0
    return round(x_min, 4), round(x_max, 4)


def _unique_spots(*values: float) -> list[float]:
    out: list[float] = []
    for value in sorted(values):
        if not out or abs(value - out[-1]) > 1e-6:
            out.append(round(value, 4))
    return out


def expiration_payoff(candidate: StrategyCandidate, spot: float) -> ExpirationPayoff | None:
    """Chart data for a single-expiry candidate. Never mix different expiries or present an unlimited loss as a dollar cap."""
    structure = structure_for(candidate.kind)
    if structure is None:
        from option_desk.general.profiles import PROFILES, TWO_SIDED
        from option_desk.general.structures import valid_candidate

        if candidate.kind in TWO_SIDED and not valid_candidate(candidate, spot):
            return None

        from option_desk.general.hedge import HEDGES
        if candidate.kind not in PROFILES and candidate.kind not in HEDGES:  # Do not enable future strategy families by accident.
            return None
    legs, stock = candidate.legs, candidate.stock
    if not legs or candidate.contracts <= 0 or len({leg.quote.expiry for leg in legs}) != 1:
        return None
    net = net_premium(legs)
    breakeven = nominal_breakeven(legs, net, stock)
    if breakeven is None:
        return None
    real_roots = breakevens(legs, net, stock)
    roots = real_roots or [max(0.0, breakeven)]  # A nominal anchor cannot be a negative stock price.
    shorts = [leg for leg in legs if leg.side is LegSide.SHORT]
    longs = [leg for leg in legs if leg.side is LegSide.LONG]
    anchor_leg = (shorts or legs)[0]
    strikes = [leg.quote.strike for leg in legs]
    basis = stock.cost_basis if stock is not None else None
    extras = [basis] if basis is not None else []
    x_min, x_max = _window(spot, [*strikes, *roots, *extras], anchor_leg.quote.strike)

    def pnl_at(at: float) -> float:
        return legs_pnl(
            legs,
            net,
            at,
            contracts=candidate.contracts,
            multiplier=candidate.multiplier,
            stock=stock,
        )

    values = [pnl_at(at) for at in (0.0, *strikes, x_max)]
    left, right = tail_slopes(legs, net, stock)
    if right < 0:
        return None  # This desk does not quote unbounded-risk structures.
    return ExpirationPayoff(
        structure=structure,
        kind=candidate.kind,
        breakevens=[round(x, 4) for x in real_roots],
        max_profit_unbounded=right > 0,
        spot=spot,
        expiry=anchor_leg.quote.expiry,
        dte=anchor_leg.quote.dte,
        short_strike=anchor_leg.quote.strike,
        long_strike=longs[0].quote.strike if longs else None,
        breakeven=round(breakeven, 4),
        credit_per_share=round(net, 4),
        contracts=candidate.contracts,
        max_profit=None if right > 0 else max(values),
        max_loss=round(max(0.0, -min(values)), 2),
        loss_limited=left <= 0 and right >= 0,
        assignment_cash=candidate.assignment_cash,
        cost_basis=basis,
        pnl_at_spot=pnl_at(spot),
        x_min=x_min,
        x_max=x_max,
        points=[PayoffPoint(spot=s, pnl=pnl_at(s)) for s in _unique_spots(x_min, x_max, *strikes, *roots, *extras)],
    )


def build_payoff(decision: TickerDecision, snapshot: TickerSnapshot) -> ExpirationPayoff | None:
    if decision.action != DeskAction.OPEN or decision.delta_bucket is None:
        return None
    bucket = snapshot.buckets.get(decision.delta_bucket)
    if bucket is None:
        return None
    if decision.contract_id and decision.contract_id != bucket.csp.contract_id:
        return None
    structure = decision.structure or (
        Structure.COVERED_CALL if snapshot.mode is DeskMode.CALL else Structure.CSP
    )
    candidate = wheel_candidate(snapshot, decision.delta_bucket, structure)
    if candidate is None:
        return None
    return expiration_payoff(candidate, snapshot.spot)


def attach_payoffs(output: DeskOutput, snapshots: list[TickerSnapshot]) -> DeskOutput:
    by_ticker = {snap.ticker: snap for snap in snapshots}
    decisions: list[TickerDecision] = []
    for decision in output.decisions:
        snap = by_ticker.get(decision.ticker)
        payoff = build_payoff(decision, snap) if snap else None
        decisions.append(decision.model_copy(update={"payoff": payoff}))
    return output.model_copy(update={"decisions": decisions})
