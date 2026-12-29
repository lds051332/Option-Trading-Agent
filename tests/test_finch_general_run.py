from datetime import timedelta

import pytest

from option_desk.config import Settings
from option_desk.finch.general_render import render_general_run
from option_desk.general.desk import trace_general_desk
from option_desk.general.earnings import calendar_evidence
from option_desk.general.profiles import PROFILES, TWO_SIDED
from option_desk.general.screen import assemble_general_snapshot
from option_desk.schemas import DailyCloseCoverage, DeskRun, TradeView
from option_desk.stream import stream_event
from tests.general_fixtures import synthetic_chain
from tests.phase2_general_vectors import AS_OF, CLOSES, EXPIRY, RECEIVED_AT, ROWS, fixed_quote
from tests.test_finch_app import make_desk
from tests.test_finch_general_tasks import invoke


def snapshot(ticker, view, settings, regime, count=1, event=False):
    if view.direction in ("neutral", "volatile"):
        rows = ROWS[:9] if view.requested_kind != "IRON_BUTTERFLY" else [ROWS[i] for i in (9, 3, 4, 10)]
        chains = {EXPIRY: [fixed_quote(row, ticker=ticker, contract_id=f"{ticker}-{row.right}-{row.strike}")
                           for row in rows]}
    else:
        chains = synthetic_chain(ticker=ticker, dtes=(35, 49, 400))
    gate = calendar_evidence(ticker, AS_OF, [AS_OF + timedelta(days=20)] if event else [], [], {})
    snap = assemble_general_snapshot(ticker=ticker, spot=100, as_of=AS_OF, view=view, quotes_by_expiry=chains,
                                     calendar=gate, settings=settings, n_tickers=count, closes=CLOSES[regime])
    snap.daily_close_coverage = DailyCloseCoverage(expected_session=AS_OF, last_session=AS_OF - timedelta(days=1))
    return snap


def fixture_run(view, lang, regime, event=False):
    settings = Settings(output_language=lang)
    snap = snapshot("NVDA", view, settings, regime, event=event)
    desk = trace_general_desk([snap], [], view, settings, None).output
    return DeskRun(as_of=AS_OF, fetched_at=RECEIVED_AT, cash=view.cash, view=view, snapshots=[snap],
                   desk=desk, events=[], mode="general", language=lang)


@pytest.mark.parametrize("kind", PROFILES)
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_report_all_kinds(kind, lang):
    p = PROFILES[kind]
    view = TradeView(direction=p.direction, requested_kind=kind, cash=50000, risk_budget=15000)
    regime = "high" if p.family in ("iron", "credit") else "low"
    run = fixture_run(view, lang, regime, event=p.family == "long_vol")
    d = run.desk.decisions[0]
    assert d.action == "OPEN"
    message = render_general_run(run)
    c = next(c for c in run.snapshots[0].candidates if c.candidate_id == d.candidate_id)
    assert all(leg.quote.contract_id in message for leg in c.legs)
    assert all(f"{be:g}" in message for be in c.breakevens)
    assert "POP" in message and "2026-11-30" in message
    if p.family == "long_vol":
        assert "IV" in message and "2026-12-21" in message
    if kind in TWO_SIDED:
        assert "fixture" in message and "2026-12-02" in message
    d.candidate_id = "fabricated"
    assert c.legs[0].quote.contract_id not in render_general_run(run)
    run.snapshots = []
    assert "SKIP" in render_general_run(run)


def test_signed_flow_and_failure_codes(make_desk):
    calls, closed = [], []
    def run(names, as_of, settings):
        calls.append((names, as_of, settings))
        try:
            yield stream_event("regime_started")
            if settings.trade_view.require_earnings:
                yield stream_event("run_finished", failure_code="market_data_unavailable")
            else:
                result = fixture_run(settings.trade_view, settings.output_language, "normal")
                yield stream_event("run_finished", run=result.model_dump(mode="json"))
        finally:
            closed.append(True)
    desk = make_desk(web_general=True, finch_general=True, pipeline=run)
    task = invoke(desk)
    desk.runner.process(task)
    assert not calls
    desk.answer(task, "现金5万")
    desk.runner.process(task)
    done = desk.poll(task).json()
    assert done["status"] == "completed"
    assert "NVDA" in done["message"]["content"][0]["text"]
    (names, day, settings), = calls
    assert names == ["NVDA"] and day is None and settings.desk_mode == "general"
    assert settings.trade_view.risk_budget == 2000 and settings.cash == 50000 and not settings.csp_one_contract
    task = invoke(desk, "TSLA 财报赌波动，现金5万，风险2千")
    desk.runner.process(task)
    assert desk.poll(task).json()["error"]["code"] == "market_data_unavailable"
    assert len(closed) == 2


def test_cancel_before_late_success(make_desk):
    closed = []
    def slow(names, as_of, settings):
        try:
            desk.cancel(task)
            yield stream_event("run_finished", run={})
        finally:
            closed.append(True)
    desk = make_desk(web_general=True, finch_general=True, pipeline=slow)
    task = invoke(desk, "NVDA 买跨 预算2000 现金5万")
    desk.runner.process(task)
    assert closed and desk.poll(task).json()["status"] == "canceled"


@pytest.mark.parametrize("kind", PROFILES)
def test_report_binds_single_expiry_decision_to_engine_chart(kind):
    p = PROFILES[kind]
    view = TradeView(direction=p.direction, requested_kind=kind, cash=50000, risk_budget=15000)
    run = fixture_run(view, "en", "high" if p.family in ("iron", "credit") else "low")
    d = run.desk.decisions[0]
    assert d.action == "OPEN" and d.payoff is not None
    assert "OPEN" in render_general_run(run)
    for change in ({"contract_id": "another"}, {"payoff": None}):
        broken = run.model_copy(deep=True)
        broken.desk.decisions[0] = d.model_copy(update=change)
        assert "OPEN" not in render_general_run(broken)
    d.payoff.points[-1].pnl += 1
    assert "OPEN" not in render_general_run(run)
