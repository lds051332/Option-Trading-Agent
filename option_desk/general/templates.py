"""Generate executable, finite-risk variants from one ticker's selected expiry."""

from datetime import date
from decimal import Decimal
from math import isfinite

from option_desk.chain.screener import select_bucket
from option_desk.config import Settings
from option_desk.general.books import _positive, _tradable
from option_desk.general.profiles import (
    CREDIT_WING_PCT, MAX_CONTRACTS, MAX_LEG_SPREAD_PCT, MAX_WING_SPREAD_PCT,
    PROFILES, TemplateProfile, TwoSidedProfile,
)
from option_desk.general.structures import select_legs, valid_candidate
from option_desk.i18n import normalize_lang
from option_desk.schemas import (
    ContractQuote, LegSide, OptionLeg, OptionRight,
    StrategyCandidate, StrategyKind, TradeView, Variant,
)
from option_desk.strategy import engine


def _legs_for_variant(
    profile: TemplateProfile, variant: Variant, primary_pool: list[ContractQuote],
    wing_pool: list[ContractQuote], spot: float, target_price: float | None,
) -> list[OptionLeg]:
    target = profile.primary[variant]
    anchor = select_bucket(primary_pool, target.delta, target.band)
    if anchor is None:
        return []
    credit = profile.family == "credit"
    legs = [OptionLeg(side=LegSide.SHORT if credit else LegSide.LONG, right=profile.right, quote=anchor)]
    if profile.family == "long":
        return legs

    sign = 1 if profile.right == OptionRight.CALL else -1
    pool = wing_pool if credit else primary_pool
    outside = [q for q in pool if (q.strike - anchor.strike) * sign > 0]
    if not outside:
        return []
    if credit:
        wanted = anchor.strike + sign * spot * CREDIT_WING_PCT
        other = min(outside, key=lambda q: (abs(q.strike - wanted), q.spread_pct, q.strike))
    else:
        assert profile.secondary is not None
        target = profile.secondary[variant]
        other = None
        if target_price is not None:
            nearest = min(pool, key=lambda q: (abs(q.strike - target_price), -sign * q.strike, q.spread_pct))
            if (nearest.strike - anchor.strike) * sign > 0:
                other = nearest
        if other is None:  # absent target, or nearest target strike is not outside the long leg
            other = select_bucket(outside, target.delta, target.band)
    if other is None:
        return []
    legs.append(OptionLeg(side=LegSide.LONG if credit else LegSide.SHORT, right=profile.right, quote=other))
    return legs


def build_template_candidates(
    *, ticker: str, spot: float, view: TradeView, kind: StrategyKind,
    quotes: list[ContractQuote], per_ticker_budget: Decimal | float, settings: Settings,
    as_of: date | None = None, expiry: date | None = None,
) -> tuple[list[StrategyCandidate], list[str]]:
    profile = PROFILES[kind]
    if (profile.direction != view.direction or not _positive(spot) or not isfinite(per_ticker_budget)
            or not isfinite(view.cash)):
        return [], []

    if isinstance(profile, TwoSidedProfile):
        if as_of is None or expiry is None or (view.requested_kind and view.requested_kind != kind):
            return [], []
        if not (7 if view.require_earnings else profile.min_dte) <= (expiry - as_of).days <= profile.max_dte:
            return [], []
        return _size_two_sided(ticker, spot, kind, quotes, per_ticker_budget, view.cash, settings, as_of, expiry)

    # If a caller accidentally supplies multiple expiries, never mix legs across them.
    pool = [q for q in quotes if q.ticker == ticker and q.right == profile.right
            and profile.min_dte <= q.dte <= profile.max_dte and _tradable(q, MAX_WING_SPREAD_PCT)]
    if not pool:
        return [], []
    expiry = min(pool, key=lambda q: (abs(q.dte - profile.target_dte), q.expiry)).expiry
    wings = [q for q in pool if q.expiry == expiry]
    primary = [q for q in wings if _tradable(q, MAX_LEG_SPREAD_PCT)]

    candidates, notes = [], []
    seen: set[tuple[float, ...]] = set()
    for variant in (Variant.STANDARD, Variant.CONSERVATIVE):
        legs = _legs_for_variant(profile, variant, primary, wings, spot, view.target_price)
        strikes = tuple(leg.quote.strike for leg in legs)
        if not legs or strikes in seen:
            continue
        seen.add(strikes)
        net = engine.net_premium(legs)
        if len(legs) == 2:
            width = abs(strikes[0] - strikes[1])
            signed_price = net if profile.family == "credit" else -net
            if not 0 < signed_price < width:
                continue
        build_args = dict(ticker=ticker, kind=kind, variant=variant, legs=legs, spot=spot,
                          r=settings.risk_free_rate, q=settings.dividend_yield)
        one = engine.build_candidate(**build_args, contracts=1, capital_required=0.0)
        if not _positive(one.max_loss) or (one.max_profit is not None and not _positive(one.max_profit)):
            continue
        if profile.family == "credit" and not _positive(one.max_profit):
            continue
        unit_capital = one.max_loss if profile.family == "credit" else round(-one.net_premium * one.multiplier, 2)
        if not _positive(unit_capital):
            continue
        # The engine quotes money to cents. Binary floats can otherwise floor
        # an exactly funded five-lot (e.g. $25.15 / $5.03) to four lots.
        contracts = int(min(MAX_CONTRACTS, Decimal(str(per_ticker_budget)) / Decimal(str(one.max_loss)),
                            Decimal(str(view.cash)) / Decimal(str(unit_capital))))
        if contracts < 1:
            if normalize_lang(settings.output_language) == "zh":
                notes.append(f"风险预算 ${per_ticker_budget:,.2f} 或可用资金 ${view.cash:,.2f} 不足以开 1 张 "
                             f"{kind.value}（单张最多亏 ${one.max_loss:,.2f}，需资金 ${unit_capital:,.2f}）。")
            else:
                notes.append(f"Risk budget ${per_ticker_budget:,.2f} or available cash ${view.cash:,.2f} cannot fund "
                             f"1 {kind.value} contract (max loss ${one.max_loss:,.2f}; capital ${unit_capital:,.2f}).")
            continue
        sized = engine.build_candidate(**build_args, contracts=contracts, capital_required=unit_capital * contracts)
        if not _positive(sized.max_loss) or Decimal(str(sized.max_loss)) > Decimal(str(per_ticker_budget)):
            continue
        if profile.family == "credit":
            sized.capital_required = sized.max_loss
        if _positive(sized.capital_required) and sized.capital_required <= view.cash:
            candidates.append(sized)
    return candidates, notes


def _size_two_sided(ticker, spot, kind, quotes, budget, cash, settings, as_of, expiry):
    zh = normalize_lang(settings.output_language) == "zh"
    legs, reason = select_legs(kind, quotes, ticker, spot, as_of, expiry)
    if not legs:
        if reason == "executable":
            note = "按卖腿买价和买腿卖价计算，净收入不为正。" if zh else "Nonpositive credit at executable bid/ask."
        else:
            note = "没有满足报价、腿形和盈亏要求的组合。" if zh else "No legs meet book, structure and payoff rules."
        return [], [f"{kind.value} {note}"]

    def price(n, variant):
        c = engine.build_candidate(
            ticker=ticker, kind=kind, legs=legs, contracts=n, variant=variant,
            spot=spot, r=settings.risk_free_rate, q=settings.dividend_yield, capital_required=0,
        )
        if not _positive(c.max_loss):
            return None
        c.capital_required = c.max_loss
        return c if valid_candidate(c, spot, as_of) else None

    one = price(1, Variant.STANDARD)
    if one is None:
        return [], ["无法核实单组风险。" if zh else "Invalid unit risk."]
    limit = min(Decimal(str(budget)), Decimal(str(cash)))
    units = min(MAX_CONTRACTS, int(limit // Decimal(str(one.max_loss))))
    while units > 0:
        standard = one if units == 1 else price(units, Variant.STANDARD)
        if standard and Decimal(str(standard.max_loss)) <= limit:
            result = [standard]
            if units >= 2:
                small = price(units // 2, Variant.CONSERVATIVE)
                if small and small.max_loss < standard.max_loss:
                    result.append(small)
            return result, []
        units -= 1
    return [], [f"{kind.value} 预算或现金不足，单组需要 ${one.max_loss:,.2f}。" if zh else
                f"{kind.value} needs ${one.max_loss:,.2f} of cash and risk budget for one group."]
