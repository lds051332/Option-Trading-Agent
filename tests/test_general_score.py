from math import sqrt

import pytest

from option_desk.general.score import score_strategy
from option_desk.schemas import StrategyKind as K, ViewDirection as D
from tests.test_general_payoff import _candidate
from tests.test_strategy_engine import CALL, PUT, LONG, SHORT, _leg


def test_credit_components_and_weak_wing():
    short, wing = _leg(SHORT, PUT, 95, 2, dte=35), _leg(LONG, PUT, 90, 0.6, dte=35)
    short.quote.open_interest, short.quote.volume = 500, 100
    wing.quote.open_interest, wing.quote.volume, wing.quote.spread_pct = 250, 100, .15
    c = _candidate(K.BULL_PUT_SPREAD, short, wing).model_copy(update={"pop": .78})
    score = score_strategy(c, spot=100, direction=D.BULLISH, iv_hv_ratio=1.25, closes=[100]*70)
    em = .4 * sqrt(35/365)
    assert score.reward_risk_ratio == pytest.approx(1.4/3.6)
    assert score.move_ratio == pytest.approx(.064/em)
    assert (score.pop, score.reward_risk, score.move, score.iv_fit, score.liquidity) == (78, 68, 2, 75, 62)
    assert score.total == round((78*25 + 68*25 + 2*20 + 75*15 + 62*15)/100)
    assert (score.hist_breach_rate, score.hist_breach_samples) == (0, 45)


def test_long_call_one_sigma_estimate_and_missing_iv_weight():
    c = _candidate(K.LONG_CALL, _leg(LONG, CALL, 100, 4, iv=.2, dte=60)).model_copy(update={"pop": .52})
    score = score_strategy(c, spot=100, direction=D.BULLISH, iv_hv_ratio=None, closes=[])
    em = .2*sqrt(60/365)
    rr = round((100*em - 4)*200, 2)/800
    assert score.reward_risk_ratio == pytest.approx(rr)
    assert score.reward_risk == round((rr-.5)/1.5*100)
    assert score.move_ratio == pytest.approx(.04/em)
    assert score.move == round(100 - .04/em*50)
    assert score.iv_fit is None and score.hist_breach_rate is None
    assert score.total == round((52*25 + score.reward_risk*25 + score.move*20 + 50*15)/85)


def test_bearish_credit_breach_uses_upward_moves():
    c = _candidate(K.BEAR_CALL_SPREAD, _leg(SHORT, CALL, 105, 2, dte=35), _leg(LONG, CALL, 110, 1, dte=35))
    score = score_strategy(c, spot=100, direction=D.BEARISH, iv_hv_ratio=1, closes=[100*1.01**i for i in range(80)])
    assert score.hist_breach_rate == 1 and score.hist_breach_samples == 55
