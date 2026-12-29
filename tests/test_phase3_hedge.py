from math import ceil

import pytest

from option_desk.general.hedge import hedge_candidates, valid_hedge
from option_desk.general.validation import GeneralInputError, validate_general_request, validate_view
from option_desk.schemas import StrategyKind as K
from tests.general_fixtures import synthetic_chain
from tests.phase2_general_vectors import AS_OF, EXPIRY

POSITION = {"shares": 200, "cost_basis": 120}


def hedge(**kwargs):
    return validate_general_request(**(dict(tickers=["XYZ"], direction="hedge", cash=50000,
        risk_budget=5000, holdings={"XYZ": POSITION}) | kwargs))[1]


def candidates(kind, view, n=1, quotes=None):
    if quotes is None:
        quotes = synthetic_chain(dtes=(35,))[EXPIRY]
    return hedge_candidates(kind, "XYZ", 100, AS_OF, EXPIRY, quotes, view, n, "en")[0]


@pytest.mark.parametrize("change", [
    {"shares": 150}, {"shares": True}, {"shares": 5100}, {"shares": 0}, {"shares": "200"},
    {"cost_basis": 0}, {"cost_basis": float("nan")}, {"cost_basis": -90}, {"cost_basis": True},
    {"unused": 100},
])
def test_invalid_holding(change):
    with pytest.raises(GeneralInputError):
        hedge(holdings={"XYZ": POSITION | change})


def test_holdings_tied_to_exact_ticker_set_and_view():
    for change in (dict(tickers=["XYZ", "ABC"]), dict(direction="neutral"), dict(holdings=None),
                   dict(target_price=100), dict(requested_kind="LONG_PUT"), dict(require_earnings=True)):
        with pytest.raises(GeneralInputError):
            hedge(**change)
    view = hedge(tickers=["XYZ", "ABC"], holdings={"XYZ": POSITION, "ABC": POSITION | {"shares": 100}})
    assert validate_view(["XYZ","ABC"], view)[1] == view
    view.holdings["ABC"].shares = -100
    with pytest.raises(GeneralInputError):
        validate_view(["XYZ","ABC"], view)


@pytest.mark.parametrize("kind", [K.PROTECTIVE_PUT, K.COLLAR])
def test_risk_from_spot_separate_from_stock_basis(kind):
    view = hedge(requested_kind=kind)
    c = candidates(kind, view)[0]
    assert valid_hedge(c, view, 100, AS_OF)
    assert c.shares_required == 200 and c.contracts == 2 and c.legs[0].quote.strike == 95
    assert c.max_loss == pytest.approx((5 - c.net_premium) * 200, abs=.01)
    assert c.hedge.floor_pnl == pytest.approx((-25 + c.net_premium) * 200)
    assert c.hedge.floor_pnl == pytest.approx(-4000 - c.max_loss)
    if kind == K.COLLAR:
        assert c.hedge.cap_pnl == pytest.approx(c.max_profit - 4000)
        assert c.hedge.cap_pnl < 0 and "assignment" in c.warnings[1]
    else:
        assert c.max_profit is None and c.hedge.cap_pnl is None
        assert c.capital_required == ceil(200 * c.legs[0].quote.ask * 100) / 100
    assert not candidates(kind, hedge(risk_budget=100), n=2)
    assert not valid_hedge(c, hedge(holdings={"XYZ": POSITION | {"shares": 100}}), 100, AS_OF)
    assert not valid_hedge(c, hedge(holdings={"XYZ": POSITION | {"cost_basis": 90}}), 100, AS_OF)


@pytest.mark.parametrize("bad", [
    {"shares_required": 100}, {"max_loss": 1}, {"contracts": 1}, {"multiplier": 10},
    {"capital_required": 999}, {"stock": None}, {"hedge": None},
])
def test_collar_tampering(bad):
    view = hedge()
    c = candidates(K.COLLAR, view)[0]
    assert not valid_hedge(c.model_copy(update=bad), view, 100, AS_OF)


def test_cash_and_coverage_no_silent_downsizing():
    limited = hedge(cash=1000, risk_budget=1000, holdings={"XYZ": POSITION | {"shares": 5000}})
    assert not candidates(K.PROTECTIVE_PUT, limited)
    c = candidates(K.COLLAR, hedge())[0]
    c.legs[1].quote.contract_id = c.legs[0].quote.contract_id
    assert not valid_hedge(c, hedge(), 100, AS_OF)


@pytest.mark.parametrize("shares,basis", [(100, 87.1234), (5000, 120.3456)])
def test_collar_inclusive_strike_limits_and_full_position_payoff(shares, basis):
    from option_desk.payoff import expiration_payoff

    view = hedge(holdings={"XYZ": {"shares": shares, "cost_basis": basis}}, cash=200000, risk_budget=150000)
    quotes = [q for q in synthetic_chain(dtes=(35,))[EXPIRY] if q.strike in (90, 115)]
    c, = candidates(K.COLLAR, view, quotes=quotes)
    assert valid_hedge(c, view, 100, AS_OF)
    put, call = [l.quote for l in c.legs]
    premium = call.mid - put.mid

    def total(price, start):
        return (min(115, max(price, 90)) - start + premium) * shares

    assert c.hedge.floor_pnl == pytest.approx(total(0, basis), abs=.00501)
    assert c.hedge.cap_pnl == pytest.approx(total(500, basis), abs=.00501)
    assert c.max_loss == pytest.approx(-total(0, 100), abs=.00501)
    assert c.max_profit == pytest.approx(total(500, 100), abs=.00501)
    payoff = expiration_payoff(c, 100)
    for p in payoff.points:
        assert p.pnl == pytest.approx(total(p.spot, 100), abs=.00501)
    call.strike = 115.00001
    assert not candidates(K.COLLAR, view, quotes=quotes)
