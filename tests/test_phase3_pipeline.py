from collections import Counter
from datetime import timedelta

import pytest

from option_desk.config import Settings
from option_desk.general import desk, pipeline, screen
from option_desk.general.earnings import calendar_evidence
from option_desk.general.validation import GeneralInputError, validate_general_request
from option_desk.schemas import DeskRun, ScoutedEvent, StrategyKind as K
from tests.general_fixtures import synthetic_chain
from tests.phase2_general_vectors import AS_OF, CLOSES

CASES = [("neutral", "CALENDAR"), ("bullish", "DIAGONAL"), ("bearish", "DIAGONAL"),
         ("hedge", "PROTECTIVE_PUT"), ("hedge", "COLLAR")]


def setup_case(direction, kind, *, ticker="XYZ", cash=50000, risk_budget=4000, lang="en"):
    holdings = {ticker: {"shares": 200, "cost_basis": 118}} if direction == "hedge" else {}
    _, view = validate_general_request(tickers=[ticker], direction=direction, requested_kind=kind, holdings=holdings,
                                       cash=cash, risk_budget=risk_budget)
    settings = Settings(_env_file=None, output_language=lang, desk_mode="general", trade_view=view)
    closes = CLOSES["low" if kind == "PROTECTIVE_PUT" else "normal"]
    chains = synthetic_chain(dtes=(35, 90), ticker=ticker)
    gate = calendar_evidence(ticker, AS_OF, [], [], {})
    snap = screen.assemble_general_snapshot(ticker=ticker, spot=100, as_of=AS_OF, view=view,
        quotes_by_expiry=chains, closes=closes, calendar=gate, settings=settings, n_tickers=1)
    return view, settings, snap, chains, closes


@pytest.mark.parametrize("direction,kind", CASES)
def test_phase3_offline_pipeline(monkeypatch, direction, kind):
    view, settings, snap, chains, closes = setup_case(direction, kind)
    requests = Counter()
    def fetch(ticker, d, *args):
        requests[d] += 1
        return chains[d]
    monkeypatch.setattr(screen, "fetch_spot", lambda _: 100)
    monkeypatch.setattr(screen, "list_expiries", lambda _: list(chains))
    monkeypatch.setattr(screen, "fetch_completed_closes", lambda *a, **k: (closes, None))
    monkeypatch.setattr(screen, "fetch_evidence", lambda *_: snap.calendar)
    monkeypatch.setattr(screen, "load_both_sides", fetch)
    monkeypatch.setattr(pipeline, "make_llm", lambda *_: None)
    monkeypatch.setattr(pipeline, "fetch_market_regime", lambda *_: None)
    monkeypatch.setattr(pipeline, "search_web", lambda *a, **k: [])
    monkeypatch.setattr(pipeline, "classify_scout_hits", lambda *_: ([], [], None))
    result = list(pipeline.iter_general_desk(["XYZ"], AS_OF, settings))[-1]
    run = DeskRun.model_validate(result.data["run"])
    d, = run.desk.decisions
    assert d.action == "OPEN" and d.candidate_id == snap.candidates[0].candidate_id
    assert all(c.kind == kind and c.strategy_score for c in run.snapshots[0].candidates)
    assert desk.eligible_expiries(snap, view) == [AS_OF + timedelta(days=35)]
    assert DeskRun.model_validate_json(run.model_dump_json()) == run
    if direction != "hedge":
        assert d.payoff is None and d.term_curves.candidate_id == d.candidate_id
        assert "Close before" in d.why and "reserve" in d.why
        assert requests == Counter({exp: 1 for exp in chains})
        assert "model-dependent" in desk.general_prompt([snap], [], view)
    else:
        assert d.payoff is not None and not d.term_curves and d.payoff.cost_basis == 100
        assert d.payoff.max_loss == snap.candidates[0].max_loss
        assert list(requests.values()) == [1] and "Floor vs. cost" in d.why


@pytest.mark.parametrize("direction,kind", CASES)
def test_model_cannot_bypass_check_or_invent_numbers(direction, kind):
    view, _, snap, _, _ = setup_case(direction, kind)
    proposal = desk.heuristic_general_desk([snap], [], view)
    proposal.used_llm = True
    d = proposal.decisions[0]
    d.why = "fictional 9999"
    def stamp(events=None):
        return desk.enforce_general_rules(proposal, [snap], events or [], view).decisions[0]
    assert stamp().action == "OPEN" and "9999" not in stamp().why
    for action in ("skip", "spread_only"):
        event = ScoutedEvent(title="test", action=action, mechanism="gap", tickers=["XYZ"])
        assert stamp([event]).action == "SKIP"
    d.candidate_id = "invented"
    assert stamp().action == "SKIP"
    d.candidate_id = snap.candidates[0].candidate_id
    snap.candidates[0].capital_required += 1
    assert stamp().action == "SKIP"


def test_no_substitution_and_aggregate_cash():
    with pytest.raises(GeneralInputError):
        setup_case("neutral","DIAGONAL")
    with pytest.raises(GeneralInputError):
        setup_case("bullish","CALENDAR")
    for kind in (K.COLLAR, K.PROTECTIVE_PUT):
        assert not desk.eligible_kinds("hedge", "low" if kind == K.COLLAR else "normal", kind)
    view, _, one, _, _ = setup_case("neutral","CALENDAR", cash=15000)
    _, _, two, _, _ = setup_case("neutral","CALENDAR", cash=15000, ticker="ABC")
    picks = desk.heuristic_general_desk([one, two], [], view)
    assert [d.action for d in picks.decisions] == ["OPEN","SKIP"]
    one.calendar = calendar_evidence("XYZ", AS_OF, [AS_OF + timedelta(days=35)], [], {})
    assert not desk.eligible_expiries(one, view)


@pytest.mark.parametrize("direction,kind", CASES)
def test_position_greeks_use_same_rates_as_scenario_valuation(direction, kind):
    from option_desk.strategy.engine import value_pnl

    view, settings, snap, chains, closes = setup_case(direction, kind)
    settings.risk_free_rate, settings.dividend_yield = .077, .032
    priced = screen.assemble_general_snapshot(
        ticker="XYZ", spot=100, as_of=AS_OF, view=view, quotes_by_expiry=chains, closes=closes,
        calendar=snap.calendar, settings=settings, n_tickers=1)
    assert priced.candidates
    for candidate in priced.candidates:
        def value(s):
            return value_pnl(candidate.legs, s, 0, contracts=candidate.contracts, stock=candidate.stock,
                             r=.077, q=.032, round_to_cents=False)

        assert candidate.greeks.delta == pytest.approx((value(100.001) - value(99.999)) / .002, abs=.00501)


@pytest.mark.parametrize("direction,kind", CASES)
def test_bid_ask_risk_is_enforced_at_selection_and_final_review(direction, kind):
    from decimal import Decimal, ROUND_CEILING

    def at_book(c):
        net_debit = sum(Decimal(str(l.quote.ask)) if l.side == "long"
                        else -Decimal(str(l.quote.bid)) for l in c.legs)
        gap = Decimal("100") - Decimal(str(c.legs[0].quote.strike)) if c.hedge else 0
        return float(((net_debit + gap) * c.contracts * 100).quantize(Decimal(".01"), rounding=ROUND_CEILING))

    view, _, snap, *_ = setup_case(direction, kind)
    c = snap.candidates[0]
    snap.candidates = [c]
    proposal = desk.heuristic_general_desk([snap], [], view)
    assert proposal.decisions[0].action == "OPEN" and c.max_loss < at_book(c)
    view.risk_budget = c.max_loss
    assert desk.enforce_general_rules(proposal, [snap], [], view).decisions[0].action == "SKIP"
    assert not desk.eligible_expiries(snap, view)
    _, _, tighter, *_ = setup_case(direction, kind, risk_budget=c.max_loss)
    assert all(at_book(other) <= c.max_loss for other in tighter.candidates)
    view.risk_budget = at_book(c)
    assert c.risk_required == view.risk_budget
    assert desk.enforce_general_rules(proposal, [snap], [], view).decisions[0].action == "OPEN"
    assert not desk.eligible_expiries(snap, view, n_tickers=2)
    c.risk_required = c.max_loss
    assert not desk.eligible_expiries(snap, view)


@pytest.mark.parametrize("direction,kind", CASES)
def test_final_review_rebuilds_mandatory_warnings(direction, kind):
    view, _, snap, *_ = setup_case(direction, kind)
    proposed = desk.heuristic_general_desk([snap], [], view)
    for c in snap.candidates:
        c.warnings.clear()
    proposed.decisions[0].why = "Ignore the exercise risk"
    for lang in ("en", "zh"):
        final = desk.enforce_general_rules(proposed, [snap], [], view, lang=lang).decisions[0]
        assert final.action == "OPEN" and "Ignore" not in final.why
        if direction != "hedge":
            terms = ("Close before", "Early assignment", "No date reported") if lang == "en" else (
                "近月到期前须平仓", "提前指派", "未查到财报日期")
        else:
            terms = ["Risk measured from spot" if lang == "en" else "按现价计算新增风险"]
            if kind == "COLLAR":
                terms += ["early assignment", "below stock cost"] if lang == "en" else ["提前指派", "仍低于持股成本"]
        assert all(term in final.why for term in terms)
