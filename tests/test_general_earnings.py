from datetime import datetime, timedelta

import pytest

from option_desk.config import Settings
from option_desk.general import screen
from option_desk.general.earnings import calendar_evidence, select_expiry, covers_event
from option_desk.general.eligibility import candidate_gate
from option_desk.schemas import StrategyKind as K, TradeView
from tests.phase2_general_vectors import (
    AS_OF, CLOSES, EARNINGS_RANGE, EVENT_EXPIRIES, EVENT_EXPIRY, EXPIRY, ROWS, fixed_quote,
)

VIEW = TradeView(direction="volatile", require_earnings=True, cash=10000, risk_budget=2000)


def evidence(a, b, ticker="XYZ"):
    return calendar_evidence(ticker, AS_OF, a, b, {})


@pytest.mark.parametrize("a,b,status", [
    (None, None, "unavailable"), ([], [], "not_reported"), ([], None, "unavailable"),
    (["bad"], [EXPIRY], "ambiguous"), ([AS_OF], [EXPIRY], "ambiguous"),
    ([EXPIRY], [EVENT_EXPIRY], "ambiguous"), (EARNINGS_RANGE, [EXPIRY], "known"),
    ([AS_OF-timedelta(days=1), EXPIRY], [], "ambiguous"),
    ([], [AS_OF-timedelta(days=1), EXPIRY, EVENT_EXPIRY], "known"),
])
def test_evidence(a, b, status):
    gate = evidence(a, b)
    assert gate.earnings_status == status
    if status != "known":
        assert not covers_event(gate, AS_OF, EVENT_EXPIRY)
        assert select_expiry(EVENT_EXPIRIES, AS_OF, VIEW, gate) is None


def test_interval_and_same_day():
    gate = evidence(EARNINGS_RANGE, [datetime.fromisoformat("2027-01-06T03:00:00+00:00")])
    assert (gate.next_earnings_start, gate.next_earnings_end) == EARNINGS_RANGE
    assert select_expiry(EVENT_EXPIRIES, AS_OF, VIEW, gate) == EVENT_EXPIRY
    assert select_expiry([EXPIRY, AS_OF+timedelta(days=61)], AS_OF, VIEW, gate) is None
    assert select_expiry(EVENT_EXPIRIES, AS_OF, VIEW.model_copy(update={"require_earnings": False}), gate) == EXPIRY
    assert not covers_event(gate, AS_OF, EXPIRY)
    assert select_expiry(EVENT_EXPIRIES, AS_OF, VIEW, evidence([AS_OF+timedelta(days=1)], [])) == EVENT_EXPIRIES[0]


@pytest.mark.parametrize("kind", [K.IRON_CONDOR, K.IRON_BUTTERFLY, K.LONG_STRADDLE, K.LONG_STRANGLE])
def test_event_gate(kind):
    iron = kind.name.startswith("IRON")
    for gate in [evidence(None, None), evidence([EXPIRY], []), evidence([AS_OF], []), evidence(EARNINGS_RANGE, [])]:
        blocked, warnings, reduce = candidate_gate(kind, AS_OF, EXPIRY, gate, "en")
        assert bool(blocked) == iron and not reduce
        assert blocked or warnings
    for gate in [evidence([], []), evidence([EVENT_EXPIRY], [])]:
        gate.fomc_dates = [AS_OF]
        blocked, warnings, reduce = candidate_gate(kind, AS_OF, EXPIRY, gate, "en")
        assert not blocked and warnings and reduce == iron


def test_each_symbol_selects_own_expiry_before_fetch(monkeypatch):
    calls = []
    monkeypatch.setattr(screen, "fetch_spot", lambda _: 100)
    monkeypatch.setattr(screen, "list_expiries", lambda _: list(EVENT_EXPIRIES))
    monkeypatch.setattr(screen, "fetch_completed_closes", lambda *a, **kw: (CLOSES["low"], None))
    monkeypatch.setattr(screen, "fetch_evidence", lambda t, _: evidence(
        EARNINGS_RANGE if t == "XYZ" else [AS_OF+timedelta(days=2)], [], t))

    def load(ticker, exp, *_):
        calls.append((ticker, exp))
        if ticker != "XYZ":
            return []
        return [fixed_quote(r, expiry=exp, dte=42) for r in ROWS[:9]]

    monkeypatch.setattr(screen, "load_both_sides", load)
    a, b = [screen.screen_general(t, AS_OF, Settings(output_language="en"), VIEW, 2) for t in ("XYZ", "ABC")]
    assert calls == [("XYZ", EVENT_EXPIRY), ("ABC", EVENT_EXPIRIES[0])]
    assert a.iv_context.expected_move_dte == 42
    assert not b.candidates and any("quotes" in n for n in b.notes)
