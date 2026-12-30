export type StreamEvent = {
  type: string;
  message: string;
  ticker: string | null;
  data: Record<string, unknown>;
};

export type Defaults = {
  ok: boolean;
  tickers: string[];
  delta: number;
  cash: number;
  shares?: number;
  cost_basis?: number | null;
  language?: string;
  suggested_language?: string | null;
  ads?: AdsConfig | null;
  general?: boolean;
};

export type AdsConfig = {
  client: string;
  slot: string | null;
};

export type DeskMode = "put" | "call" | "general";
export type GeneralDirection = "bullish" | "bearish" | "neutral" | "volatile" | "hedge";
export type Holdings = Record<string, { shares: number; cost_basis: number }>;
export type AdvancedKind = "CALENDAR" | "DIAGONAL" | "PROTECTIVE_PUT" | "COLLAR";
export type TradeView = {
  direction: GeneralDirection;
  holdings?: Holdings;
  require_earnings?: boolean;
  requested_kind?: GeneralKind | null;
  risk_budget: number;
  cash: number;
  target_price?: number | null;
};

export type GeneralKind =
  | "BULL_PUT_SPREAD" | "BEAR_CALL_SPREAD" | "BULL_CALL_SPREAD"
  | "BEAR_PUT_SPREAD" | "LONG_CALL" | "LONG_PUT" | "LEAPS_CALL"
  | "IRON_CONDOR" | "IRON_BUTTERFLY" | "LONG_STRADDLE" | "LONG_STRANGLE" | AdvancedKind;

export type StrategyScore = {
  short_leg_breaches?: { right: string; strike: number; delta: number; rate: number | null; samples: number; elevated: boolean }[] | null;
  total: number;
  pop?: number | null;
  reward_risk?: number | null;
  move?: number | null;
  iv_fit?: number | null;
  liquidity: number;
  reward_risk_ratio?: number | null;
  move_ratio?: number | null;
  hist_breach_rate?: number | null;
  hist_breach_samples: number;
};

export type OptionLeg = {
  side: "long" | "short";
  right: "C" | "P";
  quote: ContractQuote;
  ratio: number;
};

export type StrategyCandidate = {
  shares_required?: number;
  stock?: { cost_basis: number } | null;
  assignment_cash?: number | null;
  risk_required?: number;
  term_iv_ratio?: number;
  hedge?: { cost_basis: number; floor_pnl: number; cap_pnl: number | null };
  candidate_id: string;
  ticker: string;
  kind: string;
  variant: "standard" | "conservative" | "aggressive";
  legs: OptionLeg[];
  contracts: number;
  multiplier: number;
  net_premium: number; // Signed dollars per share; positive is credit.
  max_profit: number | null; // Whole sized position; null means unbounded.
  max_loss: number | null;
  breakevens: number[];
  capital_required: number;
  pop?: number | null;
  greeks?: { delta: number; gamma: number; theta: number; vega: number } | null;
  strategy_score?: StrategyScore | null;
  blocked_reasons?: string[];
  warnings?: string[];
};

export type ContractQuote = {
  provenance?: { provider: string; snapshot_received_at: string; market_quote_at?: string | null; last_trade_at?: string | null } | null;
  contract_id: string;
  ticker: string;
  expiry: string;
  dte: number;
  strike: number;
  bid: number;
  ask: number;
  mid: number;
  last?: number | null;
  iv: number;
  delta: number;
  open_interest: number;
  volume: number;
  spread_pct: number;
  quote_source?: "nbbo" | "last";
  iv_source?: "chain" | "implied" | "floored";
  right?: "C" | "P" | null;
};

export type SpreadQuote = {
  short: ContractQuote;
  long: ContractQuote;
  width: number;
  max_loss_per_contract: number;
  contracts: number;
};

export type ContractScore = {
  total: number;
  delta: number;
  iv: number;
  premium: number;
  spread: number;
  expected_move: number;
  liquidity: number;
  strike_distance_pct: number;
  premium_yield: number;
  expected_move_pct: number;
  inside_expected_move: boolean;
  history?: number | null;
  hist_breach_rate?: number | null;
  hist_breach_samples?: number;
  hist_horizon_days?: number | null;
  beyond_recent_range?: boolean | null;
};

export type TrendContext = {
  label: "unknown" | "up" | "flat" | "down";
  sma_20: number | null;
  sma_50: number | null;
  return_5d: number | null;
  low_20: number | null;
  high_20: number | null;
};

export type IvContext = {
  atm_iv: number | null;
  hv_20: number | null;
  hv_60: number | null;
  hv_120: number | null;
  iv_hv_ratio: number | null;
  regime: "unknown" | "low" | "normal" | "high" | "rich";
  expected_move_pct: number | null;
  expected_move: number | null;
  expected_move_dte: number | null;
};

export type MarketRegime = {
  label: "risk_on" | "neutral" | "caution" | "risk_off";
  vix: number | null;
  vix3m: number | null;
  vix_term: number | null;
  spy: number | null;
  spy_sma20: number | null;
  spy_sma50: number | null;
  spy_hv20: number | null;
  qqq: number | null;
  qqq_sma20: number | null;
  qqq_sma50: number | null;
  qqq_hv20: number | null;
  why: string;
};

export type BucketCandidate = {
  bucket: string;
  target_delta: number;
  csp: ContractQuote;
  spread: SpreadQuote | null;
  csp_contracts: number;
  assignment_cash: number;
  premium_per_contract: number;
  score?: ContractScore | null;
};

export type SoftMacro = {
  name: string;
  event_date: string;
  kind: string;
};

export type CalendarGate = {
  earnings_sources?: string[];
  earnings_status?: "known" | "not_reported" | "ambiguous" | "unavailable";
  next_earnings_start?: string | null;
  next_earnings_end?: string | null;
  ticker: string;
  hard_skip: boolean;
  hard_reasons: string[];
  earnings_dates: string[];
  fomc_dates: string[];
  soft_macros: SoftMacro[];
  holding_start: string;
  holding_end: string;
};

export type TickerSnapshot = {
  ticker: string;
  spot: number;
  as_of: string;
  fetched_at: string;
  buckets: Record<string, BucketCandidate>;
  candidates?: StrategyCandidate[];
  calendar: CalendarGate;
  notes: string[];
  mode?: DeskMode;
  shares?: number | null;
  cost_basis?: number | null;
  iv_context?: IvContext | null;
  trend_context?: TrendContext | null;
};

export type ScoutedEvent = {
  title: string;
  expected_time: string | null;
  tickers: string[];
  mechanism: string;
  already_priced: boolean;
  action: string;
  sources: string[];
  detail: string;
};

export type SearchHit = {
  title: string;
  url: string;
  snippet: string;
  query: string;
};

export type PayoffPoint = {
  spot: number;
  pnl: number;
};

export type ExpirationPayoff = {
  structure: string | null;
  kind?: string | null;
  breakevens?: number[];
  max_profit_unbounded?: boolean;
  spot: number;
  expiry: string;
  dte: number;
  short_strike: number;
  long_strike: number | null;
  breakeven: number;
  credit_per_share: number;
  contracts: number;
  max_profit: number | null;
  max_loss: number;
  loss_limited: boolean;
  assignment_cash: number | null;
  cost_basis?: number | null;
  pnl_at_spot: number;
  x_min: number;
  x_max: number;
  points: PayoffPoint[];
};

export type ScenarioCurve = { date: string; points: { spot: number; pnl: number }[]; breakevens: number[] };
export type TermCurves = { risk_free_rate: number; dividend_yield: number; candidate_id: string; kind: string; spot: number; contracts: number;
  far_expiry: string; today: ScenarioCurve; front: ScenarioCurve };

export type TickerDecision = {
  term_curves?: TermCurves;
  ticker: string;
  action: string;
  structure: string | null;
  delta_bucket: string | null;
  contract_id: string | null;
  assignment_ok: boolean;
  why: string;
  premium_tradeoff: string | null;
  payoff: ExpirationPayoff | null;
  candidate_id?: string | null;
};

export type DeskOutput = {
  decisions: TickerDecision[];
  portfolio_note: string;
  used_llm: boolean;
};

export type DeskRun = {
  mode?: DeskMode;
  view?: TradeView | null;
  shares?: number | null;
  cost_basis?: number | null;
  as_of: string;
  fetched_at: string;
  cash: number;
  snapshots: TickerSnapshot[];
  events: ScoutedEvent[];
  desk: DeskOutput;
  warnings: string[];
  llm_label: string;
  language: string;
  market?: MarketRegime | null;
};

export type ModelCall = {
  method: string;
  elapsed_ms: number;
  input_tokens: number | null;
  output_tokens: number | null;
  token_source: "usage" | "estimate" | null;
  error: string | null;
};

export type DecisionChange = {
  ticker: string;
  field: "action" | "structure" | "delta_bucket" | "contract_id" | "candidate_id";
  before: string;
  after: string;
  changed: boolean;
};

export type StepStatus = "running" | "done" | "error";

export type TimelineStep = {
  id: string;
  type: string;
  status: StepStatus;
  message: string;
  ticker?: string;
  snapshot?: TickerSnapshot;
  calendar?: CalendarGate;
  hits?: SearchHit[];
  queries?: string[];
  events?: ScoutedEvent[];
  desk?: DeskOutput;
  warnings?: string[];
  market?: MarketRegime;
  call?: ModelCall;
  changes?: DecisionChange[];
};
