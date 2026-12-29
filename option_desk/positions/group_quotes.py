"""One request's exact-contract quotes. No cached quotes cross requests."""
from datetime import datetime
from functools import cache
from math import isfinite

from option_desk.calendar.sessions import NEW_YORK
from option_desk.chain.screener import fetch_spot
from option_desk.config import Settings
from option_desk.general.chain import chain_session, load_both_sides
from option_desk.positions.groups import Group, RuleSettings, mark_group
from option_desk.positions.market import is_us_equity_rth


@chain_session()
def evaluate_groups(groups: list[Group], *, now: datetime, settings: Settings, rules: RuleSettings,
                    spot_lookup=None, book_lookup=None) -> list[dict]:
    day = now.astimezone(NEW_YORK).date()
    market_open = is_us_equity_rth(now)
    # An existing position is not subject to the opening volume threshold.
    relaxed = settings.model_copy(update={"min_open_interest": 0})

    @cache
    def price(symbol):
        try:
            spot = (spot_lookup or fetch_spot)(symbol)
            return spot if isfinite(spot) and 0 < spot <= 1e9 else None
        except Exception:
            return None

    @cache
    def contracts(symbol, expiry):
        try:
            book = (book_lookup or load_both_sides)(symbol, expiry, price(symbol), day, relaxed)
            result = {}
            for quote in book:
                if quote.ticker == symbol and quote.expiry == expiry:
                    key = (quote.right, quote.strike)
                    # Ambiguous listings cannot be resolved by row order.
                    result[key] = None if key in result else quote
            return result
        except Exception:
            return {}

    results = []
    for group in groups:
        spot = price(group.ticker) if day < group.legs[0].expiry else None
        quotes = [contracts(group.ticker, leg.expiry).get((leg.right, leg.strike))
                  for leg in group.legs] if spot is not None else []
        value = mark_group(group, spot, quotes, day, rules)
        value.update(fetchedAt=now.isoformat(), marketOpen=market_open)
        if not market_open:
            value["warnings"].append("MARKET_CLOSED")
        results.append(value)
    return results
