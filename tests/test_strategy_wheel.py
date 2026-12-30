from option_desk.agents.desk import enforce_desk_rules
from option_desk.payoff import expiration_payoff
from option_desk.schemas import (
    DeltaBucket,
    DeskAction,
    DeskOutput,
    LegSide,
    OptionRight,
    StrategyKind,
    Structure,
    TickerDecision,
    Variant,
)
from option_desk.strategy.wheel import kind_for, structure_for, wheel_candidate, wheel_candidates
from tests.test_desk import _call_snap, _snap, _two_bucket_snap
from tests.test_payoff import _spread_snap


def _open(structure: Structure | None, contract_id: str, bucket: DeltaBucket = DeltaBucket.STANDARD) -> DeskOutput:
    return DeskOutput(
        decisions=[
            TickerDecision(
                ticker="NVDA",
                action=DeskAction.OPEN,
                structure=structure,
                delta_bucket=bucket,
                contract_id=contract_id,
                why="test",
            )
        ]
    )


def test_put_desk_lists_csp_and_spread_per_bucket():
    ids = [c.candidate_id for c in wheel_candidates(_spread_snap())]
    assert ids == ["NVDA-CSP-standard-20260911", "NVDA-BULL_PUT_SPREAD-standard-20260911"]
    two = [(c.kind, c.variant) for c in wheel_candidates(_two_bucket_snap())]
    assert two == [(StrategyKind.CSP, Variant.STANDARD), (StrategyKind.CSP, Variant.CONSERVATIVE)]


def test_csp_candidate_carries_bucket_numbers():
    cand = wheel_candidate(_snap("NVDA"), DeltaBucket.STANDARD, Structure.CSP)
    assert cand is not None
    assert [(leg.side, leg.right, leg.quote.strike) for leg in cand.legs] == [(LegSide.SHORT, OptionRight.PUT, 160)]
    assert cand.contracts == 3
    assert cand.capital_required == 48000
    assert cand.assignment_cash == 48000
    assert cand.net_premium == 1.05
    assert cand.breakevens == [158.95]
    assert cand.max_profit == 315 and cand.max_loss == 47685
    assert cand.greeks is not None and cand.greeks.delta > 0


def test_spread_candidate_uses_net_credit_and_capped_capital():
    cand = wheel_candidate(_spread_snap(), DeltaBucket.STANDARD, Structure.BULL_PUT_SPREAD)
    assert cand is not None
    assert [leg.side for leg in cand.legs] == [LegSide.SHORT, LegSide.LONG]
    assert cand.contracts == 2
    assert cand.net_premium == 0.8
    assert cand.capital_required == 1840
    assert cand.max_loss == 1840
    assert cand.assignment_cash is None


def test_covered_call_candidate_holds_stock_and_infers_call_right():
    snap = _call_snap()
    assert snap.buckets[DeltaBucket.STANDARD].csp.right is None
    cand = wheel_candidate(snap, DeltaBucket.STANDARD, Structure.COVERED_CALL)
    assert cand is not None
    assert cand.legs[0].right is OptionRight.CALL
    assert cand.stock is not None and cand.stock.cost_basis == 170
    assert cand.shares_required == 300
    assert cand.capital_required == 0
    assert cand.breakevens == [168.95]


def test_desk_mode_limits_structures():
    assert wheel_candidate(_call_snap(), DeltaBucket.STANDARD, Structure.CSP) is None
    assert wheel_candidate(_snap("NVDA"), DeltaBucket.STANDARD, Structure.COVERED_CALL) is None
    assert wheel_candidate(_snap("NVDA"), DeltaBucket.STANDARD, Structure.BULL_PUT_SPREAD) is None
    assert wheel_candidate(_snap("NVDA"), DeltaBucket.CONSERVATIVE, Structure.CSP) is None


def test_structure_kind_roundtrip():
    for structure in Structure:
        assert structure_for(kind_for(structure)) is structure
    assert structure_for(StrategyKind.IRON_CONDOR) is None


def test_expiration_payoff_refuses_kinds_without_a_structure_label():
    cand = wheel_candidate(_snap("NVDA"), DeltaBucket.STANDARD, Structure.CSP)
    assert cand is not None
    assert expiration_payoff(cand.model_copy(update={"kind": StrategyKind.IRON_CONDOR}), 180.0) is None


def test_enforcer_stamps_candidate_id_on_open_only():
    out = enforce_desk_rules(_open(Structure.CSP, "NVDA-2026-09-11-P-160"), [_snap("NVDA")], cash=55000)
    assert out.decisions[0].candidate_id == "NVDA-CSP-standard-20260911"
    skipped = enforce_desk_rules(_open(Structure.CSP, "NVDA-2026-09-11-P-999"), [_snap("NVDA")], cash=55000)
    assert skipped.decisions[0].action == DeskAction.SKIP
    assert skipped.decisions[0].candidate_id is None
    call = enforce_desk_rules(
        _open(Structure.COVERED_CALL, "NVDA-2026-09-11-C-180"), [_call_snap()], cash=0, mode="call"
    )
    assert call.decisions[0].candidate_id == "NVDA-COVERED_CALL-standard-20260911"


def test_put_desk_relabels_covered_call_as_csp():
    out = enforce_desk_rules(_open(Structure.COVERED_CALL, "NVDA-2026-09-11-P-160"), [_snap("NVDA")], cash=55000)
    decision = out.decisions[0]
    assert decision.action == DeskAction.OPEN
    assert decision.structure == Structure.CSP
    assert decision.candidate_id == "NVDA-CSP-standard-20260911"
    poor = enforce_desk_rules(_open(Structure.COVERED_CALL, "NVDA-2026-09-11-P-160"), [_snap("NVDA")], cash=1000)
    assert poor.decisions[0].action == DeskAction.SKIP


def test_spread_and_csp_share_one_cash_limit():
    spread = _spread_snap()
    csp = _snap("AMD")
    proposal = _open(Structure.BULL_PUT_SPREAD, "NVDA-2026-09-11-P-160")
    second = _open(Structure.CSP, "AMD-2026-09-11-P-160").decisions[0]
    second.ticker = "AMD"
    proposal.decisions.append(second)
    opened, skipped = DeskAction.OPEN, DeskAction.SKIP

    def actions(cash):
        return [d.action for d in enforce_desk_rules(proposal, [spread, csp], cash).decisions]

    assert actions(1839.99) == [skipped, skipped]
    assert actions(49839.99) == [opened, skipped]
    assert actions(49840) == [opened, opened]
    proposal.decisions.reverse()
    assert actions(49839.99) == [opened, skipped]


def test_wheel_rechecks_exposure_and_spread_legs():
    snap = _spread_snap()
    bucket = snap.buckets[DeltaBucket.STANDARD]
    put = _open(Structure.CSP, bucket.csp.contract_id)
    bucket.assignment_cash = 1
    assert enforce_desk_rules(put, [snap], 1000).decisions[0].action == DeskAction.SKIP
    call = _call_snap()
    call.shares = 299
    covered = _open(Structure.COVERED_CALL, "NVDA-2026-09-11-C-180")
    assert enforce_desk_rules(covered, [call], 0, mode="call").decisions[0].action == DeskAction.SKIP
    for field, value in (("ticker", "AMD"), ("strike", 165), ("mid", 1.05), ("right", OptionRight.CALL)):
        altered = _spread_snap()
        setattr(altered.buckets[DeltaBucket.STANDARD].spread.long, field, value)
        assert wheel_candidate(altered, DeltaBucket.STANDARD, Structure.BULL_PUT_SPREAD) is None


def test_spread_sizing_caps_loss_by_cash_and_rejects_noncredit():
    from option_desk.chain.screener import build_buckets
    from option_desk.config import Settings

    pair = _spread_snap().buckets[DeltaBucket.STANDARD].spread
    settings = Settings(max_spread_loss=5000)
    quotes = [pair.short, pair.long]
    assert build_buckets(quotes, 1000, settings)[DeltaBucket.STANDARD].spread.contracts == 1
    assert build_buckets(quotes, 919.99, settings)[DeltaBucket.STANDARD].spread.contracts == 0
    pair.long.mid = pair.short.mid
    assert build_buckets(quotes, 5000, settings)[DeltaBucket.STANDARD].spread.contracts == 0
