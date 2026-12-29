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


@pytest.mark.parametrize("total,expected", [(900.30, 1), (900.29, 0)])
def test_cent_boundary_after_splitting_three_ways(total, expected):
    view = TradeView(direction="volatile", requested_kind="LONG_STRANGLE", cash=5000, risk_budget=total)
    call = fixed_quote(ROWS[5], bid=1.511, ask=1.591, mid=1.551)
    snap = assemble_general_snapshot(
        ticker="XYZ", as_of=AS_OF, spot=100, view=view,
        quotes_by_expiry={EXPIRY: [fixed_quote(ROWS[2]), call]}, closes=CLOSES["normal"],
        calendar=calendar_evidence("XYZ", AS_OF, [], [], {}), settings=Settings(), n_tickers=3)
    assert [c.max_loss for c in snap.candidates] == [300.10] * expected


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
