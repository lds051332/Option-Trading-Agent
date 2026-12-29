"""Choose limited-risk structures and gate each at its own expiry, never by Wheel's ticker flag."""

from datetime import date

from option_desk.general.profiles import family_of, is_two_sided
from option_desk.i18n import normalize_lang
from option_desk.schemas import CalendarGate, IvRegime, TradeView, StrategyKind, ViewDirection

_K = StrategyKind
_PREFERENCES = {
    ViewDirection.BULLISH: {
        IvRegime.LOW: (_K.LONG_CALL, _K.BULL_CALL_SPREAD, _K.LEAPS_CALL),
        IvRegime.NORMAL: (_K.BULL_CALL_SPREAD, _K.BULL_PUT_SPREAD, _K.LEAPS_CALL),
        IvRegime.HIGH: (_K.BULL_PUT_SPREAD, _K.BULL_CALL_SPREAD),
    },
    ViewDirection.BEARISH: {
        IvRegime.LOW: (_K.LONG_PUT, _K.BEAR_PUT_SPREAD),
        IvRegime.NORMAL: (_K.BEAR_PUT_SPREAD, _K.BEAR_CALL_SPREAD),
        IvRegime.HIGH: (_K.BEAR_CALL_SPREAD, _K.BEAR_PUT_SPREAD),
    },
    ViewDirection.NEUTRAL: {
        IvRegime.NORMAL: (_K.IRON_CONDOR,),
        IvRegime.HIGH: (_K.IRON_CONDOR, _K.IRON_BUTTERFLY),
        IvRegime.UNKNOWN: (_K.IRON_CONDOR,),
    },
    ViewDirection.VOLATILE: {
        IvRegime.LOW: (_K.LONG_STRADDLE, _K.LONG_STRANGLE),
        IvRegime.NORMAL: (_K.LONG_STRANGLE,),
        IvRegime.UNKNOWN: (_K.LONG_STRANGLE,),
    },
}


def eligible_kinds(direction: ViewDirection, regime: IvRegime,
                   requested_kind: StrategyKind | None = None) -> tuple[StrategyKind, ...]:
    bucket = IvRegime.HIGH if regime == IvRegime.RICH else regime
    if bucket == IvRegime.UNKNOWN and not is_two_sided(direction):
        bucket = IvRegime.NORMAL
    kinds = _PREFERENCES.get(direction, {}).get(bucket, ())
    return tuple(k for k in kinds if requested_kind is None or requested_kind == k)


def exclusion_reason(view: TradeView, regime: IvRegime, lang: str) -> str:
    if not eligible_kinds(view.direction, regime):
        if view.direction == ViewDirection.NEUTRAL:
            return _L(lang, "Low IV does not support selling volatility.", "低 IV 不卖波动，暂不支持日历价差。")
        return _L(lang, "High IV makes buying volatility too expensive.", "IV 偏高，买波动成本过高。")
    if view.requested_kind and not eligible_kinds(view.direction, regime, view.requested_kind):
        name = view.requested_kind.value
        return _L(lang, f"{name} excluded by IV. No substitution.", f"当前 IV 不允许 {name}，不替换策略。")
    return ""


def _L(lang: str, en: str, zh: str) -> str:
    return zh if normalize_lang(lang) == "zh" else en


def candidate_gate(
    kind: StrategyKind, as_of: date, expiry: date, calendar: CalendarGate, lang: str,
) -> tuple[list[str], list[str], bool]:
    family = family_of(kind)
    blocked, warnings = [], []
    reduce = False
    earnings = sorted({d for d in calendar.earnings_dates if as_of <= d <= expiry})
    if kind == StrategyKind.LEAPS_CALL:
        if earnings:
            n = len(earnings)
            warnings.append(_L(lang, f"The holding period includes {n} known earnings date(s); more may be announced.",
                               f"持有期覆盖 {n} 个已知财报日，后续可能公布更多。"))
        return blocked, warnings, False

    if earnings:
        days = ", ".join(map(str, earnings))
        if family == "credit":
            blocked.append(_L(lang, f"Credit spread blocked: earnings before or at expiry ({days}).",
                               f"到期前（含到期日）有财报（{days}），不做贷方价差。"))
        else:
            warnings.append(_L(lang, f"IV may fall after earnings ({days}).", f"财报后 IV 可能回落（{days}）。"))
            reduce = family == "long"

    fomc = sorted({d for d in calendar.fomc_dates if as_of <= d <= expiry})
    if fomc:
        days = ", ".join(map(str, fomc))
        warnings.append(_L(lang, f"FOMC decision in holding window: {days}.", f"持有期内有 FOMC 决议：{days}。"))
        reduce |= family == "credit"
    soft = sorted({(e.event_date, e.kind) for e in calendar.soft_macros if as_of <= e.event_date <= expiry})
    if soft:
        releases = ", ".join(f"{name} {day}" for day, name in soft)
        warnings.append(_L(lang, f"Scheduled data releases in holding window: {releases}.",
                           f"持有期内有数据发布：{releases}。"))
        reduce |= family == "credit"
    return blocked, warnings, reduce
