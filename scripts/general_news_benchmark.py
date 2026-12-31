"""Repeat General's five searches with free providers only. No quote or model calls.

Run as a standalone process with python -m scripts.general_news_benchmark --live.
Writes one JSON line per measurement, without article text, URLs or credentials.
"""
import argparse
import json
import os
from datetime import datetime, timedelta
from math import ceil
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from unittest.mock import patch

from option_desk.calendar.sessions import NEW_YORK
from option_desk.events import cache, search
from option_desk.general import pipeline

SYMBOLS = "SNDK NVDA TSLA PLTR AAPL AMD SPY".split()


def measure(ticker: str, days: int = 37) -> list[dict]:
    day = cache.market_day()
    queries = list(pipeline._general_queries([ticker], day, day + timedelta(days=days)))
    rows = []
    # Each pair owns its own file, even for the market-wide query.
    with TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "scout.sqlite")
        with patch.dict(os.environ, OPTION_DESK_SCOUT_CACHE=db):
            try:
                for phase in ("cold", "warm"):
                    if cache.market_day() != day:
                        raise RuntimeError("US date changed during measurement")
                    at = datetime.now(NEW_YORK).isoformat()
                    with patch.object(search, "_search_live", wraps=search._search_live) as live:
                        start = perf_counter()
                        events = list(pipeline._scout_hits(iter(queries), None, "en"))
                        elapsed = round((perf_counter() - start) * 1000, 2)
                    if len(events) != 5 or [e.data["query"] for e in events] != queries:
                        raise RuntimeError("Missing or reordered search events")
                    if cache.market_day() != day:
                        raise RuntimeError("US date changed during measurement")
                    hits = events[-1].data["hits"]
                    counts = [sum(h["query"] == q for h in hits) for q in queries]
                    rows.append(dict(ticker=ticker, phase=phase, at=at, ms=elapsed, counts=counts,
                                     live_queries=live.call_count, complete=all(counts)))
            finally:
                # The search pool is joined. Close only this temporary handle on Windows.
                with cache._lock:
                    conn = cache._conns.pop(db, None)
                    if conn is not None:
                        conn.close()
    return rows


def summarize(rows: list[dict]) -> dict:
    cold = [r for r in rows if r["phase"] == "cold"]
    warm = [r for r in rows if r["phase"] == "warm" and r["live_queries"] == 0]
    elapsed = sorted(r["ms"] for r in cold)
    return dict(cold=len(cold), complete=sum(r["complete"] for r in cold),
                cold_topics=sum(bool(n) for r in cold for n in r["counts"]), topics_total=len(cold) * 5,
                mean_ms=round(mean(elapsed), 2), p95_ms=elapsed[ceil(.95 * len(cold)) - 1],
                pure_cache=len(warm), pure_cache_max_ms=max((r["ms"] for r in warm), default=None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True, help="contact free public search providers")
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--days", type=int, default=37)
    parser.add_argument("symbols", nargs="*", default=SYMBOLS)
    args = parser.parse_args()
    if not 1 <= args.days <= 60 or args.rounds < 1:
        parser.error("expected 1–60 days and at least one round")
    rows = []
    for number in range(1, args.rounds + 1):
        for ticker in args.symbols:
            if rows:
                sleep(2)
            for row in measure(ticker.upper(), args.days):
                rows.append(row)
                print(json.dumps(dict(round=number, **row)), flush=True)
    print(json.dumps(summarize(rows)))


if __name__ == "__main__":
    main()
