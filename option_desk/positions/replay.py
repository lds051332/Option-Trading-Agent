"""Reproducible position-management examples. Only the fills and markets are scripted."""
from datetime import date

from option_desk.positions.groups import Group, RuleSettings, mark_group
from option_desk.schemas import ContractQuote

FRONT = "2026-12-18"
BACK = "2027-01-15"
FIRST = date(2026, 12, 4)
LATE = date(2026, 12, 17)


def _leg(code, strike, fill, expiry=FRONT):
    return dict(side="long" if code[0] == "+" else "short", right=code[1], expiry=expiry,
                strike=strike, entryPremium=fill)


def _scenario(kind, legs, frames, *, contracts=1, **stock):
    group = Group(id="demo-" + kind, ticker="XYZ", strategy=kind, contracts=contracts, legs=legs, **stock)
    position = group.model_dump(mode="json", by_alias=True, exclude_none=True)
    position.update(openedAt="2026-12-01", status="OPEN")
    steps = []
    for day, spot, prices in frames:
        quotes = []
        for leg, pair in zip(group.legs, prices, strict=True):
            if pair is None:
                quotes.append(None)
                continue
            bid, ask = pair
            mid = round((bid + ask) / 2, 4)
            quotes.append(ContractQuote(
                ticker=group.ticker, contract_id=f"XYZ-{leg.expiry}-{leg.right.value}-{leg.strike}",
                right=leg.right, expiry=leg.expiry, dte=(leg.expiry - day).days, strike=leg.strike,
                bid=bid, ask=ask, mid=mid, spread_pct=(ask - bid) / mid, iv=.25, delta=.5,
            ))
        value = mark_group(group, spot, quotes, day, RuleSettings())
        steps.append(dict(asOf=day.isoformat(), evaluation=value))
    return dict(position=position, steps=steps)


def position_replays() -> list[dict]:
    """Fixed bid/ask pairs in leg order, evaluated by the live position rules."""
    return [
        _scenario("BULL_PUT_SPREAD", [_leg("-P", 95, 2.5), _leg("+P", 90, 1.5)], [
            (FIRST, 99, [(1.55, 1.65), (.85, .95)]),
            (date(2026, 12, 11), 102, [(.30, .32), (.12, .14)]),
        ]),
        _scenario("BULL_CALL_SPREAD", [_leg("+C", 100, 4), _leg("-C", 105, 2)], [
            (FIRST, 101, [(3.9, 4.1), (1.9, 2.1)]),
            (LATE, 104, [(4.10, 4.20), (.50, .55)]),
        ]),
        _scenario("LONG_STRADDLE", [_leg("+P", 100, 3), _leg("+C", 100, 3)], [
            (FIRST, 100, [(2.8, 3), (2.8, 3)]),
            (date(2026, 12, 11), 111, [(.10, .12), (11.05, 11.15)]),
        ]),
        _scenario("CALENDAR", [_leg("-C", 100, 3), _leg("+C", 100, 5, BACK)], [
            (FIRST, 100, [(2.45, 2.55), (4.45, 4.55)]),
            (LATE, 100, [(.49, .51), (2.44, 2.56)]),
            (date.fromisoformat(FRONT), 101, [None, None]),
        ]),
        _scenario("COLLAR", [_leg("+P", 95, 1.50), _leg("-C", 105, 1.25)], [
            (FIRST, 97, [(2.35, 2.45), (.58, .62)]),
            (LATE, 108, [(.10, .12), (3.10, 3.20)]),
        ], contracts=2, shares=200, costBasis=100),
        _scenario("IRON_CONDOR", [
            _leg("+P", 90, .5), _leg("-P", 95, 1.5), _leg("-C", 105, 1.5), _leg("+C", 110, .5),
        ], [
            (FIRST, 100, [(.45, .55), (1.1, 1.2), (1.1, 1.2), (.45, .55)]),
            (LATE, 100, [(.10, .12), (.30, .32), (.30, .32), None]),
        ]),
    ]
