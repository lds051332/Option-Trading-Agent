from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import lru_cache
from importlib.resources import files

import yaml
import yfinance as yf

from option_desk.calendar.sessions import NEW_YORK
from option_desk.config import Settings
from option_desk.schemas import CalendarGate, SoftMacroEvent


@lru_cache
def load_macro_dates() -> dict[str, list[date]]:
    raw = files("option_desk.calendar").joinpath("macro_dates.yaml").read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw) or {}
    out: dict[str, list[date]] = {}
    for key, values in parsed.items():
        out[key] = [date.fromisoformat(str(v)) for v in values or []]
    return out


def _in_window(day: date, start: date, end: date) -> bool:
    return start <= day <= end


def _coerce_date(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(NEW_YORK).date() if value.tzinfo else value.date()
    if isinstance(value, date):
        return value
    if hasattr(value, "to_pydatetime"):
        try:
            return value.to_pydatetime().date()
        except Exception:
            return None
    if hasattr(value, "date"):
        try:
            return value.date()
        except Exception:
            return None
    text = str(value)[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def earnings_calendar(instrument) -> list[date] | None:
    """Read Yahoo epochs before yfinance.calendar discards the timezone.

    Keep this version-sensitive adapter in one place. Never infer an exchange
    date by shifting a host-local date or accepting a failed lookup as empty.
    """
    try:
        payload = instrument._quote._fetch(modules=["calendarEvents"])
        events = payload["quoteSummary"]["result"][0]["calendarEvents"]
        stamps = events.get("earnings", {}).get("earningsDate", [])
        if not isinstance(stamps, list) or any(type(t) not in (int, float) or t <= 0 for t in stamps):
            return None
        return [datetime.fromtimestamp(t, NEW_YORK).date() for t in stamps]
    except Exception:
        return None


def parse_earnings_dates(ticker: str, start: date, end: date) -> list[date]:
    instrument = yf.Ticker(ticker)
    found: list[date] = []
    try:
        frame = instrument.get_earnings_dates(limit=12)
    except Exception:
        frame = None
    if frame is not None and not getattr(frame, "empty", True):
        for stamp in frame.index:
            day = _coerce_date(stamp)
            if day and _in_window(day, start, end):
                found.append(day)
    for day in earnings_calendar(instrument) or []:
        if _in_window(day, start, end):
            found.append(day)
    return sorted(set(found))


def evaluate_calendar(
    ticker: str,
    as_of: date,
    holding_end: date,
    settings: Settings,
) -> CalendarGate:
    start = as_of
    end = holding_end or (as_of + timedelta(days=settings.max_dte))
    macros = load_macro_dates()
    earnings = parse_earnings_dates(ticker, start, end)
    fomc = [d for d in macros.get("fomc", []) if _in_window(d, start, end)]
    hard_reasons: list[str] = []
    if earnings:
        hard_reasons.append(
            "Earnings in holding window: " + ", ".join(d.isoformat() for d in earnings)
        )
    if fomc:
        hard_reasons.append(
            "FOMC decision in holding window: " + ", ".join(d.isoformat() for d in fomc)
        )
    soft: list[SoftMacroEvent] = []
    for kind, key in (("CPI", "cpi"), ("NFP", "nfp"), ("PCE", "pce")):
        for day in macros.get(key, []):
            if _in_window(day, start, end):
                soft.append(SoftMacroEvent(name=f"{kind} release", event_date=day, kind=kind))
    return CalendarGate(
        ticker=ticker,
        hard_skip=bool(hard_reasons),
        hard_reasons=hard_reasons,
        earnings_dates=earnings,
        fomc_dates=fomc,
        soft_macros=soft,
        holding_start=start,
        holding_end=end,
    )
