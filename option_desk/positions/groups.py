"""Validated, fully matched standard-contract positions from the general desk."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

from option_desk.general.books import _tradable
from option_desk.general.profiles import MAX_CONTRACTS, MAX_LEG_SPREAD_PCT, MAX_WING_SPREAD_PCT, family_of
from option_desk.positions.evaluate import RuleSettings
from option_desk.schemas import ContractQuote, LegSide, OptionRight, StrategyKind as K

# Canonical order matches the actual legs in a general desk candidate.
SHAPES = {
    K.LONG_CALL: "+C", K.LONG_PUT: "+P", K.LEAPS_CALL: "+C",
    K.BULL_PUT_SPREAD: "-P+P", K.BEAR_CALL_SPREAD: "-C+C",
    K.BULL_CALL_SPREAD: "+C-C", K.BEAR_PUT_SPREAD: "+P-P",
    K.IRON_CONDOR: "+P-P-C+C", K.IRON_BUTTERFLY: "+P-P-C+C",
    K.LONG_STRADDLE: "+P+C", K.LONG_STRANGLE: "+P+C",
    K.PROTECTIVE_PUT: "+P", K.COLLAR: "+P-C",
}


def dec(n):
    return Decimal(str(n))


def money(n):
    return float(n.quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


class Input(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", allow_inf_nan=False)


class Fill(Input):
    side: LegSide
    right: OptionRight
    expiry: date
    strike: float = Field(strict=True, gt=0, le=1e9)
    entry_premium: float = Field(strict=True, ge=0, le=1e9)

    @field_validator("expiry", mode="before")
    @classmethod
    def iso_date(cls, value):
        if not isinstance(value, str) or len(value) != 10 or date.fromisoformat(value).isoformat() != value:
            raise ValueError("Expected YYYY-MM-DD")
        return value

    @property
    def sign(self):
        return 1 if self.side == LegSide.LONG else -1


class Group(Input):
    id: str = Field(min_length=1, max_length=128, pattern=r"^\S+$")
    ticker: str = Field(pattern=r"^[A-Z][A-Z.]{0,9}$")
    strategy: K
    contracts: int = Field(strict=True, ge=1, le=MAX_CONTRACTS)
    legs: list[Fill] = Field(min_length=1, max_length=4)
    shares: int | None = Field(default=None, strict=True, gt=0)
    cost_basis: float | None = Field(default=None, strict=True, gt=0, le=1e9)

    @property
    def entry(self):
        """Signed opening cash per share. A credit is positive."""
        return sum(-leg.sign * dec(leg.entry_premium) for leg in self.legs)

    @model_validator(mode="after")
    def structure(self):
        kind, legs = self.strategy, self.legs
        shape = "".join(("+" if l.sign > 0 else "-") + l.right.value for l in legs)
        k = [dec(l.strike) for l in legs]
        if kind in (K.CALENDAR, K.DIAGONAL):
            if (shape not in ("-C+C", "-P+P") or legs[0].expiry >= legs[1].expiry
                    or (k[0] == k[1]) != (kind == K.CALENDAR)
                    or (k[0] < k[1] if shape == "-C+C" else k[0] > k[1])):
                raise ValueError("Invalid front and back legs")
        elif shape != SHAPES.get(kind) or len({l.expiry for l in legs}) != 1:
            raise ValueError("Invalid strategy legs")
        family = family_of(kind)
        if family == "hedge":
            if (self.shares != self.contracts * 100 or self.cost_basis is None
                    or (kind == K.COLLAR and k[0] >= k[1])):
                raise ValueError("Invalid stock cover")
        elif self.shares is not None or self.cost_basis is not None:
            raise ValueError("Unexpected stock")
        if family in ("credit", "debit"):
            width = k[0] - k[1] if legs[0].right == "P" else k[1] - k[0]
            if not 0 < (self.entry if family == "credit" else -self.entry) < width:
                raise ValueError("Invalid vertical spread")
        elif family == "iron":
            if (not k[0] < k[1] <= k[2] < k[3] or (k[1] == k[2]) != (kind == K.IRON_BUTTERFLY)
                    or not 0 < self.entry < min(k[1] - k[0], k[3] - k[2])):
                raise ValueError("Invalid iron wings")
        elif family != "hedge" and self.entry >= 0:
            raise ValueError("Expected a debit")
        if family == "long_vol" and (k[0] > k[1] or (k[0] == k[1]) != (kind == K.LONG_STRADDLE)):
            raise ValueError("Invalid straddle or strangle")
        return self


def _rule(group, rules, close, dte, short_itm):
    family = family_of(group.strategy)
    near = dte <= rules.near_expiry_dte
    if family == "hedge":
        # The stock is still held after an option close. Never recommend
        # removing its protection just because an option is profitable.
        return None, "REVIEW" if near or short_itm else "HOLD", (
            "SHORT_ITM" if short_itm else "HEDGE_EXPIRING" if near else "KEEP_COVER")
    base = abs(group.entry)
    if family == "debit":
        base = abs(dec(group.legs[0].strike) - dec(group.legs[1].strike)) + group.entry
    # Credit / debit verticals use maximum profit. Outrights, volatility
    # purchases and calendars use return on initial debit.
    ratio = close / base
    if family == "term" and dte <= max(1, rules.near_expiry_dte):
        return ratio, "CLOSE", "FRONT_EXPIRY"
    if short_itm:
        return ratio, "REVIEW", "SHORT_ITM"
    if ratio >= dec(rules.profit_target):
        return ratio, "CLOSE", "PROFIT_TARGET_REACHED"
    if near and ratio >= dec(rules.near_expiry_profit_target):
        return ratio, "CLOSE", "NEAR_EXPIRY_PROFIT"
    if near:
        return ratio, "REVIEW", "EXPIRY_RISK"
    return ratio, "HOLD", "HOLD"


def mark_group(group: Group, spot: float | None, quotes: list[ContractQuote | None],
               as_of: date, rules: RuleSettings) -> dict:
    """Calculate an all-legs exit. Never substitute intrinsic value or a neighboring contract."""
    dte = (group.legs[0].expiry - as_of).days
    valid_spot = spot is not None and isfinite(spot) and spot > 0
    out = dict(positionId=group.id, underlyingSpot=spot if valid_spot else None, dte=dte,
               entryCash=money(group.entry * group.contracts * 100), markPnl=None, estimatedClosePnl=None,
               optionExitCash=None, profitCapture=None, stockPnl=None, combinedPnl=None, legMarks=[],
               management=dict(action=None, reasons=[]), warnings=[])
    if dte <= 0:
        out["management"] = dict(action="REVIEW", reasons=["SETTLEMENT_REQUIRED"])
        return out
    if not valid_spot or len(quotes) != len(group.legs):
        out["warnings"].append("QUOTE_UNAVAILABLE")
        return out
    seen = set()
    mark = exit_cash = Decimal(0)
    short_itm = False
    for leg, q in zip(group.legs, quotes):
        limit = (MAX_WING_SPREAD_PCT if leg.sign > 0 and family_of(group.strategy) in ("credit", "iron")
                 else MAX_LEG_SPREAD_PCT)
        if (q is None or q.ticker != group.ticker or q.right != leg.right or q.expiry != leg.expiry
                or q.strike != leg.strike or q.dte != (leg.expiry - as_of).days
                or not q.contract_id.strip() or q.contract_id in seen or not _tradable(q, limit)):
            out["warnings"].append("QUOTE_UNAVAILABLE")
            return out
        seen.add(q.contract_id)
        exit_price = q.bid if leg.sign > 0 else q.ask
        mark += leg.sign * dec(q.mid)
        exit_cash += leg.sign * dec(exit_price)
        short_itm |= leg.sign < 0 and (spot > leg.strike if leg.right == "C" else spot < leg.strike)
    size = group.contracts * 100
    ratio, action, reason = _rule(group, rules, group.entry + exit_cash, dte, short_itm)
    out.update(markPnl=money((group.entry + mark) * size), estimatedClosePnl=money((group.entry + exit_cash) * size),
               optionExitCash=money(exit_cash * size), profitCapture=None if ratio is None else float(round(ratio, 6)),
               legMarks=[dict(contractId=q.contract_id, mid=q.mid, exitPrice=q.bid if leg.sign > 0 else q.ask)
                         for leg, q in zip(group.legs, quotes)],
               management=dict(action=action, reasons=[reason]))
    if group.cost_basis is not None:
        stock = dec(spot) - dec(group.cost_basis)
        out.update(stockPnl=money(stock * size), combinedPnl=money((stock + group.entry + mark) * size))
    return out
