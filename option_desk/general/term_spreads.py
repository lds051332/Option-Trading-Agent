"""Long calendars and covered-strike diagonals. No reverse or ratio spreads."""
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from math import isfinite

from option_desk.general.books import ExpiryBooks, liquidity_key, strike_in_band, usable_quote
from option_desk.general.earnings import known_window
from option_desk.general.profiles import MAX_CONTRACTS
from option_desk.schemas import (
    CalendarGate, LegSide, OptionLeg, OptionRight, StrategyCandidate, StrategyKind as K, Variant,
)
from option_desk.strategy.engine import position_greeks

TERM = (K.CALENDAR, K.DIAGONAL)
C, P = OptionRight.CALL, OptionRight.PUT


def term_expiries(dates: list[date], as_of: date):
    def pick(lo, target, hi):
        return min((d for d in dates if lo <= (d - as_of).days <= hi),
                   key=lambda d: (abs((d - as_of).days - target), d), default=None)
    return pick(21, 35, 60), pick(61, 90, 120)


def term_gate(gate: CalendarGate, as_of: date, front: date, lang: str):
    zh = lang == "zh"
    warnings = ["近月到期前须平仓。可能提前指派，预留行权现金。固定 IV 估值未含费用、滑点及提前指派。"
                if zh else "Close before front expiry. Early assignment is possible. Reserve exercise cash. "
                "Fixed-IV estimates exclude fees, slippage and early assignment."]
    window = known_window(gate, as_of)
    missing = (getattr(gate, "earnings_status", None) == "not_reported"
               and {"calendar", "earnings_dates"} <= set(gate.earnings_sources))
    if gate.holding_start != as_of or gate.holding_end < front or (not window and not missing):
        return ["近月财报日期无法核实。" if zh else "Unverified front-month earnings calendar."], warnings
    if (window and window[0] <= front) or any(as_of <= d <= front for d in gate.earnings_dates):
        return ["近月到期前或当日有财报。" if zh else "Earnings on or before front expiry."], warnings
    if missing:
        warnings.append("未查到财报日期，并非确认没有。" if zh else "No date reported. Earnings may still occur.")
    return [], warnings


def _unit_costs(near, far):
    reserve = Decimal(str(far.strike if near.right == C else near.strike)) * 100
    natural = (Decimal(str(far.ask)) - Decimal(str(near.bid))) * 100
    mid = (Decimal(str(far.mid)) - Decimal(str(near.mid))) * 100
    return reserve, natural, mid


def _price(legs, kind, ticker, spot, as_of, count, variant, ratio, *, rate=.04, dividend_yield=0.):
    if (len(legs) != 2 or kind not in TERM or not isfinite(spot) or spot <= 0
            or type(count) is not int or not 1 <= count <= MAX_CONTRACTS
            or variant not in (Variant.STANDARD, Variant.CONSERVATIVE)
            or ratio is None or not isfinite(ratio) or ratio <= 0):
        return None
    short, long = legs
    near, far = short.quote, long.quote
    if (short.side is not LegSide.SHORT or long.side is not LegSide.LONG
            or short.right is not long.right or near.contract_id == far.contract_id
            or not 21 <= near.dte <= 60 or not 61 <= far.dte <= 120
            or any(leg.ratio != 1 or leg.quote.right is not leg.right or leg.quote.ticker != ticker
                   or not leg.quote.contract_id.strip() or not usable_quote(leg.quote)
                   or (leg.quote.expiry - as_of).days != leg.quote.dte for leg in legs)):
        return None
    # The far exercise strike must cover a near assignment without a strike deficit.
    sign = 1 if short.right == C else -1
    if not strike_in_band(far.strike, spot, 97.5, 102.5):
        return None
    if kind == K.CALENDAR:
        if near.strike != far.strike:
            return None
    elif (sign * (near.strike - far.strike) <= 0 or sign * (near.strike - spot) <= 0
          or not strike_in_band(near.strike, spot, 90, 110)):
        return None
    reserve, natural, mid = _unit_costs(near, far)
    if mid <= 0:
        return None

    def dollars(value):
        return float((value * count).quantize(Decimal(".01"), rounding=ROUND_CEILING))

    cid = f"{ticker}-{kind.value}-{variant.value}-{near.contract_id}-{far.contract_id}"
    return StrategyCandidate(candidate_id=cid, ticker=ticker, kind=kind, variant=variant, legs=legs,
                             contracts=count, net_premium=-float(mid / 100), max_loss=dollars(mid),
                             risk_required=dollars(max(mid, natural)),
                             capital_required=dollars(reserve + natural), assignment_cash=dollars(reserve),
                             max_profit=None, term_iv_ratio=ratio, greeks=position_greeks(
                                 legs, spot, contracts=count, r=rate, q=dividend_yield))


def valid_term(c, spot, as_of, direction):
    if c.kind == K.DIAGONAL and (not c.legs or c.legs[0].right != (C if direction == "bullish" else P)):
        return False
    priced = _price(c.legs, c.kind, c.ticker, spot, as_of, c.contracts, c.variant, c.term_iv_ratio)
    return priced is not None and all(getattr(c, name) == getattr(priced, name) for name in (
        "candidate_id", "net_premium", "max_profit", "max_loss", "capital_required", "risk_required", "assignment_cash",
        "breakevens", "pop", "stock", "shares_required", "multiplier"))


def term_candidates(books: ExpiryBooks, dates, spot, view, gate, n_tickers, lang, *,
                    rate=.04, dividend_yield=0.):
    kind = view.requested_kind
    near, far = term_expiries(dates, books.as_of)
    zh = lang == "zh"
    if not near or not far or gate.ticker != books.ticker:
        return [], ["缺少匹配的近远月或日历。" if zh else "Missing expiry pair or matching calendar."]
    blocked, warnings = term_gate(gate, books.as_of, near, lang)
    if blocked:
        return [], blocked
    term = books.term_structure(near, far, spot)
    if not term:
        return [], ["缺少近远月同价双边报价。" if zh else "Missing matched quotes across expiries."]
    rights = (C, P) if kind == K.CALENDAR else ((C,) if view.direction == "bullish" else (P,))

    def options(expiry, right, target):
        quotes = (q for q in books.load(expiry) if q.right == right and q.expiry == expiry
                  and q.ticker == books.ticker and q.dte == (expiry - books.as_of).days and usable_quote(q))
        return sorted(quotes, key=lambda q: (abs(q.strike - target), liquidity_key(q)))

    cent = Decimal(".01")
    budget = (Decimal(str(view.risk_budget)) / n_tickers).quantize(cent, rounding=ROUND_FLOOR)
    cash = Decimal(str(view.cash)).quantize(cent, rounding=ROUND_FLOOR)
    for right in rights:
        target = spot if kind == K.CALENDAR else spot * (1.05 if right == C else .95)
        for long in options(far, right, spot):
            if not strike_in_band(long.strike, spot, 97.5, 102.5):
                continue
            for short in options(near, right, target):
                legs = [OptionLeg(side=side, right=right, quote=q)
                        for side, q in ((LegSide.SHORT, short), (LegSide.LONG, long))]
                def price(n, variant):
                    return _price(legs, kind, books.ticker, spot, books.as_of, n, variant, term.ratio,
                                  rate=rate, dividend_yield=dividend_yield)
                one = price(1, Variant.STANDARD)
                if not one:
                    continue
                # Size on unrounded group costs and round the whole position up once.
                reserve, natural, mid = _unit_costs(short, long)
                n = min(MAX_CONTRACTS, int(budget // max(mid, natural)),
                        int(cash // (reserve + natural)))
                if n:
                    candidates = [price(n, Variant.STANDARD)]
                    if n >= 2:
                        candidates.append(price(n // 2, Variant.CONSERVATIVE))
                    for c in candidates:
                        c.warnings = warnings.copy()
                    return candidates, []
    return [], ["无合格跨月组合，检查报价、预算和行权现金。" if zh else
                "No eligible term spread. Check quotes, risk budget and exercise cash."]
