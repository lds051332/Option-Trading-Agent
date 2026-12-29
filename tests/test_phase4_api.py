from collections import Counter
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from option_desk.config import Settings
from option_desk.positions import group_quotes as service
from option_desk.positions.groups import Group, RuleSettings
from option_desk.positions.market import is_us_equity_rth
from option_desk.web import app
from tests.test_phase4_groups import book, row
from tests.test_position_api import _eval

NOW = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)
URL = "/api/positions/evaluate"
SETTINGS = Settings(_env_file=None, general_enabled=True)


def test_shared_books_and_failures_isolated_per_request():
    calls = Counter()
    groups = [Group.model_validate(data) for data in [
        row("CALENDAR"), row("LONG_CALL"), row("LONG_CALL") | dict(id="bad", ticker="BAD"),
        row("LONG_PUT", 0) | dict(ticker="OLD"), row("LONG_CALL") | dict(id="also"),
    ]]

    def spot(ticker):
        calls[ticker] += 1
        if ticker == "BAD":
            raise RuntimeError("private diagnostic")
        return 100

    def quotes(symbol, expiry, price, day, settings):
        calls[expiry] += 1
        if expiry == groups[0].legs[1].expiry:
            raise RuntimeError("failed expiry")
        return book(groups[1])

    for n in (1, 2):
        values = service.evaluate_groups(groups, now=NOW, settings=SETTINGS, rules=RuleSettings(),
                                         spot_lookup=spot, book_lookup=quotes)
        assert [v["markPnl"] for v in values] == [None, 0, None, None, 0]
        assert values[3]["management"]["action"] == "REVIEW"
        assert "private" not in str(values)
        assert calls == Counter({"XYZ": n, "BAD": n, **{l.expiry: n for l in groups[0].legs}})


def test_exact_or_no_quote():
    group = Group.model_validate(row("LONG_CALL"))
    q, = book(group)
    for quotes in ([q, q], [q.model_copy(update={"strike": 100.01})], []):
        result, = service.evaluate_groups([group], now=NOW, settings=SETTINGS, rules=RuleSettings(),
                                           spot_lookup=lambda _: 100, book_lookup=lambda *_: quotes)
        assert result["warnings"] == ["QUOTE_UNAVAILABLE"] and not result["legMarks"]


@pytest.mark.parametrize("stamp,expected", [
    ("2026-11-26T15:00", False), ("2026-11-27T17:59", True), ("2026-11-27T18:00", False),
    ("2026-12-01T14:29", False), ("2026-12-01T14:30", True), ("2026-12-01T21:00", False),
])
def test_session_boundaries(stamp, expected):
    assert bool(is_us_equity_rth(datetime.fromisoformat(stamp + "+00:00"))) == expected


def test_mixed_api_and_flag(monkeypatch):
    def evaluate(groups, *, rules, settings, now):
        assert rules.profit_target == .6
        return service.evaluate_groups(groups, now=NOW, settings=settings, rules=rules, spot_lookup=lambda _: 100,
                                       book_lookup=lambda *_: book(groups[0]))

    monkeypatch.setattr(app, "evaluate_groups", evaluate)
    monkeypatch.setattr(app, "evaluate_positions", lambda items, **_: [_eval(p.id) for p in items])
    monkeypatch.setattr(app, "get_settings", lambda: SETTINGS)
    wheel = dict(id="old", ticker="XYZ", strategy="CSP", expiry="2027-01-05", strike=95,
                 entryPremium=1, contracts=1, optionType="PUT")
    with TestClient(app.create_app()) as client:
        body = dict(positions=[row("COLLAR"), wheel], settings=dict(profitTarget=.6))
        response = client.post(URL, json=body)
        assert response.status_code == 200
        first, second = response.json()["evaluations"]
        assert first["positionId"] == "COLLAR" and second["positionId"] == "old"
        assert first["combinedPnl"] == -3600 and len(first["legMarks"]) == 2
        assert "legMarks" not in second
        monkeypatch.setattr(app, "get_settings", lambda: SETTINGS.model_copy(update={"general_enabled": False}))
        assert client.post(URL, json=body).status_code == 404
        assert client.post(URL, json={"positions":[wheel]}).status_code == 200


def test_malformed_groups_and_roll_rejected_before_fetch(monkeypatch):
    monkeypatch.setattr(app, "get_settings", lambda: SETTINGS)
    monkeypatch.setattr(service, "fetch_spot", lambda *_: pytest.fail("unexpected quote"))
    monkeypatch.setattr(app, "collect_roll_candidates", lambda **_: pytest.fail("unexpected roll"))
    with TestClient(app.create_app()) as client:
        for data in ([row(), row()], [row() | {"contracts": -1}], [row() | {"legs": []}],
                     [row("COLLAR") | {"shares":100}], [row() | {"strategy":"CSP"}]):
            assert client.post(URL, json={"positions":data}).status_code == 422
        legacy = dict(ticker="XYZ", optionType="PUT", expiry="2027-01-05", strike=100, contracts=1)
        for invalid in (dict(strategy="COLLAR"), dict(strategy="COVERED_CALL"), dict(legs=row()["legs"])):
            assert client.post("/api/positions/roll-candidates", json=legacy | invalid).status_code == 422


def test_wheel_request_rejects_conflicting_strategy_and_coercion_before_quotes(monkeypatch):
    calls = []
    monkeypatch.setattr(app, "evaluate_positions", lambda ps, **_: calls.append(1) or [_eval(p.id) for p in ps])
    monkeypatch.setattr(app, "collect_roll_candidates", lambda **_: calls.append(1) or ([], None, None))
    base = dict(ticker="NVDA", optionType="PUT", strategy="CSP", expiry="2027-01-05", strike=100, contracts=1)
    with TestClient(app.create_app()) as client:
        for bad in (dict(strategy="COVERED_CALL"), dict(optionType="CALL"), dict(contracts=True),
                    dict(strike=-1), dict(strike=True), dict(expiry=0), dict(contracts="2")):
            data = base | bad
            assert client.post(URL, json={"positions":[dict(data, id="old", entryPremium=1)]}).status_code == 422
            assert client.post("/api/positions/roll-candidates", json=data).status_code == 422
        for bad in (dict(targetDelta=2), dict(estimatedClosePrice=-1)):
            assert client.post("/api/positions/roll-candidates", json=base | bad).status_code == 422
    assert not calls
