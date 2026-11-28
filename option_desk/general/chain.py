"""Expiry selection and two-sided option chain access for the general desk."""

from datetime import date

import yfinance as yf

from option_desk.chain.screener import _row_quote, _with_retry
from option_desk.config import Settings
from option_desk.general.profiles import MAX_WING_SPREAD_PCT, TemplateProfile
from option_desk.schemas import ContractQuote


def list_expiries(ticker: str) -> list[date]:
    def fetch() -> list[date]:
        # Empty options can be a transient failure. Re-create the instrument on retry
        # rather than repeatedly reading the same yfinance object's cached result.
        options = yf.Ticker(ticker).options
        if not options:
            raise ValueError(f"No option expiries returned for {ticker}")
        return sorted({date.fromisoformat(exp) for exp in options})

    return _with_retry(fetch)


def pick_expiry(expiries: list[date], as_of: date, profile: TemplateProfile) -> date | None:
    eligible = (exp for exp in expiries if profile.min_dte <= (exp - as_of).days <= profile.max_dte)
    return min(eligible, key=lambda exp: (abs((exp - as_of).days - profile.target_dte), exp), default=None)


def load_both_sides(
    ticker: str, expiry: date, spot: float, as_of: date, settings: Settings,
) -> list[ContractQuote]:
    chain = yf.Ticker(ticker).option_chain(expiry.isoformat())
    wide = settings.model_copy(update={"max_spread_pct": MAX_WING_SPREAD_PCT})
    dte = (expiry - as_of).days
    quotes = []
    for right, frame in (("C", chain.calls), ("P", chain.puts)):
        if frame is None or frame.empty:
            continue
        for _, row in frame.iterrows():
            quote = _row_quote(ticker, expiry, dte, row, spot, wide, right=right, as_of=as_of)
            if quote is not None:
                quotes.append(quote)
    return quotes
