"""Local-only positions and general desk with synthetic option books."""
import argparse
import sys
from datetime import timedelta

import uvicorn
from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse

from option_desk.agents.desk import run_desk_llm
from option_desk.chain.screener import build_buckets, build_call_buckets
from option_desk.config import Settings, apply_run_overrides
from option_desk.schemas import CalendarGate, DeskRun, OptionRight, ScoutedEvent, TickerSnapshot
from option_desk.stream import stream_event
from option_desk.positions.evaluate import PositionInput, RuleSettings, evaluate_positions
from option_desk.positions.group_quotes import evaluate_groups
from option_desk.positions.groups import Group
from option_desk.positions.market import is_us_equity_rth
from option_desk.positions.replay import position_replays
from option_desk.replay import iter_replay, list_scenarios, scenario_ids
from option_desk.web.app import EvaluateBody, RunBody, _evaluation_payload, _validate_run
from scripts.phase3_preview import create_preview, offline
from tests.general_fixtures import synthetic_chain
from tests.phase2_general_vectors import AS_OF, RECEIVED_AT


def preview_book(ticker, day, dte):
    chain = synthetic_chain(ticker=ticker, as_of=day, dtes=(dte,))
    book = chain[day + timedelta(days=dte)]
    if ticker == "SPREAD":
        # Paired offline examples use identical mids. WIDE retains the wider fixture book.
        for quote in book:
            if quote.bid > 0 and quote.mid > .005:
                quote.bid, quote.ask = quote.mid - .005, quote.mid + .005
                quote.spread_pct = .01 / quote.mid
    return book


def wheel_preview(body):
    """Use the same frozen book and receipt time as the general preview and position marks."""
    lang = "en" if body.get("language") == "en" else "zh"
    tickers, delta, cash, mode, shares, basis = _validate_run(RunBody.model_validate(body), lang)
    if len(tickers) != 1:
        raise HTTPException(422, "One ticker per Wheel run.")
    ticker = tickers[0]
    call = mode == "call"
    settings = apply_run_overrides(
        Settings(_env_file=None), tickers=tickers, desk_mode=mode, language=lang, delta=delta,
        cash=cash, shares=shares if call else None, cost_basis=basis if call else None,
    )
    expiry = AS_OF + timedelta(days=7)
    book = preview_book(ticker, AS_OF, 7)
    right = OptionRight.CALL if call else OptionRight.PUT
    quotes = [q for q in book
              if q.right == right and q.bid > 0 and (q.strike > 100 if call else q.strike < 100)]
    buckets = build_call_buckets(quotes, shares, settings) if call else build_buckets(quotes, cash, settings)
    gate = CalendarGate(ticker=ticker, hard_skip=False, holding_start=AS_OF, holding_end=expiry)
    snapshot = TickerSnapshot(
        ticker=ticker, mode=mode, as_of=AS_OF, fetched_at=RECEIVED_AT, spot=100, calendar=gate,
        buckets=buckets, shares=shares if call else None, cost_basis=basis if call else None,
    )
    # Local fixture for the two-leg Wheel handoff. No synthetic news in the live app.
    news = []
    if ticker in ("SPREAD", "WIDE") and not call:
        news.append(ScoutedEvent(title="Offline spread-only example", mechanism="gap", action="spread_only"))
    result = run_desk_llm([snapshot], news, cash, settings, llm=None)
    run = DeskRun(
        mode=mode, as_of=AS_OF, fetched_at=RECEIVED_AT, cash=cash, snapshots=[snapshot],
        shares=snapshot.shares, cost_basis=snapshot.cost_basis, events=news, desk=result,
        language=lang, llm_label="offline",
    )
    events = (
        stream_event("screen_done", ticker=ticker, snapshot=snapshot.model_dump(mode="json")),
        stream_event("calendar_done", ticker=ticker, calendar=gate.model_dump(mode="json")),
        stream_event("desk_done", desk=result.model_dump(mode="json")),
        stream_event("run_finished", run=run.model_dump(mode="json")),
    )
    return StreamingResponse((e.to_sse() for e in events), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store"})


def register(app):
    @app.get("/api/positions/replays")
    def replay_positions():
        return {"scenarios": position_replays()}

    def language(request):
        return "en" if request.headers.get("X-Option-Desk-Lang") == "en" else "zh"

    @app.get("/api/demos")
    def demos(request: Request):
        return {"scenarios": list_scenarios(language(request))}

    @app.post("/api/demos/{scenario}")
    def demo(scenario: str, request: Request):
        if scenario not in scenario_ids():
            raise HTTPException(404)
        events = iter_replay(scenario, language(request))
        return StreamingResponse((event.to_sse() for event in events), media_type="text/event-stream")

    @app.post("/api/positions/evaluate")
    def pricing(body: EvaluateBody):
        if len({p.id for p in body.positions}) != len(body.positions):
            raise HTTPException(422, "Duplicate position ID")
        settings = Settings(_env_file=None)
        rules = RuleSettings(**body.settings.model_dump())
        groups, wheel = [], []
        for p in body.positions:
            if isinstance(p, Group):
                groups.append(p)
            else:
                wheel.append(PositionInput(**p.model_dump(exclude={"legs"})))

        def book(ticker, expiry, spot, day, settings):
            dte = (expiry - day).days
            return preview_book(ticker, day, dte) if 0 < dte <= 1100 else []

        def single(ticker, expiry, spot, day, settings, right):
            return [q for q in book(ticker, expiry, spot, day, settings) if q.right == right]

        kwargs = dict(rules=rules, now=RECEIVED_AT, settings=settings, spot_lookup=lambda _: 100)
        data = evaluate_groups(groups, book_lookup=book, **kwargs)
        data.extend(_evaluation_payload(v) for v in evaluate_positions(wheel, as_of=AS_OF, quote_lookup=single, **kwargs))
        by_id = {item["positionId"]: item for item in data}
        return dict(evaluations=[by_id[p.id] for p in body.positions], fetchedAt=RECEIVED_AT.isoformat(),
                    marketOpen=is_us_equity_rth(RECEIVED_AT))

    @app.post("/api/positions/roll-candidates")
    def no_real_rolls():
        return dict(candidates=[], current=None, fetchedAt=RECEIVED_AT.isoformat(), marketOpen=False)

    return ("put", "call", "positions", "replay", "replay/positions", "privacy", "about", *(f"replay/{s}" for s in scenario_ids()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5175)
    args = parser.parse_args()
    sys.addaudithook(offline)
    uvicorn.run(create_preview(phase=4, register=register, wheel=wheel_preview), host="127.0.0.1", port=args.port,
                proxy_headers=False, access_log=False)
