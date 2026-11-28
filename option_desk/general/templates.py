"""Generate executable, finite-risk variants from one ticker's selected expiry."""

from decimal import Decimal
from math import isclose, isfinite

from option_desk.chain.screener import select_bucket
from option_desk.config import Settings
from option_desk.general.profiles import (
    CREDIT_WING_PCT, MAX_CONTRACTS, MAX_LEG_SPREAD_PCT, MAX_WING_SPREAD_PCT,
    PROFILES, TemplateProfile,
)
from option_desk.i18n import normalize_lang
from option_desk.schemas import (
    ContractQuote, LegSide, OptionLeg, OptionRight, QuoteSource,
    StrategyCandidate, StrategyKind, TradeView, Variant,
)
from option_desk.strategy import engine


def _positive(x: float | None) -> bool:
    return x is not None and isfinite(x) and x > 0


def _tradable(q: ContractQuote, spread_limit: float) -> bool:
    if q.quote_source != QuoteSource.NBBO or not all(_positive(v) for v in (q.bid, q.ask, q.mid, q.strike, q.iv)):
        return False
    if q.ask < q.bid or not 0 <= q.delta <= 1 or not 0 <= q.spread_pct <= spread_limit:
        return False
    # _row_quote stores the midpoint and relative spread rounded to four decimals.
    # Recheck the unrounded book: a crossed or wide market isn't fixed by its metadata.
    midpoint = q.bid + (q.ask - q.bid) / 2
    return (isclose(q.mid, midpoint, rel_tol=1e-12, abs_tol=0.0000500001)
            and (q.ask - q.bid) / midpoint <= spread_limit + 1e-12)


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
    quotes: list[ContractQuote], per_ticker_budget: float, settings: Settings,
) -> tuple[list[StrategyCandidate], list[str]]:
    profile = PROFILES[kind]
    if (profile.direction != view.direction or not _positive(spot) or not isfinite(per_ticker_budget)
            or not isfinite(view.cash)):
        return [], []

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
        if not _positive(sized.max_loss) or sized.max_loss > per_ticker_budget:
            continue
        if profile.family == "credit":
            sized.capital_required = sized.max_loss
        if _positive(sized.capital_required) and sized.capital_required <= view.cash:
            candidates.append(sized)
    return candidates, notes
