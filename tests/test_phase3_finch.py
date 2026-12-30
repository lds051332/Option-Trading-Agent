import pytest

from option_desk.finch.general_parse import parse_turn, question
from option_desk.finch.general_render import render_general_run
from option_desk.finch.routing import route
from option_desk.general.desk import trace_general_desk
from option_desk.schemas import DeskRun
from tests.phase2_general_vectors import AS_OF, RECEIVED_AT
from tests.test_phase3_pipeline import CASES, setup_case


def test_explicit_spreads():
    view = parse_turn("NVDA 日历价差 风险1000 现金5万").request()["view"]
    assert view["requested_kind"] == "CALENDAR" and view["direction"] == "neutral"
    draft = parse_turn("NVDA diagonal spread risk 1000 cash 50000")
    assert draft.errors == ["direction"] and "bullish" in question(draft)
    assert parse_turn("bearish", draft).request()["view"]["requested_kind"] == "DIAGONAL"
    assert route("short diagonal spread") == "unsupported"
    assert route("NVDA 反向日历价差") == "unsupported"


def test_holdings_followup_and_corrections():
    draft = parse_turn("持股保护 NVDA 100股 成本90 AMD 200股 现金5万 风险2000")
    assert draft.errors == ["holdings"] and "每股成本" in question(draft)
    draft = parse_turn("AMD 成本80", draft)
    assert draft.request()["view"]["holdings"] == {"NVDA": {"shares":100, "cost_basis":90},
                                                  "AMD": {"shares":200, "cost_basis":80}}
    for text in ["NVDA 成本-20", "AMD 150股", "AMD 成本HKD 80", "AMD 成本90或100", "成本100"]:
        assert parse_turn(text, draft).request() is None


@pytest.mark.parametrize("text", ["NVDA 100 shares cost 90 protective put cash 50000 risk 2000",
                                  "NVDA 保护性Put 100股 成本90 现金5万 风险2000"])
def test_hedge_exact_request(text):
    draft = parse_turn(text)
    view = draft.request()["view"]
    assert view["holdings"]["NVDA"]["cost_basis"] == 90
    assert view["requested_kind"] == "PROTECTIVE_PUT"
    assert parse_turn("TSLA", draft).request() is None


@pytest.mark.parametrize("direction,kind", CASES)
@pytest.mark.parametrize("lang", ["en","zh"])
def test_final_report(direction, kind, lang):
    view, settings, snap, *_ = setup_case(direction, kind, lang=lang)
    desk = trace_general_desk([snap], [], view, settings, None).output
    run = DeskRun(as_of=AS_OF, fetched_at=RECEIVED_AT, cash=view.cash, view=view, snapshots=[snap],
                  desk=desk, events=[], mode="general", language=lang)
    text = render_general_run(run)
    assert "OPEN" in text
    if direction == "hedge":
        assert "$118.00" in text and ("相对成本盈亏" if lang=="zh" else "P/L vs cost") in text
    else:
        assert ("图内模型平衡价" if lang=="zh" else "Model breakevens") in text
        assert "2027-03-01" in text and "unbounded" not in text and "无上限" not in text

@pytest.mark.parametrize("correction", [
    "200股或300", "200股-300", "200股/300", "200股或三百", "200 shares or 300",
    "200 shares (or 300)", "100 或者 200股", "股数 -100, 200股", "1e200股",
    "成本90，成本-100", "cost 90 cost -100", "成本95或一百", "成本90 USD or 110",
    "- 100股", "− 200 shares", "负100股", "100至 200股", "100 和 200 股", "100股或200股",
    "成本95和100", "成本100 / 120", "成本100以及120", "cost 95 and 100", "成本1e3", "成本100万",
])
def test_ambiguous_holding_correction_must_not_reuse_or_guess(correction):
    original = parse_turn("NVDA 领口 100股 成本90 现金5万")
    corrected = parse_turn(correction + " 风险2000", original)
    assert "holdings" in corrected.errors and corrected.request() is None
    assert corrected.fields["cash"] == 50000 and corrected.fields["risk_budget"] == 2000
    assert parse_turn("NVDA 200股 成本90", corrected).request()["view"]["holdings"]["NVDA"]["shares"] == 200


def test_stock_basis_with_grouping_and_duplicates():
    valid = parse_turn("NVDA 领口 1,000股 成本1,200.50 现金5万 风险2000")
    assert valid.request()["view"]["holdings"]["NVDA"] == {"shares": 1000, "cost_basis": 1200.50}
    duplicate = parse_turn("持股保护 NVDA 100股 成本90 AMD 100股 成本80 NVDA 200股 成本90 现金5万 风险2000")
    assert "holdings" in duplicate.errors


@pytest.mark.parametrize("turns,expected", [
    (["NVDA 对角价差", "现金5万", "风险2000", "看涨"], "bullish"),
    (["NVDA diagonal spread", "risk 2000", "cash 50000", "bearish"], "bearish"),
])
def test_diagonal_can_complete_other_fields_before_direction(turns, expected):
    draft = None
    for message in turns[:-1]:
        draft = parse_turn(message, draft)
        assert "direction" in draft.errors and "requested_kind" not in draft.errors
    view = parse_turn(turns[-1], draft).request()["view"]
    assert view["requested_kind"] == "DIAGONAL" and view["direction"] == expected
    assert view["cash"] == 50000 and view["risk_budget"] == 2000


@pytest.mark.parametrize("direction,kind", CASES)
def test_report_rejects_stale_or_conflicting_charts(direction, kind):
    view, settings, snap, *_ = setup_case(direction, kind)
    result = trace_general_desk([snap], [], view, settings, None).output
    run = DeskRun(as_of=AS_OF, fetched_at=RECEIVED_AT, cash=view.cash, view=view, snapshots=[snap],
                  desk=result, events=[], mode="general", language="en")
    assert "OPEN" in render_general_run(run)
    changes = [lambda d: setattr(d, "contract_id", "other-contract")]
    if direction == "hedge":
        changes += [lambda d: setattr(d.payoff, "pnl_at_spot", 12345),
                    lambda d: setattr(d.payoff.points[0], "pnl", 12345)]
    else:
        changes += [lambda d: setattr(d.term_curves.front, "date", AS_OF),
                    lambda d: setattr(d.term_curves, "spot", 101),
                    lambda d: d.term_curves.today.breakevens.append(12345),
                    lambda d: setattr(d.term_curves.front.points[0], "pnl", -12345),
                    lambda d: d.term_curves.front.breakevens.clear()]
    for change in changes:
        broken = run.model_copy(deep=True)
        change(broken.desk.decisions[0])
        text = render_general_run(broken)
        assert "SKIP" in text and "OPEN" not in text and "12345" not in text


@pytest.mark.parametrize("variant", [
    "sell a calendar spread", "short a bullish diagonal spread", "reverse-calendar spread",
    "卖出 日历价差", "反向 对角价差 看涨", "做空日历价差", "sell 2 calendar spreads",
    "short collar 100 shares cost 120", "卖出保护性Put 100股 成本120",
    "put calendar spread", "日历价差只要Put", "bearish call diagonal spread", "看涨对角价差 Put",
])
def test_finch_cannot_reverse_or_discard_explicit_strategy_leg(variant):
    text = f"NVDA {variant} cash 50000 risk 2000"
    assert route(text) in ("unsupported", "clarify")
    assert parse_turn(text).request() is None


def test_variant_correction_cannot_silently_reuse_standard_strategy():
    draft = parse_turn("NVDA calendar spread cash 50000")
    for answer in ("reverse risk 2000", "Put risk 2000", "做空 风险2000"):
        rejected = parse_turn(answer, draft)
        assert rejected.request() is None
        assert parse_turn("risk 2000", rejected).request() is None
        assert parse_turn("calendar spread risk 2000", rejected).request()
    assert parse_turn("risk 2000", draft).request()
    assert parse_turn("NVDA sell near buy far calendar spread cash 50000 risk 2000").request()
    assert parse_turn("NVDA 卖近月买远月 日历价差 现金5万 风险2000").request()
    assert parse_turn("NVDA bearish put diagonal spread cash 50000 risk 2000").request()
    assert parse_turn("NVDA 看涨 Call 对角价差 现金5万 风险2000").request()
