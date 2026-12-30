import pytest

from option_desk.general.structures import select_legs, valid_candidate
from option_desk.payoff import expiration_payoff
from option_desk.schemas import StrategyKind as K, Variant
from option_desk.strategy.engine import build_candidate
from tests.phase2_general_vectors import (
    AS_OF, CONDOR_SHAPE_CASES, EXPIRY, VECTORS, fixed_quote, ROWS,
)


def make(name):
    vector = VECTORS[name]
    charge = vector.loss + 4 * len(vector.legs())
    candidate = build_candidate(ticker="XYZ", kind=K(vector.kind), variant=Variant.STANDARD,
                                legs=vector.legs(), contracts=1, spot=100, capital_required=charge)
    candidate.risk_required = charge
    return candidate


@pytest.mark.parametrize("name", VECTORS)
def test_shape_selection_and_chart(name):
    c = make(name)
    quotes = [leg.quote for leg in reversed(c.legs)]
    legs, _ = select_legs(c.kind, quotes, c.ticker, 100, AS_OF, EXPIRY)
    assert legs == c.legs
    assert valid_candidate(c, 100, AS_OF)
    chart = expiration_payoff(c, 100)
    assert chart.breakevens == list(VECTORS[name].roots)
    assert chart.max_loss == VECTORS[name].loss and chart.loss_limited
    assert chart.max_profit == VECTORS[name].best


@pytest.mark.parametrize("case,changes", CONDOR_SHAPE_CASES)
def test_malformed_structures(case, changes):
    c = make("condor")
    if "omit" in changes:
        c.legs.pop(changes["omit"])
    elif "kind" in changes:
        c.kind = K(changes["kind"])
    else:
        leg = c.legs[changes["leg"]]
        if "quote" in changes:
            leg.quote = leg.quote.model_copy(update=changes["quote"])
        else:
            setattr(leg, next(key for key in changes if key != "leg"), list(changes.values())[1])
    assert not valid_candidate(c, 100, AS_OF)
    assert expiration_payoff(c, 100) is None


def test_tie_and_missing_atm():
    quotes = [fixed_quote(r) for r in ROWS[:9]]
    extra = fixed_quote(ROWS[2], open_interest=1000, contract_id="PREFERRED")
    for pool in (quotes + [extra], [extra] + quotes[::-1]):
        legs, _ = select_legs(K.LONG_STRANGLE, pool, "XYZ", 100, AS_OF, EXPIRY)
        assert legs[0].quote.contract_id == "PREFERRED"
    assert not select_legs(K.LONG_STRADDLE, quotes[:4], "XYZ", 100, AS_OF, EXPIRY)[0]
    assert not select_legs(K.IRON_BUTTERFLY, quotes, "XYZ", 110, AS_OF, EXPIRY)[0]
