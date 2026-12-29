import pytest

from option_desk.general.validation import (
    GeneralInputError, direction_for, validate_general_request, validate_view,
)
from option_desk.schemas import (
    CalendarGate, GeneralCalendarGate, StrategyKind, StrategyScore, TickerSnapshot, TradeView,
)
from tests.phase2_general_vectors import AS_OF, EXPIRY, MATRIX, RECEIVED_AT


def request(**fields):
    return validate_general_request(**dict(
        dict(tickers=[" brk.b ", "BRK.B", "", " nvda "], cash=1000, risk_budget=100,
             direction="volatile"), **fields))


@pytest.mark.parametrize("key,value", [
    ("tickers", ["X", "Y", "Z", "A"]), ("tickers", []), ("tickers", ["#"]),
    ("tickers", "ABC"), ("tickers", [None]), ("direction", None), ("direction", "unknown"), ("holdings", {"X": {}}),
    ("cash", True), ("cash", 999), ("cash", 10000001), ("cash", float("inf")),
    ("risk_budget", 1001), ("risk_budget", float("nan")), ("risk_budget", False),
    ("target_price", 99), ("require_earnings", 1), ("require_earnings", "false"),
    ("requested_kind", "CSP"), ("requested_kind", "IRON_CONDOR"), ("requested_kind", []),
])
def test_invalid(key, value):
    with pytest.raises(GeneralInputError) as exc:
        request(**{key: value})
    assert key in exc.value.errors


def test_order_missing_and_recheck():
    with pytest.raises(GeneralInputError) as exc:
        validate_general_request()
    assert list(exc.value.errors) == ["tickers", "direction", "cash", "risk_budget"]
    tickers, view = request(require_earnings=True, requested_kind="LONG_STRANGLE")
    assert tickers == ["BRK.B", "NVDA"]
    assert TradeView.model_validate_json(view.model_dump_json()) == view
    with pytest.raises(GeneralInputError):
        validate_view(tickers, view.model_copy(update={"risk_budget": True}))
    with pytest.raises(GeneralInputError):
        request(direction="neutral", require_earnings=True)
    for target in [True, 0, float("nan"), float("inf")]:
        with pytest.raises(GeneralInputError):
            request(tickers=["X"], direction="bullish", target_price=target)
    assert request(tickers=["X", "x"], direction="bearish", target_price=20)[1].target_price == 20


def test_all_kinds():
    for direction, rows in MATRIX.items():
        for kind in {k for row in rows for k in row}:
            assert direction_for(StrategyKind(kind)) == direction
            assert request(direction=direction, requested_kind=kind)[1].requested_kind == kind


def test_calendar_and_score_roundtrip():
    old = TradeView(direction="bullish", cash=1000, risk_budget=100)
    assert not old.require_earnings and old.requested_kind is None
    gate = dict(ticker="X", holding_start=AS_OF, holding_end=EXPIRY, hard_skip=False)
    snap = TickerSnapshot(ticker="X", spot=100, as_of=AS_OF, fetched_at=RECEIVED_AT, calendar=gate)
    assert type(snap.calendar) is CalendarGate
    assert "earnings_status" not in snap.model_dump()["calendar"]
    snap.calendar = GeneralCalendarGate(**gate, earnings_status="known", next_earnings_start=EXPIRY,
                                        next_earnings_end=EXPIRY, earnings_sources=["calendar"])
    assert TickerSnapshot.model_validate_json(snap.model_dump_json()) == snap
    score = StrategyScore(total=55, liquidity=80, short_leg_breaches=[
        dict(right="P", strike=90, delta=.2, rate=None, samples=0, elevated=False)])
    assert StrategyScore.model_validate_json(score.model_dump_json()) == score
