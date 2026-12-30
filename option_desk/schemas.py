from __future__ import annotations

from datetime import date, datetime
from datetime import date as Date
from enum import Enum
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field


class DeltaBucket(str, Enum):
    CONSERVATIVE = "conservative"
    STANDARD = "standard"


class DeskAction(str, Enum):
    SKIP = "SKIP"
    OPEN = "OPEN"
    CLOSE_EARLY = "CLOSE_EARLY"


class DeskMode(str, Enum):
    PUT = "put"
    CALL = "call"
    GENERAL = "general"


class ViewDirection(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"
    VOLATILE = "volatile"
    HEDGE = "hedge"


class Structure(str, Enum):
    CSP = "CSP"
    BULL_PUT_SPREAD = "BULL_PUT_SPREAD"
    COVERED_CALL = "COVERED_CALL"


class OptionRight(str, Enum):
    CALL = "C"
    PUT = "P"


class LegSide(str, Enum):
    LONG = "long"
    SHORT = "short"


class StrategyKind(str, Enum):
    CSP = "CSP"
    COVERED_CALL = "COVERED_CALL"
    BULL_PUT_SPREAD = "BULL_PUT_SPREAD"
    BEAR_CALL_SPREAD = "BEAR_CALL_SPREAD"
    BULL_CALL_SPREAD = "BULL_CALL_SPREAD"
    BEAR_PUT_SPREAD = "BEAR_PUT_SPREAD"
    LONG_CALL = "LONG_CALL"
    LONG_PUT = "LONG_PUT"
    IRON_CONDOR = "IRON_CONDOR"
    IRON_BUTTERFLY = "IRON_BUTTERFLY"
    LONG_STRADDLE = "LONG_STRADDLE"
    LONG_STRANGLE = "LONG_STRANGLE"
    CALENDAR = "CALENDAR"
    DIAGONAL = "DIAGONAL"
    PROTECTIVE_PUT = "PROTECTIVE_PUT"
    COLLAR = "COLLAR"
    LEAPS_CALL = "LEAPS_CALL"


class Holding(BaseModel):
    model_config = {"extra": "forbid", "revalidate_instances": "always"}
    shares: int = Field(strict=True, ge=100, le=5000, multiple_of=100)
    cost_basis: float = Field(strict=True, gt=0, allow_inf_nan=False)


class HedgeSummary(BaseModel):
    cost_basis: float
    floor_pnl: float
    cap_pnl: float | None


class TradeView(BaseModel):
    holdings: dict[str, Holding] = Field(default_factory=dict, exclude_if=lambda v: not v)
    direction: ViewDirection
    risk_budget: float = Field(gt=0, allow_inf_nan=False)
    cash: float = Field(gt=0, allow_inf_nan=False)
    target_price: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    require_earnings: bool = False
    requested_kind: StrategyKind | None = None


class Variant(str, Enum):
    CONSERVATIVE = "conservative"
    STANDARD = "standard"
    AGGRESSIVE = "aggressive"


class QuoteSource(str, Enum):
    NBBO = "nbbo"
    LAST = "last"


class IvSource(str, Enum):
    CHAIN = "chain"
    IMPLIED = "implied"
    FLOORED = "floored"


class IvRegime(str, Enum):
    UNKNOWN = "unknown"
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    RICH = "rich"


class TrendLabel(str, Enum):
    UNKNOWN = "unknown"
    UP = "up"
    FLAT = "flat"
    DOWN = "down"


class MarketLabel(str, Enum):
    RISK_ON = "risk_on"
    NEUTRAL = "neutral"
    CAUTION = "caution"
    RISK_OFF = "risk_off"


class EventAction(str, Enum):
    IGNORE = "ignore"
    REDUCE = "reduce"
    SPREAD_ONLY = "spread_only"
    SKIP = "skip"


class EventMechanism(str, Enum):
    GAP = "gap"
    REPRICING = "repricing"
    NOISE = "noise"


class QuoteProvenance(BaseModel):
    provider: str
    snapshot_received_at: AwareDatetime
    market_quote_at: AwareDatetime | None = None
    last_trade_at: AwareDatetime | None = None


class ContractQuote(BaseModel):
    contract_id: str
    ticker: str
    expiry: date
    dte: int
    strike: float
    bid: float
    ask: float
    mid: float
    last: float | None = None
    iv: float
    delta: float
    open_interest: int = 0
    volume: int = 0
    spread_pct: float
    quote_source: QuoteSource = QuoteSource.NBBO
    iv_source: IvSource = IvSource.CHAIN
    # None on quotes recorded before the field existed; the desk mode then implies it.
    right: OptionRight | None = None
    provenance: QuoteProvenance | None = None


class SpreadQuote(BaseModel):
    short: ContractQuote
    long: ContractQuote
    width: float
    max_loss_per_contract: float
    contracts: int


class ContractScore(BaseModel):
    """0-100 ranking aid for a bucket candidate. Not an order."""

    total: int
    delta: int
    iv: int
    premium: int
    spread: int
    expected_move: int
    liquidity: int
    strike_distance_pct: float
    premium_yield: float
    expected_move_pct: float
    inside_expected_move: bool
    history: int | None = None
    hist_breach_rate: float | None = None
    hist_breach_samples: int = 0
    hist_horizon_days: int | None = None
    beyond_recent_range: bool | None = None


class TrendContext(BaseModel):
    """The ticker's own trend from daily closes. Backward-looking, not a forecast."""

    label: TrendLabel = TrendLabel.UNKNOWN
    sma_20: float | None = None
    sma_50: float | None = None
    return_5d: float | None = None
    low_20: float | None = None
    high_20: float | None = None


class IvContext(BaseModel):
    """IV vs realized vol for this ticker. Not a historical percentile."""

    atm_iv: float | None = None
    hv_20: float | None = None
    hv_60: float | None = None
    hv_120: float | None = None
    iv_hv_ratio: float | None = None
    regime: IvRegime = IvRegime.UNKNOWN
    expected_move_pct: float | None = None
    expected_move: float | None = None
    expected_move_dte: int | None = None


class MarketRegime(BaseModel):
    """VIX + SPY/QQQ snapshot for this run. Reduce signal, never a hard skip."""

    label: MarketLabel = MarketLabel.NEUTRAL
    vix: float | None = None
    vix3m: float | None = None
    vix_term: float | None = None
    spy: float | None = None
    spy_sma20: float | None = None
    spy_sma50: float | None = None
    spy_hv20: float | None = None
    qqq: float | None = None
    qqq_sma20: float | None = None
    qqq_sma50: float | None = None
    qqq_hv20: float | None = None
    why: str = ""


class BucketCandidate(BaseModel):
    bucket: DeltaBucket
    target_delta: float
    csp: ContractQuote
    spread: SpreadQuote | None = None
    csp_contracts: int
    assignment_cash: float
    premium_per_contract: float
    score: ContractScore | None = None


class OptionLeg(BaseModel):
    side: LegSide
    right: OptionRight
    quote: ContractQuote
    ratio: int = 1


class StockLeg(BaseModel):
    """Long stock covering the option legs: multiplier shares per contract."""

    cost_basis: float = 0.0


class PositionGreeks(BaseModel):
    """Whole position. delta/gamma in shares, theta in $ per calendar day, vega in $ per 1 vol point."""

    delta: float
    gamma: float
    theta: float
    vega: float


class ShortLegBreach(BaseModel):
    right: OptionRight
    strike: float
    delta: float
    rate: float | None
    samples: int
    elevated: bool


class StrategyScore(BaseModel):
    """0–100 ranking within a single strategy family, not across families."""

    total: int
    pop: int | None = None
    reward_risk: int | None = None
    move: int | None = None
    iv_fit: int | None = None
    liquidity: int
    reward_risk_ratio: float | None = None
    move_ratio: float | None = None
    hist_breach_rate: float | None = None
    hist_breach_samples: int = 0
    short_leg_breaches: list[ShortLegBreach] | None = None


class StrategyCandidate(BaseModel):
    """A priced, sized trade the desk may pick by candidate_id. All numbers come from code."""

    candidate_id: str
    ticker: str
    kind: StrategyKind
    variant: Variant
    legs: list[OptionLeg]
    stock: StockLeg | None = None
    contracts: int
    multiplier: int = 100
    hedge: HedgeSummary | None = Field(default=None, exclude_if=lambda v: v is None)
    risk_required: float | None = Field(default=None, gt=0, allow_inf_nan=False, exclude_if=lambda v: v is None)
    term_iv_ratio: float | None = Field(default=None, gt=0, allow_inf_nan=False, exclude_if=lambda v: v is None)
    net_premium: float  # per share; positive is a credit
    max_profit: float | None  # None means unbounded
    max_loss: float | None
    breakevens: list[float] = Field(default_factory=list)
    capital_required: float
    shares_required: int = 0
    assignment_cash: float | None = None
    pop: float | None = None
    greeks: PositionGreeks | None = None
    score: ContractScore | None = None
    strategy_score: StrategyScore | None = None
    blocked_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SoftMacroEvent(BaseModel):
    name: str
    event_date: date
    kind: Literal["CPI", "NFP", "PCE"]


class CalendarGate(BaseModel):
    ticker: str
    hard_skip: bool
    hard_reasons: list[str] = Field(default_factory=list)
    earnings_dates: list[date] = Field(default_factory=list)
    fomc_dates: list[date] = Field(default_factory=list)
    soft_macros: list[SoftMacroEvent] = Field(default_factory=list)
    holding_start: date
    holding_end: date


class GeneralCalendarGate(CalendarGate):
    earnings_status: Literal["known", "not_reported", "ambiguous", "unavailable"]
    next_earnings_start: date | None = None
    next_earnings_end: date | None = None
    earnings_sources: list[str] = Field(default_factory=list)


class DailyCloseCoverage(BaseModel):
    """US exchange session dates for the daily closes applied to ticker metrics."""

    expected_session: date
    last_session: date | None = None


class TickerSnapshot(BaseModel):
    ticker: str
    spot: float
    as_of: date
    fetched_at: datetime
    buckets: dict[DeltaBucket, BucketCandidate] = Field(default_factory=dict)
    calendar: GeneralCalendarGate | CalendarGate
    notes: list[str] = Field(default_factory=list)
    mode: DeskMode = DeskMode.PUT
    shares: float | None = None
    cost_basis: float | None = None
    iv_context: IvContext | None = None
    trend_context: TrendContext | None = None
    daily_close_coverage: DailyCloseCoverage | None = None
    candidates: list[StrategyCandidate] = Field(default_factory=list)


class ScoutedEvent(BaseModel):
    title: str
    expected_time: str | None = None
    tickers: list[str] = Field(default_factory=list)
    mechanism: EventMechanism
    already_priced: bool = False
    action: EventAction
    sources: list[str] = Field(default_factory=list)
    detail: str = ""


class EventList(BaseModel):
    events: list[ScoutedEvent] = Field(default_factory=list)


class DeskLLMDecision(BaseModel):
    """Fields the desk model may emit. Payoff is computed later, never by the LLM."""

    ticker: str
    action: DeskAction
    structure: Structure | None = None
    delta_bucket: DeltaBucket | None = None
    contract_id: str | None = None
    assignment_ok: bool = True
    why: str
    premium_tradeoff: str | None = None


class PayoffPoint(BaseModel):
    spot: float
    pnl: float


class ScenarioCurve(BaseModel):
    """Numerical breakevens within the displayed price window only."""

    date: Date
    breakevens: list[float]
    points: list[PayoffPoint]


class TermCurves(BaseModel):
    risk_free_rate: float = Field(allow_inf_nan=False)
    dividend_yield: float = Field(allow_inf_nan=False)
    # This is a model scenario. Never use the plot extrema as loss limits.
    candidate_id: str | None = None
    contracts: int
    kind: StrategyKind
    spot: float
    far_expiry: Date
    today: ScenarioCurve
    front: ScenarioCurve


class ExpirationPayoff(BaseModel):
    structure: Structure | None = None
    kind: StrategyKind | None = None
    breakevens: list[float] = Field(default_factory=list)
    max_profit_unbounded: bool = False
    spot: float
    expiry: date
    dte: int
    short_strike: float
    long_strike: float | None = None
    breakeven: float
    credit_per_share: float
    contracts: int
    max_profit: float | None  # None for unbounded upside; never substitute a chart-window maximum.
    max_loss: float
    loss_limited: bool
    assignment_cash: float | None = None
    cost_basis: float | None = None
    pnl_at_spot: float
    x_min: float
    x_max: float
    points: list[PayoffPoint] = Field(default_factory=list)


class TickerDecision(DeskLLMDecision):
    term_curves: TermCurves | None = Field(default=None, exclude_if=lambda v: v is None)
    payoff: ExpirationPayoff | None = None
    candidate_id: str | None = None


class DeskLLMResult(BaseModel):
    """Shape the model is allowed to emit. used_llm is filled by the caller."""

    decisions: list[DeskLLMDecision]
    portfolio_note: str = ""


class DeskOutput(BaseModel):
    decisions: list[TickerDecision]
    portfolio_note: str = ""
    used_llm: bool = False


class DeskRun(BaseModel):
    as_of: date
    fetched_at: datetime
    cash: float
    snapshots: list[TickerSnapshot]
    events: list[ScoutedEvent]
    desk: DeskOutput
    warnings: list[str] = Field(default_factory=list)
    llm_label: str = "heuristic"
    language: str = "en"
    mode: DeskMode = DeskMode.PUT
    shares: float | None = None
    cost_basis: float | None = None
    market: MarketRegime | None = None
    view: TradeView | None = None
