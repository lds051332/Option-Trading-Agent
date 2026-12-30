from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime

from option_desk.calendar.sessions import NEW_YORK
from option_desk.chain.screener import fetch_spot, load_call_quotes, load_put_quotes, usable_spot
from option_desk.config import Settings, get_settings
from option_desk.positions.quotes import estimated_close_price as close_mark
from option_desk.positions.quotes import load_open_contract_quote, usable_book
from option_desk.schemas import ContractQuote


@dataclass(frozen=True)
class RollCandidate:
    contract: ContractQuote
    estimated_net_per_share: float | None
    estimated_net: float | None
    recommended: bool


def find_roll_candidates(
    quotes: list[ContractQuote],
    *,
    current_expiry,
    current_strike: float,
    target_delta: float,
    estimated_close_price: float | None,
    contracts: int,
    limit: int = 12,
) -> list[RollCandidate]:
    filtered = [
        quote
        for quote in quotes
        if usable_book(quote) and not (quote.expiry == current_expiry and quote.strike == current_strike)
    ]
    filtered.sort(
        key=lambda quote: (
            abs(quote.delta - target_delta),
            quote.spread_pct,
            -quote.open_interest,
            -quote.volume,
        )
    )
    picked = filtered[:limit]
    out: list[RollCandidate] = []
    for index, quote in enumerate(picked):
        net_share = None if estimated_close_price is None else round(quote.mid - estimated_close_price, 4)
        net = None if net_share is None else round(net_share * contracts * 100, 2)
        out.append(
            RollCandidate(
                contract=quote,
                estimated_net_per_share=net_share,
                estimated_net=net,
                recommended=index == 0,
            )
        )
    return out


def collect_roll_candidates(
    *,
    ticker: str,
    option_type: str,
    expiry: date,
    strike: float,
    contracts: int,
    estimated_close_price: float | None = None,
    target_delta: float | None = None,
    as_of: date | None = None,
    settings: Settings | None = None,
) -> tuple[list[RollCandidate], ContractQuote | None, float | None]:
    settings = settings or get_settings()
    as_of = as_of or datetime.now(NEW_YORK).date()
    symbol = ticker.upper()
    spot = fetch_spot(symbol)
    if not usable_spot(spot):
        return [], None, None
    right = "C" if option_type == "CALL" else "P"
    if right == "C":
        quotes = load_call_quotes(symbol, spot, as_of, settings)
    else:
        quotes = load_put_quotes(symbol, spot, as_of, settings)
    current = load_open_contract_quote(symbol, expiry, strike, right, spot, as_of, settings)
    if current is None:
        return [], None, spot
    # The optional client estimate belongs to an earlier valuation. Never combine
    # it with a newly fetched candidate chain, even for older clients.
    close_px = close_mark(current)
    symbols = Counter(q.contract_id for q in quotes)
    strikes = Counter((q.expiry, q.strike) for q in quotes)
    quotes = [
        q for q in quotes
        if q.ticker == symbol and q.right == right and q.dte == (q.expiry - as_of).days > 0
        and q.contract_id != current.contract_id and symbols[q.contract_id] == strikes[q.expiry, q.strike] == 1
    ]
    target = settings.standard_delta if target_delta is None else target_delta
    return (
        find_roll_candidates(
            quotes,
            current_expiry=expiry,
            current_strike=strike,
            target_delta=target,
            estimated_close_price=close_px,
            contracts=contracts,
        ),
        current,
        spot,
    )
