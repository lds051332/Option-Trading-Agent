from __future__ import annotations

from datetime import datetime

from option_desk.calendar.sessions import NEW_YORK as NY, _equity_schedule


def is_us_equity_rth(now: datetime | None = None) -> bool:
    current = now.astimezone(NY) if now is not None else datetime.now(NY)
    calendar, sessions = _equity_schedule(current.year)
    day = current.date()
    return day in sessions and calendar.session_open(day) <= current < calendar.session_close(day)
