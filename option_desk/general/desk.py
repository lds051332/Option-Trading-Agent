"""Decisions for the defined-risk directional desk, using only listed candidates."""

from __future__ import annotations

from decimal import Decimal
from math import isfinite

from option_desk.chain.quality import breach_exceeds_delta
from option_desk.general.eligibility import candidate_gate, eligible_kinds, family_of
from option_desk.i18n import market_label, normalize_lang
from option_desk.payoff import expiration_payoff
from option_desk.schemas import (
    DeskAction, DeskOutput, EventAction, IvRegime, LegSide, MarketLabel, MarketRegime,
    ScoutedEvent, StrategyCandidate, StrategyKind, TickerDecision, TickerSnapshot,
    TradeView, TrendLabel, Variant, ViewDirection,
)
from option_desk.strategy.wheel import structure_for


def _L(lang: str, en: str, zh: str) -> str:
    return zh if normalize_lang(lang) == "zh" else en


def _events_for(ticker: str, events: list[ScoutedEvent]) -> list[ScoutedEvent]:
    return [e for e in events if not e.tickers or ticker in e.tickers]


def _regime(snap: TickerSnapshot) -> IvRegime:
    return snap.iv_context.regime if snap.iv_context else IvRegime.UNKNOWN


def _earnings_in_window(snap: TickerSnapshot, candidate: StrategyCandidate) -> bool:
    return bool(candidate.legs) and any(
        snap.as_of <= day <= candidate.legs[0].quote.expiry for day in snap.calendar.earnings_dates
    )


def _breach_inputs(candidate: StrategyCandidate) -> tuple[float | None, float]:
    # Historical breaches concern only the short leg of a credit spread, never a debit wing.
    if candidate.strategy_score and family_of(candidate.kind) == "credit":
        short = next((leg for leg in candidate.legs if leg.side == LegSide.SHORT), None)
        if short:
            return candidate.strategy_score.hist_breach_rate, short.quote.delta
    return None, 0.0


def general_reduce(
    snap: TickerSnapshot, candidate: StrategyCandidate, market: MarketRegime | None,
    view: TradeView, events: list[ScoutedEvent], *, lang: str = "en",
) -> list[str]:
    """Reasons to prefer less exposure; none of these is a veto."""
    reasons = []
    trend = snap.trend_context.label if snap.trend_context else TrendLabel.UNKNOWN
    if (view.direction, trend) in {
        (ViewDirection.BULLISH, TrendLabel.DOWN), (ViewDirection.BEARISH, TrendLabel.UP),
    }:
        reasons.append(_L(lang, "The stock's trend is against the view.", "标的走势与观点相反。"))
    if view.direction == ViewDirection.BULLISH and market and market.label in (MarketLabel.CAUTION, MarketLabel.RISK_OFF):
        label = market_label(market.label, lang)
        reasons.append(_L(lang, f"Market conditions are {label}.", f"市场环境：{label}。"))
    for event in _events_for(snap.ticker, events):
        if event.action == EventAction.REDUCE:
            reasons.append(_L(lang, f"Risk-reducing news: {event.title}.", f"新闻提示应降风险：{event.title}。"))
    if candidate.legs:
        _, warnings, reduce = candidate_gate(candidate.kind, snap.as_of, candidate.legs[0].quote.expiry, snap.calendar, lang)
        if reduce:
            reasons.extend(warnings)
    if breach_exceeds_delta(*_breach_inputs(candidate)):
        variant = "标准档" if candidate.variant == Variant.STANDARD else "保守档"
        reasons.append(_L(
            lang,
            f"The {candidate.variant.value} credit spread's short strike has an elevated historical breach rate versus its delta.",
            f"{variant}贷方价差卖出腿的历史击穿率相对 Delta 偏高。",
        ))
    return reasons


def _positive(value: float | None) -> bool:
    return value is not None and isfinite(value) and value > 0


def _sizing_error(candidate: StrategyCandidate, lang: str) -> str | None:
    if candidate.contracts < 1:
        return _L(lang, "Open rejected: fewer than one contract.", "已拒绝开仓：张数不足一张。")
    if not _positive(candidate.max_loss) or not _positive(candidate.capital_required):
        return _L(lang, "Open rejected: maximum loss and required capital must both be finite and positive.",
                  "已拒绝开仓：最大亏损和所需资金必须是有限正数。")
    if not candidate.legs:
        return _L(lang, "Open rejected: this candidate has no option legs.", "已拒绝开仓：候选没有期权腿。")
    return None


class _Allocation:
    """Accumulate only accepted positions; compare exact dollar totals at the cap."""

    def __init__(self, view: TradeView):
        # A deserialized or model_copy(update=...) view must not turn an invalid cap into unlimited cash.
        self.cash = Decimal(str(view.cash)) if _positive(view.cash) else Decimal(0)
        self.budget = Decimal(str(view.risk_budget)) if _positive(view.risk_budget) else Decimal(0)

    def fits(self, c: StrategyCandidate) -> bool:
        return Decimal(str(c.capital_required)) <= self.cash and Decimal(str(c.max_loss)) <= self.budget

    def spend(self, c: StrategyCandidate) -> None:
        self.cash -= Decimal(str(c.capital_required))
        self.budget -= Decimal(str(c.max_loss))


def _skip(ticker: str, why: str) -> TickerDecision:
    return TickerDecision(ticker=ticker, action=DeskAction.SKIP, why=why)


def _budget_error(lang: str) -> str:
    return _L(lang, "Not enough remaining cash or risk budget for this position.", "剩余现金或风险预算不足以开仓。")


def _news_error(event: ScoutedEvent, lang: str) -> str:
    if event.action == EventAction.SKIP:
        return _L(lang, f"News requires skipping this ticker: {event.title}.", f"新闻要求跳过这个标的：{event.title}。")
    return _L(lang, f"News allows only spreads: {event.title}.", f"新闻要求只做价差：{event.title}。")


_KIND_ZH = {
    StrategyKind.BULL_PUT_SPREAD: "牛市看跌价差", StrategyKind.BEAR_CALL_SPREAD: "熊市看涨价差",
    StrategyKind.BULL_CALL_SPREAD: "牛市看涨价差", StrategyKind.BEAR_PUT_SPREAD: "熊市看跌价差",
    StrategyKind.LONG_CALL: "买入看涨期权", StrategyKind.LONG_PUT: "买入看跌期权", StrategyKind.LEAPS_CALL: "长期看涨期权",
}


def _open_why(c: StrategyCandidate, snap: TickerSnapshot, reasons: list[str], lang: str) -> str:
    strikes = "/".join(f"{leg.right.value}{leg.quote.strike:g}" for leg in c.legs)
    expiry = c.legs[0].quote.expiry
    variant = "保守档" if c.variant == Variant.CONSERVATIVE else "标准档"
    why = _L(lang, f"Open {c.contracts} × {c.variant.value} {c.kind.value} ({strikes}, expires {expiry}); "
             f"maximum loss ${c.max_loss:,.2f}.",
             f"选择 {c.contracts} 张{variant}{_KIND_ZH[c.kind]}（{strikes}，到期日 {expiry}），最大亏损 ${c.max_loss:,.2f}。")
    if c.kind == StrategyKind.LEAPS_CALL:
        why += _L(lang, " This long-dated stock substitute spans several earnings reports.", " 这是替代持股的长期期权，持有期覆盖多次财报。")
    elif family_of(c.kind) == "debit" and _earnings_in_window(snap, c):
        why += _L(lang, " A post-earnings IV drop can hurt the debit spread.", " 财报后 IV 回落可能令借方价差贬值。")
    return " ".join([why, *dict.fromkeys(reasons)])


def _pick(
    snap: TickerSnapshot, events: list[ScoutedEvent], view: TradeView, lang: str,
    market: MarketRegime | None, remaining: _Allocation,
) -> TickerDecision:
    relevant = _events_for(snap.ticker, events)
    veto = next((e for e in relevant if e.action == EventAction.SKIP), None)
    if veto:
        return _skip(snap.ticker, _news_error(veto, lang))
    spread_only = next((e for e in relevant if e.action == EventAction.SPREAD_ONLY), None)
    kinds = list(eligible_kinds(view.direction, _regime(snap)))
    candidates = [c for c in snap.candidates if c.kind in kinds]
    if not candidates:
        why = _L(lang, "No eligible candidates.", "没有符合条件的候选。")
        return _skip(snap.ticker, " ".join([why, *snap.notes]))
    if all(c.blocked_reasons for c in candidates):
        reasons = dict.fromkeys(reason for c in candidates for reason in c.blocked_reasons)
        why = _L(lang, "All candidates are blocked:", "全部候选均被阻止：")
        return _skip(snap.ticker, " ".join([why, *reasons]))

    single = StrategyKind.LONG_CALL if view.direction == ViewDirection.BULLISH else StrategyKind.LONG_PUT
    debit = StrategyKind.BULL_CALL_SPREAD if view.direction == ViewDirection.BULLISH else StrategyKind.BEAR_PUT_SPREAD
    prefer_debit = single in kinds and debit in kinds and any(
        c.kind == single and _earnings_in_window(snap, c) for c in candidates
    )
    if prefer_debit:
        kinds.remove(debit)
        kinds.insert(kinds.index(single), debit)

    last_error = ""
    over_budget = False
    for kind in kinds:
        options = [c for c in candidates if c.kind == kind and not c.blocked_reasons]
        if not options:
            continue
        if spread_only and family_of(kind) == "long":
            last_error = _news_error(spread_only, lang)
            continue
        # Use the standard variant's risk signals to decide whether to move away from it.
        default = next((c for c in options if c.variant == Variant.STANDARD), options[0])
        reasons = general_reduce(snap, default, market, view, relevant, lang=lang)
        order = (Variant.CONSERVATIVE, Variant.STANDARD) if reasons else (Variant.STANDARD, Variant.CONSERVATIVE)
        for variant in order:
            for c in options:
                if c.variant != variant:
                    continue
                error = _sizing_error(c, lang)
                if error:
                    last_error = error
                    continue
                if not remaining.fits(c):
                    over_budget = True
                    continue
                remaining.spend(c)
                if kind == debit and prefer_debit:
                    reasons.append(_L(lang, "Earnings in the single option's window favor a debit spread.",
                                      "单腿买方期权的持有期内有财报，优先借方价差。"))
                return TickerDecision(ticker=snap.ticker, action=DeskAction.OPEN, candidate_id=c.candidate_id,
                                      why=_open_why(c, snap, reasons, lang))
    why = _budget_error(lang) if over_budget else last_error or _L(lang, "No eligible candidates.", "没有符合条件的候选。")
    return _skip(snap.ticker, why)


def heuristic_general_desk(
    snapshots: list[TickerSnapshot], events: list[ScoutedEvent], view: TradeView,
    lang: str = "en", market: MarketRegime | None = None,
) -> DeskOutput:
    remaining = _Allocation(view)
    return DeskOutput(
        decisions=[_pick(snap, events, view, lang, market, remaining) for snap in snapshots],
        portfolio_note=_L(lang, "Rule-based decision (no model call).", "启发式规则决策（未调用模型）。"),
    )


def _find_candidate(snap: TickerSnapshot, proposed_id: str | None) -> StrategyCandidate | None:
    if not proposed_id:
        return None
    exact = next((c for c in snap.candidates if c.candidate_id == proposed_id), None)
    if exact is not None:
        return exact
    folded = proposed_id.strip().casefold()
    return next((c for c in snap.candidates if c.candidate_id.strip().casefold() == folded), None)


def _open_error(
    snap: TickerSnapshot, candidate: StrategyCandidate, events: list[ScoutedEvent],
    view: TradeView, remaining: _Allocation, lang: str,
) -> str | None:
    if candidate.blocked_reasons:
        return "; ".join(candidate.blocked_reasons)
    if candidate.kind not in eligible_kinds(view.direction, _regime(snap)):
        return _L(lang, "Open rejected: strategy is not eligible for this direction and IV regime.",
                  "已拒绝开仓：策略不符合这个方向和 IV 水平。")
    relevant = _events_for(snap.ticker, events)
    veto = next((e for e in relevant if e.action == EventAction.SKIP), None)
    if veto:
        return _news_error(veto, lang)
    if family_of(candidate.kind) == "long":
        spread_only = next((e for e in relevant if e.action == EventAction.SPREAD_ONLY), None)
        if spread_only:
            return _news_error(spread_only, lang)
    error = _sizing_error(candidate, lang)
    if error:
        return error
    return None if remaining.fits(candidate) else _budget_error(lang)


def enforce_general_rules(
    output: DeskOutput, snapshots: list[TickerSnapshot], events: list[ScoutedEvent], view: TradeView, lang: str = "en",
) -> DeskOutput:
    """Stamp candidate facts, never model-proposed economics. Allocation follows proposal order."""
    by_ticker = {s.ticker: s for s in snapshots}
    remaining = _Allocation(view)
    seen: set[str] = set()
    cleaned = []
    for d in output.decisions:
        snap = by_ticker.get(d.ticker)
        if snap is None or d.ticker in seen:
            continue
        seen.add(d.ticker)
        if d.action == DeskAction.CLOSE_EARLY:
            cleaned.append(_skip(d.ticker, _L(lang, "There is no position data here to close a trade.", "这里没有持仓数据，不能提前平仓。")))
            continue
        if d.action == DeskAction.SKIP:
            cleaned.append(_skip(d.ticker, d.why))
            continue
        candidate = _find_candidate(snap, d.candidate_id)
        if candidate is None:
            cleaned.append(_skip(d.ticker, _L(lang, "Open rejected: this candidate does not exist.", "已拒绝开仓：这个候选不存在。")))
            continue
        error = _open_error(snap, candidate, events, view, remaining, lang)
        if error:
            cleaned.append(_skip(d.ticker, error))
            continue
        remaining.spend(candidate)
        anchor = next((leg for leg in candidate.legs if leg.side == LegSide.SHORT), candidate.legs[0])
        cleaned.append(d.model_copy(update={"candidate_id": candidate.candidate_id, "structure": structure_for(candidate.kind),
                                            "contract_id": anchor.quote.contract_id, "delta_bucket": None}))
    for ticker in by_ticker:
        if ticker not in seen:
            cleaned.append(_skip(ticker, _L(lang, "The model gave no decision for this ticker; defaulting to SKIP.",
                                            "模型没有给出这个标的的决策，默认跳过。")))
    return output.model_copy(update={"decisions": cleaned})


def attach_general_payoffs(output: DeskOutput, snapshots: list[TickerSnapshot]) -> DeskOutput:
    by_ticker = {s.ticker: s for s in snapshots}
    decisions = []
    for d in output.decisions:
        snap = by_ticker.get(d.ticker)
        candidate = _find_candidate(snap, d.candidate_id) if snap and d.action == DeskAction.OPEN else None
        payoff = expiration_payoff(candidate, snap.spot) if candidate is not None else None
        decisions.append(d.model_copy(update={"payoff": payoff}))
    return output.model_copy(update={"decisions": decisions})
