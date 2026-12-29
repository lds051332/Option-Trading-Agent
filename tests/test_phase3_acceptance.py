"""Rebuild each strategy independently via local Web SSE and signed Finch requests."""
import json

import pytest
from fastapi.testclient import TestClient

from option_desk.config import Settings
from option_desk.finch.general_render import render_general_run
from option_desk.general import pipeline, screen
from option_desk.general.earnings import calendar_evidence
from option_desk.pipeline import iter_desk
from option_desk.schemas import DeskRun
from option_desk.web import app
from tests.general_fixtures import synthetic_chain
from tests.phase2_general_vectors import AS_OF, CLOSES, RECEIVED_AT
from tests.test_finch_app import make_desk
from tests.test_finch_general_tasks import invoke


@pytest.mark.parametrize("text,direction,kind,names", [
    ("NVDA 日历价差", "neutral", "CALENDAR", ["NVDA"]),
    ("NVDA 看涨对角价差", "bullish", "DIAGONAL", ["NVDA"]),
    ("NVDA 看跌对角价差", "bearish", "DIAGONAL", ["NVDA"]),
    ("NVDA 保护性Put 200股 成本118", "hedge", "PROTECTIVE_PUT", ["NVDA"]),
    ("领口 NVDA 200股 成本118 AMD 100股 成本80", "hedge", "COLLAR", ["NVDA","AMD"]),
    ("BAD NVDA 日历价差", "neutral", "CALENDAR", ["BAD", "NVDA"]),
])
def test_phase3_web_and_signed_finch(make_desk, monkeypatch, text, direction, kind, names):
    builds, results = [], []
    monkeypatch.setattr(app, "get_settings", lambda: Settings(_env_file=None, general_enabled=True))
    monkeypatch.setattr(pipeline, "_utc_now", lambda: RECEIVED_AT)
    monkeypatch.setattr(pipeline, "fetch_market_regime", lambda _: None)
    monkeypatch.setattr(pipeline, "make_llm", lambda *_: None)
    monkeypatch.setattr(pipeline, "search_web", lambda *a, **kw: [])
    monkeypatch.setattr(pipeline, "classify_scout_hits", lambda *_: ([], [], None))

    def rebuild(ticker, day, settings, view, count, started):
        assert day == AS_OF and count == len(names)
        builds.append(ticker)
        if ticker == "BAD":
            raise ValueError("upstream-only")
        gate = calendar_evidence(ticker, day, [], [], {})
        return screen.assemble_general_snapshot(
            ticker=ticker, as_of=day, view=view, spot=100, settings=settings, n_tickers=count,
            quotes_by_expiry=synthetic_chain(ticker=ticker, dtes=(35,90)),
            calendar=gate, closes=CLOSES["low" if kind == "PROTECTIVE_PUT" else "normal"])

    def capture(*args, **kwargs):
        for event in iter_desk(*args, **kwargs):
            if event.type == "run_finished":
                results.append(DeskRun.model_validate(event.data["run"]))
            yield event

    monkeypatch.setattr(pipeline, "screen_general", rebuild)
    bot = make_desk(web_general=True, finch_general=True, pipeline=capture)
    payload = dict(mode="general", tickers=names, direction=direction, requested_kind=kind,
                   cash=50000, risk_budget=4000, language="zh")
    if direction == "hedge":
        payload["holdings"] = {"NVDA": {"shares":200, "cost_basis":118}}
        if len(names) > 1:
            payload["holdings"]["AMD"] = {"shares":100, "cost_basis":80}
    with TestClient(app.create_app()) as client:
        for _ in range(4):
            res = client.post("/api/runs", json=payload)
            assert res.status_code == 200
            events = [json.loads(row[6:]) for row in res.iter_lines() if row.startswith("data: ")]
            run = DeskRun.model_validate(events[-1]["data"]["run"])
            assert events[-2]["data"]["desk"] == run.desk.model_dump(mode="json")
            assert [d.action for d in run.desk.decisions] == ["SKIP" if n == "BAD" else "OPEN" for n in names]
            task = invoke(bot, text + " 现金5万 风险4000")
            bot.runner.process(task)
            finished = bot.poll(task).json()
            assert finished["status"] == "completed", finished
            report = finished["message"]["content"][0]["text"]
            assert run == results[-1] == results[0]
            assert report == render_general_run(run) and "upstream-only" not in report
            for snap in run.snapshots:
                chosen = next(d for d in run.desk.decisions if d.ticker == snap.ticker)
                c = next(c for c in snap.candidates if c.candidate_id == chosen.candidate_id)
                assert c.kind == kind and c.max_loss <= c.risk_required <= 4000 / len(names)
                assert all(leg.quote.contract_id in report for leg in c.legs)
    assert builds == names * 8
