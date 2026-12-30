from datetime import date

from option_desk.positions.roll import find_roll_candidates
from option_desk.schemas import ContractQuote, QuoteSource


def _quote(**overrides) -> ContractQuote:
    base = dict(
        contract_id="NVDA-2026-09-25-P-170",
        ticker="NVDA",
        expiry=date(2026, 9, 25),
        dte=7,
        strike=170.0,
        bid=1.9,
        ask=2.0,
        mid=1.95,
        last=1.95,
        iv=0.4,
        delta=0.20,
        open_interest=500,
        volume=200,
        spread_pct=0.05,
        quote_source=QuoteSource.NBBO,
    )
    base.update(overrides)
    return ContractQuote(**base)


def test_find_roll_candidates_excludes_current_and_ranks_delta():
    current_expiry = date(2026, 9, 18)
    quotes = [
        _quote(contract_id="old", expiry=current_expiry, strike=170, delta=0.61, bid=3.75, ask=3.85, mid=3.8, dte=2),
        _quote(contract_id="far", expiry=date(2026, 9, 25), strike=180, delta=0.45, bid=2.75, ask=2.85, mid=2.8),
        _quote(contract_id="best", expiry=date(2026, 9, 25), strike=170, delta=0.21, bid=1.92, ask=2.02, mid=1.97),
        _quote(contract_id="low", expiry=date(2026, 9, 25), strike=165, delta=0.18, bid=1.2, ask=1.3, mid=1.25),
    ]
    picked = find_roll_candidates(
        quotes,
        current_expiry=current_expiry,
        current_strike=170,
        target_delta=0.20,
        estimated_close_price=2.00,
        contracts=3,
    )
    assert [item.contract.contract_id for item in picked] == ["best", "low", "far"]
    assert picked[0].recommended is True
    assert picked[0].estimated_net_per_share == -0.03
    assert picked[0].estimated_net == -9.0


def test_roll_does_not_recommend_on_missing_current_or_last_only(monkeypatch):
    from option_desk.positions import roll

    monkeypatch.setattr(roll, "fetch_spot", lambda _: 180)
    monkeypatch.setattr(roll, "load_put_quotes", lambda *_: [_quote()])
    monkeypatch.setattr(roll, "load_open_contract_quote", lambda *_: None)
    rows, current, _ = roll.collect_roll_candidates(ticker="NVDA", option_type="PUT", expiry=date(2026, 9, 18),
                                                    strike=170, contracts=1, as_of=date(2026, 9, 14))
    assert not rows and current is None
    assert not find_roll_candidates([_quote(quote_source=QuoteSource.LAST), _quote(ask=0), _quote(mid=3)],
                                    current_expiry=date(2026, 9, 18), current_strike=170, target_delta=.2,
                                    estimated_close_price=2, contracts=1)


def test_roll_net_uses_fresh_current_ask_and_only_matching_books(monkeypatch):
    from option_desk.positions import roll

    day = date(2026, 9, 18)
    expiry = date(2026, 9, 20)
    current = _quote(contract_id="old", expiry=expiry, dte=2, right="P", bid=2.0, mid=2.05, ask=2.1)
    nxt = _quote(right="P")
    monkeypatch.setattr(roll, "fetch_spot", lambda _: 180)
    monkeypatch.setattr(roll, "load_open_contract_quote", lambda *_: current)
    quotes = [nxt]
    monkeypatch.setattr(roll, "load_put_quotes", lambda *_: quotes)
    def collect():
        return roll.collect_roll_candidates(ticker="NVDA", option_type="PUT", expiry=expiry, strike=170,
                                            contracts=2, as_of=day, estimated_close_price=1.45)[0]
    row, = collect()
    assert (row.estimated_net_per_share, row.estimated_net) == (-.15, -30)
    for change in ({"ticker": "AMD"}, {"right": "C"}, {"dte": 8}, {"contract_id": "old"},
                   {"expiry": day, "dte": 0}, {"mid": 1.91}):
        quotes[:] = [nxt.model_copy(update=change)]
        assert collect() == [], change
    quotes[:] = [nxt, nxt.model_copy(update={"contract_id": "duplicate"})]
    assert collect() == []
