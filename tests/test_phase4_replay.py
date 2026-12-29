import pytest
from fastapi.testclient import TestClient

from option_desk.config import Settings
from option_desk.positions.replay import position_replays
from option_desk.web import app

URL = "/api/positions/replays"


@pytest.mark.parametrize("strategy,reason,mid,exit_pnl", [
    ("BULL_PUT_SPREAD", "PROFIT_TARGET_REACHED", 82, 80),
    ("BULL_CALL_SPREAD", "NEAR_EXPIRY_PROFIT", 162.50, 155),
    ("LONG_STRADDLE", "PROFIT_TARGET_REACHED", 521, 515),
    ("CALENDAR", "FRONT_EXPIRY", 0, -7),
    ("COLLAR", "SHORT_ITM", -658, -670),
    ("IRON_CONDOR", None, None, None),
])
def test_position_playback(strategy, reason, mid, exit_pnl):
    case, = (s for s in position_replays() if s["position"]["strategy"] == strategy)
    first, next_day, *rest = case["steps"]
    assert first["asOf"] < next_day["asOf"]
    assert first["evaluation"]["management"]["action"] == "HOLD"
    value = next_day["evaluation"]
    assert value["positionId"] == case["position"]["id"]
    assert value["management"]["reasons"] == ([reason] if reason else [])
    assert (value["markPnl"], value["estimatedClosePnl"]) == (mid, exit_pnl)
    if strategy == "COLLAR":
        assert (value["stockPnl"], value["combinedPnl"]) == (1600, 942)
        assert value["management"]["action"] == "REVIEW"
    elif strategy == "IRON_CONDOR":
        assert not value["legMarks"] and value["management"]["action"] is None
        assert value["warnings"] == ["QUOTE_UNAVAILABLE"]
    else:
        assert value["management"]["action"] == "CLOSE"
    if strategy == "CALENDAR":
        settled = rest[0]["evaluation"]
        assert settled["management"] == dict(action="REVIEW", reasons=["SETTLEMENT_REQUIRED"])
        assert settled["markPnl"] is None and settled["dte"] == 0


def test_replay_api_is_isolated_and_gated(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("No real portfolio or quote requests in a replay")

    for name in ("evaluate_groups", "evaluate_positions", "collect_roll_candidates"):
        monkeypatch.setattr(app, name, unexpected)
    settings = Settings(_env_file=None, general_enabled=False)
    monkeypatch.setattr(app, "get_settings", lambda: settings)
    with TestClient(app.create_app()) as client:
        wheel = client.get("/api/demos").json()
        assert len(wheel["scenarios"]) == 3
        assert client.get(URL).status_code == 404
        settings = settings.model_copy(update={"general_enabled": True})
        data = client.get(URL).json()
        assert len(data["scenarios"]) == 6
        assert data == client.get(URL).json() == {"scenarios": position_replays()}
        assert client.get("/api/demos").json() == wheel
