from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from option_desk.config import Settings
from option_desk.general import chain
from option_desk.general.profiles import PROFILES
from option_desk.schemas import OptionRight, StrategyKind as K
from tests.general_fixtures import synthetic_chain


START = date(2026, 12, 1)


def test_list_expiries_retries_empty_options(monkeypatch):
    responses = iter([(), ("2027-02-02", "2027-01-05", "2027-01-05")])
    monkeypatch.setattr(chain.yf, "Ticker", lambda _: SimpleNamespace(options=next(responses)))
    monkeypatch.setattr("option_desk.chain.screener.time.sleep", lambda _: None)
    assert chain.list_expiries("XYZ") == [date(2027, 1, 5), date(2027, 2, 2)]


@pytest.mark.parametrize("kind,dtes,expected", [
    (K.BULL_PUT_SPREAD, [63, 40, 30, 7], 30),
    (K.BULL_CALL_SPREAD, [91, 30, 45, 90], 45),
    (K.BEAR_CALL_SPREAD, [21, 60], 21),
    (K.LONG_CALL, [7, 121], None),
    (K.LEAPS_CALL, [269, 450, 801], 450),
    (K.LEAPS_CALL, [800], 800),
    (K.LEAPS_CALL, [270], 270),
    (K.LEAPS_CALL, [269, 801], None),
])
def test_pick_expiry(kind, dtes, expected):
    got = chain.pick_expiry([START + timedelta(days=dte) for dte in dtes], START, PROFILES[kind])
    assert got == (START + timedelta(days=expected) if expected is not None else None)


def test_load_both_sides_one_request_per_expiry(monkeypatch):
    calls = []

    def fetch(expiry):
        calls.append(expiry)
        # 30% bid/ask spread: protection can use this even if normal settings cannot.
        frame = pd.DataFrame([dict(strike=100, bid=1.7, ask=2.3, impliedVolatility=0.4,
                                   openInterest=500, volume=100)])
        return SimpleNamespace(puts=frame, calls=frame)

    monkeypatch.setattr(chain.yf, "Ticker", lambda _: SimpleNamespace(option_chain=fetch))
    settings = Settings(max_spread_pct=0.15)
    for dte in (35, 400):
        expiry = START + timedelta(days=dte)
        quotes = chain.load_both_sides("XYZ", expiry, 100, START, settings)
        assert {q.right for q in quotes} == {OptionRight.CALL, OptionRight.PUT}
        assert len(quotes) == 2 and all(q.dte == dte and q.expiry == expiry for q in quotes)
        assert calls.count(expiry.isoformat()) == 1
    assert settings.max_spread_pct == 0.15


def test_synthetic_chain_strike_grid_and_rights():
    fixture = synthetic_chain(dtes=(35, 400), ticker="ABC")
    for dte, step in [(35, 2.5), (400, 5.0)]:
        quotes = fixture[START + timedelta(days=dte)]
        assert {(q.ticker, q.dte) for q in quotes} == {("ABC", dte)}
        strikes = sorted({q.strike for q in quotes})
        assert (strikes[0], strikes[-1]) == (50.0, 150.0)
        assert all(b - a == step for a, b in zip(strikes, strikes[1:]))
        assert len({q.contract_id for q in quotes}) == len(strikes) * 2


def test_provenance_and_adjustments(monkeypatch):
    row = dict(strike=100, bid=2, ask=2.2, impliedVolatility=.4, openInterest=50,
               lastTradeDate=pd.Timestamp("2026-12-01T18:50Z"))
    frame = pd.DataFrame([row, dict(row, contractSize="MINI"), dict(row, multiplier=10),
                          dict(row, adjusted=True), dict(row, contractSymbol="XYZ1270105C00100000")])
    book = SimpleNamespace(calls=frame, puts=frame)
    monkeypatch.setattr(chain.yf, "Ticker", lambda _: SimpleNamespace(option_chain=lambda _: book))
    quotes = chain.load_both_sides("XYZ", START + timedelta(days=35), 100, START, Settings())
    assert len(quotes) == 2
    assert len({q.provenance.snapshot_received_at for q in quotes}) == 1
    for q in quotes:
        source = q.provenance
        assert source.snapshot_received_at.utcoffset() == timedelta(0)
        assert source.market_quote_at is None and "Yahoo" in source.provider
        assert source.last_trade_at == row["lastTradeDate"]
