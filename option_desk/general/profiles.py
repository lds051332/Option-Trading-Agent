"""General strategy parameters. Delta targets use absolute delta for both rights."""

from dataclasses import dataclass
from typing import Literal

from option_desk.schemas import OptionRight, StrategyKind, Variant, ViewDirection

Family = Literal["credit", "debit", "long", "iron", "long_vol", "term", "hedge"]


@dataclass(frozen=True)
class LegTarget:
    delta: float
    band: float


@dataclass(frozen=True)
class TemplateProfile:
    kind: StrategyKind
    family: Family
    direction: ViewDirection
    right: OptionRight
    min_dte: int
    max_dte: int
    target_dte: int
    primary: dict[Variant, LegTarget]
    secondary: dict[Variant, LegTarget] | None = None


def _targets(standard: float, conservative: float, band: float = 0.08) -> dict[Variant, LegTarget]:
    return {
        Variant.STANDARD: LegTarget(standard, band),
        Variant.CONSERVATIVE: LegTarget(conservative, band),
    }


_K = StrategyKind
_BULL, _BEAR = ViewDirection.BULLISH, ViewDirection.BEARISH
_CALL, _PUT = OptionRight.CALL, OptionRight.PUT
DIRECTIONAL: dict[StrategyKind, TemplateProfile] = {
    p.kind: p for p in (
        TemplateProfile(_K.BULL_PUT_SPREAD, "credit", _BULL, _PUT, 21, 60, 35, _targets(0.25, 0.16, 0.06)),
        TemplateProfile(_K.BEAR_CALL_SPREAD, "credit", _BEAR, _CALL, 21, 60, 35, _targets(0.25, 0.16, 0.06)),
        TemplateProfile(_K.BULL_CALL_SPREAD, "debit", _BULL, _CALL, 30, 90, 45, _targets(0.50, 0.65), _targets(0.25, 0.35)),
        TemplateProfile(_K.BEAR_PUT_SPREAD, "debit", _BEAR, _PUT, 30, 90, 45, _targets(0.50, 0.65), _targets(0.25, 0.35)),
        TemplateProfile(_K.LONG_CALL, "long", _BULL, _CALL, 30, 120, 60, _targets(0.50, 0.65)),
        TemplateProfile(_K.LONG_PUT, "long", _BEAR, _PUT, 30, 120, 60, _targets(0.50, 0.65)),
        TemplateProfile(_K.LEAPS_CALL, "long", _BULL, _CALL, 270, 800, 450, _targets(0.70, 0.80)),
    )
}

CREDIT_WING_PCT = 0.05
MAX_LEG_SPREAD_PCT = 0.20
MAX_WING_SPREAD_PCT = 0.35
MAX_CONTRACTS = 50
MAX_CANDIDATES_PER_TICKER = 6
MAX_GENERAL_TICKERS = 3


@dataclass(frozen=True)
class TwoSidedProfile:
    kind: StrategyKind
    family: Literal["iron", "long_vol", "term", "hedge"]
    direction: ViewDirection
    min_dte: int = 21
    max_dte: int = 60
    target_dte: int = 35
    primary: LegTarget | None = None  # None means a common ATM strike.


TWO_SIDED = {
    profile.kind: profile for profile in (
        TwoSidedProfile(_K.IRON_CONDOR, "iron", ViewDirection.NEUTRAL, primary=LegTarget(.20, .06)),
        TwoSidedProfile(_K.IRON_BUTTERFLY, "iron", ViewDirection.NEUTRAL),
        TwoSidedProfile(_K.LONG_STRADDLE, "long_vol", ViewDirection.VOLATILE),
        TwoSidedProfile(_K.LONG_STRANGLE, "long_vol", ViewDirection.VOLATILE, primary=LegTarget(.25, .08)),
    )
}


PROFILES: dict[StrategyKind, TemplateProfile | TwoSidedProfile] = {**DIRECTIONAL, **TWO_SIDED}


def is_two_sided(direction: ViewDirection) -> bool:
    return direction in (ViewDirection.NEUTRAL, ViewDirection.VOLATILE)


def family_of(kind: StrategyKind) -> Family:
    if kind in (_K.CALENDAR, _K.DIAGONAL):
        return "term"
    if kind in (_K.PROTECTIVE_PUT, _K.COLLAR):
        return "hedge"
    return PROFILES[kind].family


def is_short_premium(kind: StrategyKind) -> bool:
    return family_of(kind) in ("credit", "iron", "term")


def is_spread(kind: StrategyKind) -> bool:
    return family_of(kind) in ("credit", "debit", "iron")
