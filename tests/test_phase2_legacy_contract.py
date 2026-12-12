"""Freeze the legacy Finch parser contract before adding separate general routing."""

import pytest

from option_desk.finch.parse import parse_texts


@pytest.mark.parametrize(
    ("turns", "mode", "ticker", "language", "cash", "shares", "cost_basis", "delta", "assumed"),
    [
        pytest.param(
            ("NVDA",), "put", "NVDA", "en", None, None, None, 0.20, ["cash"], id="bare-ticker"
        ),
        pytest.param(
            ("帮我看看nvda",), "put", "NVDA", "zh", None, None, None, 0.20, ["cash"], id="weak-inquiry"
        ),
        pytest.param(
            ("苹果套牢了，怎么办",), "call", "AAPL", "zh", None, 100, None, 0.20,
            ["shares", "cost_basis"], id="weak-covered-call",
        ),
        pytest.param(
            ("AAPL 200 shares, cost 175",), "call", "AAPL", "en", None, 200, 175, 0.20, [],
            id="shares-only-call-hint",
        ),
        pytest.param(
            ("CSP on AAPL, cash $20k, holding 100 shares",), "put", "AAPL", "en", 20_000,
            None, None, 0.20, [], id="csp-over-weak-shares-hint",
        ),
        pytest.param(
            ("CC on $aapl, cost $180, delta 15",), "call", "AAPL", "en", None, 100, 180, 0.15,
            ["shares"], id="covered-call-with-cost-only",
        ),
        pytest.param(
            ("NVDA", "现金 2 万"), "put", "NVDA", "zh", 20_000, None, None, 0.20, [],
            id="bare-ticker-cash-followup",
        ),
    ],
)
def test_finch_legacy_parse_route(turns, mode, ticker, language, cash, shares, cost_basis, delta, assumed):
    result = parse_texts(list(turns), max_tickers=3)
    request = result.request

    assert result.complete
    assert result.missing == []
    assert result.problems == []
    assert (request.mode, request.tickers, request.language) == (mode, [ticker], language)
    assert (request.cash, request.shares, request.cost_basis, request.delta) == (cash, shares, cost_basis, delta)
    assert request.assumed == assumed
    assert request.dropped == []
