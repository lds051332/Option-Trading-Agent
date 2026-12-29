import json

import pytest
from fastapi.testclient import TestClient

from option_desk.config import Settings
from option_desk.i18n import t
from option_desk.stream import stream_event
from option_desk.web import app as web
from option_desk.web import seo

BASE = {"mode": "general", "tickers": ["AMD"], "direction": "bullish", "cash": 5000, "risk_budget": 1000}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("OPTION_DESK_GENERAL", "1")
    monkeypatch.setattr(web, "get_settings", lambda: Settings(_env_file=None))
    # If validation accidentally lets a bad request through, never touch a provider.
    monkeypatch.setattr(web, "iter_desk", lambda *_a, **_k: pytest.fail("unexpected desk run"))
    with TestClient(web.create_app()) as http:
        yield http


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_feature_gate_precedes_even_missing_or_malformed_inputs(client, monkeypatch, lang):
    monkeypatch.setenv("OPTION_DESK_GENERAL", "0")
    for payload in ({"mode": "general"}, BASE, {**BASE, "require_earnings": 10, "requested_kind": {}}, {"mode": "general", "cash": "bad", "direction": "sideways"}):
        response = client.post("/api/runs", json=payload, headers={"X-Option-Desk-Lang": lang})
        assert response.status_code == 404
        assert response.json()["detail"] == t(lang, "web_general_disabled")
    assert client.get("/api/me").json()["general"] is False


@pytest.mark.parametrize("lang", ["en", "zh"])
@pytest.mark.parametrize("update,omit,key", [
    ({}, "tickers", "web_need_ticker"),
    ({"tickers": []}, None, "web_need_ticker"),
    ({"tickers": ["AMD", "SPY", "IWM", "T"]}, None, "web_too_many_tickers"),
    ({}, "direction", "web_direction_required"),
    ({"direction": None}, None, "web_direction_required"),
    ({"direction": "neutral", "target_price": 100}, None, "web_single_target"),
    ({"require_earnings": 1}, None, "web_earnings_invalid"),
    ({"require_earnings": True}, None, "web_earnings_invalid"),
    ({"requested_kind": "LONG_PUT"}, None, "web_kind_invalid"),
    ({"risk_budget": True}, None, "web_budget_range"),
    ({"direction": "hedge"}, None, "web_direction_unsupported"),
    ({"direction": "volatile", "requested_kind": "CSP"}, None, "web_kind_invalid"),
    ({"direction": "sideways"}, None, "web_direction_unsupported"),
    ({}, "cash", "web_cash_range"),
    ({"cash": None}, None, "web_cash_range"),
    ({"cash": 999}, None, "web_cash_range"),
    ({"cash": 10_000_001}, None, "web_cash_range"),
    ({"cash": float("inf")}, None, "web_cash_range"),
    ({"cash": float("nan")}, None, "web_cash_range"),
    ({}, "risk_budget", "web_budget_range"),
    ({"risk_budget": 99.99}, None, "web_budget_range"),
    ({"risk_budget": 5000.01}, None, "web_budget_range"),
    ({"risk_budget": float("inf")}, None, "web_budget_range"),
    ({"risk_budget": float("nan")}, None, "web_budget_range"),
    ({"tickers": ["AMD", "T"], "target_price": 102}, None, "web_single_target"),
    ({"target_price": 0}, None, "web_target_range"),
    ({"target_price": -1}, None, "web_target_range"),
    ({"target_price": float("inf")}, None, "web_target_range"),
    ({"target_price": float("nan")}, None, "web_target_range"),
    ({"target_price": True}, None, "web_target_range"),
])
def test_invalid_general_requests_are_localized(client, lang, update, omit, key):
    payload = {**BASE, **update}
    if omit:
        del payload[omit]
    # Raw content includes non-finite values; clients may send these even though
    # compliant JSON encoders reject them. Never attempt to serialize them back.
    response = client.post("/api/runs", content=json.dumps(payload),
                           headers={"Content-Type": "application/json", "Accept-Language": lang})
    assert response.status_code == 422
    assert response.json()["detail"] == t(lang, key, n=3)


@pytest.mark.parametrize("tickers,direction,cash,budget,target", [
    ([" amd "], "bearish", 1000, 100, 99.5),
    (["TSLA"], "volatile", 50000, 2000, None),
    (["NVDA"], "neutral", 5000, 1000, None),
    (["AMD", "SPY", "T"], "bullish", 10_000_000, 10_000_000, None),
])
def test_valid_general_run_reaches_only_general_pipeline(client, monkeypatch, tickers, direction, cash, budget, target):
    from option_desk.general import pipeline
    from option_desk.pipeline import iter_desk

    monkeypatch.setattr(web, "iter_desk", iter_desk)
    source = Settings(_env_file=None)
    monkeypatch.setattr(web, "get_settings", lambda: source)
    overrides, seen = [], []
    apply = web.apply_run_overrides

    def record(settings, **kwargs):
        overrides.append(kwargs)
        return apply(settings, **kwargs)

    def fake_general(names, as_of, settings):
        seen.append((names, settings))
        yield stream_event("run_started", mode="general", view=settings.trade_view.model_dump(mode="json"))
        yield stream_event("run_finished", run={"mode": settings.desk_mode})

    monkeypatch.setattr(web, "apply_run_overrides", record)
    monkeypatch.setattr(pipeline, "iter_general_desk", fake_general)
    payload = {**BASE, "tickers": tickers, "direction": direction, "risk_budget": budget, "cash": cash,
               "language": "zh", "delta": "not a Wheel run"}
    if direction == "volatile":
        payload.update(require_earnings=True, requested_kind="LONG_STRADDLE")
    if target is not None:
        payload["target_price"] = target
    with client.stream("POST", "/api/runs", json=payload) as resp:
        assert resp.status_code == 200 and resp.headers["content-type"].startswith("text/event-stream")
        events = [json.loads(line[6:]) for line in resp.iter_lines() if line.startswith("data: ")]
    assert [e["type"] for e in events] == ["run_started", "run_finished"]
    (names, run_settings), = seen
    assert names == [name.strip().upper() for name in tickers] == run_settings.ticker_list()
    assert run_settings.output_language == "zh" and run_settings.cash == cash
    view = {"direction": direction, "risk_budget": budget, "cash": cash, "target_price": target,
            "require_earnings": direction == "volatile", "requested_kind": payload.get("requested_kind")}
    assert events[0]["data"]["view"] == view == run_settings.trade_view.model_dump(mode="json")
    assert set(overrides[0]) == {"tickers", "cash", "language", "desk_mode", "trade_view"}
    assert source.trade_view is None and source.standard_delta == run_settings.standard_delta
    assert client.get("/api/me").json()["general"] is True


def test_beta_page_is_known_but_not_indexed():
    assert "/general" not in seo.sitemap_paths()
    for lang, title in (("zh", "通用期权决策台"), ("en", "General options desk")):
        tags, known = seo.head_tags("/general", lang, "https://example.test", explicit_lang=True)
        assert known and title in tags and 'name="description"' in tags
        assert 'name="robots" content="noindex"' in tags
