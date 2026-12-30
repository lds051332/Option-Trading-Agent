from datetime import date, datetime, timezone

from option_desk.positions.evaluate import PositionInput, RuleSettings, evaluate_positions
from option_desk.schemas import ContractQuote, QuoteSource


def _quote() -> ContractQuote:
    return ContractQuote(
        contract_id="NVDA-2026-09-18-P-170",
        ticker="NVDA",
        expiry=date(2026, 9, 18),
        dte=5,
        strike=170,
        bid=0.38,
        ask=0.46,
        mid=0.42,
        last=0.43,
        iv=0.4,
        delta=0.07,
        open_interest=100,
        volume=50,
        spread_pct=0.14,
        quote_source=QuoteSource.NBBO,
    )


def test_evaluate_empty_short_circuits():
    assert evaluate_positions([]) == []


def test_evaluate_partial_quote_failure(monkeypatch):
    def fake_spot(ticker: str) -> float:
        if ticker == "TSLA":
            raise RuntimeError("yahoo down")
        return 180.0

    def fake_quotes(ticker, expiry, spot, as_of, settings, right):
        return [_quote()]

    monkeypatch.setattr("option_desk.positions.evaluate.fetch_spot", fake_spot)
    monkeypatch.setattr("option_desk.positions.evaluate.load_expiry_quotes", fake_quotes)
    monkeypatch.setattr("option_desk.positions.evaluate.is_us_equity_rth", lambda now=None: True)

    results = evaluate_positions(
        [
            PositionInput(
                id="ok",
                ticker="NVDA",
                strategy="CSP",
                option_type="PUT",
                expiry=date(2026, 9, 18),
                strike=170,
                contracts=3,
                entry_premium=1.8,
                assignment_ok=True,
            ),
            PositionInput(
                id="bad",
                ticker="TSLA",
                strategy="CSP",
                option_type="PUT",
                expiry=date(2026, 9, 18),
                strike=200,
                contracts=1,
                entry_premium=2.0,
                assignment_ok=True,
            ),
        ],
        as_of=date(2026, 9, 13),
        rules=RuleSettings(),
        now=datetime(2026, 9, 13, 14, 0, tzinfo=timezone.utc),
    )
    by_id = {item.position_id: item for item in results}
    assert by_id["ok"].management.action == "CLOSE"
    assert by_id["ok"].profit_capture == 0.7667
    assert by_id["ok"].mark_pnl == 414
    assert by_id["ok"].estimated_close_pnl == 402
    assert by_id["bad"].management.action is None
    assert "QUOTE_UNAVAILABLE" in by_id["bad"].warnings


def test_wheel_uses_same_new_york_day_as_group_marks():
    seen = []
    def book(symbol, expiry, spot, day, settings, right):
        seen.append(day)
        return [_quote()]

    item = PositionInput("p", "NVDA", "CSP", "PUT", _quote().expiry, 170, 1, 1.8)
    result, = evaluate_positions([item], now=datetime(2026, 9, 14, 1, tzinfo=timezone.utc),
                                 spot_lookup=lambda _: 180, quote_lookup=book)
    assert seen == [date(2026, 9, 13)] and result.contract.dte == 5


def test_wheel_open_mark_and_roll_require_one_exact_book(monkeypatch):
    from option_desk.positions.quotes import load_open_contract_quote

    q = _quote()
    day = date(2026, 9, 13)
    item = PositionInput("p", "NVDA", "CSP", "PUT", q.expiry, q.strike, 1, 1.8)
    for change in ({"strike": 170.05}, {"strike": 171}, {"ticker": "AMD"}, {"right": "C"},
                   {"expiry": day}, {"dte": 4}, {"contract_id": ""}, {"bid": 0}, {"ask": .3},
                   {"quote_source": QuoteSource.LAST}, {"mid": float("nan")}, {"mid": .40}, None):
        book = [q, q] if change is None else [q.model_copy(update=change)]
        monkeypatch.setattr("option_desk.positions.quotes.load_expiry_quotes", lambda *_: book)
        result, = evaluate_positions([item], as_of=day, spot_lookup=lambda _: 180, quote_lookup=lambda *_: book)
        assert result.contract is None and result.management.action is None, change
        assert result.mark_pnl is result.estimated_close_pnl is None
        assert load_open_contract_quote("NVDA", q.expiry, q.strike, "P", 180, day, None) is None


def test_capture_display_rounding_must_not_trigger_either_close_rule():
    item = PositionInput("threshold", "NVDA", "CSP", "PUT", _quote().expiry, 170, 1, 4)
    for dte, target, mark in [(5, .75, 1.), (2, .5, 2.)]:
        for move, expected in [(.0001, "HOLD"), (0, "CLOSE"), (-.0001, "CLOSE")]:
            q = _quote().model_copy(update=dict(dte=dte, mid=mark + move, bid=mark - .02, ask=mark + .02 + move * 2))
            result, = evaluate_positions([item], as_of=date(2026, 9, 18 - dte),
                                         spot_lookup=lambda _: 180, quote_lookup=lambda *_: [q])
            assert result.profit_capture == target
            assert result.management.action == expected, (dte, move)


def test_invalid_spot_never_triggers_itm_or_requests_a_chain(monkeypatch):
    from option_desk.positions import roll

    day = date(2026, 9, 13)
    q = _quote()
    item = PositionInput("spot", "NVDA", "CSP", "PUT", q.expiry, q.strike, 1, 1.8)
    chains = []

    def lookup(*args):
        chains.append(args)
        return [q]

    monkeypatch.setattr(roll, "load_put_quotes", lookup)
    monkeypatch.setattr(roll, "load_open_contract_quote", lambda *_: q)
    for bad in (-1, 0, None, float("nan"), float("inf"), 1e10):
        result, = evaluate_positions([item], as_of=day, spot_lookup=lambda _: bad, quote_lookup=lookup)
        assert result.underlying_spot is None and result.contract is None
        assert result.management.action is None and "QUOTE_UNAVAILABLE" in result.warnings
        monkeypatch.setattr(roll, "fetch_spot", lambda _: bad)
        assert roll.collect_roll_candidates(ticker="NVDA", option_type="PUT", expiry=q.expiry, strike=170,
                                            contracts=1, as_of=day) == ([], None, None)
    assert chains == []
