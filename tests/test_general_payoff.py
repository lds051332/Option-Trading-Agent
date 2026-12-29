from option_desk.payoff import expiration_payoff
from option_desk.schemas import StrategyKind, Variant
from option_desk.strategy.engine import build_candidate
from tests.test_strategy_engine import CALL, LONG, PUT, SHORT, _leg


def _candidate(kind, *legs):
    return build_candidate(ticker="NVDA", kind=kind, variant=Variant.STANDARD, legs=list(legs),
                           contracts=2, spot=100, capital_required=800)


def test_long_call_risk_and_unbounded_reward():
    candidate = _candidate(StrategyKind.LONG_CALL, _leg(LONG, CALL, 99, 4))
    chart = expiration_payoff(candidate, 100)
    assert chart.kind is candidate.kind and chart.structure is None
    assert chart.loss_limited and chart.max_loss == 800
    assert chart.max_profit_unbounded and chart.max_profit is None
    assert chart.breakevens == [103] and chart.short_strike == 99
    assert any(p.spot == 103 and p.pnl == 0 for p in chart.points)


def test_long_put_and_bear_call_spread_use_theoretical_extremes():
    long_put = _candidate(StrategyKind.LONG_PUT, _leg(LONG, PUT, 100, 4))
    chart = expiration_payoff(long_put, 100)
    assert chart.loss_limited and not chart.max_profit_unbounded
    assert (chart.max_loss, chart.max_profit) == (800, 19200)
    spread = _candidate(StrategyKind.BEAR_CALL_SPREAD, _leg(SHORT, CALL, 105, 2), _leg(LONG, CALL, 110, 1))
    chart = expiration_payoff(spread, 100)
    assert chart.loss_limited and not chart.max_profit_unbounded
    assert (chart.max_loss, chart.max_profit, chart.breakevens) == (800, 200, [106])


def test_no_single_expiry_chart_for_calendar_or_unbounded_risk():
    # A stored or externally constructed candidate can bypass the new builder guard.
    spread = _candidate(StrategyKind.BEAR_CALL_SPREAD, _leg(SHORT, CALL, 105, 2), _leg(LONG, CALL, 110, 1))
    mixed = spread.model_copy(update={"legs": [spread.legs[0], _leg(LONG, CALL, 110, 1, dte=30)]})
    assert expiration_payoff(mixed, 100) is None
    assert expiration_payoff(mixed.model_copy(update={"kind": StrategyKind.DIAGONAL}), 100) is None
    short = _candidate(StrategyKind.BEAR_CALL_SPREAD, _leg(SHORT, CALL, 105, 2))
    assert expiration_payoff(short, 100) is None
