"""Deterministic, offline Black-Scholes option chains for general-desk tests."""

from datetime import date, timedelta
from math import floor

from option_desk.chain.greeks import abs_put_delta, call_delta, option_price, years_from_dte
from option_desk.schemas import ContractQuote, OptionRight, QuoteSource


def synthetic_chain(
    spot=100.0, iv=0.40, as_of=date(2026, 12, 1), dtes=(7, 35, 49, 63, 400),
    step=2.5, leaps_step=5.0, oi=500, volume=100, *, ticker="XYZ",
) -> dict[date, list[ContractQuote]]:
    result = {}
    for dte in dtes:
        expiry = as_of + timedelta(days=dte)
        quotes = result[expiry] = []
        years = years_from_dte(dte)
        spacing = leaps_step if dte >= 270 else step
        for i in range(floor(spot / spacing) + 1):
            strike = round(spot * 0.5 + i * spacing, 8)
            for right, delta_fn in ((OptionRight.CALL, call_delta), (OptionRight.PUT, abs_put_delta)):
                mid = option_price(right.value, spot, strike, years, iv)
                delta = delta_fn(spot, strike, years, iv)
                assert mid is not None and delta is not None
                half = max(0.02, mid * 0.03)
                # A cheap option may have no bid; do not give it a negative or fictitious bid.
                bid, ask = max(0.0, mid - half), mid + half
                quotes.append(ContractQuote(
                    contract_id=f"{ticker}-{expiry}-{right.value}-{strike:g}", ticker=ticker,
                    expiry=expiry, dte=dte, strike=strike, right=right, delta=round(delta, 4), iv=iv,
                    bid=bid, ask=ask, mid=round(mid, 4), last=mid,
                    spread_pct=(ask - bid) / mid if bid > 0 else 1.0,
                    quote_source=QuoteSource.NBBO if bid > 0 else QuoteSource.LAST,
                    open_interest=oi, volume=volume,
                ))
    return result


def complete_news(monkeypatch):
    """Successful coverage fixture for route tests. Failure paths have their own tests."""
    from option_desk.agents.structured import ModelCall
    from option_desk.events.search import SearchHit
    from option_desk.general import pipeline

    monkeypatch.setattr(pipeline, "search_web", lambda q, *_a, **_kw: [
        SearchHit(title="Scheduled release", url="https://example.test/calendar", snippet="Event", query=q)
    ])
    monkeypatch.setattr(pipeline, "classify_scout_hits", lambda *_: ([], [], ModelCall(method="cached")))
