from datetime import date, timedelta

import pytest

from option_desk.calendar.gates import load_macro_dates
from option_desk.general.eligibility import candidate_gate, eligible_kinds, family_of
from option_desk.general.profiles import DIRECTIONAL, PROFILES, TWO_SIDED
from option_desk.schemas import CalendarGate, IvRegime, SoftMacroEvent, StrategyKind as K, ViewDirection


@pytest.mark.parametrize("direction,regime,expected", [
    ("bullish", "low", (K.LONG_CALL, K.BULL_CALL_SPREAD, K.LEAPS_CALL)),
    ("bullish", "normal", (K.BULL_CALL_SPREAD, K.BULL_PUT_SPREAD, K.LEAPS_CALL)),
    ("bullish", "unknown", (K.BULL_CALL_SPREAD, K.BULL_PUT_SPREAD, K.LEAPS_CALL)),
    ("bullish", "high", (K.BULL_PUT_SPREAD, K.BULL_CALL_SPREAD)),
    ("bullish", "rich", (K.BULL_PUT_SPREAD, K.BULL_CALL_SPREAD)),
    ("bearish", "low", (K.LONG_PUT, K.BEAR_PUT_SPREAD)),
    ("bearish", "normal", (K.BEAR_PUT_SPREAD, K.BEAR_CALL_SPREAD)),
    ("bearish", "unknown", (K.BEAR_PUT_SPREAD, K.BEAR_CALL_SPREAD)),
    ("bearish", "high", (K.BEAR_CALL_SPREAD, K.BEAR_PUT_SPREAD)),
    ("bearish", "rich", (K.BEAR_CALL_SPREAD, K.BEAR_PUT_SPREAD)),
])
def test_eligible_matrix(direction, regime, expected):
    assert eligible_kinds(ViewDirection(direction), IvRegime(regime)) == expected


def test_only_limited_risk_kinds_are_enabled():
    assert set(PROFILES) == set(DIRECTIONAL) | set(TWO_SIDED)
    assert set(DIRECTIONAL) == {K.LONG_CALL, K.LONG_PUT, K.LEAPS_CALL, K.BULL_CALL_SPREAD, K.BEAR_PUT_SPREAD,
                             K.BULL_PUT_SPREAD, K.BEAR_CALL_SPREAD}
    for direction in ViewDirection:
        for regime in IvRegime:
            assert set(eligible_kinds(direction, regime)) <= PROFILES.keys() | {K.COLLAR, K.PROTECTIVE_PUT}


def gate(kind, start, end, **events):
    # Mimic a ticker-wide Wheel hard skip: candidates must use only their own dates.
    cal = CalendarGate(ticker="XYZ", hard_skip=True, hard_reasons=["Wheel skip"],
                       holding_start=start, holding_end=end + timedelta(days=500), **events)
    return candidate_gate(kind, start, end, cal, "en")


@pytest.mark.parametrize("kind", list(DIRECTIONAL))
@pytest.mark.parametrize("event", ["earnings", "FOMC", "CPI", "NFP", "PCE"])
def test_calendar_matrix_and_boundaries(kind, event):
    start, end = date(2026, 12, 12), date(2027, 1, 18)
    family = family_of(kind)
    for day in [start, end, start - timedelta(days=1), end + timedelta(days=1)]:
        if event == "earnings":
            events = {"earnings_dates": [day]}
        elif event == "FOMC":
            events = {"fomc_dates": [day]}
        else:
            events = {"soft_macros": [SoftMacroEvent(event_date=day, kind=event, name=event)]}
        blocked, warn, reduce = gate(kind, start, end, **events)
        if day < start or day > end:
            assert not (blocked or warn or reduce)
        elif event == "earnings":
            assert bool(blocked) == (family == "credit")
            assert bool(warn) == (family != "credit")
            assert reduce == (kind in (K.LONG_CALL, K.LONG_PUT))
        else:
            assert not blocked
            assert bool(warn) == (kind != K.LEAPS_CALL)
            assert reduce == (family == "credit")


def test_fomc_calendar_covers_next_sixty_days():
    assert max(load_macro_dates()["fomc"]) >= date.today() + timedelta(days=60), "请更新 macro_dates.yaml"
