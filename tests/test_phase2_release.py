"""Phase 2 release boundaries: default-off flags, old data, malformed feeds and requests."""
from datetime import timedelta

import pytest

from option_desk.config import Settings
from option_desk.finch.config import load_config
from option_desk.finch.general_parse import parse_turn
from option_desk.finch.routing import route
from option_desk.general.earnings import calendar_evidence, covers_event
from option_desk.general.screen import assemble_general_snapshot
from option_desk.schemas import TradeView
from tests.phase2_general_vectors import AS_OF, EXPIRY, ROWS, fixed_quote
from tests.test_finch_app import make_desk
from tests.test_finch_general_tasks import invoke
from tests.test_general_desk import proposal, stamp
from tests.test_two_sided_desk import pair


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("OPTION_DESK_GENERAL", raising=False)
    assert not Settings(_env_file=None).general_enabled
    env = {"FINCH_KEY_ID": "test", "FINCH_REQUEST_SECRET": "A"*43, "FINCH_CALLBACK_SECRET": "B"*42+"A"}
    assert not load_config(env).general_enabled
    for web in ("off", "1"):
        for finch in ("0", "true"):
            assert load_config(dict(env, OPTION_DESK_GENERAL=web, FINCH_GENERAL=finch)).general_enabled == (
                web == "1" and finch == "true")


def test_stale_or_mismatched_earnings_cannot_authorize():
    gate = calendar_evidence("XYZ", AS_OF, [AS_OF + timedelta(days=7)], [], {})
    assert not covers_event(gate, AS_OF + timedelta(days=1), EXPIRY)
    gate.earnings_sources = []
    assert not covers_event(gate, AS_OF, EXPIRY)
    gate.earnings_sources = ["calendar"]
    quotes = [fixed_quote(r) for r in ROWS[:9]]
    snap = assemble_general_snapshot(
        ticker="AMD", spot=100, as_of=AS_OF, view=TradeView(direction="volatile", cash=2000,
        risk_budget=1000, require_earnings=True), quotes_by_expiry={EXPIRY: quotes}, calendar=gate,
        n_tickers=1, settings=Settings(), closes=[100, 104]*70)
    assert not snap.candidates and (not snap.iv_context or not snap.iv_context.atm_iv)


@pytest.mark.parametrize("field", ["max_loss", "capital_required", "breakevens", "net_premium", "contracts"])
def test_corrupt_financial_fields_fail_closed(field):
    view, snap = pair()
    c = snap.candidates[0]
    setattr(c, field, [1, 2] if field == "breakevens" else 1)
    assert stamp([proposal(c)], [snap], view=view).decisions[0].action == "SKIP"


def test_supplement_keeps_only_valid_amounts():
    d = parse_turn("NVDA 看涨 现金5万 最多亏10%")
    assert d.errors == ["risk_budget"] and d.fields["cash"] == 50000
    assert parse_turn("2000", d).request()["view"]["risk_budget"] == 2000
    assert parse_turn("NVDA 看涨 现金5万 预算2000 目标价-100").request() is None
    assert parse_turn("NVDA 看涨 风险1000 现金2000股").request() is None


@pytest.mark.parametrize("text", ["什么是铁鹰", "What is a long straddle?", "解释一下买跨式"])
def test_free_education(make_desk, text):
    bot = make_desk(web_general=True, finch_general=True)
    task = bot.store.get_task(invoke(bot, text))
    assert task.status == "completed" and not task.started_on and not bot.calls


def test_plain_language_and_conflicts():
    assert route("我不想买跨式") == "clarify"
    assert route("卖出看跌期权 NVDA") == "wheel"
    assert route("NVDA sell a strangle") == "unsupported"
    assert route("buy a put on AMD") == "general"
    assert parse_turn("NVDA 看涨，现金5万，风险预算2000，delta 20%").request() is not None
