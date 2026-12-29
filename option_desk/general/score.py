"""Comparable scores for variants within a family, not for choosing between families."""

from option_desk.chain import quality
from option_desk.general.eligibility import family_of
from option_desk.schemas import DeskMode, LegSide, OptionRight, ShortLegBreach, StrategyCandidate, StrategyScore, ViewDirection
from option_desk.strategy.engine import expiration_pnl


def score_strategy(
    candidate: StrategyCandidate, *, spot: float, direction: ViewDirection,
    iv_hv_ratio: float | None, closes: list[float],
) -> StrategyScore:
    family = family_of(candidate.kind)
    legs = candidate.legs
    liquidity = min(quality.clamp((quality._spread_score(leg.quote) + quality._liq_score(leg.quote)) / 2) for leg in legs)
    if family == "term":
        # No common expiration. Do not score an invented maximum profit or POP.
        fit = quality.clamp(50 + 100 * (candidate.term_iv_ratio - 1))
        return StrategyScore(total=round((fit + liquidity) / 2), iv_fit=fit, liquidity=liquidity)
    if family == "hedge":
        # Compare reduction in protected downside with unhedged stock exposure.
        protection = quality.clamp(100 * (1 - candidate.max_loss / (spot * candidate.shares_required)))
        return StrategyScore(total=round((protection + liquidity) / 2), liquidity=liquidity)
    dte = legs[0].quote.dte
    em = quality.expected_move_pct(sum(leg.quote.iv for leg in legs) / len(legs), dte)
    sign = 1 if direction is ViewDirection.BULLISH else -1
    loss = candidate.max_loss
    reward = candidate.max_profit
    if family == "long_vol" and spot > 0 and em > 0:
        reward = min(expiration_pnl(legs, candidate.net_premium, at, contracts=candidate.contracts,
                                    multiplier=candidate.multiplier)
                     for at in (max(0, spot * (1 - em)), spot * (1 + em)))
    elif reward is None and spot > 0 and em > 0:
        reward = expiration_pnl(legs, candidate.net_premium, max(0.0, spot * (1 + sign * em)),
                                contracts=candidate.contracts, multiplier=candidate.multiplier, stock=candidate.stock)
    rr = reward / loss if reward is not None and loss is not None and loss > 0 else None
    rr_score = None
    if rr is not None:
        base, width = (0.15, 0.35) if family in ("credit", "iron") else (0.5, 1.5)
        rr_score = quality.clamp((rr - base) / width * 100)

    move_ratio = move_score = None
    if spot > 0 and em > 0 and candidate.breakevens:
        gap = min(candidate.breakevens, key=lambda root: abs(root - spot)) - spot
        if family in ("credit", "iron"):
            move_ratio = abs(gap) / (spot * em)
            move_score = quality.clamp((move_ratio - 0.5) * 100)
        else:
            move_ratio = (abs(gap) if family == "long_vol" else sign * gap) / (spot * em)
            move_score = quality.clamp(100 - max(0.0, move_ratio) * 50)

    hist_rate, samples = None, 0
    if family == "credit":
        short = next(leg for leg in legs if leg.side is LegSide.SHORT)
        mode = DeskMode.PUT if short.right is OptionRight.PUT else DeskMode.CALL
        hist_rate, samples = quality.historical_breach_rate(
            closes, quality.cushion_pct(spot, short.quote.strike, mode), quality.trading_days(dte), mode,
        )
    breaches = None
    if family == "iron":
        breaches = []
        for leg in legs:
            if leg.side != LegSide.SHORT:
                continue
            mode = DeskMode.PUT if leg.right == OptionRight.PUT else DeskMode.CALL
            q = leg.quote
            rate, count = quality.historical_breach_rate(
                closes, quality.cushion_pct(spot, q.strike, mode), quality.trading_days(dte), mode)
            breaches.append(ShortLegBreach(
                right=leg.right, strike=q.strike, delta=abs(q.delta), rate=rate, samples=count,
                elevated=quality.breach_exceeds_delta(rate, abs(q.delta)),
            ))
    pop = quality.clamp(candidate.pop * 100) if candidate.pop is not None else None
    slope = {"credit": 100, "iron": 100, "long_vol": -100, "long": -100, "debit": -50}[family]
    iv_fit = None if iv_hv_ratio is None else quality.clamp(50 + (iv_hv_ratio - 1) * slope)
    available = [(value, w) for value, w in ((pop, 25), (rr_score, 25), (move_score, 20), (iv_fit, 15), (liquidity, 15)) if value is not None]
    total = quality.clamp(sum(value * w for value, w in available) / sum(w for _, w in available))
    return StrategyScore(total=total, pop=pop, reward_risk=rr_score, move=move_score, iv_fit=iv_fit,
                         liquidity=liquidity, reward_risk_ratio=rr, move_ratio=move_ratio,
                         hist_breach_rate=hist_rate, hist_breach_samples=samples, short_leg_breaches=breaches)
