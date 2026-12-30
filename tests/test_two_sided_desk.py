from datetime import timedelta

import pytest

from option_desk.general.desk import heuristic_general_desk
from option_desk.general.earnings import calendar_evidence
from option_desk.schemas import IvContext, TickerSnapshot, TradeView
from tests.phase2_general_vectors import AS_OF, EXPIRY, RECEIVED_AT
from tests.test_general_desk import news, proposal, stamp
from tests.test_two_sided_sizing import build


def pair(name="condor", budget=2000):
    iron = name == "condor"
    view = TradeView(direction="neutral" if iron else "volatile", cash=5000, risk_budget=budget)
    snap = TickerSnapshot(ticker="XYZ", spot=100, as_of=AS_OF, fetched_at=RECEIVED_AT,
                          calendar=calendar_evidence("XYZ", AS_OF, [], [], {}),
                          iv_context=IvContext(regime="normal" if iron else "low"),
                          candidates=build(name, budget, 5000)[0])
    return view, snap


@pytest.mark.parametrize("change", ["id", "ticker", "loss", "leg", "calendar", "expiry", "duplicate"])
def test_revalidate(change):
    view, snap = pair()
    c = snap.candidates[0]
    snap.candidates = [c]
    if change == "id":
        c.candidate_id = "made up"
    elif change == "ticker":
        c.ticker = "XXX"
    elif change == "loss":
        c.max_loss = .01
    elif change == "leg":
        c.legs[0].quote.ticker = "AMD"
    elif change == "calendar":
        snap.calendar = calendar_evidence("XYZ", AS_OF, [EXPIRY], [], {})
    elif change == "expiry":
        snap.as_of += timedelta(days=1)
    else:
        snap.candidates.append(c)
    assert stamp([proposal(c)], [snap], view=view).decisions[0].action == "SKIP"
    assert heuristic_general_desk([snap], [], view).decisions[0].action == "SKIP"


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_actual_reduced_legs_and_risk(lang):
    view, snap = pair("straddle")
    view.require_earnings = True
    snap.calendar = calendar_evidence("XYZ", AS_OF, [AS_OF + timedelta(days=10)], [], {})
    c, small = snap.candidates
    def decide(action):
        return stamp([proposal(c, why="guaranteed $12345")], [snap], [news(action)], view, lang).decisions[0]
    assert decide("spread_only").action == "SKIP"
    d = decide("reduce")
    assert d.candidate_id == small.candidate_id
    assert "12345" not in d.why and "620" in d.why and "IV" in d.why and "2026-12-11" in d.why
    snap.calendar = calendar_evidence("XYZ", AS_OF, [EXPIRY], [], {})
    assert decide("reduce").action == "SKIP"


def test_iron_one_group_not_rejected():
    view, snap = pair(budget=376)
    c, = snap.candidates
    d = stamp([proposal(c)], [snap], [news("spread_only"), news("reduce")], view).decisions[0]
    assert d.action == "OPEN" and "assignment" in d.why and "one group" in d.why
