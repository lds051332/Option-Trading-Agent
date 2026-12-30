"""P2-P01 offline inputs/oracles. None of the expectations call desk code."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from option_desk.schemas import ContractQuote, OptionLeg, OptionRight, QuoteProvenance

TICKER = "XYZ"
AS_OF = date(2026, 12, 1)
# Dec 2 UTC, still Dec 1 on the exchange. Received time is not market time.
RECEIVED_AT = datetime(2026, 12, 2, 0, 15, tzinfo=UTC)
SPOT = 100.0
EXPIRY = date(2027, 1, 5)
# Same fixed closes as the S14 synthetic-chain cases; missing history is deliberate.
CLOSES = {
    "low": (100.0, 104.0) * 70,
    "normal": (100.0, 102.5) * 70,
    "high": (100.0, 102.0) * 70,
    "rich": (100.0, 101.0) * 70,
    "unknown": (),
}
REGIMES = ("low", "normal", "high", "rich", "unknown")
# Each cell is the ordered list of allowed structures (all others are forbidden).
MATRIX = {
    "bullish": (
        ("LONG_CALL", "BULL_CALL_SPREAD", "LEAPS_CALL"),
        ("BULL_CALL_SPREAD", "BULL_PUT_SPREAD", "LEAPS_CALL"),
        ("BULL_PUT_SPREAD", "BULL_CALL_SPREAD"),
        ("BULL_PUT_SPREAD", "BULL_CALL_SPREAD"),
        ("BULL_CALL_SPREAD", "BULL_PUT_SPREAD", "LEAPS_CALL"),
    ),
    "bearish": (
        ("LONG_PUT", "BEAR_PUT_SPREAD"),
        ("BEAR_PUT_SPREAD", "BEAR_CALL_SPREAD"),
        ("BEAR_CALL_SPREAD", "BEAR_PUT_SPREAD"),
        ("BEAR_CALL_SPREAD", "BEAR_PUT_SPREAD"),
        ("BEAR_PUT_SPREAD", "BEAR_CALL_SPREAD"),
    ),
    "neutral": ((), ("IRON_CONDOR",), ("IRON_CONDOR", "IRON_BUTTERFLY"),
                ("IRON_CONDOR", "IRON_BUTTERFLY"), ("IRON_CONDOR",)),
    "volatile": (("LONG_STRADDLE", "LONG_STRANGLE"), ("LONG_STRANGLE",), (), (), ("LONG_STRANGLE",)),
}
# Semantic reasons, not prescribed internal codes or localized strings.
EMPTY_MATRIX_CASES = (
    ("neutral", "low", None, "low IV does not support selling volatility"),
    ("volatile", "high", None, "IV too expensive to buy volatility"),
    ("volatile", "rich", None, "IV too expensive to buy volatility"),
    ("volatile", "normal", "LONG_STRADDLE", "named structure excluded by IV; do not switch to strangle"),
    ("neutral", "normal", "IRON_BUTTERFLY", "named structure excluded by IV; do not switch to condor"),
)
EARNINGS_RANGE = (date(2027, 1, 3), date(2027, 1, 5))
# An estimate from one source, with a single overlapping day from the other.
EARNINGS_SOURCES = {"calendar": EARNINGS_RANGE, "earnings_dates": (date(2027, 1, 4),)}
EVENT_EXPIRIES = (date(2026, 12, 29), EXPIRY, date(2027, 1, 12))
EVENT_EXPIRY = date(2027, 1, 12)  # first expiry strictly after Jan 5
NEWS_FIELDS = {
    "tickers": [TICKER], "action": "reduce", "mechanism": "gap",
    "title": "Synthetic catalyst", "detail": "Offline fixture; no live search.",
    "expected_time": "2026-12-01",
}
MODEL_REPLY = {
    "decisions": [{"ticker": TICKER, "action": "OPEN",
                   "candidate_id": "XYZ-IRON_CONDOR-standard-20270105", "why": "Synthetic proposal."}],
    "portfolio_note": "Offline fixed response.",
}


@dataclass(frozen=True)
class QuoteRow:
    right: str
    strike: int
    bid: float
    ask: float
    mid: float
    delta: float
    iv: float = 0.40


# Fixed inputs, not Black-Scholes. Each row is one distinct contract.
ROWS = (
    QuoteRow("P", 85, .46, .54, .50, .11), QuoteRow("P", 90, 1.16, 1.24, 1.20, .20),
    QuoteRow("P", 95, 1.41, 1.49, 1.45, .25), QuoteRow("P", 100, 2.96, 3.04, 3.00, .49),
    QuoteRow("C", 100, 3.16, 3.24, 3.20, .51), QuoteRow("C", 105, 1.51, 1.59, 1.55, .25),
    QuoteRow("C", 110, 1.06, 1.14, 1.10, .20), QuoteRow("C", 115, .36, .44, .40, .11),
    QuoteRow("C", 117, .36, .44, .40, .08),
    # Dedicated chain adjustments for the ATM iron butterfly (credit 3.00).
    QuoteRow("P", 95, 1.46, 1.54, 1.50, .25), QuoteRow("C", 105, 1.66, 1.74, 1.70, .25),
)


def fixed_quote(row: QuoteRow, *, expiry: date = EXPIRY, **overrides) -> ContractQuote:
    data = dict(
        contract_id=f"{TICKER}-{expiry}-{row.right}-{row.strike}", ticker=TICKER, expiry=expiry,
        dte=(expiry - AS_OF).days, strike=row.strike, right=row.right, bid=row.bid, ask=row.ask,
        mid=row.mid, last=row.mid, spread_pct=(row.ask - row.bid) / row.mid, delta=row.delta,
        iv=row.iv, open_interest=500, volume=100,
        provenance=QuoteProvenance(provider="fixture", snapshot_received_at=RECEIVED_AT),
    )
    return ContractQuote(**(data | overrides))


@dataclass(frozen=True)
class PayoffVector:
    kind: str
    rows: tuple[int, ...]
    sides: tuple[str, ...]
    net: float
    roots: tuple[float, float]
    best: float | None
    loss: float
    # Literal expiry spots and dollar P/L, including all kinks, zero, ATM and right tail.
    pnl: tuple[tuple[float, float], ...]

    def legs(self) -> list[OptionLeg]:
        return [OptionLeg(side=side, right=OptionRight(ROWS[index].right), quote=fixed_quote(ROWS[index]))
                for side, index in zip(self.sides, self.rows, strict=True)]


IRON = ("long", "short", "short", "long")
LONG = ("long", "long")
VECTORS = {
    "condor": PayoffVector("IRON_CONDOR", (0, 1, 6, 7), IRON, 1.4, (88.6, 111.4), 140, 360,
                          ((0, -360), (85, -360), (90, 140), (100, 140), (110, 140), (115, -360), (300, -360))),
    "butterfly": PayoffVector("IRON_BUTTERFLY", (9, 3, 4, 10), IRON, 3.0, (97, 103), 300, 200,
                             ((0, -200), (95, -200), (100, 300), (105, -200), (300, -200))),
    "straddle": PayoffVector("LONG_STRADDLE", (3, 4), LONG, -6.2, (93.8, 106.2), None, 620,
                            ((0, 9380), (100, -620), (300, 19380))),
    "strangle": PayoffVector("LONG_STRANGLE", (2, 5), LONG, -3.0, (92, 108), None, 300,
                            ((0, 9200), (95, -300), (100, -300), (105, -300), (300, 19200))),
    "unequal-wings": PayoffVector("IRON_CONDOR", (0, 1, 6, 8), IRON, 1.4, (88.6, 111.4), 140, 560,
                                 ((0, -360), (85, -360), (90, 140), (100, 140), (110, 140), (117, -560), (300, -560))),
}

# P06/P07 consume these against a good vector; deliberately not asserting feature behavior on BASE2.
CONDOR_SHAPE_CASES = (
    ("missing-wing", {"omit": -1}),
    ("wrong-side", {"leg": 1, "side": "long"}),
    ("wrong-label", {"kind": "IRON_BUTTERFLY"}),
    ("wrong-ticker", {"leg": 0, "quote": {"ticker": "ABC"}}),
    ("wrong-expiry", {"leg": 0, "quote": {"expiry": date(2027, 1, 12), "dte": 42}}),
    ("wrong-right", {"leg": 0, "right": "C"}),
    ("wrong-dte", {"leg": 0, "quote": {"dte": 36}}),
    ("duplicate-id", {"leg": 0, "quote": {"contract_id": "XYZ-2027-01-05-P-90"}}),
)
# Quote edits use the condor leg order. Root <=0 is covered separately with a low-strike debit.
CONDOR_QUOTE_CASES = (
    ("negative-credit", {1: {"bid": .06, "ask": .08, "mid": .07}, 2: {"bid": .06, "ask": .08, "mid": .07}}),
    ("zero-credit", {1: {"bid": .46, "ask": .54, "mid": .50}, 2: {"bid": .36, "ask": .44, "mid": .40}}),
    ("wide-main", {1: {"bid": 1.05, "ask": 1.35, "spread_pct": .25}}),
    ("wide-wing", {0: {"bid": .40, "ask": .60, "spread_pct": .40}}),
    ("nan-iv", {0: {"iv": float("nan")}}),
    ("inf-ask", {0: {"ask": float("inf")}}),
    ("last-only", {0: {"bid": 0, "ask": 0, "quote_source": "last"}}),
    ("floored-iv", {0: {"iv_source": "floored"}}),
)
# All markets within their spread caps, net mid credit $0.20, executable credit -$0.20.
NONPOSITIVE_EXECUTABLE_CREDIT = (
    QuoteRow("P", 85, .86, 1.14, 1.00, .11), QuoteRow("P", 90, 1.00, 1.20, 1.10, .20),
    QuoteRow("C", 110, 1.00, 1.20, 1.10, .20), QuoteRow("C", 115, .94, 1.06, 1.00, .11),
)
NONPOSITIVE_ROOT = (QuoteRow("P", 100, 51.9, 52.1, 52.0, .49), QuoteRow("C", 100, 47.9, 48.1, 48.0, .51))
# budget, cash, standard groups; unequal wing example has $560 loss per group.
# Unequal wings lose $560 at mid, plus $16 across four bid/ask half spreads.
SIZING_CASES = ((575.99, 2000, 0), (576, 2000, 1), (2000, 575.99, 0), (2000, 576, 1),
                (1152, 2000, 2), (50_000, 50_000, 50))
