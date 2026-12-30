"""Offline unit tests: fixed quotes, calendar and news; no screener or network."""

from datetime import date, datetime, timedelta, timezone

import pytest

from option_desk.general.desk import (
    _Allocation, attach_general_payoffs, enforce_general_rules, general_reduce, heuristic_general_desk,
)
from option_desk.schemas import (
    CalendarGate, ContractQuote, DeskAction, DeskOutput, EventAction, IvContext, IvRegime,
    LegSide, MarketRegime, OptionLeg, OptionRight, ScoutedEvent, SoftMacroEvent,
    StrategyKind as K, StrategyScore, Structure, TickerDecision, TickerSnapshot, TradeView,
    TrendContext, Variant,
)
from option_desk.strategy.engine import build_candidate

AS_OF = date(2026, 11, 22)
EXPIRY = date(2026, 12, 25)
VIEW = TradeView(direction="bullish", risk_budget=2_000, cash=50_000)


def make_candidate(kind=K.BULL_PUT_SPREAD, variant=Variant.STANDARD, ticker="NVDA", expiry=EXPIRY):
    if kind == K.LEAPS_CALL and expiry == EXPIRY:
        expiry = AS_OF + timedelta(days=450)
    specs = {
        K.BULL_PUT_SPREAD: [("short", "P", 115, 2.10, .25), ("long", "P", 110, 1.20, .17)],
        K.BEAR_CALL_SPREAD: [("short", "C", 130, 2.10, .25), ("long", "C", 135, 1.20, .17)],
        K.BULL_CALL_SPREAD: [("long", "C", 125, 3., .50), ("short", "C", 130, 1., .25)],
        K.BEAR_PUT_SPREAD: [("long", "P", 125, 3., .50), ("short", "P", 120, 1., .25)],
        K.LONG_CALL: [("long", "C", 125, 3., .5)], K.LONG_PUT: [("long", "P", 125, 3., .5)],
        K.LEAPS_CALL: [("long", "C", 110, 17., .7)],
    }[kind]
    legs = [OptionLeg(
        side=LegSide(side), right=OptionRight(right), quote=ContractQuote(
            contract_id=f"{ticker}-{expiry}-{right}-{strike}", ticker=ticker, expiry=expiry,
            dte=(expiry - AS_OF).days, strike=strike, bid=mid-.05, ask=mid+.05, mid=mid,
            iv=.42, delta=delta, spread_pct=.05, right=OptionRight(right),
        ),
    ) for side, right, strike, mid, delta in specs]
    c = build_candidate(ticker=ticker, kind=kind, variant=variant, legs=legs, contracts=1,
                        spot=125.53, capital_required=1.)
    c.capital_required = c.risk_required = c.max_loss + 5 * len(c.legs)
    return c


def make_snap(*candidates, ticker="NVDA", regime=IvRegime.NORMAL):
    return TickerSnapshot(
        ticker=ticker, spot=125.53, as_of=AS_OF, fetched_at=datetime(2026, 11, 22, tzinfo=timezone.utc),
        calendar=CalendarGate(ticker=ticker, hard_skip=False, holding_start=AS_OF, holding_end=EXPIRY),
        mode="general", iv_context=IvContext(regime=regime), candidates=list(candidates),
    )


def news(action, *tickers):
    return ScoutedEvent(tickers=list(tickers), title="Named catalyst", action=action, mechanism="gap")


def proposal(c, **kw):
    fields = dict(ticker=c.ticker, action="OPEN", candidate_id=c.candidate_id, why="model reason")
    return TickerDecision(**{**fields, **kw})


def stamp(decisions, snaps, events=(), view=VIEW, lang="en"):
    return enforce_general_rules(DeskOutput(decisions=decisions, used_llm=True, portfolio_note="model note"),
                                 snaps, list(events), view, lang)


def test_unknown_duplicate_and_missing_decisions():
    c = make_candidate()
    out = stamp([proposal(c, ticker="OTHER"), proposal(c), proposal(c, action="CLOSE_EARLY")],
                [make_snap(c), make_snap(ticker="AMD")])
    assert [d.ticker for d in out.decisions] == ["NVDA", "AMD"]
    assert out.decisions[0].action == DeskAction.OPEN
    assert out.decisions[1].action == DeskAction.SKIP
    assert "no decision" in out.decisions[1].why
    assert out.portfolio_note == "model note" and out.used_llm


@pytest.mark.parametrize("action,reason", [("CLOSE_EARLY", "no position"), ("SKIP", "model reason")])
def test_close_rejected_or_skip_preserved_and_stale_fields_removed(action, reason):
    c = make_candidate()
    d = stamp([proposal(c, action=action, contract_id="stale", delta_bucket="standard", structure="CSP")],
              [make_snap(c)]).decisions[0]
    assert d.action == DeskAction.SKIP and reason in d.why
    assert (d.candidate_id, d.contract_id, d.structure, d.delta_bucket, d.payoff) == (None,)*5


@pytest.mark.parametrize("invented", [None, "?", "NVDA-BULL_PUT_SPREAD-standard"])
def test_candidate_match_does_not_repair_invented_or_truncated_ids(invented):
    c = make_candidate()
    d = stamp([proposal(c, candidate_id=invented)], [make_snap(c)]).decisions[0]
    assert d.action == DeskAction.SKIP and "does not exist" in d.why


@pytest.mark.parametrize("kind", [K.BULL_PUT_SPREAD, K.BULL_CALL_SPREAD, K.LEAPS_CALL])
def test_canonical_id_structure_short_leg_or_first_leg(kind):
    c = make_candidate(kind)
    d = stamp([proposal(c, candidate_id=f" {c.candidate_id.swapcase()} ", structure="CSP", delta_bucket="standard",
                        contract_id="fabricated")], [make_snap(c)]).decisions[0]
    assert d.action == DeskAction.OPEN and d.candidate_id == c.candidate_id
    assert d.structure == (Structure.BULL_PUT_SPREAD if kind == K.BULL_PUT_SPREAD else None)
    assert d.contract_id == (c.legs[1] if kind == K.BULL_CALL_SPREAD else c.legs[0]).quote.contract_id
    assert d.delta_bucket is None and d.assignment_ok


def test_blocked_reasons_before_direction_news_and_sizing():
    c = make_candidate(K.LONG_PUT)
    c.blocked_reasons = ["Blocked by earnings", "Second reason"]
    c.contracts = 0
    d = stamp([proposal(c)], [make_snap(c)], [news("skip", c.ticker)]).decisions[0]
    assert d.action == DeskAction.SKIP and d.why == "; ".join(c.blocked_reasons)


@pytest.mark.parametrize("kind", [K.LONG_PUT, K.LONG_CALL])
def test_live_direction_iv_matrix_overrides_snapshot_and_precedes_news(kind):
    c = make_candidate(kind)
    d = stamp([proposal(c)], [make_snap(c)], [news("skip", c.ticker)]).decisions[0]
    assert d.action == DeskAction.SKIP and "not eligible" in d.why


@pytest.mark.parametrize("kind,regime,action,expected", [
    (K.BULL_CALL_SPREAD, IvRegime.NORMAL, "skip", DeskAction.SKIP),
    (K.LONG_CALL, IvRegime.LOW, "spread_only", DeskAction.SKIP),
    (K.LEAPS_CALL, IvRegime.NORMAL, "spread_only", DeskAction.SKIP),
    (K.BULL_CALL_SPREAD, IvRegime.NORMAL, "spread_only", DeskAction.OPEN),
    (K.BULL_PUT_SPREAD, IvRegime.NORMAL, "spread_only", DeskAction.OPEN),
])
def test_news_restrictions_do_not_cross_tickers(kind, regime, action, expected):
    a, b = make_candidate(kind), make_candidate(kind, ticker="AMD")
    snaps = [make_snap(a, regime=regime), make_snap(b, ticker="AMD", regime=regime)]
    # Only one LEAPS ($1,700) fits the default budget; allow both to isolate news.
    view = TradeView(direction="bullish", risk_budget=5_000, cash=50_000)
    events = [news(action, a.ticker)]
    for out in (stamp([proposal(a), proposal(b)], snaps, events, view), heuristic_general_desk(snaps, events, view)):
        assert [d.action for d in out.decisions] == [expected, DeskAction.OPEN]
        if expected == DeskAction.SKIP:
            assert events[0].title in out.decisions[0].why


@pytest.mark.parametrize("field,value", [
    ("contracts", 0), ("max_loss", None), ("max_loss", 0.), ("max_loss", -1.),
    ("max_loss", float("inf")), ("max_loss", float("nan")), ("capital_required", 0.),
    ("capital_required", -1.), ("capital_required", float("nan")), ("capital_required", float("inf")),
])
def test_empty_or_invalid_size_refused_before_portfolio_arithmetic(field, value):
    c = make_candidate()
    setattr(c, field, value)
    snap = make_snap(c)
    for d in (stamp([proposal(c)], [snap]).decisions[0], heuristic_general_desk([snap], [], VIEW).decisions[0]):
        assert d.action == DeskAction.SKIP and d.candidate_id is None
        assert ("contract" if field == "contracts" else "finite and positive") in d.why


@pytest.mark.parametrize("limit", ["cash", "risk_budget"])
def test_respects_both_totals_in_proposal_order_and_does_not_charge_refusals(limit):
    candidates = []
    # Use real leg economics for the same penny-boundary allocation test.
    for ticker, cost in zip(("NVDA", "AMD", "MSFT", "TSLA"), (.10, 1., .20, .01)):
        legs = make_candidate(K.LONG_CALL, ticker=ticker).legs
        legs[0].quote.bid = legs[0].quote.ask = legs[0].quote.mid = cost / 100
        candidates.append(build_candidate(ticker=ticker, kind=K.LONG_CALL, variant=Variant.STANDARD,
                                          legs=legs, contracts=1, spot=125.53, capital_required=cost))
        candidates[-1].risk_required = cost
    snaps = [make_snap(c, ticker=c.ticker, regime=IvRegime.LOW) for c in candidates]
    view = VIEW.model_copy(update={limit: .30})
    expected = [DeskAction.OPEN, DeskAction.SKIP, DeskAction.OPEN, DeskAction.SKIP]
    # Exercise the original aggregate penny boundary independently of the per-symbol limit.
    ledger = _Allocation(view)
    accepted = []
    for c in candidates:
        if ledger.fits(c):
            ledger.spend(c)
            accepted.append(DeskAction.OPEN)
        else:
            accepted.append(DeskAction.SKIP)
    assert accepted == expected
    if limit == "risk_budget":
        # At $0.075 each, only the last $0.01 candidate also fits its own slice.
        expected = [DeskAction.SKIP, DeskAction.SKIP, DeskAction.SKIP, DeskAction.OPEN]
    ruled = stamp([proposal(c) for c in candidates], snaps[::-1], view=view)
    heuristic = heuristic_general_desk(snaps, [], view)
    for out in (ruled, heuristic):
        assert {d.ticker: d.action for d in out.decisions} == dict(zip([c.ticker for c in candidates], expected))
        assert [d.ticker for d in out.decisions] == [s.ticker for s in (snaps[::-1] if out is ruled else snaps)]
        assert all("budget" in d.why for d in out.decisions if d.action == DeskAction.SKIP)


@pytest.mark.parametrize("signal", ["trend_down", "trend_up", "caution", "risk_off", "news", "CPI", "NFP", "PCE", "FOMC", "breach", "earnings"])
def test_each_reduce_signal_prefers_conservative_never_forces_skip(signal):
    kind = K.LONG_CALL if signal == "earnings" else K.BEAR_CALL_SPREAD if signal == "trend_up" else K.BULL_PUT_SPREAD
    std, cons = make_candidate(kind), make_candidate(kind, Variant.CONSERVATIVE)
    snap = make_snap(std, cons, regime=IvRegime.LOW if signal == "earnings" else IvRegime.HIGH)
    view = TradeView(direction="bearish" if signal == "trend_up" else "bullish", risk_budget=2_000, cash=50_000)
    events, market = [], None
    if signal.startswith("trend_"):
        snap.trend_context = TrendContext(label=signal.removeprefix("trend_"))
    elif signal in ("caution", "risk_off"):
        market = MarketRegime(label=signal)
    elif signal == "news":
        events = [news(EventAction.REDUCE, "NVDA")]
    elif signal == "FOMC":
        snap.calendar.fomc_dates = [EXPIRY]
    elif signal == "earnings":
        snap.calendar.earnings_dates = [AS_OF]
    elif signal == "breach":
        std.strategy_score = StrategyScore(total=80, liquidity=90, hist_breach_rate=.375, hist_breach_samples=65)
        std.legs.reverse()  # Anchor on the short, not the first leg.
    else:
        snap.calendar.soft_macros = [SoftMacroEvent(kind=signal, name=signal, event_date=AS_OF)]
    reasons = general_reduce(snap, std, market, view, events)
    assert reasons
    for options, pick in (([std, cons], cons), ([std], std)):
        snap.candidates = options
        d = heuristic_general_desk([snap], events, view, "en", market).decisions[0]
        assert d.action == DeskAction.OPEN and d.candidate_id == pick.candidate_id
        assert all(reason in d.why for reason in reasons)


@pytest.mark.parametrize("direction,long_kind,debit_kind", [("bullish", K.LONG_CALL, K.BULL_CALL_SPREAD), ("bearish", K.LONG_PUT, K.BEAR_PUT_SPREAD)])
def test_prefers_debit_only_for_earnings_in_single_window(direction, long_kind, debit_kind):
    single, debit = make_candidate(long_kind), make_candidate(debit_kind)
    snap = make_snap(debit, single, regime=IvRegime.LOW)
    view = TradeView(direction=direction, risk_budget=2_000, cash=50_000)
    for earnings, pick in (([], single), ([EXPIRY + timedelta(days=1)], single), ([AS_OF - timedelta(days=1)], single), ([EXPIRY], debit)):
        snap.calendar.earnings_dates = earnings
        d = heuristic_general_desk([snap], [], view, "zh").decisions[0]
        assert d.candidate_id == pick.candidate_id
        if pick == debit:
            assert "优先借方价差" in d.why
    # If the preferred debit isn't available, earnings by itself still doesn't force SKIP.
    debit.blocked_reasons = ["test veto"]
    assert heuristic_general_desk([snap], [], view).decisions[0].candidate_id == single.candidate_id


def test_bearish_market_caution_other_ticker_news_out_of_window_macro_are_not_reductions():
    c = make_candidate(K.BEAR_CALL_SPREAD)
    snap = make_snap(c, regime=IvRegime.HIGH)
    snap.calendar.fomc_dates = [EXPIRY + timedelta(days=1)]
    view = TradeView(direction="bearish", risk_budget=2_000, cash=50_000)
    assert not general_reduce(snap, c, MarketRegime(label="risk_off"), view, [news("reduce", "AMD")])


def test_can_fall_back_to_other_variant_or_kind_when_default_does_not_fit():
    other, std, cons = make_candidate(K.BULL_PUT_SPREAD), make_candidate(K.BULL_CALL_SPREAD), make_candidate(K.BULL_CALL_SPREAD, Variant.CONSERVATIVE)
    snap = make_snap(other, cons, std)
    for too_expensive, expected in (([], std), ([std], cons), ([std, cons], other)):
        for candidate in too_expensive:
            candidate.capital_required = VIEW.cash + 1
        assert heuristic_general_desk([snap], [], VIEW).decisions[0].candidate_id == expected.candidate_id


@pytest.mark.parametrize("lang,blocked,missing,not_open", [("en", "All candidates are blocked", "No eligible candidates", "no decision"),
                                                         ("zh", "全部候选均被阻止", "没有符合条件的候选", "没有给出")])
def test_explicit_absence_reasons_and_earnings_block_in_both_languages(lang, blocked, missing, not_open):
    c = make_candidate()
    c.blocked_reasons = ["财报" if lang == "zh" else "Earnings on expiry"]
    d = heuristic_general_desk([make_snap(c)], [], VIEW, lang).decisions[0]
    assert d.action == DeskAction.SKIP and blocked in d.why and c.blocked_reasons[0] in d.why
    empty = make_snap()
    empty.notes = ["预算不足" if lang == "zh" else "Budget insufficient for 1 contract."]
    d = heuristic_general_desk([empty], [], VIEW, lang).decisions[0]
    assert d.action == DeskAction.SKIP and missing in d.why and empty.notes[0] in d.why
    assert not_open in stamp([], [empty], lang=lang).decisions[0].why


def test_attachment_uses_selected_candidate_not_delta_bucket_and_leaves_proposal_alone():
    c = make_candidate(K.BULL_CALL_SPREAD)
    snap = make_snap(c)
    proposed = stamp([proposal(c)], [snap])
    attached = attach_general_payoffs(proposed, [snap])
    payoff = attached.decisions[0].payoff
    assert proposed.decisions[0].payoff is None
    assert payoff is not None and payoff.kind == c.kind and payoff.spot == snap.spot
    assert payoff.max_loss == c.max_loss
    assert attach_general_payoffs(stamp([proposal(c, action="SKIP")], [snap]), [snap]).decisions[0].payoff is None
