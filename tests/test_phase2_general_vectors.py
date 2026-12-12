"""P2-P01: check hand-calculated oracles against the existing engine, not future templates."""

from math import erf, log, sqrt

import pytest

from option_desk.chain.quality import build_iv_context
from option_desk.general.eligibility import eligible_kinds
from option_desk.schemas import IvRegime, StrategyKind, Variant, ViewDirection
from option_desk.strategy.engine import build_candidate, expiration_pnl
from tests.phase2_general_vectors import CLOSES, MATRIX, REGIMES, SPOT, TICKER, VECTORS


def _cdf(x):
    # Independent CDF from the documented inputs; no production Greeks/POP helpers.
    sd = .40 * sqrt(35 / 365)
    mu = log(100) - sd**2 / 2
    return (1 + erf((log(x) - mu) / (sd * sqrt(2)))) / 2


@pytest.mark.parametrize("name", VECTORS)
def test_generic_engine_matches_hand_calculated_vectors(name):
    v = VECTORS[name]
    legs = v.legs()
    low, high = v.roots
    profit_inside = v.best is not None
    middle_probability = _cdf(high) - _cdf(low)
    pop = middle_probability if profit_inside else 1 - middle_probability
    positions = []
    for n in (1, 2):
        c = build_candidate(ticker=TICKER, kind=StrategyKind(v.kind), variant=Variant.STANDARD,
                            legs=legs, contracts=n, spot=SPOT, capital_required=v.loss * n)
        assert c.contracts == n
        assert c.net_premium == pytest.approx(v.net, abs=0.0001)
        assert c.breakevens == pytest.approx(v.roots, abs=0.0001)
        assert c.max_loss == pytest.approx(v.loss * n, abs=0.01)
        if profit_inside:
            assert c.max_profit == pytest.approx(v.best * n, abs=0.01)
        else:
            assert c.max_profit is None
        assert c.pop == pytest.approx(pop, abs=0.0001)
        for expiry_spot, dollar_pnl in v.pnl:
            assert expiration_pnl(legs, c.net_premium, expiry_spot, contracts=n) == pytest.approx(
                dollar_pnl * n, abs=0.01,
            )
        for root in v.roots:
            assert expiration_pnl(legs, c.net_premium, root, contracts=n) == 0
        # One cent of distance from each root: slope is one share per share of underlying.
        sign = 1 if profit_inside else -1
        for spot, pnl in ((low - .01, -sign), (low + .01, sign),
                          (high - .01, sign), (high + .01, -sign)):
            assert expiration_pnl(legs, c.net_premium, spot, contracts=n) == pnl * n
        assert c.greeks is not None
        if profit_inside:
            assert c.greeks.vega < 0 < c.greeks.theta
        else:
            assert c.greeks.theta < 0 < c.greeks.vega
        positions.append(c.greeks)
    one, two = positions
    for key, tolerance in (("delta", .0151), ("gamma", .000151), ("theta", .0151), ("vega", .0151)):
        assert getattr(two, key) == pytest.approx(2 * getattr(one, key), abs=tolerance)


@pytest.mark.parametrize("direction", ("bullish", "bearish"))
@pytest.mark.parametrize("regime", REGIMES)
def test_existing_ordered_matrix(direction, regime):
    assert eligible_kinds(ViewDirection(direction), IvRegime(regime)) == MATRIX[direction][REGIMES.index(regime)]


@pytest.mark.parametrize("regime", REGIMES)
def test_fixed_closes_exercise_all_iv_regimes(regime):
    chain = [leg.quote for leg in VECTORS["straddle"].legs()]
    iv = build_iv_context(chain, SPOT, CLOSES[regime])
    assert iv is not None and iv.regime == regime and iv.atm_iv == .40
    if regime == "unknown":
        assert iv.hv_20 is None and iv.iv_hv_ratio is None
