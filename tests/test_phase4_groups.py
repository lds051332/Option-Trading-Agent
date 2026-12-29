import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from option_desk.positions.groups import Group, RuleSettings, mark_group
from option_desk.schemas import ContractQuote, StrategyKind

DAY = date(2026, 12, 1)
VECTORS = {kind: (shape, strikes, premiums) for kind, shape, strikes, premiums in
           json.loads(Path(__file__).with_name("position_vectors.json").read_text())}


def row(kind="BULL_CALL_SPREAD", dte=35):
    shape, strikes, premiums = VECTORS[kind]
    data = dict(id=kind, strategy=kind, ticker="XYZ", contracts=2, legs=[])
    for i, (strike, premium) in enumerate(zip(strikes, premiums)):
        days = dte + (55 if i and kind in ("CALENDAR", "DIAGONAL") else 0)
        data["legs"].append(dict(side="long" if shape[i*2] == "+" else "short",
                                 right=shape[i*2+1], expiry=(DAY + timedelta(days=days)).isoformat(),
                                 strike=strike, entryPremium=premium))
    if kind in ("PROTECTIVE_PUT", "COLLAR"):
        data.update(shares=200, costBasis=118)
    return data


def book(g, mids=None):
    return [ContractQuote(contract_id=f"{g.ticker}-{l.expiry}-{l.right.value}-{l.strike}", ticker=g.ticker,
                          right=l.right, expiry=l.expiry, strike=l.strike, dte=(l.expiry-DAY).days,
                          mid=m, bid=m-.05, ask=m+.05, last=m, iv=.4, delta=.5, open_interest=50,
                          volume=12, spread_pct=.1/m, quote_source="nbbo")
            for l, m in zip(g.legs, mids or [l.entry_premium for l in g.legs])]


def mark(kind, mids=None, spot=100, dte=35):
    g = Group.model_validate(row(kind, dte))
    return mark_group(g, spot, book(g, mids), DAY, RuleSettings())


def test_coverage():
    assert set(VECTORS) == {k.value for k in StrategyKind} - {"CSP", "COVERED_CALL"}


@pytest.mark.parametrize("kind", VECTORS)
def test_all_kinds_reprice_and_never_roll(kind):
    result = mark(kind)
    assert result["markPnl"] == 0
    assert result["estimatedClosePnl"] == -10 * len(row(kind)["legs"])
    assert result["management"]["action"] == "HOLD"
    assert mark(kind, dte=1)["management"]["action"] in ("REVIEW", "CLOSE")
    expired = mark(kind, dte=0)
    assert expired["markPnl"] is None and expired["management"]["reasons"] == ["SETTLEMENT_REQUIRED"]


@pytest.mark.parametrize("kind,field,value", [
    ("BULL_CALL_SPREAD","strike",110), ("BEAR_PUT_SPREAD","strike",90),
    ("BULL_PUT_SPREAD","entryPremium",1), ("IRON_CONDOR","strike",95),
    ("IRON_BUTTERFLY","entryPremium",5), ("LONG_STRADDLE","strike",95),
    ("LONG_STRANGLE","strike",105), ("CALENDAR","expiry","2027-03-01"),
    ("DIAGONAL","strike",105), ("COLLAR","strike",106),
    ("LONG_CALL","entryPremium",True), ("LONG_PUT","strike",float("nan")),
    ("LEAPS_CALL","expiry","2027-02-29"), ("PROTECTIVE_PUT","side","short"),
    ("CALENDAR","ratio",2), ("BULL_CALL_SPREAD","expiry","2026-12-31"),
])
def test_invalid_shape(kind, field, value):
    data = row(kind)
    data["legs"][0][field] = value
    with pytest.raises(ValidationError):
        Group.model_validate(data)


@pytest.mark.parametrize("change", [{"shares": 100}, {"shares": 201}, {"costBasis": 0},
                                    {"contracts": 1.5}, {"contracts": True}, {"strategy":"CSP"}])
def test_invalid_cover(change):
    with pytest.raises(ValidationError):
        Group.model_validate(row("COLLAR") | change)


def test_valuation_and_capture_use_actual_entry_and_executable_prices():
    credit = mark("BULL_PUT_SPREAD", [1.4, 1])
    assert credit["entryCash"] == 400 and credit["markPnl"] == 320
    assert credit["optionExitCash"] == -100 and credit["estimatedClosePnl"] == 300
    assert credit["profitCapture"] == .75 and credit["management"]["action"] == "CLOSE"
    debit = mark("BULL_CALL_SPREAD", [5, 1])
    assert debit["entryCash"] == -400 and debit["markPnl"] == 400
    assert debit["estimatedClosePnl"] == 380 and debit["profitCapture"] == .633333
    assert mark("LONG_CALL", [5.3])["management"]["action"] == "CLOSE"
    assert mark("LONG_CALL", [5.29])["management"]["action"] == "HOLD"
    assert mark("LONG_STRANGLE", [3.1, 3.1], dte=2)["management"]["action"] == "CLOSE"
    assert mark("CALENDAR", [1, 3], dte=1)["management"]["reasons"] == ["FRONT_EXPIRY"]
    assert mark("DIAGONAL", spot=92)["management"]["reasons"] == ["SHORT_ITM"]


@pytest.mark.parametrize("kind", ["COLLAR","PROTECTIVE_PUT"])
def test_hedge_separates_stock_and_options(kind):
    result = mark(kind, [5, 1], spot=90)
    assert result["stockPnl"] == -5600
    assert result["markPnl"] == (1000 if kind == "COLLAR" else 600)
    assert result["combinedPnl"] == -5600 + result["markPnl"]
    assert result["profitCapture"] is None and result["management"]["action"] == "HOLD"
    assert mark("COLLAR", spot=110)["management"]["action"] == "REVIEW"


@pytest.mark.parametrize("bad", [dict(right="P"), dict(strike=100.01), dict(expiry=DAY), dict(ticker="ZZZ"),
                                 dict(bid=10), dict(quote_source="last"), dict(mid=99), dict(dte=-2), None])
def test_no_partial_mark_or_substitutions(bad):
    g = Group.model_validate(row("CALENDAR"))
    quotes = book(g)
    quotes[0] = quotes[0].model_copy(update=bad) if bad else None
    result = mark_group(g, 100, quotes, DAY, RuleSettings())
    assert result["warnings"] == ["QUOTE_UNAVAILABLE"]
    assert result["management"]["action"] is None and result["markPnl"] is None and not result["legMarks"]
