"""The wheel desk's delta buckets (sell put / covered call) as strategy candidates."""

from __future__ import annotations

from decimal import Decimal
from math import isfinite

from option_desk.schemas import (
    BucketCandidate,
    ContractQuote,
    DeltaBucket,
    DeskMode,
    LegSide,
    OptionLeg,
    OptionRight,
    StockLeg,
    StrategyCandidate,
    StrategyKind,
    Structure,
    TickerSnapshot,
    Variant,
)
from option_desk.strategy.engine import build_candidate

_VARIANT = {
    DeltaBucket.CONSERVATIVE: Variant.CONSERVATIVE,
    DeltaBucket.STANDARD: Variant.STANDARD,
}

_KIND = {
    Structure.CSP: StrategyKind.CSP,
    Structure.BULL_PUT_SPREAD: StrategyKind.BULL_PUT_SPREAD,
    Structure.COVERED_CALL: StrategyKind.COVERED_CALL,
}

_STRUCTURE = {kind: structure for structure, kind in _KIND.items()}


def kind_for(structure: Structure) -> StrategyKind:
    return _KIND[structure]


def structure_for(kind: StrategyKind) -> Structure | None:
    return _STRUCTURE.get(kind)


def wheel_structures(mode: DeskMode) -> tuple[Structure, ...]:
    if mode is DeskMode.CALL:
        return (Structure.COVERED_CALL,)
    return (Structure.CSP, Structure.BULL_PUT_SPREAD)


def _leg(side: LegSide, quote: ContractQuote, mode: DeskMode) -> OptionLeg:
    right = quote.right or (OptionRight.CALL if mode is DeskMode.CALL else OptionRight.PUT)
    return OptionLeg(side=side, right=right, quote=quote)


def spread_loss(short: ContractQuote, long: ContractQuote) -> Decimal | None:
    """Recompute the maximum loss of one same-expiry credit spread at quoted mids."""
    if (short.ticker != long.ticker or short.expiry != long.expiry or short.dte != long.dte
            or short.contract_id == long.contract_id
            or any(q.right not in (None, OptionRight.PUT) or not isfinite(q.strike)
                   or not isfinite(q.mid) or q.strike <= 0 or q.mid <= 0 for q in (short, long))):
        return None
    width = Decimal(str(short.strike)) - Decimal(str(long.strike))
    credit = Decimal(str(short.mid)) - Decimal(str(long.mid))
    if not 0 < credit < width:
        return None
    return (width - credit) * 100


def _from_bucket(
    snapshot: TickerSnapshot,
    bucket: DeltaBucket,
    cand: BucketCandidate,
    structure: Structure,
) -> StrategyCandidate | None:
    mode = snapshot.mode
    short = cand.csp
    right = OptionRight.CALL if mode is DeskMode.CALL else OptionRight.PUT
    if (short.ticker != snapshot.ticker or short.right not in (None, right)
            or not isfinite(short.mid) or not isfinite(short.strike) or short.mid <= 0 or short.strike <= 0):
        return None
    if structure != Structure.BULL_PUT_SPREAD:
        assignment = round(Decimal(str(short.strike)) * 100 * cand.csp_contracts, 2)
        if cand.assignment_cash != float(assignment):
            return None
    common = {
        "ticker": snapshot.ticker,
        "kind": kind_for(structure),
        "variant": _VARIANT[bucket],
        "spot": snapshot.spot,
        "score": cand.score,
    }
    if mode is DeskMode.CALL:
        return build_candidate(
            legs=[_leg(LegSide.SHORT, cand.csp, mode)],
            contracts=cand.csp_contracts,
            capital_required=0.0,
            stock=StockLeg(cost_basis=float(snapshot.cost_basis or 0.0)),
            assignment_cash=cand.assignment_cash,
            **common,
        )
    if structure is Structure.CSP:
        return build_candidate(
            legs=[_leg(LegSide.SHORT, cand.csp, mode)],
            contracts=cand.csp_contracts,
            capital_required=cand.assignment_cash,
            assignment_cash=cand.assignment_cash,
            **common,
        )
    spread = cand.spread
    if spread is None or spread.contracts <= 0 or spread.short != short:
        return None
    loss = spread_loss(short, spread.long)
    if loss is None or float(round(loss, 2)) != spread.max_loss_per_contract:
        return None
    return build_candidate(
        legs=[_leg(LegSide.SHORT, cand.csp, mode), _leg(LegSide.LONG, spread.long, mode)],
        contracts=spread.contracts,
        capital_required=float(loss * spread.contracts),
        **common,
    )


def wheel_candidate(
    snapshot: TickerSnapshot,
    bucket: DeltaBucket,
    structure: Structure,
) -> StrategyCandidate | None:
    """The candidate behind a (bucket, structure) pick; None if this desk cannot open it."""
    cand = snapshot.buckets.get(bucket)
    if cand is None or structure not in wheel_structures(snapshot.mode):
        return None
    return _from_bucket(snapshot, bucket, cand, structure)


def wheel_candidates(snapshot: TickerSnapshot) -> list[StrategyCandidate]:
    out: list[StrategyCandidate] = []
    for bucket in snapshot.buckets:
        for structure in wheel_structures(snapshot.mode):
            candidate = wheel_candidate(snapshot, bucket, structure)
            if candidate is not None:
                out.append(candidate)
    return out
