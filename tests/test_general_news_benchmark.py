"""No external providers needed to verify the measurement process."""
import os
from pathlib import Path

import pytest

from scripts import general_news_benchmark as bench
from option_desk.events import cache, search


def test_benchmark_isolates_caches_and_counts_refills(monkeypatch, tmp_path):
    original = str(tmp_path / "regular.sqlite")
    monkeypatch.setenv("OPTION_DESK_SCOUT_CACHE", original)
    attempts = []

    def lookup(q, key, limit, *, general):
        assert general and key is None and limit == 4
        assert os.environ["OPTION_DESK_SCOUT_CACHE"] != original
        attempts.append(q)
        if "FOMC" in q and attempts.count(q) == 1:
            return []
        return [search.SearchHit("SNDK earnings DOJ chip restrictions Azure CPI", "https://example.org/news", "", q)]

    monkeypatch.setattr(search, "_search_live", lookup)
    first = bench.measure("SNDK")
    second = bench.measure("SNDK")
    assert [r["live_queries"] for r in first + second] == [5, 1, 5, 0]
    assert [r["complete"] for r in first + second] == [False, True, True, True]
    assert len(attempts) == 11 and os.environ["OPTION_DESK_SCOUT_CACHE"] == original
    assert not Path(original).exists() and "example.org" not in str(first)
    summary = bench.summarize(first + second)
    assert summary["complete"] == 1 and summary["cold_topics"] == 9
    assert summary["pure_cache"] == 1 and summary["p95_ms"] == max(first[0]["ms"], second[0]["ms"])


def test_benchmark_aborts_on_us_date_change(monkeypatch):
    from datetime import date

    days = iter([date(2026, 12, 30), date(2026, 12, 31)])
    monkeypatch.setattr(cache, "market_day", lambda: next(days))
    with pytest.raises(RuntimeError, match="US date"):
        bench.measure("AMD")
