"""General-only earnings evidence. A forecast range is a single event."""
from datetime import date, datetime, timedelta

import yfinance as yf

from option_desk.calendar.gates import load_macro_dates
from option_desk.calendar.sessions import NEW_YORK
from option_desk.general.chain import pick_expiry
from option_desk.general.profiles import TWO_SIDED
from option_desk.schemas import CalendarGate, GeneralCalendarGate, SoftMacroEvent, StrategyKind, TradeView


def _day(value) -> date:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if isinstance(value, datetime):
        value = value.astimezone(NEW_YORK) if value.tzinfo else value
        value = value.date()
    if not isinstance(value, date) or value != value:
        raise ValueError("Invalid earnings date")
    return value


def calendar_evidence(ticker, as_of, calendar, history, macros) -> GeneralCalendarGate:
    through = as_of + timedelta(days=60)
    sources = [key for key, data in (("calendar", calendar), ("earnings_dates", history)) if data is not None]
    gate = GeneralCalendarGate(
        ticker=ticker, hard_skip=False, holding_start=as_of, holding_end=through,
        earnings_status="not_reported" if len(sources) == 2 else "unavailable", earnings_sources=sources,
        fomc_dates=[d for d in macros.get("fomc", []) if as_of <= d <= through],
        soft_macros=[SoftMacroEvent(name=f"{key} release", kind=key, event_date=d)
                     for key in ("CPI", "NFP", "PCE") for d in macros.get(key.lower(), [])
                     if as_of <= d <= through],
    )
    try:
        window = sorted({_day(v) for v in calendar or []})
        dates = sorted({_day(v) for v in history or []})
    except (ValueError, TypeError, OverflowError):
        gate.earnings_status = "ambiguous"
        return gate
    if window and window[-1] < as_of:
        window = []
    dates = [d for d in dates if d >= as_of]
    if not window and not dates:
        return gate
    start, end = (window[0], window[-1]) if window else (dates[0], dates[0])
    if len(window) > 2 or start <= as_of or (dates and not start <= dates[0] <= end):
        gate.earnings_status = "ambiguous"
        return gate
    gate.earnings_status = "known"
    gate.next_earnings_start, gate.next_earnings_end = start, end
    gate.earnings_dates = sorted(set(window + dates))
    return gate


def fetch_evidence(ticker: str, as_of: date) -> GeneralCalendarGate:
    instrument = yf.Ticker(ticker)
    calendar = history = None
    try:
        data = instrument.calendar
        if isinstance(data, dict):
            values = data.get("Earnings Date", data.get("earningsDate", []))
            calendar = values if isinstance(values, (list, tuple)) else [values]
    except Exception:
        pass  # A failed provider is not a successful negative result.
    try:
        frame = instrument.get_earnings_dates(limit=12)
        if frame is not None:
            history = list(frame.index)
    except Exception:
        pass
    return calendar_evidence(ticker, as_of, calendar, history, load_macro_dates())


def known_window(gate: CalendarGate, as_of: date) -> tuple[date, date] | None:
    if isinstance(gate, GeneralCalendarGate) and gate.earnings_status == "known":
        start, end = gate.next_earnings_start, gate.next_earnings_end
        if (start and end and as_of < start <= end and gate.holding_start == as_of
                and any(s in ("calendar", "earnings_dates") for s in gate.earnings_sources)):
            return start, end
    return None


def covers_event(gate: CalendarGate, as_of: date, expiry: date) -> bool:
    window = known_window(gate, as_of)
    return bool(window and window[1] < expiry <= gate.holding_end and 7 <= (expiry - as_of).days <= 60)


def select_expiry(dates, as_of: date, view: TradeView, gate: CalendarGate) -> date | None:
    if view.require_earnings:
        return min((d for d in dates if covers_event(gate, as_of, d)), default=None)
    return pick_expiry(dates, as_of, TWO_SIDED[StrategyKind.IRON_CONDOR])
