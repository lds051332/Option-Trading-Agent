"""Real Web SSE + signed Finch HTTP, independent reconstruction on each run."""
import json

import pytest
from fastapi.testclient import TestClient

from option_desk.agents.structured import ModelCall
from option_desk.config import Settings
from option_desk.finch.general_render import render_general_run
from option_desk.general import desk, pipeline
from option_desk.pipeline import iter_desk
from option_desk.schemas import DeskRun, MarketRegime, TradeView
from option_desk.web import app
from tests.phase2_general_vectors import AS_OF, MATRIX, REGIMES, RECEIVED_AT
from tests.test_finch_app import make_desk
from tests.test_finch_general_run import fixture_run, snapshot
from tests.test_finch_general_tasks import invoke


@pytest.mark.parametrize("direction", ["neutral", "volatile"])
@pytest.mark.parametrize("regime", REGIMES)
def test_complete_two_sided_matrix(direction, regime):
    view = TradeView(direction=direction, cash=50000, risk_budget=2000)
    expected = MATRIX[direction][REGIMES.index(regime)]
    runs = [fixture_run(view, "en", regime) for _ in range(4)]
    assert all(run == runs[0] for run in runs)
    snap, decision = runs[0].snapshots[0], runs[0].desk.decisions[0]
    assert set(c.kind for c in snap.candidates) == set(expected)
    if expected:
        assert decision.action == "OPEN" and decision.payoff.kind == expected[0]
    else:
        assert decision.action == "SKIP" and "IV" in decision.why
    if regime == "unknown":
        assert any("unknown" in n for n in snap.notes)


@pytest.mark.parametrize("text,names,direction,regime,kind,event,actions", [
    ("TSLA 财报赌波动，现金5万，风险2千", ["TSLA"], "volatile", "low", None, True, ["OPEN"]),
    ("NVDA 只做铁蝶 现金5万 风险2千", ["NVDA"], "neutral", "normal", "IRON_BUTTERFLY", False, ["SKIP"]),
    ("NVDA 买跨 现金5万 风险2千", ["NVDA"], "volatile", "normal", "LONG_STRADDLE", False, ["SKIP"]),
    ("BAD AMD NVDA 震荡 现金5万 风险2千", ["BAD", "AMD", "NVDA"], "neutral", "normal", None, False,
     ["SKIP", "SKIP", "OPEN"]),
    ("看涨 NVDA 最多亏2000", ["NVDA"], "bullish", "normal", None, False, ["OPEN"]),
])
def test_four_independent_runs_per_channel(make_desk, monkeypatch, text, names, direction,
                                           regime, kind, event, actions):
    builds, calls, results = [], [], []
    monkeypatch.setattr(app, "get_settings", lambda: Settings(_env_file=None, general_enabled=True))
    monkeypatch.setattr(pipeline, "_utc_now", lambda: RECEIVED_AT)
    monkeypatch.setattr(pipeline, "fetch_market_regime", lambda _: MarketRegime())
    monkeypatch.setattr(pipeline, "make_llm", lambda *_: object())
    monkeypatch.setattr(pipeline, "search_web", lambda *a, **kw: [])
    monkeypatch.setattr(pipeline, "classify_scout_hits", lambda *_: ([], [], None))

    def screen(ticker, day, settings, view, count, started):
        assert day == AS_OF and started == RECEIVED_AT and count == len(names)
        builds.append(ticker)
        if ticker == "BAD":
            raise ValueError("private upstream diagnostic")
        return snapshot(ticker, view, settings, regime, count=count, event=event or ticker == "AMD")

    def propose(llm, schema, messages, **kwargs):
        calls.append(1)
        mode = {"bullish": "BULL_CALL_SPREAD", "neutral": "IRON_CONDOR", "volatile": "LONG_STRADDLE"}[direction]
        expiry = "20270119" if direction == "bullish" else "20270105"
        picks = [{"ticker": t, "action": "OPEN", "candidate_id": f"{t}-{mode}-standard-{expiry}",
                  "why": "invented 99999"} for t in names]
        return schema(decisions=picks[::-1]), ModelCall(method="json_mode")

    def capture(*args, **kwargs):
        for item in iter_desk(*args, **kwargs):
            if item.type == "run_finished":
                results.append(DeskRun.model_validate(item.data["run"]))
            yield item

    monkeypatch.setattr(pipeline, "screen_general", screen)
    monkeypatch.setattr(desk, "invoke_structured_traced", propose)
    bot = make_desk(web_general=True, finch_general=True, pipeline=capture)
    payload = dict(mode="general", tickers=names, direction=direction, require_earnings=event,
                   requested_kind=kind, cash=50000, risk_budget=2000, language="zh")
    with TestClient(app.create_app()) as client:
        for _ in range(4):
            response = client.post("/api/runs", json=payload)
            assert response.status_code == 200
            events = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
            run = DeskRun.model_validate(events[-1]["data"]["run"])
            assert run.desk.model_dump(mode="json") == events[-2]["data"]["desk"]
            assert [d.action for d in run.desk.decisions] == actions
            assert [d.ticker for d in run.desk.decisions] == names
            task = invoke(bot, text)
            before = len(builds)
            bot.runner.process(task)
            if direction == "bullish":
                assert len(builds) == before
                assert bot.answer(task, "现金5万").status_code == 202
                bot.runner.process(task)
            done = bot.poll(task).json()
            assert done["status"] == "completed"
            assert len(builds) == before + len(names)
            report = done["message"]["content"][0]["text"]
            assert run == results[-1] == results[0]
            assert report == render_general_run(run) and "private upstream" not in report
            if event:
                assert "99999" not in report and "IV" in report and "2026-12-21" in report
                assert "权利金" in run.desk.decisions[0].why
            if kind:
                assert kind in report and not run.snapshots[0].candidates
            if len(names) == 3:
                assert run.desk.decisions[-1].payoff.contracts == 1
                assert "360.00" in report and "财报" in report
    assert len(calls) == (8 if "OPEN" in actions else 0)
    assert len(builds) == 8 * len(names)
