from collections import Counter
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from option_desk.config import Settings
from option_desk.general import chain, screen
from option_desk.schemas import CalendarGate, DeskMode, IvRegime, StrategyKind as K, TradeView
from tests.general_fixtures import synthetic_chain


DAY = date(2026, 12, 1)
SETTINGS = Settings(_env_file=None, output_language="en")
VIEW = TradeView(direction="bullish", risk_budget=15000, cash=50000)


def calendar(**kw):
    return CalendarGate(ticker="XYZ", holding_start=DAY, holding_end=DAY+timedelta(days=400),
                        hard_skip=True, hard_reasons=["Wheel only"], **kw)


def snapshot(chains, closes, cal=None, count=1):
    return screen.assemble_general_snapshot(ticker="XYZ", spot=100, as_of=DAY, view=VIEW, quotes_by_expiry=chains,
                                            closes=closes, calendar=cal or calendar(), settings=SETTINGS, n_tickers=count)


def test_low_iv_matrix_uses_near_month_not_leaps_and_no_network():
    chains = synthetic_chain()
    for q in chains[DAY+timedelta(days=400)]:
        q.iv = 1.8
    snap = snapshot(chains, [100, 104]*70, count=2)
    assert snap.iv_context.expected_move_dte == 35 and snap.iv_context.regime is IvRegime.LOW
    assert list(dict.fromkeys(c.kind for c in snap.candidates)) == [K.LONG_CALL, K.BULL_CALL_SPREAD, K.LEAPS_CALL]
    assert snap.mode is DeskMode.GENERAL and not snap.buckets and not snap.calendar.hard_skip
    assert not snap.calendar.hard_reasons and len(snap.candidates) <= 6
    assert all(c.strategy_score is not None and 0 < c.max_loss <= VIEW.risk_budget/2 for c in snap.candidates)
    assert snap == snapshot(chains, [100, 104]*70, count=2)


def test_calendar_block_is_local_and_snapshot_inputs_are_not_mutated():
    cal = calendar(earnings_dates=[DAY+timedelta(days=8)])
    snap = snapshot(synthetic_chain(), [], cal)
    assert cal.hard_skip and not snap.calendar.hard_skip
    assert {c.kind for c in snap.candidates if c.blocked_reasons} == {K.BULL_PUT_SPREAD}
    assert all(not c.blocked_reasons and c.warnings for c in snap.candidates if c.kind == K.LEAPS_CALL)


def test_leaps_only_and_missing_data_are_explicit():
    snap = snapshot(synthetic_chain(dtes=(400,)), [100, 104]*70)
    assert snap.iv_context.regime is IvRegime.UNKNOWN and snap.iv_context.atm_iv is None
    assert snap.candidates and {c.kind for c in snap.candidates} == {K.LEAPS_CALL}
    assert any('Near-term' in s for s in snap.notes)
    empty = snapshot({}, [])
    assert not empty.candidates and any('no available expiry' in s for s in empty.notes)


@pytest.mark.parametrize('lang,quote_term', [('en', 'quote'), ('zh', '报价')])
def test_no_executable_legs_explains_quotes_and_delta_not_budget(lang, quote_term):
    chains = synthetic_chain()
    for quotes in chains.values():
        for q in quotes:
            q.delta = 0.01  # Nonempty chains, but no primary leg in any selected delta band.
    snap = screen.assemble_general_snapshot(
        ticker='XYZ', spot=100, as_of=DAY, view=VIEW, quotes_by_expiry=chains,
        closes=[100, 104]*70, calendar=calendar(), settings=SETTINGS.model_copy(update={'output_language': lang}),
        n_tickers=1,
    )
    assert not snap.candidates
    assert any(quote_term in n and 'Delta' in n for n in snap.notes)
    assert not any('budget' in n.lower() or '预算' in n for n in snap.notes)


def test_network_boundary_loads_each_needed_expiry_once_and_tolerates_bad_chain(monkeypatch):
    chains = synthetic_chain(dtes=(35, 400)); calls = Counter(); ends = []
    monkeypatch.setattr(screen, 'fetch_spot', lambda _: 100)
    monkeypatch.setattr(screen, 'list_expiries', lambda _: list(chains))
    monkeypatch.setattr(screen, 'fetch_completed_closes', lambda _, now: ([], None))
    def load(_, exp, *args):
        calls[exp] += 1
        if (exp - DAY).days == 400:
            raise ValueError('upstream timeout')
        return chains[exp]
    monkeypatch.setattr(screen, 'load_both_sides', load)
    monkeypatch.setattr(screen, 'evaluate_calendar', lambda _, start, end, settings: ends.append(end) or calendar())
    snap = screen.screen_general('XYZ', DAY, SETTINGS, VIEW, 1)
    assert calls == Counter({exp: 1 for exp in chains}) and ends == [max(chains)]
    assert snap.candidates and not any(c.kind == K.LEAPS_CALL for c in snap.candidates)
    assert any('LEAPS_CALL' in s for s in snap.notes)


@pytest.fixture
def instrument_requests(monkeypatch):
    expiries = tuple((DAY + timedelta(days=d)).isoformat() for d in (35, 400))
    requests = []

    class DirectoryCachingTicker:
        def __init__(self, ticker):
            self.directory = ()

        @property
        def options(self):
            if not self.directory:
                requests.append((self, 'directory'))
                self.directory = expiries
            return self.directory

        def option_chain(self, expiry):
            # Like yfinance, a cold dated request must populate the directory first.
            assert expiry in self.options
            requests.append((self, expiry))
            return SimpleNamespace(calls=None, puts=None)

    monkeypatch.setattr(chain.yf, 'Ticker', DirectoryCachingTicker)
    monkeypatch.setattr(screen, 'fetch_spot', lambda _: 100)
    monkeypatch.setattr(screen, 'fetch_completed_closes', lambda _, now: ([], None))
    return requests, expiries


def test_directory_reused_within_screen_only(instrument_requests):
    requests, expiries = instrument_requests
    instruments = []
    for _ in range(2):
        requests.clear()
        screen.screen_general('XYZ', DAY, SETTINGS, VIEW, 1)
        assert [req for _, req in requests] == ['directory', *expiries]
        assert len({instrument for instrument, _ in requests}) == 1
        instruments.append(requests[0][0])
    assert instruments[0] is not instruments[1]


def test_screen_exception_releases_populated_directory(instrument_requests, monkeypatch):
    requests, expiries = instrument_requests

    def fail(_, now):
        raise RuntimeError('failed after listing expiries')

    monkeypatch.setattr(screen, 'fetch_completed_closes', fail)
    with pytest.raises(RuntimeError, match='failed after listing expiries'):
        screen.screen_general('XYZ', DAY, SETTINGS, VIEW, 1)
    chain.load_both_sides('XYZ', date.fromisoformat(expiries[0]), 100, DAY, SETTINGS)
    assert [req for _, req in requests] == ['directory', 'directory', expiries[0]]
    assert requests[0][0] is not requests[1][0]


@pytest.mark.parametrize('spot,count', [(0, 1), (float('nan'), 1), (100, 0)])
def test_invalid_spot_or_count_rejected(spot, count):
    with pytest.raises(ValueError):
        screen.assemble_general_snapshot(ticker='XYZ', spot=spot, as_of=DAY, view=VIEW, quotes_by_expiry={},
                                         closes=[], calendar=calendar(), settings=SETTINGS, n_tickers=count)


def test_stale_daily_closes(monkeypatch):
    from option_desk.schemas import DailyCloseCoverage
    from tests.phase2_general_vectors import RECEIVED_AT
    coverage = DailyCloseCoverage(expected_session=DAY, last_session=DAY - timedelta(days=1))
    monkeypatch.setattr(screen, "fetch_spot", lambda _: 100)
    monkeypatch.setattr(screen, "list_expiries", lambda _: [DAY + timedelta(days=35)])
    monkeypatch.setattr(screen, "load_both_sides", lambda *_: [])
    clocks = []
    monkeypatch.setattr(screen, "fetch_completed_closes", lambda _, now: (clocks.append(now) or [], coverage))
    snap = screen.screen_general("XYZ", DAY, SETTINGS, VIEW, 1, RECEIVED_AT)
    assert clocks == [RECEIVED_AT] and snap.daily_close_coverage == coverage
    assert any(str(DAY) in line and str(coverage.last_session) in line for line in snap.notes)
