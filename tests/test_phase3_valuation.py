"""Independent European value checks. No project pricing helpers in the oracle."""
from math import erf, exp, log, sqrt

import pytest

from option_desk.schemas import StockLeg
from option_desk.strategy import engine
from tests.test_strategy_engine import CALL, LONG, PUT, SHORT, _leg


def reference(right, spot, strike, days, sigma, r, q):
    if not days:
        return max(spot - strike if right == CALL else strike - spot, 0.0)
    time = days / 365
    discounted_strike = strike * exp(-r * time)
    if spot == 0:
        return 0.0 if right == CALL else discounted_strike
    forward = spot * exp((r - q) * time)
    vol = sigma * sqrt(time)
    z = log(forward / strike) / vol
    # Evaluate the option on the forward, independently of the desk's spot formula.
    sign = 1 if right == CALL else -1

    def cdf(x):
        return (1 + erf(sign * x / sqrt(2))) / 2

    return sign * exp(-r * time) * (forward * cdf(z + vol / 2) - strike * cdf(z - vol / 2))


@pytest.mark.parametrize("right", [CALL, PUT])
@pytest.mark.parametrize("far_strike", [95, 100, 105])
@pytest.mark.parametrize("elapsed", [0, 11, 21])
def test_calendar_and_diagonal_match_independent_values(right, far_strike, elapsed):
    legs = [_leg(SHORT, right, 100, 3.25, dte=21, iv=.42),
            _leg(LONG, right, far_strike, 6.75, dte=63, iv=.27)]
    for spot in (0, 40, 95, 99.999, 100, 100.001, 105, 180):
        near = reference(right, spot, 100, 21 - elapsed, .42, .051, .017)
        far = reference(right, spot, far_strike, 63 - elapsed, .27, .051, .017)
        expected = (3.25 - 6.75 + far - near) * 3 * 50
        got = engine.value_pnl(legs, spot, elapsed, contracts=3, multiplier=50, r=.051, q=.017)
        assert got == pytest.approx(expected, abs=.005001)


def test_protected_stock_and_unequal_ratios_use_their_own_units():
    legs = [_leg(LONG, PUT, 95, 2.2, dte=30), _leg(SHORT, CALL, 110, 1.1, dte=30)]
    legs[0].ratio = 2
    for spot in (0, 75, 100, 120):
        expected = (spot - 90 + 2 * (max(95 - spot, 0) - 2.2) + 1.1 - max(spot - 110, 0)) * 200
        assert engine.value_pnl(legs, spot, 30, contracts=2, stock=StockLeg(cost_basis=90)) == pytest.approx(expected)


@pytest.mark.parametrize("change", [
    {"iv": 0}, {"iv": float("nan")}, {"mid": float("inf")}, {"mid": -1}, {"strike": 0},
    {"ticker": "MSFT"}, {"dte": 27}, {"right": PUT},
])
def test_reject_inconsistent_or_unpriceable_far_leg(change):
    legs = [_leg(SHORT, CALL, 100, 1), _leg(LONG, CALL, 100, 3, dte=28)]
    legs[1].quote = legs[1].quote.model_copy(update=change)
    with pytest.raises(ValueError):
        engine.value_pnl(legs, 100, 7, contracts=1)


@pytest.mark.parametrize("change", [
    {"days_forward": -1}, {"days_forward": 8}, {"days_forward": 1.25}, {"contracts": 0},
    {"multiplier": -100}, {"spot": -1}, {"spot": float("nan")}, {"q": float("inf")},
])
def test_reject_invalid_scenarios_and_unknown_settlement_path(change):
    legs = [_leg(SHORT, PUT, 100, 1), _leg(LONG, PUT, 100, 3, dte=28)]
    with pytest.raises(ValueError):
        engine.value_pnl(legs, **({"spot": 100, "days_forward": 0, "contracts": 1} | change))


def test_only_expired_leg_may_use_intrinsic_without_iv(monkeypatch):
    legs = [_leg(SHORT, CALL, 100, 1, iv=0)]
    assert engine.value_pnl(legs, 102, 7, contracts=1) == -100
    legs.append(_leg(LONG, CALL, 100, 3, dte=28))
    monkeypatch.setattr(engine, "option_price", lambda *args: None)
    with pytest.raises(ValueError):
        engine.value_pnl(legs, 102, 7, contracts=1)
