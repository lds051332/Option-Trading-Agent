import pytest

from option_desk.config import Settings
from option_desk.general.profiles import TWO_SIDED
from option_desk.general.templates import build_template_candidates
from option_desk.schemas import StrategyKind as K, TradeView
from tests.phase2_general_vectors import (
    AS_OF, EXPIRY, SIZING_CASES, VECTORS, CONDOR_QUOTE_CASES, NONPOSITIVE_EXECUTABLE_CREDIT,
    NONPOSITIVE_ROOT, fixed_quote,
)


def build(name, budget, cash, quotes=None):
    vector = VECTORS[name]
    kind = K(vector.kind)
    if quotes is None:
        quotes = [leg.quote for leg in vector.legs()]
    view = TradeView(direction=TWO_SIDED[kind].direction, cash=cash, risk_budget=budget)
    return build_template_candidates(ticker="XYZ", spot=100, quotes=quotes, view=view, kind=kind,
                                     per_ticker_budget=budget, settings=Settings(output_language="en"),
                                     as_of=AS_OF, expiry=EXPIRY)


@pytest.mark.parametrize("budget,cash,count", SIZING_CASES)
def test_unequal_wings(budget, cash, count):
    candidates, notes = build("unequal-wings", budget, cash)
    if not count:
        assert not candidates and "576.00" in notes[0]
    else:
        assert not notes
        assert [c.contracts for c in candidates] == ([count, count//2] if count >= 2 else [count])
        assert all(c.max_loss == c.contracts * 560 and c.capital_required == c.risk_required == c.contracts * 576 for c in candidates)


@pytest.mark.parametrize("name", VECTORS)
def test_same_legs_and_exact_budget(name):
    vector = VECTORS[name]
    required = vector.loss + 4 * len(vector.legs())
    assert not build(name, required - .01, 5000)[0]
    standard, conservative = build(name, 3 * required, 5000)[0]
    assert standard.risk_required == standard.capital_required == 3 * required
    assert standard.legs == conservative.legs == vector.legs()
    assert standard.contracts == 3 and conservative.contracts == 1
    assert standard.max_loss == 3 * vector.loss and conservative.max_loss == vector.loss
    assert standard.net_premium == conservative.net_premium == vector.net
    assert standard.candidate_id != conservative.candidate_id


@pytest.mark.parametrize("name,changes", CONDOR_QUOTE_CASES)
def test_quote_guard(name, changes):
    rows = [leg.quote.model_copy(update=changes.get(i, {})) for i, leg in enumerate(VECTORS["condor"].legs())]
    assert not build("condor", 10000, 10000, rows)[0]


def test_executable_and_roots():
    candidates, notes = build("condor", 2000, 5000, list(map(fixed_quote, NONPOSITIVE_EXECUTABLE_CREDIT)))
    assert not candidates and "bid/ask" in notes[0]
    assert not build("straddle", 50000, 50000, list(map(fixed_quote, NONPOSITIVE_ROOT)))[0]
