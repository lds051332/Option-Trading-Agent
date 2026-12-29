from math import sqrt

import pytest

from option_desk.general.desk import general_reduce
from option_desk.general.earnings import calendar_evidence
from option_desk.general.profiles import TWO_SIDED
from option_desk.general.score import score_strategy
from option_desk.schemas import TickerSnapshot, TradeView
from tests.phase2_general_vectors import AS_OF, RECEIVED_AT, VECTORS
from tests.test_two_sided_structures import make


@pytest.mark.parametrize("name", VECTORS)
def test_scoring(name):
    c = make(name)
    direction = TWO_SIDED[c.kind].direction
    s = score_strategy(c, spot=100, direction=direction, iv_hv_ratio=1.2, closes=[])
    iron = direction == "neutral"
    em = 40 * sqrt(35/365)
    m = (100 - c.breakevens[0]) / em
    rr = c.max_profit/c.max_loss if iron else round((em - (100 - c.breakevens[0]))*100, 2)/c.max_loss
    assert s.move_ratio == pytest.approx(m)
    assert s.reward_risk_ratio == pytest.approx(rr)
    assert s.move == round(max(0, (m-.5)*100) if iron else 100-50*m)
    assert s.iv_fit == (70 if iron else 30)
    assert s.hist_breach_rate is None and bool(s.short_leg_breaches) == iron
    if iron:
        assert all(b.rate is None and not b.elevated for b in s.short_leg_breaches)


@pytest.mark.parametrize("factor,flags", [(1.01, [False, True]), (.99, [True, False]), (1., [False, False])])
def test_each_short_leg_triggers_independently(factor, flags):
    c = make("condor")
    view = TradeView(direction="neutral", cash=5000, risk_budget=1000)
    c.strategy_score = score_strategy(c, spot=100, direction=view.direction, iv_hv_ratio=None,
                                      closes=[100 * factor**i for i in range(90)])
    assert [item.elevated for item in c.strategy_score.short_leg_breaches] == flags
    assert [item.samples for item in c.strategy_score.short_leg_breaches] == [65, 65]
    snap = TickerSnapshot(ticker="XYZ", spot=100, as_of=AS_OF, fetched_at=RECEIVED_AT,
                          calendar=calendar_evidence("XYZ", AS_OF, [], [], {}))
    assert bool(general_reduce(snap, c, None, view, [])) == any(flags)
