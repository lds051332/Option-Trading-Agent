from datetime import timedelta

import pytest

from option_desk.general.books import ExpiryBooks
from option_desk.general.earnings import calendar_evidence
from option_desk.general.term_spreads import term_candidates, valid_term, term_expiries
from option_desk.schemas import TradeView
from tests.general_fixtures import synthetic_chain
from tests.phase2_general_vectors import AS_OF


def candidates(direction="neutral", *, gate=None, chains=None, n=1, **changes):
    if chains is None:
        chains = synthetic_chain(dtes=(35, 90))
    gate = gate or calendar_evidence("XYZ", AS_OF, [], [], {})
    kind = "CALENDAR" if direction == "neutral" else "DIAGONAL"
    view = TradeView(**(dict(direction=direction, requested_kind=kind, cash=50000, risk_budget=5000) | changes))
    return term_candidates(ExpiryBooks("XYZ", AS_OF, chains.get), list(chains), 100, view, gate, n, "en")


@pytest.mark.parametrize("direction,right", [("bullish","C"), ("bearish","P"), ("neutral","C")])
def test_risk_and_assignment_coverage(direction, right):
    (c, small), notes = candidates(direction)
    near, far = [leg.quote for leg in c.legs]
    assert not notes and c.legs[0].side == "short" and c.legs[1].side == "long"
    assert near.right == far.right == right
    assert (near.strike == far.strike) == (direction == "neutral")
    assert c.contracts == 4 and small.contracts == 2
    assert c.assignment_cash == (40000 if right == "C" else 38000)
    assert c.max_loss == pytest.approx((far.mid - near.mid) * 100 * c.contracts)
    assert c.capital_required >= c.assignment_cash + c.max_loss and c.capital_required <= 50000
    assert not c.breakevens and c.pop is None and c.max_profit is None
    assert "Close before" in c.warnings[0] and "assignment" in c.warnings[0]
    assert valid_term(c, 100, AS_OF, direction)
    assert not valid_term(c.model_copy(update={"legs": c.legs[::-1]}), 100, AS_OF, direction)
    assert not candidates(direction, cash=9000)[0]
    assert not candidates(direction, risk_budget=100, n=3)[0]


@pytest.mark.parametrize("change", [
    {"contracts": 51}, {"capital_required": 1}, {"max_loss": 1}, {"assignment_cash": 0},
    {"net_premium": 1}, {"candidate_id": "fake"}, {"breakevens": [100]}, {"multiplier": 10},
])
def test_final_reprice(change):
    c = candidates()[0][0]
    assert not valid_term(c.model_copy(update=change), 100, AS_OF, "neutral")


@pytest.mark.parametrize("field,value", [("ticker","ABC"), ("right","P"), ("dte",95), ("strike",101),
                                          ("bid",0), ("contract_id","")])
def test_invalid_far_leg(field, value):
    c = candidates()[0][0]
    setattr(c.legs[1].quote, field, value)
    assert not valid_term(c, 100, AS_OF, "neutral")


@pytest.mark.parametrize("dates,expected", [([0],False), ([20],False), ([35],False), ([35,41],False), ([36],True)])
def test_front_earnings_window(dates, expected):
    gate = calendar_evidence("XYZ", AS_OF, [AS_OF + timedelta(days=n) for n in dates], [], {})
    assert bool(candidates(gate=gate)[0]) == expected


def test_no_expiry_or_unavailable_calendar():
    assert not candidates(chains=synthetic_chain(dtes=(35,)))[0]
    assert not candidates(gate=calendar_evidence("XYZ", AS_OF, None, None, {}))[0]
    days = [AS_OF + timedelta(days=n) for n in (20, 61, 40, 30, 100, 80)]
    assert term_expiries(days, AS_OF) == (days[3], days[5])


def test_calendar_fractional_strike_at_inclusive_limit():
    from option_desk.general.term_spreads import _price
    from option_desk.schemas import StrategyKind, Variant

    legs = candidates()[0][0].legs
    for strike, expected in [(5.74, True), (5.74001, False)]:
        for leg in legs:
            leg.quote.strike = strike
        priced = _price(legs, StrategyKind.CALENDAR, "XYZ", 5.60, AS_OF, 1, Variant.STANDARD, 1)
        assert bool(priced) == expected
