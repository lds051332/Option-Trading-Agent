from datetime import date, timedelta
from math import log, sqrt

import pytest
from scipy.stats import norm

from option_desk.chain.greeks import option_greeks, option_price, years_from_dte
from option_desk.payoff import expiration_pnl as legacy_put_pnl, expiration_pnl_covered_call as legacy_cc_pnl
from option_desk.schemas import (
    ContractQuote,
    LegSide,
    OptionLeg,
    OptionRight,
    StockLeg,
    StrategyKind,
    Variant,
)
from option_desk.strategy.engine import (
    breakevens,
    build_candidate,
    expiration_pnl,
    make_candidate_id,
    net_premium,
    nominal_breakeven,
    payoff_extremes,
    position_greeks,
    probability_of_profit,
    tail_slopes,
    value_pnl,
)

SHORT, LONG = LegSide.SHORT, LegSide.LONG
PUT, CALL = OptionRight.PUT, OptionRight.CALL


def _quote(strike: float, mid: float, *, dte: int = 7, iv: float = 0.4, right: OptionRight = PUT) -> ContractQuote:
    expiry = date(2026, 9, 4) + timedelta(days=dte)
    return ContractQuote(
        contract_id=f"NVDA-{expiry.isoformat()}-{right.value}-{strike:g}",
        ticker="NVDA",
        expiry=expiry,
        dte=dte,
        strike=strike,
        bid=mid - 0.05,
        ask=mid + 0.05,
        mid=mid,
        iv=iv,
        delta=0.2,
        spread_pct=0.05,
        right=right,
    )


def _leg(side: LegSide, right: OptionRight, strike: float, mid: float, **kw) -> OptionLeg:
    return OptionLeg(side=side, right=right, quote=_quote(strike, mid, right=right, **kw))


def _fair(side: LegSide, right: OptionRight, strike: float, *, spot: float = 100.0, dte: int = 7, iv: float = 0.4) -> OptionLeg:
    price = option_price(right.value, spot, strike, years_from_dte(dte), iv)
    return _leg(side, right, strike, round(price, 4), dte=dte, iv=iv)


def _iron_condor() -> list[OptionLeg]:
    return [
        _leg(SHORT, PUT, 90, 1.2),
        _leg(LONG, PUT, 85, 0.5),
        _leg(SHORT, CALL, 110, 1.1),
        _leg(LONG, CALL, 115, 0.4),
    ]


@pytest.mark.parametrize("spot", [0.0, 120.0, 150.0, 155.0, 158.95, 159.99, 160.0, 175.5, 400.0])
def test_engine_matches_legacy_put_and_spread_formulas(spot):
    csp = [_leg(SHORT, PUT, 160, 1.05)]
    assert expiration_pnl(csp, net_premium(csp), spot, contracts=3) == legacy_put_pnl(
        spot, short_strike=160, credit_per_share=1.05, contracts=3
    )
    spread = [_leg(SHORT, PUT, 160, 1.05), _leg(LONG, PUT, 150, 0.25)]
    net = net_premium(spread)
    assert expiration_pnl(spread, net, spot, contracts=2) == legacy_put_pnl(
        spot, short_strike=160, credit_per_share=net, long_strike=150, contracts=2
    )


@pytest.mark.parametrize("spot", [0.0, 150.0, 168.95, 179.0, 180.0, 210.0])
def test_engine_matches_legacy_covered_call_formula(spot):
    legs = [_leg(SHORT, CALL, 180, 1.05)]
    stock = StockLeg(cost_basis=170)
    assert expiration_pnl(legs, net_premium(legs), spot, contracts=3, stock=stock) == legacy_cc_pnl(
        spot, short_strike=180, credit_per_share=1.05, cost_basis=170, contracts=3
    )


def test_iron_condor_has_two_breakevens_and_capped_tails():
    legs = _iron_condor()
    net = net_premium(legs)
    assert net == pytest.approx(1.4)
    assert breakevens(legs, net) == pytest.approx([88.6, 111.4])
    best, worst = payoff_extremes(legs, net, contracts=2)
    assert best == pytest.approx(280.0)
    assert worst == pytest.approx(720.0)
    assert tail_slopes(legs, net) == (0.0, 0.0)


def test_long_straddle_debit_and_open_upside():
    legs = [_leg(LONG, PUT, 100, 3.0), _leg(LONG, CALL, 100, 3.2)]
    net = net_premium(legs)
    assert net == pytest.approx(-6.2)
    assert breakevens(legs, net) == pytest.approx([93.8, 106.2])
    best, worst = payoff_extremes(legs, net, contracts=1)
    assert best is None
    assert worst == pytest.approx(620.0)


def test_naked_short_call_reports_unbounded_loss():
    legs = [_leg(SHORT, CALL, 110, 1.0)]
    best, worst = payoff_extremes(legs, net_premium(legs), contracts=1)
    assert best == pytest.approx(100.0)
    assert worst is None


def test_underwater_covered_call_has_no_breakeven_but_a_nominal_one():
    legs = [_leg(SHORT, CALL, 180, 1.05)]
    stock = StockLeg(cost_basis=200)
    net = net_premium(legs)
    assert breakevens(legs, net, stock) == []
    assert nominal_breakeven(legs, net, stock) == pytest.approx(198.95)


def test_value_pnl_converges_to_expiration_and_starts_near_zero():
    legs = [_fair(SHORT, PUT, 95), _fair(LONG, PUT, 90)]
    net = net_premium(legs)
    for spot in (80.0, 92.5, 100.0):
        assert value_pnl(legs, spot, 7, contracts=2) == expiration_pnl(legs, net, spot, contracts=2)
    assert abs(value_pnl(legs, 100.0, 0, contracts=2)) < 0.05


def test_calendar_value_at_front_expiry_keeps_the_back_month():
    front = _fair(SHORT, CALL, 100, dte=7)
    back = _fair(LONG, CALL, 100, dte=35)
    pnl = value_pnl([front, back], 100.0, 7, contracts=1)
    back_left = option_price("C", 100.0, 100.0, years_from_dte(28), 0.4)
    expected = (front.quote.mid + back_left - back.quote.mid) * 100
    assert pnl == pytest.approx(expected, abs=0.01)
    assert pnl > 0


def test_probability_of_profit_matches_lognormal_for_short_put():
    legs = [_leg(SHORT, PUT, 95, 1.0, dte=30, iv=0.3)]
    sd = 0.3 * sqrt(30 / 365)
    mu = log(100.0) - 0.5 * sd * sd
    expected = 1 - norm.cdf((log(94.0) - mu) / sd)
    assert probability_of_profit(legs, net_premium(legs), 100.0) == pytest.approx(expected, abs=1e-4)


def test_probability_of_profit_is_low_for_far_long_call():
    legs = [_leg(LONG, CALL, 120, 0.3, dte=7)]
    pop = probability_of_profit(legs, net_premium(legs), 100.0)
    assert pop is not None and pop < 0.1


def test_position_greeks_sign_and_scale():
    put = _fair(SHORT, PUT, 95)
    greeks = position_greeks([put], 100.0, contracts=3)
    one = option_greeks("P", 100.0, 95.0, years_from_dte(7), 0.4)
    assert greeks is not None and one is not None
    assert greeks.delta == pytest.approx(-one.delta * 300, abs=0.01)
    assert greeks.delta > 0 and greeks.theta > 0 and greeks.vega < 0
    covered = position_greeks([_fair(SHORT, CALL, 105)], 100.0, contracts=1, stock=StockLeg(cost_basis=90))
    assert covered is not None and 0 < covered.delta < 100


def test_build_candidate_fills_derived_fields():
    legs = _iron_condor()
    cand = build_candidate(
        ticker="NVDA",
        kind=StrategyKind.IRON_CONDOR,
        variant=Variant.STANDARD,
        legs=legs,
        contracts=2,
        spot=100.0,
        capital_required=720.0,
    )
    assert cand.candidate_id == "NVDA-IRON_CONDOR-standard-20260911"
    assert cand.candidate_id == make_candidate_id("NVDA", StrategyKind.IRON_CONDOR, Variant.STANDARD, date(2026, 9, 11))
    assert cand.net_premium == 1.4
    assert cand.max_profit == 280.0 and cand.max_loss == 720.0
    assert cand.breakevens == [88.6, 111.4]
    assert cand.shares_required == 0
    assert cand.pop is not None and 0 < cand.pop < 1
    assert cand.greeks is not None
