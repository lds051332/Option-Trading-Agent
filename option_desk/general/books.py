"""Book quality and two-sided volatility anchors."""
from math import isclose, isfinite

from option_desk.chain.quality import build_iv_context
from option_desk.general.profiles import MAX_LEG_SPREAD_PCT
from option_desk.schemas import ContractQuote, IvSource, OptionRight, QuoteSource


def _positive(x: float | None) -> bool:
    return x is not None and isfinite(x) and x > 0


def _tradable(q: ContractQuote, spread_limit: float) -> bool:
    if q.quote_source != QuoteSource.NBBO or not all(_positive(v) for v in (q.bid, q.ask, q.mid, q.strike, q.iv)):
        return False
    if q.ask < q.bid or not 0 <= q.delta <= 1 or not 0 <= q.spread_pct <= spread_limit:
        return False
    # _row_quote stores the midpoint and relative spread rounded to four decimals.
    # Recheck the unrounded book: a crossed or wide market isn't fixed by its metadata.
    midpoint = q.bid + (q.ask - q.bid) / 2
    return (isclose(q.mid, midpoint, rel_tol=1e-12, abs_tol=0.0000500001)
            and (q.ask - q.bid) / midpoint <= spread_limit + 1e-12)


def usable_quote(q: ContractQuote, limit: float = MAX_LEG_SPREAD_PCT) -> bool:
    return q.iv_source in (IvSource.CHAIN, IvSource.IMPLIED) and _tradable(q, limit)


def liquidity_key(q: ContractQuote):
    return ((q.ask - q.bid) / q.mid, -q.open_interest, -q.volume, q.strike, q.contract_id)


def paired_iv_context(quotes, spot, closes):
    books = {}
    for q in sorted((q for q in quotes if usable_quote(q)), key=liquidity_key):
        books.setdefault((q.strike, q.expiry), {}).setdefault(q.right, q)
    pairs = [(key, sides) for key, sides in books.items()
             if OptionRight.PUT in sides and OptionRight.CALL in sides]
    if not pairs:
        return build_iv_context([], spot, closes)
    _, sides = min(pairs, key=lambda p: (abs(p[0][0] - spot), p[0]))
    call, put = sides[OptionRight.CALL], sides[OptionRight.PUT]
    return build_iv_context([call.model_copy(update={"iv": (call.iv + put.iv) / 2})], spot, closes)
