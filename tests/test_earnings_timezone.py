"""A date stripped in the host timezone can be a day late for US earnings."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from option_desk.calendar import gates
from option_desk.calendar.sessions import NEW_YORK
from option_desk.general.earnings import covers_event, fetch_evidence


@pytest.mark.parametrize("month", [1, 7])
@pytest.mark.parametrize("conflict", [False, True])
def test_after_close_uses_exchange_day_in_both_desks(monkeypatch, month, conflict):
    stamp = datetime(2027, month, 15, 16, tzinfo=NEW_YORK)
    local_day = stamp.date() + timedelta(days=1)
    as_of = stamp.date() - timedelta(days=15)
    history = stamp + timedelta(days=int(conflict))
    calls = []

    def raw(*, modules):
        calls.append(modules)
        events = {"earnings": {"earningsDate": [int(stamp.timestamp())]}}
        return {"quoteSummary": {"result": [{"calendarEvents": events}]}}

    instrument = SimpleNamespace(
        calendar={"Earnings Date": [local_day]}, _quote=SimpleNamespace(_fetch=raw),
        get_earnings_dates=lambda limit: SimpleNamespace(index=[history], empty=False),
    )
    monkeypatch.setattr(gates.yf, "Ticker", lambda _: instrument)
    gate = fetch_evidence("XYZ", as_of)
    assert gate.earnings_status == ("ambiguous" if conflict else "known")
    assert not covers_event(gate, as_of, stamp.date())
    assert covers_event(gate, as_of, local_day) == (not conflict)
    assert gates.parse_earnings_dates("XYZ", as_of, local_day) == sorted({stamp.date(), history.date()})
    assert calls == [["calendarEvents"], ["calendarEvents"]]


def test_failed_raw_calendar_is_not_negative_evidence(monkeypatch):
    instrument = SimpleNamespace(calendar={}, _quote=SimpleNamespace(_fetch=lambda **_: None),
                                 get_earnings_dates=lambda limit: SimpleNamespace(index=[]))
    monkeypatch.setattr(gates.yf, "Ticker", lambda _: instrument)
    gate = fetch_evidence("XYZ", date(2027, 1, 1))
    assert gate.earnings_status == "unavailable"
    assert gate.earnings_sources == ["earnings_dates"]
