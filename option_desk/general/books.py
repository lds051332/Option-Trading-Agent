"""Book quality and two-sided volatility anchors."""
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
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


def strike_in_band(strike: float, spot: float, low_pct: float, high_pct: float) -> bool:
    """Compare decimal quote prices at inclusive percentage boundaries."""
    if not isfinite(strike) or not _positive(spot):
        return False
    base = Decimal(str(spot))
    return base * Decimal(str(low_pct)) <= Decimal(str(strike)) * 100 <= base * Decimal(str(high_pct))


def liquidity_key(q: ContractQuote):
    return ((q.ask - q.bid) / q.mid, -q.open_interest, -q.volume, q.strike, q.contract_id)


def _pairs(quotes: Iterable[ContractQuote]):
    books = {}
    for q in sorted((q for q in quotes if usable_quote(q)), key=liquidity_key):
        books.setdefault((q.strike, q.expiry), {}).setdefault(q.right, q)
    return {key: sides for key, sides in books.items() if OptionRight.PUT in sides and OptionRight.CALL in sides}


def paired_iv_context(quotes, spot, closes):
    pairs = _pairs(quotes).items()
    if not pairs:
        return build_iv_context([], spot, closes)
    _, sides = min(pairs, key=lambda p: (abs(p[0][0] - spot), p[0]))
    call, put = sides[OptionRight.CALL], sides[OptionRight.PUT]
    return build_iv_context([call.model_copy(update={"iv": (call.iv + put.iv) / 2})], spot, closes)


@dataclass(frozen=True)
class TermStructure:
    strike: float
    front_expiry: date
    back_expiry: date
    front_iv: float
    back_iv: float

    @property
    def ratio(self) -> float:
        return self.front_iv / self.back_iv


class ExpiryBooks:
    """One synchronous ticker screen. Share books across families only in this run."""

    def __init__(self, ticker: str, as_of: date, fetch: Callable[[date], list[ContractQuote]]):
        self.ticker = ticker
        self.as_of = as_of
        self._fetch = fetch
        self.quotes: dict[date, list[ContractQuote]] = {}
        self.failed: set[date] = set()

    def load(self, expiry: date | None) -> list[ContractQuote]:
        if expiry is None:
            return []
        if expiry not in self.quotes:
            try:
                self.quotes[expiry] = self._fetch(expiry)
            except Exception:
                # Do not retry a failed expiry for every strategy using it.
                self.failed.add(expiry)
                self.quotes[expiry] = []
        return self.quotes[expiry]

    def _by_strike(self, expiry: date):
        dte = (expiry - self.as_of).days
        pairs = _pairs(q for q in self.load(expiry)
                       if q.ticker == self.ticker and q.expiry == expiry and q.dte == dte and q.contract_id.strip())
        return {strike: (sides[OptionRight.CALL], sides[OptionRight.PUT]) for (strike, _), sides in pairs.items()}

    def term_structure(self, front: date, back: date, spot: float) -> TermStructure | None:
        """Compare like strikes using the most liquid eligible C/P pair at each expiry."""
        if not self.as_of < front < back or not _positive(spot):
            return None
        near, far = self._by_strike(front), self._by_strike(back)
        for strike in sorted(near.keys() & far.keys(), key=lambda x: (abs(x - spot), x)):
            if len({q.contract_id for q in (*near[strike], *far[strike])}) != 4:
                continue
            near_iv = sum(q.iv / 2 for q in near[strike])
            far_iv = sum(q.iv / 2 for q in far[strike])
            if near_iv > 0 and far_iv > 0 and _positive(near_iv / far_iv):
                return TermStructure(strike, front, back, near_iv, far_iv)
        return None
