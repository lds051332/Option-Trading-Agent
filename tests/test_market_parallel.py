"""Four independent history requests must retain their semantic order."""
from threading import Barrier, current_thread

from option_desk.chain import market


def test_independent_regime_series_overlap_and_stay_ordered(monkeypatch):
    histories = {("^VIX", "3mo"): [22], ("SPY", "8mo"): list(range(20, 81)),
                 ("QQQ", "8mo"): list(range(110, 171)), ("^VIX3M", "3mo"): [24]}
    gate = Barrier(4, timeout=4)
    workers = []

    def fetch(ticker, period):
        workers.append(current_thread())
        gate.wait()
        return histories[ticker, period]

    monkeypatch.setattr(market, "fetch_closes", fetch)
    assert market.fetch_market_regime("zh") == market.build_market_regime(*histories.values(), lang="zh")
    assert len(workers) == 4 and not any(thread.is_alive() for thread in workers)


def test_market_series_failure_keeps_existing_fallback(monkeypatch):
    monkeypatch.setattr(market, "fetch_closes", lambda symbol, period: [15] if symbol == "^VIX" else [])
    assert market.fetch_market_regime() == market.build_market_regime([15], [], [], [])
    monkeypatch.setattr(market, "fetch_closes", lambda *_: [])
    assert market.fetch_market_regime() is None
