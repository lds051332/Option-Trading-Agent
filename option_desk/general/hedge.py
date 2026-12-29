"""Fully matched 100-share lots. Measure new risk from spot and report cost P/L separately."""
from decimal import Decimal, ROUND_CEILING
from math import isfinite

from option_desk.general.books import liquidity_key, strike_in_band, usable_quote
from option_desk.schemas import HedgeSummary, Holding, LegSide, OptionLeg, OptionRight, StockLeg, StrategyKind as K, Variant
from option_desk.strategy.engine import build_candidate

HEDGES = (K.PROTECTIVE_PUT, K.COLLAR)
PUT, CALL = OptionRight.PUT, OptionRight.CALL


def _hedge_price(kind, legs, ticker, holding, spot, as_of, variant, *, rate=.04, dividend_yield=0.):
    if (kind not in HEDGES or not isfinite(spot) or spot <= 0 or not isinstance(holding, Holding)
            or variant not in (Variant.STANDARD, Variant.CONSERVATIVE)):
        return None
    try:
        holding = Holding.model_validate(holding)
    except ValueError:
        return None
    shape = [(LegSide.LONG, PUT)]
    if kind == K.COLLAR:
        shape.append((LegSide.SHORT, CALL))
    if [(leg.side, leg.right) for leg in legs] != shape:
        return None
    put = legs[0].quote
    for leg in legs:
        q = leg.quote
        if (q.right is not leg.right or leg.ratio != 1 or not q.contract_id.strip() or q.ticker != ticker
                or q.expiry != put.expiry or not 21 <= q.dte <= 60 or q.dte != (q.expiry - as_of).days
                or not usable_quote(q)):
            return None
    if not strike_in_band(put.strike, spot, 90, 100):
        return None
    call = legs[1].quote if kind == K.COLLAR else None
    if call and (call.contract_id == put.contract_id or call.strike <= spot or not strike_in_band(call.strike, spot, 100, 115)):
        return None
    debit = Decimal(str(put.ask)) - (Decimal(str(call.bid)) if call else 0)
    capital = max(Decimal(0), debit * holding.shares).quantize(Decimal(".01"), rounding=ROUND_CEILING)
    c = build_candidate(ticker=ticker, kind=kind, variant=variant, legs=legs, stock=StockLeg(cost_basis=spot),
                        spot=spot, contracts=holding.shares // 100, capital_required=float(capital),
                        r=rate, q=dividend_yield)
    if not c.max_loss or (call and c.max_profit <= 0):
        return None

    # Include the signed bid/ask debit, even for a net-credit collar.
    gap = Decimal(str(spot)) - Decimal(str(put.strike))
    at_book = ((gap + debit) * holding.shares).quantize(Decimal(".01"), rounding=ROUND_CEILING)
    c.risk_required = max(c.max_loss, float(at_book))

    def versus_cost(strike):
        return round((strike - holding.cost_basis + c.net_premium) * holding.shares, 2)
    c.hedge = HedgeSummary(cost_basis=holding.cost_basis, floor_pnl=versus_cost(put.strike),
                           cap_pnl=versus_cost(call.strike) if call else None)
    return c


def valid_hedge(c, view, spot, as_of):
    expected = _hedge_price(c.kind, c.legs, c.ticker, view.holdings.get(c.ticker), spot, as_of, c.variant)
    return expected is not None and all(getattr(c, key) == getattr(expected, key) for key in (
        "candidate_id", "net_premium", "max_profit", "max_loss", "breakevens", "stock", "hedge",
        "capital_required", "risk_required", "shares_required", "assignment_cash", "contracts", "multiplier", "pop"))


def hedge_warnings(c, lang):
    zh = lang == "zh"
    warnings = ["按现价计算新增风险，另列相对成本的盈亏。" if zh else
                  "Risk measured from spot. Total P/L shown separately against cost."]
    if c.kind == K.COLLAR:
        warnings.append("卖出 Call 限制上涨收益，可能提前指派卖出股票。" if zh else
                          "Short call caps upside and may trigger early assignment of shares.")
        if c.hedge.cap_pnl < 0:
            warnings.append("即使触及收益上限仍低于持股成本。" if zh else
                              "Even the capped outcome is below stock cost.")
    return warnings


def hedge_candidates(kind, ticker, spot, as_of, expiry, quotes, view, n_tickers, lang, *,
                     rate=.04, dividend_yield=0.):
    holding = view.holdings.get(ticker)
    zh = lang == "zh"
    if not holding:
        return [], ["缺少持股信息。" if zh else "Missing stock holding."]
    book = [q for q in quotes if q.ticker == ticker and q.expiry == expiry and usable_quote(q)]
    puts = [q for q in book if q.right == PUT and strike_in_band(q.strike, spot, 90, 100)]
    calls = sorted((q for q in book if q.right == CALL and q.strike > spot and strike_in_band(q.strike, spot, 100, 115)),
                   key=lambda q: (abs(q.strike - 1.05 * spot), liquidity_key(q)))
    budget = Decimal(str(view.risk_budget)) / n_tickers
    result = []
    for variant, target in ((Variant.STANDARD, .95), (Variant.CONSERVATIVE, 1.0)):
        for put in sorted(puts, key=lambda q: (abs(q.strike - target * spot), liquidity_key(q))):
            for call in (calls if kind == K.COLLAR else [None]):
                legs = [OptionLeg(side=LegSide.LONG, right=PUT, quote=put)]
                if call:
                    legs.append(OptionLeg(side=LegSide.SHORT, right=CALL, quote=call))
                c = _hedge_price(kind, legs, ticker, holding, spot, as_of, variant,
                                 rate=rate, dividend_yield=dividend_yield)
                if (not c or c.capital_required > view.cash or Decimal(str(c.risk_required)) > budget
                        or (result and (c.max_loss >= result[0].max_loss or c.risk_required >= result[0].risk_required))):
                    continue
                c.warnings = hedge_warnings(c, lang)
                result.append(c)
                break
            else:
                continue
            break
    return result, [] if result else ["报价、现金或风险预算不足以覆盖全部持股。" if zh else
                                      "Quotes, cash or risk budget cannot protect the full holding."]
