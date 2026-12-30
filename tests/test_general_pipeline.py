from collections import Counter
from datetime import date, datetime, timedelta, timezone
from threading import Barrier, Event, Lock, current_thread

import pytest

from option_desk.agents.structured import ModelCall
from option_desk.config import Settings
from option_desk.events import scout, search
from option_desk.general import pipeline, news
from option_desk.pipeline import iter_desk
from option_desk.schemas import (
    CalendarGate, ContractQuote, DeskMode, DeskRun, IvContext, IvRegime, LegSide,
    MarketRegime, OptionLeg, OptionRight, ScoutedEvent, StrategyKind, TickerSnapshot,
    TradeView, Variant,
)
from option_desk.strategy.engine import build_candidate

AS_OF = date(2026, 10, 22)
EXPIRY = AS_OF + timedelta(days=60)
VIEW = TradeView(direction="bullish", risk_budget=1000, cash=5000)


def _settings(lang="en"):
    return Settings(desk_mode="general", trade_view=VIEW, output_language=lang)


def _snapshot():
    quote = ContractQuote(
        ticker="AMD", contract_id="AMD-C-100", expiry=EXPIRY, dte=60, strike=100,
        bid=1.9, ask=2.1, mid=2, iv=.20, delta=.51, spread_pct=.10, right=OptionRight.CALL,
    )
    candidate = build_candidate(
        ticker="AMD", kind=StrategyKind.LONG_CALL, variant=Variant.STANDARD,
        legs=[OptionLeg(side=LegSide.LONG, right=OptionRight.CALL, quote=quote)],
        contracts=1, spot=100, capital_required=210,
    )
    candidate.risk_required = 210
    return TickerSnapshot(
        mode=DeskMode.GENERAL, ticker="AMD", spot=100, as_of=AS_OF,
        fetched_at=datetime(2026, 10, 22, tzinfo=timezone.utc),
        candidates=[candidate], iv_context=IvContext(regime=IvRegime.LOW),
        calendar=CalendarGate(ticker="AMD", holding_start=AS_OF, holding_end=EXPIRY,
                              hard_skip=False, fomc_dates=[AS_OF + timedelta(days=28)]),
    )


@pytest.fixture
def offline(monkeypatch):
    snap = _snapshot()
    monkeypatch.setattr(pipeline, "make_llm", lambda *_: None)
    monkeypatch.setattr(pipeline, "fetch_market_regime", lambda *_: MarketRegime())
    monkeypatch.setattr(pipeline, "screen_general", lambda *_: snap)
    monkeypatch.setattr(pipeline, "search_web", lambda query, *_a, **_kw: [
        search.SearchHit(query=query, title="Example", url="https://example.test", snippet="Catalyst"),
    ])
    monkeypatch.setattr(pipeline, "classify_scout_hits", lambda *_: ([], [], ModelCall(method="cached")))
    return snap


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_directional_timeline_and_result(offline, monkeypatch, lang):
    source = _settings(lang)
    news = ScoutedEvent(title="Known event", tickers=["AMD"], action="ignore", mechanism="noise")
    screen_args = []
    monkeypatch.setattr(pipeline, "screen_general", lambda *args: screen_args.append(args) or offline)
    classify_args = []
    monkeypatch.setattr(pipeline, "classify_scout_hits", lambda *args: classify_args.append(args) or ([news], [], ModelCall(method="cached")))
    timeline = list(iter_desk(["AMD"], AS_OF, source))
    by_type = {e.type: e for e in timeline}
    queries = [e.data["query"] for e in timeline if e.type == "scout_hits"]
    assert [e.type for e in timeline] == [
        "run_started", "regime_started", "regime_done", "screen_started", "screen_done",
        "calendar_started", "calendar_done", "scout_search_started", *["scout_hits"] * len(queries),
        "scout_llm_started", "scout_done", "desk_started", "desk_done", "run_finished",
    ]
    assert queries and all(str(AS_OF) in q and str(EXPIRY) in q for q in queries)
    assert by_type["run_started"].data["view"] == VIEW.model_dump(mode="json")
    assert by_type["run_started"].data["mode"] == "general"
    assert [args[:5] for args in screen_args] == [("AMD", AS_OF, source, VIEW, 1)]
    (names, as_of, scout_settings, llm, hits), = classify_args
    assert (names, as_of, llm) == ({"AMD": [EXPIRY]}, AS_OF, None)
    assert (scout_settings.min_dte, scout_settings.max_dte) == (21, 60)
    assert (source.min_dte, source.max_dte) == (3, 9)
    assert [h.query for h in hits] == queries
    assert by_type["calendar_done"].data["calendar"] == by_type["screen_done"].data["snapshot"]["calendar"]
    assert ("每个候选" if lang == "zh" else "each candidate") in by_type["calendar_done"].message
    desk = by_type["desk_done"].data
    assert desk["proposal"] and desk["call"]["method"] == "heuristic"
    assert [row["field"] for row in desk["changes"]] == ["action", "candidate_id"]
    run = DeskRun.model_validate(timeline[-1].data["run"])
    assert run.mode is DeskMode.GENERAL and run.view == VIEW and run.cash == VIEW.cash
    assert run.shares is None and run.cost_basis is None
    assert run.events == [news] and run.desk.decisions[0].candidate_id == offline.candidates[0].candidate_id


def test_empty_and_failed_screens_do_not_call_scout_or_model(offline, monkeypatch):
    def screen(ticker, *_):
        if ticker == "BAD":
            raise RuntimeError("secret diagnostic")
        return offline.model_copy(update={"candidates": []})

    monkeypatch.setattr(pipeline, "screen_general", screen)
    monkeypatch.setattr(pipeline, "make_llm", lambda *_: object())
    monkeypatch.setattr(pipeline, "search_web", lambda *_a, **_k: pytest.fail("unexpected search"))
    seen = list(iter_desk(["BAD", "AMD"], AS_OF, _settings("zh")))
    assert "scout_search_started" not in [e.type for e in seen]
    assert seen[-1].type == "run_finished"
    assert all("secret diagnostic" not in e.to_sse() for e in seen)
    err = next(e for e in seen if e.type == "screen_error")
    run = seen[-1].data["run"]
    assert err.ticker == "BAD" and "未能筛选" in err.message and err.message in run["warnings"]
    assert run["desk"]["decisions"][0]["action"] == "SKIP" and not run["desk"]["used_llm"]


@pytest.mark.parametrize("lang,reason", [("en", "market data"), ("zh", "行情")])
def test_all_failed_screens_finish_with_one_safe_skip_each(offline, monkeypatch, lang, reason):
    def fail(*_):
        raise RuntimeError("provider-secret-123")

    monkeypatch.setattr(pipeline, "screen_general", fail)
    monkeypatch.setattr(pipeline, "make_llm", lambda *_: object())
    monkeypatch.setattr(pipeline, "search_web", lambda *_a, **_kw: pytest.fail("unexpected search"))
    stream = list(iter_desk(["BAD", "MISS"], AS_OF, _settings(lang)))
    assert [e.ticker for e in stream if e.type == "screen_error"] == ["BAD", "MISS"]
    assert all("provider-secret-123" not in e.to_sse() for e in stream)
    desk = next(e.data for e in stream if e.type == "desk_done")
    run = stream[-1].data["run"]
    assert stream[-1].type == "run_finished" and run["snapshots"] == []
    assert stream[-1].data["failure_code"] == "market_data_unavailable"
    assert run["desk"] == desk["desk"] and not run["desk"]["used_llm"]
    assert desk["proposal"]["decisions"] == [] and desk["call"]["method"] == "heuristic"
    assert [(d["ticker"], d["action"]) for d in run["desk"]["decisions"]] == [("BAD", "SKIP"), ("MISS", "SKIP")]
    for d in run["desk"]["decisions"]:
        assert d["candidate_id"] is None and d["payoff"] is None
        assert reason in d["why"] and d["why"] in run["warnings"]


def test_missing_data_overrules_model_open_without_overwriting_valid_decision(offline, monkeypatch):
    from option_desk.general import desk

    def screen(ticker, *_):
        if ticker == "BAD":
            raise RuntimeError("provider-secret-123")
        return offline

    def propose(_llm, schema, *_a, **_kw):
        return schema.model_validate({"decisions": [
            {"ticker": "BAD", "action": "OPEN", "candidate_id": "invented", "why": "model proposed it"},
            {"ticker": "AMD", "action": "OPEN", "candidate_id": offline.candidates[0].candidate_id, "why": "valid"},
        ]}), ModelCall(method="json_mode")

    monkeypatch.setattr(pipeline, "screen_general", screen)
    monkeypatch.setattr(pipeline, "make_llm", lambda *_: object())
    monkeypatch.setattr(desk, "invoke_structured_traced", propose)
    stream = list(iter_desk(["BAD", "AMD"], AS_OF, _settings()))
    assert all("provider-secret-123" not in e.to_sse() for e in stream)
    err, = [e for e in stream if e.type == "screen_error"]
    result = next(e.data for e in stream if e.type == "desk_done")
    run = stream[-1].data["run"]
    assert [s["ticker"] for s in run["snapshots"]] == ["AMD"]
    assert result["desk"] == run["desk"] and run["desk"]["used_llm"]
    decisions = run["desk"]["decisions"]
    assert sorted((d["ticker"], d["action"]) for d in decisions) == [("AMD", "OPEN"), ("BAD", "SKIP")]
    valid = next(d for d in decisions if d["ticker"] == "AMD")
    assert valid["candidate_id"] == offline.candidates[0].candidate_id and valid["payoff"] is not None
    skip = next(d for d in decisions if d["ticker"] == "BAD")
    assert skip["why"] == err.message and skip["candidate_id"] is None and skip["payoff"] is None
    assert any(c["ticker"] == "BAD" and c["field"] == "action" and c["before"] == "OPEN" and c["after"] == "SKIP"
               for c in result["changes"])


def test_missing_view_and_fatal_error_are_localized(monkeypatch):
    def fail(*_):
        raise RuntimeError("secret provider response")

    monkeypatch.setattr(pipeline, "make_llm", fail)
    err, = iter_desk(["AMD"], AS_OF, _settings("zh").model_copy(update={"trade_view": None}))
    assert err.type == "run_error" and err.message == "缺少观点"
    err, = iter_desk(["AMD"], AS_OF, _settings("zh"))
    assert err.type == "run_error" and "分析中断" in err.message and "secret" not in err.to_sse()


def test_searches_overlap_but_scout_and_classifier_keep_exact_order(offline, monkeypatch):
    queries = list(pipeline._general_queries(["AMD"], AS_OF, EXPIRY))
    assert len(queries) > 3
    first_wave = Barrier(3, timeout=4)
    finished = [Event() for _ in range(3)]
    lock = Lock()
    active = peak = 0
    completed, classified = [], []

    def results(q):
        if q == queries[1]:  # Still emit this query's cumulative SSE on an empty result.
            return []
        return [search.SearchHit(title=f"title{i}", url=f"url{i}", snippet=f"s{i}", query=q) for i in (1, 2)]

    def lookup(q, key, *, limit):
        nonlocal active, peak
        assert (key, limit) == ("test-key", 4)
        i = queries.index(q)
        with lock:
            active += 1
            peak = max(active, peak)
        if i < 3:
            first_wave.wait()
            if i < 2:
                assert finished[i + 1].wait(4)
        with lock:
            completed.append(q)
            active -= 1
        if i < 3:
            finished[i].set()
        return results(q)

    monkeypatch.setattr(pipeline, "search_web", lookup)
    monkeypatch.setattr(pipeline, "classify_scout_hits", lambda *a: classified.extend(a[-1]) or ([], [], None))
    settings = _settings().model_copy(update={"tavily_api_key": "test-key"})
    stream = list(iter_desk(["AMD"], AS_OF, settings))
    assert peak == 3 and Counter(completed) == Counter(queries)
    assert [q for q in completed if q in queries[:3]] == queries[:3][::-1]
    updates = [e.data for e in stream if e.type == "scout_hits"]
    assert [u["query"] for u in updates] == queries
    expected = []
    for q, update in zip(queries, updates, strict=True):
        expected.extend(results(q))
        assert update["hits"] == [hit.as_dict() for hit in expected]
    assert classified == expected and stream[-1].type == "run_finished"


@pytest.mark.parametrize("fail", [False, True], ids=["disconnect", "search-error"])
def test_search_stops_submitting_and_joins_workers(offline, monkeypatch, fail):
    started, consumed = [], []
    lock, gate = Lock(), Barrier(3, timeout=4)

    def queries(*_):
        for i in range(20):
            consumed.append(i)
            yield str(i)

    def lookup(q, *_a, **_kw):
        with lock:
            started.append(current_thread())
        gate.wait()
        if fail and q == "0":
            raise RuntimeError("secret provider diagnostic")
        return []

    monkeypatch.setattr(pipeline, "_general_queries", queries)
    monkeypatch.setattr(pipeline, "search_web", lookup)
    stream = iter_desk(["AMD"], AS_OF, _settings("zh"))
    try:
        event = next(e for e in stream if e.type in {"scout_hits", "run_error"})
        if fail:
            assert event.type == "run_error" and "分析中断" in event.message and "secret" not in event.message
        else:
            assert event.type == "scout_hits" and event.data["query"] == "0"
    finally:
        stream.close()
    assert consumed == [0, 1, 2] and len(started) == 3
    assert not any(worker.is_alive() for worker in started)


def test_real_scout_uses_distinct_searches_and_classification_cache(offline, monkeypatch, tmp_path):
    # Exercise both real cache layers without network or a model provider.
    monkeypatch.setenv("OPTION_DESK_SCOUT_CACHE", str(tmp_path / "scout.sqlite3"))
    queries, prompts = [], []

    def live(query, *_):
        queries.append(query)
        return [search.SearchHit(title="Release", snippet="Scheduled", url="https://example.test", query=query)]

    def invoke(_llm, _schema, messages, **_kwargs):
        prompts.append(messages[-1].content)
        return _schema(events=[]), ModelCall(method="json_mode")

    monkeypatch.setattr(search, "_search_live", live)
    monkeypatch.setattr(scout, "invoke_structured_traced", invoke)
    monkeypatch.setattr(pipeline, "search_web", search.search_web)
    monkeypatch.setattr(pipeline, "classify_scout_hits", news.classify_scout_hits)
    monkeypatch.setattr(pipeline, "make_llm", lambda *_: object())
    old = scout.scout_queries(["AMD"], AS_OF)
    wheel_hits = [h for query in old for h in search.search_web(query, None, limit=4)]
    scout.classify_scout_hits(["AMD"], AS_OF, Settings(), object(), wheel_hits)
    for lang, method in (("en", "json_mode"), ("zh", "cached")):
        stream = iter_desk(["AMD"], AS_OF, _settings(lang))
        try:
            done = next(e for e in stream if e.type == "scout_done")
            assert done.data["call"]["method"] == method
        finally:
            stream.close()
    assert len(queries) == len(set(queries)) == 2 * len(old)
    assert len(prompts) == 2 and "3-9 calendar days" in prompts[0] and "bullish" in prompts[1] and str(EXPIRY) in prompts[1]


@pytest.mark.parametrize("start", ["2026-12-02T00:15:00+00:00", "2026-12-01T20:59:59+00:00"])
def test_new_york_day_and_one_cutoff_across_tickers(start, offline, monkeypatch):
    clock = datetime.fromisoformat(start)
    seen = []
    monkeypatch.setattr(pipeline, "_utc_now", lambda: clock)

    def fail(symbol, day, settings, view, count, now):
        seen.append((day, now))
        raise ValueError()

    monkeypatch.setattr(pipeline, "screen_general", fail)
    stream = iter_desk(["ABC", "DEF"], settings=_settings())
    assert next(stream).data["as_of"] == "2026-12-01"
    monkeypatch.setattr(pipeline, "_utc_now", lambda: clock + timedelta(days=1))
    list(stream)
    assert seen == [(date(2026, 12, 1), clock)] * 2


def test_revalidate_before_io_and_order(offline, monkeypatch):
    def forbidden(*args, **kw):
        pytest.fail("unexpected model or search")

    monkeypatch.setattr(pipeline, "make_llm", forbidden)
    bad = _settings().model_copy(update={"trade_view": VIEW.model_copy(update={"cash": True})})
    event, = iter_desk(["AMD"], AS_OF, bad)
    assert event.type == "run_error"
    monkeypatch.setattr(pipeline, "make_llm", lambda *_: object())
    monkeypatch.setattr(pipeline, "search_web", forbidden)
    offline.candidates[0].blocked_reasons = ["calendar block"]

    def screen(ticker, day, settings, view, count, now):
        assert count == 2
        if ticker == "BAD":
            raise ValueError("unavailable")
        return offline

    monkeypatch.setattr(pipeline, "screen_general", screen)
    events = list(iter_desk([" bad ", "AMD", "Bad"], AS_OF, _settings()))
    result = events[-1].data
    assert result["failure_code"] is None
    assert [d["ticker"] for d in result["run"]["desk"]["decisions"]] == ["BAD", "AMD"]
    assert events[-2].data["desk"] == result["run"]["desk"]
    assert "calendar block" in result["run"]["desk"]["decisions"][1]["why"]


@pytest.mark.parametrize("lang,label", [("zh", "新闻搜索覆盖不完整"), ("en", "Partial news coverage")])
def test_partial_search_disclosed_to_sse_and_saved_run(offline, monkeypatch, lang, label):
    queries = list(pipeline._general_queries(["AMD"], AS_OF, EXPIRY))

    def lookup(query, *_a, **_kw):
        if query == queries[1]:
            return []
        return [search.SearchHit(query=query, title="Headline", url="https://example.org", snippet="News")]

    monkeypatch.setattr(pipeline, "search_web", lookup)
    stream = list(iter_desk(["AMD"], AS_OF, _settings(lang)))
    step = next(e.data for e in stream if e.type == "scout_done")
    note, = (w for w in step["warnings"] if label in w)
    assert "4/5" in note
    assert note in stream[-1].data["run"]["warnings"]
    assert len([e for e in stream if e.type == "scout_hits"]) == 5

    run = DeskRun.model_validate(stream[-1].data["run"])
    decision, = run.desk.decisions
    assert decision.action == "SKIP" and "4/5" in decision.why
    assert not decision.candidate_id and not decision.payoff
    from option_desk.finch.general_render import render_general_run
    assert "4/5" in render_general_run(run) and "OPEN" not in render_general_run(run)


@pytest.mark.parametrize("failure", ["empty", "failed", "no_model", "no_trace", "one_missing"])
def test_incomplete_scout_never_proposes_open_or_spends_a_desk_call(offline, monkeypatch, failure):
    from option_desk.finch.general_render import render_general_run

    monkeypatch.setattr(pipeline, "make_llm", lambda *_: None if failure == "no_model" else object())
    if failure == "empty":
        monkeypatch.setattr(pipeline, "search_web", lambda *_a, **_k: [])
    if failure == "one_missing":
        orig = pipeline.search_web
        first = next(pipeline._general_queries(["AMD"], AS_OF, EXPIRY))
        monkeypatch.setattr(pipeline, "search_web", lambda q,*a,**k: [] if q == first else orig(q,*a,**k))
    method = {"no_model":"heuristic", "failed":"failed"}.get(failure, "json_mode")
    call = None if failure == "no_trace" else ModelCall(method=method)
    monkeypatch.setattr(pipeline, "classify_scout_hits", lambda *_: ([], [], call))
    monkeypatch.setattr(pipeline, "trace_general_desk", lambda *_a, **_k: pytest.fail("unsafe desk call"))
    stream = list(iter_desk(["AMD"], AS_OF, _settings()))
    run = DeskRun.model_validate(stream[-1].data["run"])
    decision, = run.desk.decisions
    step = next(e.data for e in stream if e.type == "desk_done")
    assert step["desk"] == stream[-1].data["run"]["desk"]
    assert not step["proposal"]["decisions"] and not step["call"]
    assert run.warnings and not run.desk.used_llm
    assert decision.action == "SKIP" and decision.why and decision.candidate_id is None
    assert not decision.payoff and "OPEN" not in render_general_run(run)
