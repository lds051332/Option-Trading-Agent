"""Choose limited-risk structures and gate each at its own expiry, never by Wheel's ticker flag."""

from datetime import date

from option_desk.general.earnings import covers_event, known_window
from option_desk.general.profiles import family_of, is_short_premium, is_two_sided
from option_desk.i18n import normalize_lang
from option_desk.schemas import CalendarGate, IvRegime, TradeView, StrategyKind, ViewDirection

_K = StrategyKind
_PREFERENCES = {
    ViewDirection.HEDGE: {
        IvRegime.LOW: (_K.PROTECTIVE_PUT,),
        IvRegime.NORMAL: (_K.COLLAR,),
        IvRegime.HIGH: (_K.COLLAR,),
    },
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
    if requested_kind == _K.CALENDAR and direction == ViewDirection.NEUTRAL:
        return (_K.CALENDAR,)
    if requested_kind == _K.DIAGONAL and direction in (ViewDirection.BULLISH, ViewDirection.BEARISH):
        return (_K.DIAGONAL,)
    bucket = IvRegime.HIGH if regime == IvRegime.RICH else regime
    if bucket == IvRegime.UNKNOWN and not is_two_sided(direction):
        bucket = IvRegime.NORMAL
    kinds = _PREFERENCES.get(direction, {}).get(bucket, ())
    return tuple(k for k in kinds if requested_kind is None or requested_kind == k)


def exclusion_reason(view: TradeView, regime: IvRegime, lang: str) -> str:
    if eligible_kinds(view.direction, regime, view.requested_kind):
        return ""
    if not eligible_kinds(view.direction, regime):
        if view.direction == ViewDirection.NEUTRAL:
            return _L(lang, "Low IV does not support selling volatility.", "低 IV 不卖波动，可单独选择日历价差。")
        return _L(lang, "High IV makes buying volatility too expensive.", "IV 偏高，买波动成本过高。")
    if view.requested_kind and not eligible_kinds(view.direction, regime, view.requested_kind):
        name = view.requested_kind.value
        return _L(lang, f"{name} excluded by IV. No substitution.", f"当前 IV 不允许 {name}，不替换策略。")
    return ""


def _L(lang: str, en: str, zh: str) -> str:
    return zh if normalize_lang(lang) == "zh" else en


def candidate_gate(
    kind: StrategyKind, as_of: date, expiry: date, calendar: CalendarGate, lang: str,
    require_earnings: bool = False,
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

    if family == "term":
        from option_desk.general.term_spreads import term_gate
        blocked, warnings = term_gate(calendar, as_of, expiry, lang)
        earnings = []  # Already checked with the verified window.
    if family in ("iron", "long_vol"):
        window = known_window(calendar, as_of)
        if require_earnings and not covers_event(calendar, as_of, expiry):
            blocked.append(_L(lang, "Expiry does not cover verified earnings.", "到期日未覆盖可信财报日期。"))
        if window and window[0] <= expiry:
            earnings = sorted(set(earnings + list(window)))
        if not window:
            missing = getattr(calendar, "earnings_status", None) == "not_reported"
            if missing:
                warnings.append(_L(lang, "No reported date. Earnings may still occur.", "未查到财报日期，并非确认没有。"))
            else:
                target = blocked if family == "iron" else warnings
                target.append(_L(lang, "Earnings calendar unavailable or ambiguous.", "财报日历不可用或日期不确定。"))
    if earnings:
        days = ", ".join(map(str, earnings))
        if family == "iron":
            blocked.append(_L(lang, f"Iron strategy blocked by earnings ({days}).", f"财报阻止铁系开仓（{days}）。"))
        elif family == "long_vol":
            warnings.append(_L(lang, f"Earnings ({days}): IV may drop quickly afterwards. Even a move can lose "
                               "money, including the entire premium.",
                               f"财报日期 {days}。财报后 IV 可能快速回落，有波动也可能亏损，可损失全部权利金。"))
        elif family == "credit":
            blocked.append(_L(lang, f"Credit spread blocked: earnings before or at expiry ({days}).",
                               f"到期前（含到期日）有财报（{days}），不做贷方价差。"))
        else:
            warnings.append(_L(lang, f"IV may fall after earnings ({days}).", f"财报后 IV 可能回落（{days}）。"))
            reduce = family == "long"

    fomc = sorted({d for d in calendar.fomc_dates if as_of <= d <= expiry})
    if fomc:
        days = ", ".join(map(str, fomc))
        warnings.append(_L(lang, f"FOMC decision in holding window: {days}.", f"持有期内有 FOMC 决议：{days}。"))
        reduce |= is_short_premium(kind)
    soft = sorted({(e.event_date, e.kind) for e in calendar.soft_macros if as_of <= e.event_date <= expiry})
    if soft:
        releases = ", ".join(f"{name} {day}" for day, name in soft)
        warnings.append(_L(lang, f"Scheduled data releases in holding window: {releases}.",
                           f"持有期内有数据发布：{releases}。"))
        reduce |= is_short_premium(kind)
    return blocked, warnings, reduce
