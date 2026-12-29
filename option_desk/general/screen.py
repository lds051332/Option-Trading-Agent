"""Assemble a deterministic candidate snapshot; the network boundary is screen_general."""

from datetime import date, datetime, time, timezone
from decimal import Decimal
from math import isfinite

from option_desk.calendar.gates import evaluate_calendar
from option_desk.chain.market import fetch_completed_closes
from option_desk.chain.quality import build_iv_context, build_trend_context
from option_desk.chain.screener import fetch_spot
from option_desk.config import Settings
from option_desk.general.books import ExpiryBooks, paired_iv_context
from option_desk.general.earnings import fetch_evidence, known_window, select_expiry
from option_desk.general.chain import chain_session, list_expiries, load_both_sides, pick_expiry
from option_desk.general.eligibility import candidate_gate, eligible_kinds, exclusion_reason
from option_desk.general.profiles import MAX_CANDIDATES_PER_TICKER, PROFILES, is_two_sided
from option_desk.general.score import score_strategy
from option_desk.general.hedge import HEDGES, hedge_candidates
from option_desk.general.term_spreads import TERM, term_candidates, term_expiries
from option_desk.general.templates import build_template_candidates
from option_desk.i18n import t
from option_desk.schemas import CalendarGate, ContractQuote, DeskMode, IvRegime, StrategyKind, TickerSnapshot, TradeView


def _anchor(dates: list[date], as_of: date) -> date | None:
    # The credit profile defines the 21–60-day near-term IV window, even when
    # the user's view ultimately selects no credit spread. Never substitute LEAPS IV.
    return pick_expiry(dates, as_of, PROFILES[StrategyKind.BULL_PUT_SPREAD])


def assemble_general_snapshot(
    *, ticker: str, spot: float, as_of: date, view: TradeView,
    quotes_by_expiry: dict[date, list[ContractQuote]], closes: list[float],
    calendar: CalendarGate, settings: Settings, n_tickers: int, directory: list[date] | None = None,
) -> TickerSnapshot:
    if n_tickers < 1 or not isfinite(spot) or spot <= 0:
        raise ValueError("A positive spot and ticker count are required")
    dates = list(quotes_by_expiry) if directory is None else directory
    lang = settings.output_language
    notes, candidates = [], []
    term = view.requested_kind in TERM
    hedge = view.direction == "hedge"
    paired = is_two_sided(view.direction) and not term
    if paired:
        anchor = select_expiry(dates, as_of, view, calendar)
        book = [q for q in quotes_by_expiry.get(anchor, []) if q.ticker == ticker and q.expiry == anchor
                and q.dte == (anchor - as_of).days]
        if calendar.ticker != ticker:
            book = []
            anchor = None
            notes.append("财报日历标的不一致。" if lang == "zh" else "Earnings calendar ticker mismatch.")
        iv = paired_iv_context(book, spot, closes)
        if view.require_earnings and not known_window(calendar, as_of):
            notes.append("无法核实下次财报日期。" if lang == "zh" else "No reliable next earnings date.")
        elif anchor is None:
            notes.append("没有满足期限及事件要求的到期日。" if lang == "zh" else
                         "No expiry meets the term and event requirements.")
        elif not book:
            notes.append(f"{anchor} 无有效报价。" if lang == "zh" else f"No valid quotes on {anchor}.")
        else:
            dte = (anchor - as_of).days
            notes.append(f"{anchor}（{dte} 天）同价 C/P 平均 IV。" if lang == "zh" else
                         f"Common-strike C/P mean IV for {anchor} ({dte} DTE).")
            if not iv or iv.regime == IvRegime.UNKNOWN:
                notes.append("IV/HV 未知，限制策略范围。" if lang == "zh" else "IV/HV unknown. Limited selection.")
    else:
        anchor = _anchor(dates, as_of)
        iv = build_iv_context(quotes_by_expiry[anchor] if anchor else [], spot, closes)
    if not paired and (iv is None or iv.regime is IvRegime.UNKNOWN):
        notes.append("近月 IV/HV 数据不足，采用正常 IV 的策略顺序。" if lang == "zh" else
                     "Near-term IV/HV unavailable; using normal-IV strategy order.")
    regime = iv.regime if iv else IvRegime.UNKNOWN
    for kind in eligible_kinds(view.direction, regime, view.requested_kind):
        if kind in TERM:
            books = ExpiryBooks(ticker, as_of, lambda exp: quotes_by_expiry.get(exp, []))
            variants, skipped = term_candidates(books, dates, spot, view, calendar, n_tickers, lang,
                                                rate=settings.risk_free_rate, dividend_yield=settings.dividend_yield)
        elif kind in HEDGES:
            variants, skipped = hedge_candidates(kind, ticker, spot, as_of, anchor,
                                                  quotes_by_expiry.get(anchor, []), view, n_tickers, lang,
                                                  rate=settings.risk_free_rate, dividend_yield=settings.dividend_yield)
        else:
            exp = anchor if paired else pick_expiry(dates, as_of, PROFILES[kind])
            if paired and not book:
                continue
            if exp is None or not quotes_by_expiry.get(exp):
                notes.append(f"{kind.value}：窗口内无可用到期日或报价。" if lang == "zh" else
                             f"{kind.value}: no available expiry or quotes in the target window.")
                continue
            variants, skipped = build_template_candidates(
                ticker=ticker, spot=spot, view=view, kind=kind, quotes=quotes_by_expiry[exp],
                per_ticker_budget=Decimal(str(view.risk_budget)) / n_tickers,
                settings=settings, as_of=as_of, expiry=exp,
            )
        notes.extend(skipped)
        for candidate in variants:
            blocked, warnings, _ = candidate_gate(kind, as_of, candidate.legs[0].quote.expiry, calendar, lang, view.require_earnings)
            warnings = list(dict.fromkeys([*candidate.warnings, *warnings]))
            score = score_strategy(candidate, spot=spot, direction=view.direction,
                                   iv_hv_ratio=iv.iv_hv_ratio if iv else None, closes=closes)
            if paired and candidate.greeks:
                g = candidate.greeks
                iron = view.direction == "neutral"
                if not (g.vega < 0 < g.theta if iron else g.theta < 0 < g.vega):
                    warnings.append("组合 Vega 或 Theta 符号不同于常见情况，请核对逐腿数据。" if lang == "zh" else
                                    "Unusual Vega or Theta sign. Review the individual legs.")
            candidates.append(candidate.model_copy(update={"blocked_reasons": blocked, "warnings": warnings,
                                                          "strategy_score": score}))
    if reason := exclusion_reason(view, regime, lang):
        notes.append(reason)
    if not candidates and not notes:
        notes.append(t(lang, "note_general_no_legs"))
    return TickerSnapshot(
        ticker=ticker, spot=spot, as_of=as_of, fetched_at=datetime.combine(as_of, time.min, timezone.utc),
        mode=DeskMode.GENERAL, buckets={}, candidates=candidates[:MAX_CANDIDATES_PER_TICKER],
        calendar=calendar.model_copy(update={"hard_skip": False, "hard_reasons": []}),
        shares=view.holdings[ticker].shares if hedge and ticker in view.holdings else None,
        cost_basis=view.holdings[ticker].cost_basis if hedge and ticker in view.holdings else None,
        iv_context=iv, trend_context=build_trend_context(spot, closes), notes=list(dict.fromkeys(notes)),
    )


@chain_session()
def screen_general(ticker: str, as_of: date, settings: Settings, view: TradeView, n_tickers: int,
                   started: datetime | None = None) -> TickerSnapshot:
    fetched = datetime.now(timezone.utc)
    spot = fetch_spot(ticker)
    if not isfinite(spot) or spot <= 0:
        raise ValueError(f"{ticker}: invalid spot quote")
    dates = list_expiries(ticker)
    closes, coverage = fetch_completed_closes(ticker, now=started or fetched) if dates else ([], None)
    books = ExpiryBooks(ticker, as_of, lambda exp: load_both_sides(ticker, exp, spot, as_of, settings))
    cache = books.quotes

    if view.requested_kind in TERM:
        calendar = fetch_evidence(ticker, as_of)
        near, far = term_expiries(dates, as_of)
        if near and far and not candidate_gate(view.requested_kind, as_of, near, calendar, settings.output_language)[0]:
            books.load(near)
            books.load(far)
    elif view.direction == "hedge":
        calendar = fetch_evidence(ticker, as_of)
        books.load(_anchor(dates, as_of))
    elif is_two_sided(view.direction):
        calendar = fetch_evidence(ticker, as_of)
        books.load(select_expiry(dates, as_of, view, calendar))
    else:
        anchor = _anchor(dates, as_of)
        iv = build_iv_context(books.load(anchor), spot, closes)
        regime = iv.regime if iv else IvRegime.UNKNOWN
        for kind in eligible_kinds(view.direction, regime, view.requested_kind):
            books.load(pick_expiry(dates, as_of, PROFILES[kind]))
        holding_end = max(cache, default=as_of)
        if cache and any(cache.values()):
            calendar = evaluate_calendar(ticker, as_of, holding_end, settings)
        else:
            calendar = CalendarGate(ticker=ticker, holding_start=as_of, holding_end=holding_end, hard_skip=False)
    if books.failed and len(books.failed) == len(cache):
        raise ValueError("All requested chains unavailable")
    snapshot = assemble_general_snapshot(ticker=ticker, spot=spot, as_of=as_of, view=view,
                                         quotes_by_expiry=cache, closes=closes, calendar=calendar,
                                         settings=settings, n_tickers=n_tickers, directory=dates)
    if coverage and coverage.last_session != coverage.expected_session:
        last = coverage.last_session or "—"
        expected = coverage.expected_session
        snapshot.notes.append(f"日线截至 {last}，预期 {expected}。" if settings.output_language == "zh" else
                              f"Daily closes through {last}, expected {expected}.")
    return snapshot.model_copy(update={"fetched_at": fetched, "daily_close_coverage": coverage})
