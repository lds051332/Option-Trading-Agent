"""Read-only Phase 2 timing evidence checks. Never fetch data or run the desk."""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from option_desk.calendar.sessions import NEW_YORK, _equity_schedule

TEMPLATE = Path(__file__).resolve().parents[1] / "docs" / "phase2_g1_template.csv"
CASES = ("neutral", "volatile", "earnings", "bullish", "bearish")


def session_at(now: datetime) -> tuple[datetime, datetime]:
    """Ongoing or next regular session, including holidays, DST and half days."""
    if now.utcoffset() is None:
        raise ValueError("A UTC offset is required")
    day = now.astimezone(NEW_YORK).date()
    calendar, _ = _equity_schedule(day.year)
    session = calendar.date_to_session(day, direction="next")
    if now >= calendar.session_close(session):
        session = calendar.next_session(session)
    return tuple(t.to_pydatetime().astimezone(NEW_YORK) for t in
                 (calendar.session_open(session), calendar.session_close(session)))


def timing_status(row: dict[str, str]) -> str:
    """Triage one redacted measurement. This never certifies a G1 release."""
    try:
        if row["source"] != "live":
            return "missing_live_sample"
        if row["case"] not in CASES or row["cache"] not in ("cold", "warm"):
            return "invalid_case"
        started = datetime.fromisoformat(row["started"])
        opening, closing = session_at(started)
        ms = Decimal(row["total_ms"])
        if not ms.is_finite() or ms <= 0:
            return "invalid_time"
        if started < opening or ms >= Decimal(str((closing - started).total_seconds())) * 1000:
            return "outside_session"
        if not row["ticker"] or row["two_sided"] != "yes" or int(row["eligible_count"]) <= 0:
            return "missing_quotes_or_candidates"
        if row["case"] == "earnings":
            first, last, expiry = (date.fromisoformat(row[k]) for k in ("event_start", "event_end", "expiry"))
            if (not row["event_source"] or not opening.date() < first <= last < expiry
                    or not 7 <= (expiry - opening.date()).days <= 60):
                return "unverified_event"
        if (row["degraded"] != "no" or row["desk"] != "live" or row["search"] not in ("live", "cached")
                or row["classifier"] not in ("live", "cached")
                or (row["cache"] == "cold" and "cached" in (row["search"], row["classifier"]))):
            return "incomplete_pipeline"
        return "over_30s" if ms > 30000 else "within_30s"
    except (KeyError, ValueError, TypeError, InvalidOperation, OverflowError):
        return "invalid_record"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path, nargs="?", default=TEMPLATE)
    args = parser.parse_args()
    now = datetime.now(NEW_YORK)
    opening, closing = session_at(now)
    print("Offline only. No live run or release decision.")
    print("New York", now.isoformat(timespec="seconds"), "regular session", opening.isoformat(), closing.isoformat())
    with args.csv_path.open(encoding="utf-8-sig", newline="") as f:
        for number, row in enumerate(csv.DictReader(f), 2):
            print(number, row.get("case") if row.get("case") in CASES else "?",
                  row.get("cache") if row.get("cache") in ("cold", "warm") else "?", timing_status(row))


if __name__ == "__main__":
    main()
