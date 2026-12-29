"""Expiry selection and two-sided option chain access for the general desk."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timezone

import pandas as pd
import yfinance as yf

from option_desk.chain.screener import _last_trade_at, _row_quote, _with_retry
from option_desk.config import Settings
from option_desk.general.profiles import MAX_WING_SPREAD_PCT, TemplateProfile, TwoSidedProfile
from option_desk.schemas import ContractQuote, QuoteProvenance


# yfinance stores the expiration -> epoch map on the Ticker object itself.
# Only retain the successfully populated object for this synchronous screen;
# option_chain(date) still fetches the selected expiry's book on every call.
_screen_instruments: ContextVar[dict[str, yf.Ticker] | None] = ContextVar("screen_instruments", default=None)


@contextmanager
def chain_session() -> Iterator[None]:
    token = _screen_instruments.set({})
    try:
        yield
    finally:
        _screen_instruments.reset(token)


def list_expiries(ticker: str) -> list[date]:
    def fetch() -> list[date]:
        # Empty options can be a transient failure. Re-create the instrument on retry
        # rather than repeatedly reading the same yfinance object's cached result.
        instrument = yf.Ticker(ticker)
        options = instrument.options
        if not options:
            raise ValueError(f"No option expiries returned for {ticker}")
        dates = sorted({date.fromisoformat(exp) for exp in options})
        session = _screen_instruments.get()
        if session is not None:
            session[ticker] = instrument
        return dates

    return _with_retry(fetch)


def pick_expiry(expiries: list[date], as_of: date, profile: TemplateProfile | TwoSidedProfile) -> date | None:
    eligible = (exp for exp in expiries if profile.min_dte <= (exp - as_of).days <= profile.max_dte)
    return min(eligible, key=lambda exp: (abs((exp - as_of).days - profile.target_dte), exp), default=None)


def _nonstandard(row: pd.Series) -> bool:
    size = row.get("contractSize")
    multiplier = row.get("multiplier")
    adjusted = row.get("adjusted")
    if pd.notna(size) and str(size).upper() not in ("", "REGULAR", "STANDARD", "100"):
        return True
    if pd.notna(multiplier) and str(multiplier) not in ("100", "100.0"):
        return True
    if pd.notna(adjusted) and str(adjusted).lower() in ("true", "1", "1.0"):
        return True
    # An extra digit on the equity option root indicates an adjusted series.
    return bool(re.search(r"\d\d{6}[CP]\d{8}$", str(row.get("contractSymbol", ""))))


def load_both_sides(
    ticker: str, expiry: date, spot: float, as_of: date, settings: Settings,
) -> list[ContractQuote]:
    session = _screen_instruments.get()
    instrument = session[ticker] if session is not None and ticker in session else yf.Ticker(ticker)
    chain = instrument.option_chain(expiry.isoformat())
    received = datetime.now(timezone.utc)
    wide = settings.model_copy(update={"max_spread_pct": MAX_WING_SPREAD_PCT})
    dte = (expiry - as_of).days
    quotes = []
    for right, frame in (("C", chain.calls), ("P", chain.puts)):
        if frame is None or frame.empty:
            continue
        for _, row in frame.iterrows():
            if _nonstandard(row):
                continue
            quote = _row_quote(ticker, expiry, dte, row, spot, wide, right=right, as_of=as_of)
            if quote is not None:
                quote.provenance = QuoteProvenance(
                    provider="Yahoo Finance (yfinance)", snapshot_received_at=received,
                    last_trade_at=_last_trade_at(row.get("lastTradeDate")),
                )
                quotes.append(quote)
    return quotes
