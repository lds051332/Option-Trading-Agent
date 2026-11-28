"""Offline S14: cover both views from the same chain all the way through the stamped decision."""
from datetime import date, timedelta

import pytest

from option_desk.config import Settings
from option_desk.general.desk import trace_general_desk
from option_desk.general.screen import assemble_general_snapshot
from option_desk.schemas import CalendarGate, DeskAction, IvRegime, StrategyKind as K, TradeView
from tests.general_fixtures import synthetic_chain


@pytest.mark.parametrize("direction,close2,regime,expected", [
    ("bullish", 104, IvRegime.LOW, K.LONG_CALL),
    ("bearish", 104, IvRegime.LOW, K.LONG_PUT),
    ("bullish", 102.5, IvRegime.NORMAL, K.BULL_CALL_SPREAD),
    ("bearish", 102.5, IvRegime.NORMAL, K.BEAR_PUT_SPREAD),
    ("bullish", 102, IvRegime.HIGH, K.BULL_PUT_SPREAD),
    ("bearish", 102, IvRegime.HIGH, K.BEAR_CALL_SPREAD),
])
def test_four_independent_rule_runs_from_fixed_chain(direction, close2, regime, expected):
    day = date(2026, 12, 1)
    chain = synthetic_chain(as_of=day)
    calendar = CalendarGate(ticker="XYZ", holding_start=day, holding_end=day + timedelta(days=400), hard_skip=False)
    settings = Settings(_env_file=None, output_language="en")
    view = TradeView(direction=direction, risk_budget=15_000, cash=50_000)
    choices = []
    for _ in range(4):
        snap = assemble_general_snapshot(ticker="XYZ", spot=100, as_of=day, view=view, quotes_by_expiry=chain,
                                         closes=[100, close2] * 70, calendar=calendar, settings=settings, n_tickers=1)
        assert snap.iv_context.regime == regime
        trace = trace_general_desk([snap], [], view, settings, None)
        decision, = trace.output.decisions
        assert not trace.output.used_llm and decision.action == DeskAction.OPEN
        picked = next(c for c in snap.candidates if c.candidate_id == decision.candidate_id)
        assert picked.kind == expected and not picked.blocked_reasons
        assert decision.payoff is not None and decision.payoff.kind == expected
        choices.append(decision.candidate_id)
    assert len(set(choices)) == 1
