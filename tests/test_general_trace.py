"""General model prompt, provider adapter and post-model guardrails, with no network calls."""

from types import SimpleNamespace

import pytest

from option_desk.agents.desk import DeskTrace
from option_desk.config import Settings
from option_desk.general.desk import GENERAL_SYSTEM, GeneralLLMResult, general_prompt, trace_general_desk
from option_desk.i18n import language_instruction
from option_desk.rewrite import decision_changes
from option_desk.schemas import DeskAction, MarketRegime, StrategyKind as K, StrategyScore, TrendContext
from tests.test_general_desk import VIEW, make_candidate, make_snap, news


class FakeLLM:
    def __init__(self, payload=None, fail_methods=()):
        self.payload = payload
        self.fail_methods = fail_methods
        self.attempts = []

    def with_structured_output(self, schema, method, include_raw):
        assert schema is GeneralLLMResult and include_raw

        def invoke(messages):
            self.attempts.append((method, messages))
            if method in self.fail_methods:
                raise RuntimeError("private-provider-diagnostic")
            return {
                "parsed": schema.model_validate(self.payload), "parsing_error": None,
                "raw": SimpleNamespace(usage_metadata={"input_tokens": 40, "output_tokens": 8}),
            }

        return SimpleNamespace(invoke=invoke)

    def invoke(self, messages):
        raise RuntimeError("private-provider-diagnostic")


def settings(lang):
    return Settings(_env_file=None, output_language=lang, llm_provider="deepseek")


def choice(c, why="Defined-risk candidate fits the view.", **updates):
    return {"decisions": [dict(ticker=c.ticker, action="OPEN", candidate_id=c.candidate_id, why=why) | updates],
            "portfolio_note": "Two caps checked."}


def test_flat_schema_excludes_economics_legs_and_assignment_preferences():
    schema = GeneralLLMResult.model_json_schema()
    assert set(schema["properties"]) == {"decisions", "portfolio_note"}
    assert set(schema["$defs"]["GeneralLLMDecision"]["properties"]) == {"ticker", "action", "candidate_id", "why"}


def test_json_mode_system_message_supplies_the_opening_decision_schema():
    import json

    schema = json.loads(GENERAL_SYSTEM.split("JSON schema:\n", 1)[1])
    assert schema["properties"] == GeneralLLMResult.model_json_schema()["properties"]
    fields = schema["$defs"]["GeneralLLMDecision"]
    assert set(fields["properties"]) == {"ticker", "action", "candidate_id", "why"}
    assert set(fields["required"]) == {"ticker", "action", "why"}
    assert set(schema["$defs"]["DeskAction"]["enum"]) == {"OPEN", "SKIP"}


def test_trace_success_stamps_facts_preserves_proposal_and_limits_changes():
    c = make_candidate(K.BULL_CALL_SPREAD)
    llm = FakeLLM(choice(c, "观点与走势一致。", contract_id="invented", assignment_ok=False))
    result = trace_general_desk([make_snap(c)], [], VIEW, settings("zh"), llm)
    assert isinstance(result, DeskTrace)
    assert result.call.method == "json_mode" and result.call.token_source == "usage"
    assert (result.call.input_tokens, result.call.output_tokens) == (40, 8)
    assert result.output.portfolio_note == "Two caps checked." and result.output.used_llm
    before, after = result.proposal.decisions[0], result.output.decisions[0]
    assert before.contract_id is None and before.payoff is None
    assert after.action == DeskAction.OPEN and after.candidate_id == c.candidate_id
    assert after.assignment_ok and after.contract_id == c.legs[1].quote.contract_id
    assert after.payoff is not None and after.payoff.kind == c.kind
    rows = decision_changes(result.proposal, result.output, fields=("action", "candidate_id"))
    assert [r["field"] for r in rows] == ["action", "candidate_id"] and not any(r["changed"] for r in rows)
    # Omitting the fields argument continues to produce exactly the four Wheel rows.
    assert [r["field"] for r in decision_changes(result.proposal, result.output)] == ["action", "structure", "delta_bucket", "contract_id"]
    _, messages = llm.attempts[0]
    assert messages[0].content == GENERAL_SYSTEM + language_instruction("zh")
    assert f"[{c.candidate_id}]" in messages[1].content and "json" in messages[-1].content


def test_trace_rejects_invented_id_and_records_changes():
    c = make_candidate()
    result = trace_general_desk([make_snap(c)], [], VIEW, settings("en"), FakeLLM(choice(c, candidate_id="[A]")))
    assert result.output.used_llm and result.output.decisions[0].payoff is None
    rows = decision_changes(result.proposal, result.output, fields=("action", "candidate_id"))
    assert [(row["field"], row["before"], row["after"], row["changed"]) for row in rows] == [
        ("action", "OPEN", "SKIP", True), ("candidate_id", "[A]", "", True),
    ]


@pytest.mark.parametrize("lang,note", [("en", "Model decision failed"), ("zh", "模型决策失败")])
def test_failure_falls_back_without_leaking_provider_error(lang, note):
    c = make_candidate()
    llm = FakeLLM(fail_methods=("json_mode", "function_calling"))
    result = trace_general_desk([make_snap(c)], [], VIEW, settings(lang), llm)
    assert not result.output.used_llm and result.call.method == "heuristic"
    assert note in result.output.portfolio_note and result.call.error
    assert "private-provider-diagnostic" not in repr(result)
    assert result.output.decisions[0].candidate_id == c.candidate_id and result.output.decisions[0].payoff


def test_successful_retry_preserves_method_and_usage_but_not_provider_error():
    c = make_candidate()
    result = trace_general_desk([make_snap(c)], [], VIEW, settings("en"), FakeLLM(choice(c), fail_methods=("json_mode",)))
    assert result.call.method == "function_calling" and result.call.input_tokens == 40
    assert result.output.used_llm and result.call.error and "private-provider-diagnostic" not in repr(result)


def test_no_llm_has_no_call_or_tokens_and_absence_stays_localized():
    result = trace_general_desk([make_snap()], [], VIEW, settings("zh"), None)
    assert not result.output.used_llm and result.call.method == "heuristic"
    assert result.call.elapsed_ms == 0 and result.call.input_tokens is result.call.output_tokens is None
    assert result.call.error is None and result.output.decisions[0].payoff is None
    assert result.output.decisions[0].action == DeskAction.SKIP and "没有符合条件的候选" in result.output.decisions[0].why


def test_prompt_records_real_ids_and_every_economic_risk_field_and_scopes_events():
    c = make_candidate()
    c.strategy_score = StrategyScore(total=72, pop=71, reward_risk=55, move=80, iv_fit=60, liquidity=90,
                                     hist_breach_rate=.120, hist_breach_samples=46)
    c.pop = .71
    c.warnings = ["FOMC 2026-12-09 in window"]
    c.legs[1].quote.iv = .45
    snap = make_snap(c)
    snap.trend_context = TrendContext(label="down")
    text = general_prompt([snap, make_snap(ticker="AMD")], [news("reduce", "NVDA")], VIEW, MarketRegime(label="caution"))
    first, second = text.split("\n\n")
    assert first == (
        "NVDA spot=125.53 iv_regime=normal trend=down market=caution\n"
        "  view: bullish; risk budget $2,000 total; cash $50,000; target price none\n"
        "  candidates:\n"
        f"  [{c.candidate_id}] family=credit exp=2026-12-25 dte=33 contracts=1\n"
        "    legs: short P115 mid=2.10 delta=0.25 iv=0.42 | long P110 mid=1.20 delta=0.17 iv=0.45\n"
        "    net=+0.900/sh max_profit=$90 max_loss=$410 breakevens=114.10 pop=0.71 capital=$420\n"
        "    risk_required=$420 at quoted bid/ask\n"
        "    score=72 (pop 71, rr 55, move 80, iv 60, liq 90) hist_breach=0.120 ratio_to_delta=0.48 hist_breach_elevated=no\n"
        "    blocked=no warnings=FOMC 2026-12-09 in window\n"
        "  events:\n    reduce/gap Named catalyst"
    )
    assert "AMD" in second and "Named catalyst" not in second and "events:\n    none" in second


@pytest.mark.parametrize("kind,rate,fragment", [
    (K.BEAR_CALL_SPREAD, .375, "hist_breach=0.375 ratio_to_delta=1.50 hist_breach_elevated=yes"),
    (K.BEAR_CALL_SPREAD, .370, "hist_breach=0.370 ratio_to_delta=1.48 hist_breach_elevated=no"),
    (K.BEAR_CALL_SPREAD, None, "hist_breach=n/a ratio_to_delta=n/a hist_breach_elevated=n/a"),
    (K.BULL_CALL_SPREAD, .5, "hist_breach=n/a ratio_to_delta=n/a hist_breach_elevated=n/a"),
])
def test_prompt_uses_credit_short_delta_only_and_preserves_block_reasons(kind, rate, fragment):
    c = make_candidate(kind)
    c.legs.reverse()  # Do not assume the short is always first.
    c.blocked_reasons = ["Earnings before expiry"]
    c.strategy_score = StrategyScore(total=72, liquidity=90, hist_breach_rate=rate)
    text = general_prompt([make_snap(c)], [], VIEW)
    assert fragment in text and "blocked=yes: Earnings before expiry" in text
    assert "pop n/a, rr n/a, move n/a, iv n/a, liq 90" in text


def test_prompt_explains_missing_data_and_unbounded_upside_without_synthetic_limits():
    c = make_candidate(K.LEAPS_CALL)
    snap = make_snap(c)
    snap.iv_context = None
    c.pop = None
    text = general_prompt([snap], [], VIEW.model_copy(update={"target_price": 150.5}), None)
    assert "iv_regime=unknown trend=unknown market=unknown" in text
    assert "target price $150.50" in text and "max_profit=unbounded" in text
    assert "pop=n/a" in text and "score=n/a" in text and "hist_breach_elevated=n/a" in text
