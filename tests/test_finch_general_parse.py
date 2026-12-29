import pytest

from option_desk.finch.general_parse import parse_turn, question
from option_desk.finch.routing import PHRASES
from option_desk.schemas import StrategyKind
from option_desk.general.validation import direction_for


def test_budget_does_not_become_cash():
    draft = parse_turn("看涨 NVDA 最多亏 2000 美元")
    assert draft.errors == ["cash"] and draft.fields["risk_budget"] == 2000
    assert "2,000" in question(draft) and "现金" in question(draft)
    for reply in ("现金5万", "50k", "五万"):
        request = parse_turn(reply, draft).request()
        assert request["view"]["cash"] == 50000 and request["view"]["risk_budget"] == 2000
        assert request["tickers"] == ["NVDA"]


@pytest.mark.parametrize("text,cash,risk", [
    ("TSLA 财报赌波动，现金5万，风险2千", 50000, 2000),
    ("Large move $TSLA earnings, cash $50k, risk $2,000", 50000, 2000),
    ("特斯拉 财报大波动 本金一万五 最多亏两千", 15000, 2000),
    ("TSLA 财报买跨式 现金1.5万 预算2,000", 15000, 2000),
])
def test_event(text, cash, risk):
    request = parse_turn(text).request()
    assert request["tickers"] == ["TSLA"]
    view = request["view"]
    assert view["require_earnings"] and view["direction"] == "volatile"
    assert (view["cash"], view["risk_budget"]) == (cash, risk)


@pytest.mark.parametrize("kind", PHRASES)
def test_kinds(kind):
    phrase = {"CALENDAR": "calendar spread", "DIAGONAL": "bullish diagonal spread"}.get(kind, kind.replace("_", " "))
    holding = "100 shares cost 90" if kind in ("COLLAR", "PROTECTIVE_PUT") else ""
    d = parse_turn(f"NVDA {phrase} {holding} cash 50000 risk 2000")
    assert d.fields["direction"] == ("bullish" if kind == "DIAGONAL" else direction_for(StrategyKind(kind)))
    assert d.request()["view"]["requested_kind"] == kind
    assert d.fields["tickers"] == ["NVDA"]


@pytest.mark.parametrize("wrong", ["现金-5000", "现金5000%", "现金5000人民币", "现金5000 现金9000",
                                  "持股 2000 股 成本 100", "目标价 5000", "delta 2000", "2027-03-01"])
def test_bad_or_unrelated_cash(wrong):
    assert parse_turn("NVDA 看涨 风险2000 " + wrong).request() is None


def test_follow_up_never_forgets_constraints():
    d = parse_turn("NVDA 买call 目标价140 风险1000 现金5万")
    assert d.request()["view"]["target_price"] == 140
    d = parse_turn("改成 AMD 看跌", d)
    assert d.fields["requested_kind"] == "LONG_CALL" and "requested_kind" in d.errors
    assert d.fields.get("target_price") is None
    assert parse_turn("不限策略", d).request()["view"]["requested_kind"] is None
    assert parse_turn("NVDA AMD TSLA META 看涨 现金5万 预算2000").errors == ["tickers"]
    assert parse_turn("IV ATM BE USD IRON BUY 看涨").errors == ["tickers", "cash", "risk_budget"]
    assert parse_turn("NVDA 财报").errors == ["direction", "cash", "risk_budget"]
    assert parse_turn("5000", parse_turn("NVDA 看涨")).errors == ["cash", "risk_budget"]


def test_one_call_and_no_invented_evidence():
    calls = []
    def fake(text, timeout):
        calls.append(timeout)
        return {"cash": "$50000", "risk_budget": "2000"}
    draft = parse_turn("NVDA bullish. I can lose at most 2000", extract=fake, remaining=2)
    assert calls == [2] and "cash" in draft.errors
    def timeout(*args):
        raise TimeoutError("private")
    assert parse_turn("NVDA bullish. I can lose at most 2000", extract=timeout).request() is None


def test_earnings_alone_does_not_imply_direction():
    d = parse_turn("TSLA 财报 现金5万 预算2000")
    assert d.errors == ["direction"]
    assert parse_turn("大幅波动", d).request()["view"]["require_earnings"]
    assert parse_turn("看涨", d).request()["view"]["require_earnings"] is False
    assert parse_turn("卖put", d).request() is None


@pytest.mark.parametrize("text", [
    "NVDA bullish cash 1000 with risk 500",
    "NVDA bullish cash 1000 max loss 500",
    "NVDA bullish cash 1k risk 500",
])
def test_letters_of_following_word_are_not_amount_suffixes(text):
    result = parse_turn(text).request()
    assert result and result["view"]["cash"] == 1000 and result["view"]["risk_budget"] == 500


@pytest.mark.parametrize("change", ["现金是-5000", "现金是€5000", "港币现金5万", "现金为人民币2万",
                                    "现金2万到3万", "现金2万 或 3万", "现金20000-30000"])
def test_invalid_cash_correction_must_not_reuse_old_cash(change):
    prior = parse_turn("看涨 NVDA 现金5万")
    corrected = parse_turn(change + " 预算2000", prior)
    assert corrected.request() is None and corrected.errors == ["cash"]
    assert "cash" not in corrected.fields and "cash" not in corrected.evidence
    assert corrected.fields["risk_budget"] == 2000
    assert parse_turn("30000", corrected).request()["view"]["cash"] == 30000


def test_explicit_negative_target_cannot_disappear():
    assert parse_turn("NVDA 看涨 现金5万 预算1000 目标价是-100").errors == ["target_price"]


@pytest.mark.parametrize("reply", ["现金为HKD 5000", "现金5000 EUR", "现金JPY 5000", "现金5000 cny"])
def test_currency_in_supplement_never_replaces_confirmed_ticker(reply):
    prior = parse_turn("NVDA 看涨 目标价150 风险1000")
    draft = parse_turn(reply, prior)
    assert draft.errors == ["cash"]
    final = parse_turn("5000", draft).request()
    assert final["tickers"] == ["NVDA"] and final["view"]["target_price"] == 150


def test_dollar_tag_distinguishes_explicit_symbol_from_ambiguous_words():
    assert parse_turn("$BE bullish cash 5000 risk 200").request()["tickers"] == ["BE"]
    assert parse_turn("BE bullish cash 5000 risk 200").errors == ["tickers"]
