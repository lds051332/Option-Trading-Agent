from datetime import date

import pytest

from option_desk.schemas import StrategyKind as Kind, Variant
from option_desk.strategy.engine import build_candidate
from option_desk.strategy.term import term_curves
from tests.test_phase3_valuation import reference
from tests.test_strategy_engine import CALL, LONG, PUT, SHORT, _leg

TODAY = date(2026, 9, 4)


def pair(right=CALL, far_strike=100, debit=2.25):
    return [_leg(SHORT, right, 100, 3, dte=21, iv=.38),
            _leg(LONG, right, far_strike, 3 + debit, dte=63, iv=.31)]


def curves(legs, **changes):
    params = dict(as_of=TODAY, spot=101.375, contracts=3, multiplier=50, x_min=0, x_max=183,
                  r=.051, q=.017)
    return term_curves(legs, **(params | changes))


@pytest.mark.parametrize("right", [CALL, PUT])
@pytest.mark.parametrize("strike", [95, 100, 105])
def test_each_plot_point_and_each_root_match_independent_bs(right, strike):
    legs = pair(right, strike)
    result = curves(legs[::-1])
    assert result.kind == (Kind.CALENDAR if strike == 100 else Kind.DIAGONAL)
    assert result.far_expiry == legs[1].quote.expiry
    assert result.today.date == TODAY and result.front.date == legs[0].quote.expiry
    assert [p.spot for p in result.today.points] == [p.spot for p in result.front.points]
    for curve, elapsed in [(result.today, 0), (result.front, 21)]:
        spots = [p.spot for p in curve.points]
        assert sorted(set(spots)) == spots
        assert {0, 183, 100, strike, 101.375, *curve.breakevens} <= set(spots)

        def exact(s):
            near = reference(right, s, 100, 21 - elapsed, .38, .051, .017)
            far = reference(right, s, strike, 63 - elapsed, .31, .051, .017)
            return 150 * (-2.25 + far - near)

        for point in curve.points:
            assert point.pnl == pytest.approx(exact(point.spot), abs=.005001)
        for root in curve.breakevens:
            assert exact(root) == pytest.approx(0, abs=1e-6)
        assert all(not any(a < root < b for root in curve.breakevens)
                   for a, b in zip(spots, spots[1:]))  # roots are part of the plot
        assert not any(exact(a) * exact(b) < 0 and min(abs(exact(a)), abs(exact(b))) > 1e-6
                       for a, b in zip(spots, spots[1:]))
    if strike == 100:
        assert len(result.front.breakevens) == 2
        assert result.front.breakevens[0] < 100 < result.front.breakevens[1]


def test_no_artificial_roots_when_chart_is_flat_to_the_cent():
    # Far call almost exactly offsets the debit at the kink. Rounding early invents a root.
    peak = reference(CALL, 100, 100, 42, .31, .051, .017)
    negative = curves(pair(debit=peak + .000001))
    assert max(p.pnl for p in negative.front.points) == 0
    assert negative.front.breakevens == []
    positive = curves(pair(debit=peak - .000001))
    left, right = positive.front.breakevens
    assert 99.999 < left < 100 < right < 100.001


def test_plot_does_not_invent_roots_outside_window_or_max_loss():
    plot = curves(pair(), x_min=99, x_max=102)
    assert plot.front.breakevens == []
    assert "max_loss" not in plot.model_dump() and "max_profit" not in plot.model_dump()
    assert type(plot).model_validate_json(plot.model_dump_json()) == plot


@pytest.mark.parametrize("change", [
    {"side": SHORT}, {"ratio": 2}, {"right": PUT},
    {"quote": {"ticker": "TSLA"}}, {"quote": {"dte": 62}},
    {"quote": {"contract_id": ""}}, {"quote": {"iv": 0}},
    {"quote": {"expiry": pair()[0].quote.expiry, "dte": 21}},
    {"quote": {"contract_id": pair()[0].quote.contract_id}},
])
def test_invalid_pair_rejected(change):
    legs = pair()
    if "quote" in change:
        change = {"quote": legs[1].quote.model_copy(update=change["quote"])}
    legs[1] = legs[1].model_copy(update=change)
    with pytest.raises(ValueError):
        curves(legs)


@pytest.mark.parametrize("change", [
    {"x_min": -1}, {"x_max": float("inf")}, {"x_max": 101}, {"spot": 0},
    {"as_of": date(2026, 9, 3)}, {"x_min": 100.5}, {"contracts": 0},
])
def test_inconsistent_window_or_dates(change):
    with pytest.raises(ValueError):
        curves(pair(), **change)


@pytest.mark.parametrize("kind", [Kind.CALENDAR, Kind.DIAGONAL, Kind.BULL_CALL_SPREAD])
def test_same_expiry_builder_cannot_assign_fictitious_expiration_risk(kind):
    with pytest.raises(ValueError, match="single expiry"):
        build_candidate(ticker="NVDA", kind=kind, variant=Variant.STANDARD, legs=pair(),
                        contracts=1, spot=100, capital_required=225)


@pytest.mark.parametrize("right", [CALL, PUT])
def test_touching_zero_counts_once_and_a_narrow_profit_is_plotted(right):
    from scipy.optimize import minimize_scalar

    front_peak = reference(right, 100, 100, 42, .31, .051, .017)
    assert curves(pair(right, debit=front_peak)).front.breakevens == [100]

    def spread(x):
        return (reference(right, x, 100, 63, .31, .051, .017)
                - reference(right, x, 100, 21, .38, .051, .017))

    peak = minimize_scalar(lambda x: -spread(x), bounds=(90, 110), method="bounded").x
    tangent = curves(pair(right, debit=spread(peak))).today
    assert tangent.breakevens == pytest.approx([peak], abs=1e-5)
    narrow = curves(pair(right, debit=spread(peak) - .00011)).today
    left, right_root = narrow.breakevens
    assert left < peak < right_root
    assert max(p.pnl for p in narrow.points if left < p.spot < right_root) == .02


@pytest.mark.parametrize("operation,kwargs", [
    ("expiration_pnl", {"spot": 100, "contracts": 1}),
    ("option_pnl_per_share", {"spot": 100}),
    ("payoff_extremes", {"contracts": 1}),
    ("breakevens", {}), ("nominal_breakeven", {}), ("tail_slopes", {}),
    ("probability_of_profit", {"spot": 100}),
])
def test_single_expiry_math_rejects_mixed_legs(operation, kwargs):
    from option_desk.strategy import engine

    legs = pair()
    with pytest.raises(ValueError, match="single expiry"):
        getattr(engine, operation)(legs, engine.net_premium(legs), **kwargs)
