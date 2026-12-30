"""Independent regressions for the final financial checks, including partial data."""
import pytest

from option_desk.config import Settings
from option_desk.general.desk import heuristic_general_desk
from option_desk.general.earnings import calendar_evidence
from option_desk.general.screen import assemble_general_snapshot
from option_desk.schemas import TradeView
from tests.phase2_general_vectors import AS_OF, CLOSES, EXPIRY, ROWS, fixed_quote
from tests.test_general_desk import make_snap, proposal, stamp
from tests.test_two_sided_desk import pair


@pytest.mark.parametrize("total,expected", [(924.30, 1), (924.29, 0), (900.30, 0)])
def test_cent_boundary_after_splitting_three_ways(total, expected):
    view = TradeView(direction="volatile", requested_kind="LONG_STRANGLE", cash=5000, risk_budget=total)
    call = fixed_quote(ROWS[5], bid=1.511, ask=1.591, mid=1.551)
    snap = assemble_general_snapshot(
        ticker="XYZ", as_of=AS_OF, spot=100, view=view,
        quotes_by_expiry={EXPIRY: [fixed_quote(ROWS[2]), call]}, closes=CLOSES["normal"],
        calendar=calendar_evidence("XYZ", AS_OF, [], [], {}), settings=Settings(), n_tickers=3)
    assert [c.max_loss for c in snap.candidates] == [300.10] * expected
    assert [c.risk_required for c in snap.candidates] == [308.10] * expected


def test_overweight_candidate_cannot_use_skipped_tickers_share():
    view, snap = pair()
    c = snap.candidates[0]
    assert c.max_loss == 1800 and view.risk_budget == 2000
    snap.candidates = [c]
    snaps = [snap, make_snap(ticker="AMD")]
    for desk in (stamp([proposal(c)], snaps, view=view), heuristic_general_desk(snaps, [], view)):
        assert [d.action for d in desk.decisions] == ["SKIP", "SKIP"]


def test_failed_screen_cannot_increase_allocation(monkeypatch):
    from option_desk.general import pipeline

    view, snap = pair()
    snap.candidates = snap.candidates[:1]

    def screen(name, *_):
        if name != snap.ticker:
            raise ValueError("offline outage")
        return snap

    monkeypatch.setattr(pipeline, "make_llm", lambda *_: None)
    monkeypatch.setattr(pipeline, "fetch_market_regime", lambda *_: None)
    monkeypatch.setattr(pipeline, "screen_general", screen)
    monkeypatch.setattr(pipeline, "search_web", lambda *a, **kw: [])
    events = list(pipeline.iter_general_desk(["XYZ", "AMD"], AS_OF, Settings(trade_view=view)))
    assert [d["action"] for d in events[-1].data["run"]["desk"]["decisions"]] == ["SKIP", "SKIP"]
    assert "scout_search_started" not in [e.type for e in events]


def test_iron_credit_equal_to_narrow_wing_is_not_two_distinct_crossings():
    from option_desk.general.structures import leg_error
    from tests.phase2_general_vectors import VECTORS

    legs = VECTORS["condor"].legs()
    legs[0].quote.strike = 87.10
    legs[1].quote = fixed_quote(ROWS[1], bid=2.66, mid=2.70, ask=2.74)
    # Net 2.70 - 0.50 + 1.10 - 0.40 = 2.90, exactly the put wing.
    # The entire left tail is flat at zero. It is not a distinct crossing.
    assert leg_error("IRON_CONDOR", legs, "XYZ", 100, AS_OF, EXPIRY) == "credit"
    legs[1].quote = fixed_quote(ROWS[1], bid=2.65, mid=2.69, ask=2.73)
    assert leg_error("IRON_CONDOR", legs, "XYZ", 100, AS_OF, EXPIRY) is None


def test_payoff_grid_against_independent_piecewise_formulas():
    from decimal import Decimal
    from random import Random

    from option_desk.strategy.engine import breakevens, expiration_pnl, net_premium, payoff_extremes
    from tests.phase2_general_vectors import VECTORS

    rng = Random(526)
    for name in ("condor", "butterfly", "strangle", "straddle"):
        legs = VECTORS[name].legs()
        iron = len(legs) == 4
        for _ in range(25):
            qty = rng.randint(1, 50)
            left, right = [Decimal(rng.randrange(250, 751)) / 100 for _ in range(2)]
            a, b = (90, 110) if name in ("condor", "strangle") else (100, 100)
            amount = Decimal(rng.randrange(5, 245)) / 100
            ks = [a-left, a, b, b+right] if iron else [a, b]
            mids = [1, 1+amount/2, 1+amount/2, 1] if iron else [amount/2, amount/2]
            for leg, strike, mid in zip(legs, ks, mids, strict=True):
                leg.quote.strike, leg.quote.mid = float(strike), float(mid)
            net = net_premium(legs)
            scale = 100 * qty
            roots = [a-amount, b+amount]
            assert breakevens(legs, net) == pytest.approx(list(map(float, roots)), abs=1e-8)
            expected = (float(amount*scale), float((max(left, right)-amount)*scale)) if iron else (
                None, float(amount*scale))
            assert payoff_extremes(legs, net, contracts=qty) == expected
            for s in (0, *ks, *roots, 100, 500, Decimal(rng.randrange(8000, 12000))/100):
                pnl = (amount - min(left, max(0, a-s)) - min(right, max(0, s-b))
                       if iron else max(0, a-s) + max(0, s-b) - amount)
                assert expiration_pnl(legs, net, float(s), contracts=qty) == float(pnl * scale)


@pytest.mark.parametrize("defect", ["two_buys", "stale_roots", "no_bid", "id_collision",
                                    "wrong_direction", "too_many", "out_of_term"])
def test_directional_recheck_before_scout_and_final_approval(defect):
    from option_desk.general.desk import eligible_expiries
    from option_desk.schemas import LegSide, StrategyKind as K
    from option_desk.strategy.engine import build_candidate
    from tests.test_general_desk import VIEW, make_candidate, AS_OF as day

    c = make_candidate(K.BULL_CALL_SPREAD)
    qty = 1
    if defect == "two_buys":
        c.legs[1].side = LegSide.LONG
    if defect == "wrong_direction":
        c.legs[1].quote.strike = 120
    if defect == "no_bid":
        c.legs[1].quote.bid = 0
    if defect == "id_collision":
        c.legs[1].quote.contract_id = c.legs[0].quote.contract_id
    if defect == "too_many":
        qty = 51
    if defect == "out_of_term":
        for leg in c.legs:
            leg.quote.dte = 7
            leg.quote.expiry = day.replace(day=29)
    c = build_candidate(ticker=c.ticker, kind=c.kind, variant=c.variant, legs=c.legs, contracts=qty,
                        spot=125.53, capital_required=0)
    c.capital_required = c.max_loss
    if defect == "stale_roots":
        c.breakevens = [42]
    snap = make_snap(c)
    view = VIEW.model_copy(update={"risk_budget": 30000})
    assert stamp([proposal(c)], [snap], view=view).decisions[0].action == "SKIP"
    assert not eligible_expiries(snap, view)
