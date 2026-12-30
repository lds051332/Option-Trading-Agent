from datetime import date, timedelta
from math import isfinite

import pytest

from option_desk.config import Settings
from option_desk.general.chain import pick_expiry
from option_desk.general.profiles import PROFILES
from option_desk.general.templates import build_template_candidates
from option_desk.schemas import LegSide, OptionRight, QuoteSource, StrategyKind as K, TradeView, Variant
from tests.general_fixtures import synthetic_chain


START = date(2026, 12, 1)


@pytest.fixture(scope="module")
def chains():
    return synthetic_chain()


def build(kind, quotes, *, budget=10_000, cash=10_000, target=None, lang="en"):
    view = TradeView(direction=PROFILES[kind].direction, risk_budget=max(budget, 1.0), cash=cash, target_price=target)
    return build_template_candidates(ticker="XYZ", spot=100, view=view, kind=kind, quotes=quotes,
                                     per_ticker_budget=budget, settings=Settings(output_language=lang))


@pytest.mark.parametrize("kind,right,sides,sign", [
    (K.BULL_PUT_SPREAD, "P", ("short", "long"), -1),
    (K.BEAR_CALL_SPREAD, "C", ("short", "long"), 1),
    (K.BULL_CALL_SPREAD, "C", ("long", "short"), 1),
    (K.BEAR_PUT_SPREAD, "P", ("long", "short"), -1),
    (K.LONG_CALL, "C", ("long",), 0), (K.LONG_PUT, "P", ("long",), 0), (K.LEAPS_CALL, "C", ("long",), 0),
])
def test_all_structures_and_variants(chains, kind, right, sides, sign):
    expiry = pick_expiry(list(chains), START, PROFILES[kind])
    candidates, notes = build(kind, chains[expiry])
    assert not notes
    assert [c.variant for c in candidates] == [Variant.STANDARD, Variant.CONSERVATIVE]
    for c in candidates:
        assert tuple(leg.side.value for leg in c.legs) == sides
        assert all(leg.right.value == right and leg.quote.expiry == expiry for leg in c.legs)
        assert c.max_loss is not None and isfinite(c.max_loss) and 0 < c.max_loss <= 10_000
        assert 0 < c.capital_required <= 10_000
        if sign:
            assert (c.legs[1].quote.strike - c.legs[0].quote.strike) * sign > 0
            assert c.max_profit is not None and c.max_profit > 0
        assert c.net_premium > 0 if sides[0] == "short" else c.net_premium < 0
        capital = c.max_loss if sides[0] == "short" else -c.net_premium * 100 * c.contracts
        assert c.max_loss == pytest.approx(capital, abs=0.005)
        # Raw quotes may have more precision than stored four-decimal mids.
        debit = sum(l.quote.ask if l.side == "long" else -l.quote.bid for l in c.legs)
        width = abs(c.legs[0].quote.strike - c.legs[1].quote.strike) if sides[0] == "short" else 0
        expected = (width + debit) * 100 * c.contracts
        assert c.risk_required == c.capital_required
        assert -.000001 <= c.risk_required - expected < .010001


@pytest.mark.parametrize("kind", [K.BULL_PUT_SPREAD, K.BULL_CALL_SPREAD, K.LONG_CALL])
def test_budget_and_cash_each_limit_size_and_cap_at_50(chains, kind):
    quotes = chains[START + timedelta(days=35)]
    all_, _ = build(kind, quotes, budget=1e9, cash=1e9)
    assert all_[0].contracts == 50
    loss = all_[0].risk_required / 50
    capital = all_[0].capital_required / 50
    small, _ = build(kind, quotes, budget=loss * 2.1)
    assert small[0].contracts == 2
    small, _ = build(kind, quotes, cash=capital * 3.1)
    assert small[0].contracts == 3
    for lang, expected in [("en", "max loss"), ("zh", "单张中点最大亏损")]:
        empty, notes = build(kind, quotes, budget=1, lang=lang)
        assert not empty and all(expected in note and kind.value in note for note in notes) and notes


def q(chains, strike, delta, mid, *, right=OptionRight.PUT, spread=0.10):
    # Exact, coherent NBBO, with custom deltas for adversarial chain selection.
    orig = next(q for q in chains[START + timedelta(days=35)] if q.strike == strike and q.right == right)
    return orig.model_copy(update=dict(delta=delta, mid=mid, bid=mid * (1-spread/2), ask=mid * (1+spread/2),
                                       spread_pct=spread))


@pytest.mark.parametrize("bad", [
    {"quote_source": QuoteSource.LAST}, {"bid": 0}, {"ask": 0}, {"bid": float("inf")},
    {"ask": float("nan")}, {"bid": 3, "ask": 1}, {"mid": 3}, {"mid": float("nan")},
    {"spread_pct": float("nan")}, {"spread_pct": -0.01}, {"delta": float("nan")},
    {"strike": float("inf")}, {"iv": 0}, {"bid": 1.5, "ask": 2.5, "spread_pct": 0.01},
])
def test_invalid_primary_cannot_displace_valid_nbbo(chains, bad):
    ideal = q(chains, 100, 0.50, 2, right=OptionRight.CALL).model_copy(update=bad)
    valid = q(chains, 102.5, 0.49, 1.8, right=OptionRight.CALL)
    assert build(K.LONG_CALL, [ideal])[0] == []
    candidates, _ = build(K.LONG_CALL, [ideal, valid])
    assert [c.legs[0].quote.strike for c in candidates] == [valid.strike]


def test_credit_wing_wider_limit_and_fallback(chains):
    anchor = q(chains, 95, .25, 2)
    wing = q(chains, 90, .11, .8, spread=.35)
    alternative = q(chains, 87.5, .08, .5)
    assert build(K.BULL_PUT_SPREAD, [anchor, wing])[0][0].legs[1].quote == wing
    for bad_wing in [wing.model_copy(update={"quote_source": QuoteSource.LAST}), q(chains, 90, .11, .8, spread=.351)]:
        assert not build(K.BULL_PUT_SPREAD, [anchor, bad_wing])[0]
        assert build(K.BULL_PUT_SPREAD, [anchor, bad_wing, alternative])[0][0].legs[1].quote == alternative
    assert not build(K.BULL_PUT_SPREAD, [q(chains, 95, .25, 2, spread=.201), wing])[0]


@pytest.mark.parametrize("kind,right,direction", [(K.BULL_CALL_SPREAD, OptionRight.CALL, 1),
                                                  (K.BEAR_PUT_SPREAD, OptionRight.PUT, -1)])
def test_target_price_and_invalid_target_fallback(chains, kind, right, direction):
    anchor = q(chains, 100, .50, 3, right=right)
    by_delta = q(chains, 100 + 5*direction, .25, 1.5, right=right)
    by_target = q(chains, 100 + 10*direction, .13, 1.0, right=right)
    quotes = [anchor, by_delta, by_target]
    c = build(kind, quotes, target=100 + 9*direction)[0][0]
    assert c.legs[1].quote == by_target
    c = build(kind, quotes, target=100 - 3*direction)[0][0]
    assert c.legs[1].quote == by_delta
    assert not build(kind, [anchor, by_delta.model_copy(update={"quote_source": QuoteSource.LAST})])[0]
    # Target-price short leg uses the 20% limit, not the credit-wing limit.
    wide_target = q(chains, by_target.strike, .13, 1.0, right=right, spread=.30)
    assert build(kind, [anchor, by_delta, wide_target], target=by_target.strike)[0][0].legs[1].quote == by_delta


@pytest.mark.parametrize("kind", [K.BULL_PUT_SPREAD, K.BEAR_PUT_SPREAD])
@pytest.mark.parametrize("width,price", [(0, 1), (5, 0), (5, -0.5), (5, 5), (5, 5.01)])
def test_reject_impossible_vertical(chains, kind, width, price):
    credit = kind == K.BULL_PUT_SPREAD
    primary = q(chains, 100, .25 if credit else .50, 7)
    other = q(chains, 100 - width, .10 if credit else .25, 7-price)
    assert not build(kind, [primary, other])[0]


def test_never_mix_expiries_rights_or_tickers(chains):
    anchor = q(chains, 95, .25, 2)
    wing = q(chains, 90, .10, .8)
    for invalid in [{"expiry": anchor.expiry + timedelta(days=7), "dte": 42}, {"right": OptionRight.CALL}, {"ticker": "ABC"}]:
        assert not build(K.BULL_PUT_SPREAD, [anchor, wing.model_copy(update=invalid)])[0]


def test_same_strikes_keep_only_standard(chains):
    both = q(chains, 95, .21, 2)
    wing = q(chains, 90, .05, .8)
    assert [c.variant for c in build(K.BULL_PUT_SPREAD, [both, wing])[0]] == [Variant.STANDARD]


@pytest.mark.parametrize("limit", ["cash", "budget"])
def test_bear_put_spread_sizes_to_natural_entry_and_rechecks_tampering(chains, limit):
    from option_desk.general.structures import valid_directional_candidate

    def put(k, delta, bid, ask):
        mid = (bid + ask) / 2
        return q(chains, 100, delta, mid).model_copy(update={
            "strike": k, "bid": bid, "ask": ask, "contract_id": f"XYZ-P-{k}",
        })

    quotes = [put(140, .50, 10.20, 10.40), put(125, .25, 4.20, 4.40)]
    rows, _ = build(K.BEAR_PUT_SPREAD, quotes, **{limit: 6000})
    c = rows[0]
    assert c.contracts == 9 and c.net_premium == -6
    assert c.max_loss == 5400 and c.risk_required == c.capital_required == 5580
    assert valid_directional_candidate(c, START)
    for change in ({"risk_required": c.max_loss}, {"capital_required": c.max_loss}, {"risk_required": None}):
        assert not valid_directional_candidate(c.model_copy(update=change), START)
    assert build(K.BEAR_PUT_SPREAD, quotes, **{limit: 6200})[0][0].contracts == 10
    assert not build(K.BEAR_PUT_SPREAD, quotes, **{limit: 619.99})[0]
