"""Exercise DDGS routing with no network, including primary failures and day cache."""
import ddgs
import pytest

from option_desk.events import search
from option_desk.general import pipeline


@pytest.mark.parametrize("success_at", [0, 1, 2, None])
def test_general_queries_keep_scope_and_fall_back(monkeypatch, tmp_path, success_at):
    monkeypatch.setenv("OPTION_DESK_SCOUT_CACHE", str(tmp_path / "g1.sqlite"))
    calls = []

    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def lookup(self, stage, query, max_results):
            calls.append(stage)
            assert query == "same query" and max_results == 4
            if stage == success_at:
                return [dict(title="Report", url="https://example.org/source", body="detail")]
            if stage == 0:
                return [dict(title="missing link", href="")]
            raise TimeoutError

        def text(self, query, *, max_results, backend="auto"):
            return self.lookup(0 if backend == "brave,yahoo" else 2, query, max_results)

        def news(self, query, *, max_results):
            return self.lookup(1, query, max_results)

    monkeypatch.setattr(ddgs, "DDGS", Client)
    for _ in range(2):
        hits = pipeline.search_web("same query", None, limit=4)
        if success_at is None:
            assert hits == []
        else:
            assert hits == [search.SearchHit("Report", "https://example.org/source", "detail", "same query")]
    assert calls == ([0, 1, 2] * 2 if success_at is None else list(range(success_at + 1)))
    # A general search must never fill Wheel's cache, even with an identical query.
    search.search_web("same query", None, limit=4)
    assert calls[-1] == 2
    assert len(calls) == (7 if success_at is None else success_at + 2)
