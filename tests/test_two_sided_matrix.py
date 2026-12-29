import pytest

from option_desk.general.eligibility import eligible_kinds, exclusion_reason
from option_desk.general.books import paired_iv_context
from option_desk.schemas import IvRegime, StrategyKind, TradeView, ViewDirection
from tests.phase2_general_vectors import CLOSES, EMPTY_MATRIX_CASES, MATRIX, REGIMES, ROWS, fixed_quote


@pytest.mark.parametrize("direction", MATRIX)
@pytest.mark.parametrize("regime", REGIMES)
def test_matrix_and_requested_intersection(direction, regime):
    expected = MATRIX[direction][REGIMES.index(regime)]
    args = (ViewDirection(direction), IvRegime(regime))
    assert eligible_kinds(*args) == expected
    # Keep the default Phase 2 matrix fixed. Cross-expiry spreads require an explicit request.
    opt_in = {"neutral": "CALENDAR", "bullish": "DIAGONAL", "bearish": "DIAGONAL"}
    for kind in StrategyKind:
        allowed = kind in expected or kind == opt_in.get(direction)
        assert eligible_kinds(*args, kind) == ((kind,) if allowed else ())


@pytest.mark.parametrize("direction,regime,kind,_", EMPTY_MATRIX_CASES)
def test_reason(direction, regime, kind, _):
    view = TradeView(direction=direction, requested_kind=kind, cash=2000, risk_budget=100)
    reason = exclusion_reason(view, IvRegime(regime), "en")
    assert (kind or ("Low IV" if direction == "neutral" else "High IV")) in reason


def test_atm_matches_strike_and_ignores_bad_sources():
    put, call = fixed_quote(ROWS[3], iv=.3), fixed_quote(ROWS[4], iv=.5)
    for changes in ({"iv_source": "floored"}, {"quote_source": "last"}, {"strike": 101},
                    {"bid": 0}, {"iv": float("nan")}):
        ctx = paired_iv_context([put, call.model_copy(update=changes)], 100, CLOSES["normal"])
        assert ctx.regime == IvRegime.UNKNOWN and ctx.atm_iv is None
    for regime in REGIMES:
        ctx = paired_iv_context([call, put], 100, CLOSES[regime])
        assert ctx.atm_iv == .4 and ctx.regime == regime
