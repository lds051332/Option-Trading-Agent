"""Live general desk. Emits the Wheel timeline contract, not Wheel decisions."""

from collections import deque
from collections.abc import Generator, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from itertools import islice

from option_desk.agents.llm import make_llm
from option_desk.agents.structured import ModelCall
from option_desk.calendar.sessions import NEW_YORK
from option_desk.chain.market import fetch_market_regime
from option_desk.config import Settings
from option_desk.events.scout import scout_queries
from option_desk.general.news import classify_scout_hits
from option_desk.events.search import SearchHit, search_general_web as search_web
from option_desk.general.desk import eligible_expiries, trace_general_desk
from option_desk.general.validation import GeneralInputError, validate_view
from option_desk.general.screen import screen_general
from option_desk.i18n import market_label, t
from option_desk.rewrite import decision_changes
from option_desk.schemas import DeskAction, DeskMode, DeskOutput, DeskRun, TickerDecision, TickerSnapshot
from option_desk.stream import StreamEvent, stream_event

_SEARCH_WORKERS = 3


def _general_queries(tickers: list[str], as_of: date, through: date) -> Iterator[str]:
    # Keep the five Wheel topics while applying the capped general news horizon.
    window = f"from {as_of.isoformat()} through {through.isoformat()}"
    for query in scout_queries(tickers, as_of):
        if "this week" in query:
            yield query.replace("this week", window)
        else:
            yield f"{query} {window}"


def _scout_hits(
    queries: Iterator[str], api_key: str | None, lang: str,
) -> Generator[StreamEvent, None, tuple[list[SearchHit], int, int]]:
    """Overlap I/O only. Emit cumulative hits in the order used for the classifier's cache key."""
    hits: list[SearchHit] = []
    covered = total = 0
    pool = ThreadPoolExecutor(max_workers=_SEARCH_WORKERS, thread_name_prefix="general-scout")
    try:
        # Lazy submission keeps even queued or completed-but-unreported work bounded.
        jobs = ((q, pool.submit(search_web, q, api_key, limit=4)) for q in queries)
        pending = deque(islice(jobs, _SEARCH_WORKERS))
        while pending:
            query, future = pending.popleft()
            batch = future.result()
            total += 1
            covered += bool(batch)
            hits.extend(batch)
            yield stream_event(
                "scout_hits", message=t(lang, "pipe_scout_hits", n=len(hits)),
                query=query, hits=[h.as_dict() for h in hits],
            )
            pending.extend(islice(jobs, 1))
    finally:
        # On disconnect or exception, cancel unstarted work and join ongoing calls.
        pool.shutdown(wait=True, cancel_futures=True)
    return hits, covered, total


def _public_call(call: ModelCall | None, lang: str) -> dict | None:
    if call is None:
        return None
    data = call.model_dump(mode="json")
    if call.error:
        data["error"] = t(lang, "pipe_general_model_issue")
    return data


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iter_general_desk(tickers: list[str], as_of: date | None, settings: Settings) -> Iterator[StreamEvent]:
    started = _utc_now()
    today = started.astimezone(NEW_YORK).date()
    as_of = as_of or today
    if as_of != today:
        # Fixed date replays must not include later closes.
        started = datetime.combine(as_of, datetime.min.time(), NEW_YORK).astimezone(timezone.utc)
    lang = settings.output_language
    view = settings.trade_view
    if view is None:
        yield stream_event("run_error", message=t(lang, "pipe_general_view_required"))
        return

    try:
        tickers, view = validate_view(tickers, view)
    except GeneralInputError as exc:
        yield stream_event("run_error", message=t(lang, "web_general_invalid"), errors=exc.errors)
        return
    settings = settings.model_copy(update={"trade_view": view})
    endpoint = settings.llm_endpoint()
    llm = make_llm(settings, endpoint)
    llm_label = endpoint.label() if llm else f"heuristic (no key; provider={endpoint.provider})"
    yield stream_event(
        "run_started", message=t(lang, "pipe_run_started", tickers=", ".join(tickers)),
        tickers=tickers, as_of=as_of.isoformat(), llm_label=llm_label, language=lang,
        mode=DeskMode.GENERAL.value, cash=view.cash, view=view.model_dump(mode="json"),
    )

    warnings: list[str] = []
    yield stream_event("regime_started", message=t(lang, "pipe_regime_started"))
    try:
        market = fetch_market_regime(lang)
    except Exception:
        market = None
    if market is None:
        warnings.append(t(lang, "pipe_regime_none"))
        yield stream_event("regime_done", message=warnings[-1])
    else:
        yield stream_event(
            "regime_done", message=t(lang, "pipe_regime_done", label=market_label(market.label, lang), why=market.why),
            market=market.model_dump(mode="json"),
        )

    snapshots: list[TickerSnapshot] = []
    missing_data: dict[str, TickerDecision] = {}
    for ticker in tickers:
        yield stream_event("screen_started", ticker=ticker, message=t(lang, "pipe_general_screen", ticker=ticker))
        try:
            snap = screen_general(ticker, as_of, settings, view, len(tickers), started)
        except Exception:
            msg = t(lang, "pipe_general_screen_failed", ticker=ticker)
            warnings.append(msg)
            missing_data[ticker] = TickerDecision(ticker=ticker, action=DeskAction.SKIP, why=msg)
            yield stream_event("screen_error", ticker=ticker, message=msg, code="market_data_unavailable")
            continue
        snapshots.append(snap)
        yield stream_event(
            "screen_done", ticker=ticker, snapshot=snap.model_dump(mode="json"),
            message=t(lang, "pipe_general_screen_done", ticker=ticker, spot=f"{snap.spot:.2f}", n=len(snap.candidates)),
        )
        # S7 already evaluated each candidate's expiry, including LEAPS. Do not
        # overwrite its calendar with Wheel's ticker-wide hard-skip gate.
        yield stream_event("calendar_started", ticker=ticker, message=t(lang, "pipe_calendar_started", ticker=ticker))
        yield stream_event(
            "calendar_done", ticker=ticker, calendar=snap.calendar.model_dump(mode="json"),
            message=t(lang, "pipe_general_calendar_done", ticker=ticker),
        )

    events = []
    windows = {}
    for snap in snapshots:
        expiries = eligible_expiries(snap, view, len(tickers))
        if expiries:
            windows[snap.ticker] = expiries
    news_block = None
    names = list(windows)
    if names:
        yield stream_event("scout_search_started", message=t(lang, "pipe_scout_search"))
        scout_settings = settings.model_copy(update={"min_dte": 21, "max_dte": 60})
        latest = max(max(ends) for ends in windows.values())
        through = min(latest, as_of + timedelta(days=60))
        if latest > through:
            warnings.append(f"新闻前瞻仅截至 {through}，之后的持有期未覆盖。" if lang == "zh" else
                            f"News coverage ends {through}, before the last expiry.")
        queries = _general_queries(names, as_of, through)
        hits, covered, total = yield from _scout_hits(queries, scout_settings.tavily_api_key, lang)
        yield stream_event("scout_llm_started", message=t(lang, "pipe_scout_llm"))
        events, scout_warnings, call = classify_scout_hits(windows, as_of, scout_settings, llm, hits)
        if call and call.method == "heuristic":
            news_block = t(lang, "pipe_general_no_classifier")
        elif hits and (not call or call.method not in {"json_mode", "json_schema", "function_calling", "cached"}):
            news_block = t(lang, "pipe_general_scout_failed")
            scout_warnings = [news_block]  # Keep provider diagnostics private.
        if covered != total or not total:
            news_block = t(lang, "pipe_general_partial_search", n=covered, total=total)
        if news_block and news_block not in scout_warnings:
            scout_warnings = [*scout_warnings, news_block]
        warnings.extend(scout_warnings)
        yield stream_event(
            "scout_done", message=t(lang, "pipe_scout_done", n=len(events)) if events else t(lang, "pipe_scout_done_empty"),
            events=[event.model_dump(mode="json") for event in events], warnings=scout_warnings,
            call=_public_call(call, lang),
        )

    yield stream_event("desk_started", message=t(lang, "pipe_general_desk_started" if names else "pipe_general_empty"))
    if news_block:
        # The same news batch covers every eligible ticker. Neither a model
        # proposal nor the rule fallback can authorize an open without it.
        proposal, desk_call = DeskOutput(decisions=[]), None
        desk = DeskOutput(decisions=[
            TickerDecision(ticker=s.ticker, action=DeskAction.SKIP,
                           why=news_block if s.ticker in windows else t(lang, "pipe_general_empty"))
            for s in snapshots
        ], portfolio_note=news_block)
    else:
        traced = trace_general_desk(snapshots, events, view, settings, llm if names else None, market,
                                    n_tickers=len(tickers))
        desk, proposal, desk_call = traced.output, traced.proposal, traced.call
    decisions = {d.ticker: d for d in desk.decisions}
    decisions.update(missing_data)
    desk = desk.model_copy(update={"decisions": [decisions[t] for t in tickers]})
    yield stream_event(
        "desk_done", message=t(lang, "pipe_desk_done"), desk=desk.model_dump(mode="json"),
        proposal=proposal.model_dump(mode="json"), call=_public_call(desk_call, lang),
        changes=decision_changes(proposal, desk, fields=("action", "candidate_id")),
    )
    run = DeskRun(
        as_of=as_of, fetched_at=started,
        cash=view.cash, snapshots=snapshots, events=events, desk=desk, warnings=warnings,
        llm_label=llm_label, language=lang, mode=DeskMode.GENERAL, view=view, shares=None, cost_basis=None,
        market=market,
    )
    yield stream_event("run_finished", message=t(lang, "pipe_run_finished"), run=run.model_dump(mode="json"),
                       failure_code="market_data_unavailable" if not snapshots else None)
