"""Text report for the exact final combinations approved by the shared desk."""
from decimal import Decimal
from math import isfinite

from option_desk.finch.render import _quote_attribution
from option_desk.general.desk import _Allocation, _KIND_ZH, _open_error, budget_risk
from option_desk.general.hedge import HEDGES
from option_desk.general.term_spreads import TERM
from option_desk.payoff import expiration_payoff
from option_desk.schemas import DeskAction, DeskRun, LegSide


def _usd(n):
    return f"${n:,.2f}"


def _verified_chart(d, c, snap) -> bool:
    """Keep the report bound to the same contracts, dates and prices as the chart."""
    if c.kind not in TERM + HEDGES:
        return True
    anchor = next((l for l in c.legs if l.side == LegSide.SHORT), c.legs[0])
    if d.contract_id != anchor.quote.contract_id:
        return False
    curves = d.term_curves
    if c.kind in HEDGES:
        return curves is None and d.payoff is not None and d.payoff == expiration_payoff(c, snap.spot)
    near, far = (leg.quote for leg in c.legs)
    if (d.payoff is not None or curves is None or curves.candidate_id != c.candidate_id
            or curves.kind != c.kind or curves.spot != snap.spot or curves.contracts != c.contracts
            or curves.today.date != snap.as_of or curves.front.date != near.expiry or curves.far_expiry != far.expiry):
        return False
    grid = [p.spot for p in curves.today.points]
    if (not 2 <= len(grid) <= 1000 or grid != sorted(set(grid)) or grid[0] < 0
            or grid != [p.spot for p in curves.front.points]
            or not {snap.spot, near.strike, far.strike}.issubset(grid)):
        return False
    for curve in (curves.today, curves.front):
        if any(not isfinite(p.spot) or not isfinite(p.pnl) for p in curve.points):
            return False
        zeros = {p.spot for p in curve.points if p.pnl == 0}
        if (curve.breakevens != sorted(set(curve.breakevens)) or not zeros.issuperset(curve.breakevens)
                or any(a.pnl * b.pnl < 0 for a, b in zip(curve.points, curve.points[1:]))):
            return False
    return True


def render_general_run(run: DeskRun) -> str:
    view = run.view
    if view is None or run.mode != "general":
        raise ValueError("General view required")
    zh = run.language == "zh"

    def tr(en, cn):
        return cn if zh else en

    direction = {"bullish": "看涨", "bearish": "看跌", "neutral": "区间震荡", "volatile": "大幅波动", "hedge": "持股保护"}
    lines = [tr("General options desk", "通用期权决策台") + f" · {run.as_of}",
             f"{tr(view.direction.value, direction[view.direction])} · {tr('cash', '现金')} {_usd(view.cash)} · "
             f"{tr('risk budget', '风险预算')} {_usd(view.risk_budget)}"]
    if view.requested_kind:
        lines.append(tr("Only ", "只做") + tr(view.requested_kind.value, _KIND_ZH[view.requested_kind]))
    if view.require_earnings:
        lines.append(tr("Must cover next earnings", "必须覆盖下次财报"))
    if view.target_price:
        lines.append(tr("Target ", "目标价 ") + _usd(view.target_price))
    loss = capital = Decimal(0)
    remaining = _Allocation(view, len(run.desk.decisions))
    for d in run.desk.decisions:
        lines.append("")
        if d.action != DeskAction.OPEN:
            lines.append(f"{d.ticker} · SKIP · {d.why}")
            continue
        snaps = [s for s in run.snapshots if s.ticker == d.ticker]
        matches = [c for s in snaps for c in s.candidates if c.candidate_id == d.candidate_id and c.ticker == d.ticker]
        if (len(snaps) != 1 or len(matches) != 1 or snaps[0].as_of != run.as_of
                or _open_error(snaps[0], matches[0], run.events, view, remaining, run.language)
                or not _verified_chart(d, matches[0], snaps[0])):
            lines.append(f"{d.ticker} · SKIP · " + tr("Unverified combination.", "无法核实组合。"))
            continue
        c = matches[0]
        remaining.spend(c)
        loss += budget_risk(c)
        capital += Decimal(str(c.capital_required))
        lines.extend([f"{d.ticker} · OPEN · {d.why}",
                      f"{tr(c.kind.value, _KIND_ZH[c.kind])} · {c.legs[0].quote.expiry} · "
                      f"{c.contracts} {tr('groups', '组')} × {c.multiplier}"])
        for leg in c.legs:
            q = leg.quote
            side = tr("Buy", "买入") if leg.side == LegSide.LONG else tr("Sell", "卖出")
            if c.term_iv_ratio:
                lines.append(f"{tr('Expiry', '到期日')} {q.expiry}")
            lines.append(f"{side} {leg.ratio * c.contracts} × {leg.right.value}{q.strike:g} · {q.contract_id} · "
                         f"{tr('bid/ask/mid', '买价/卖价/中点')} {q.bid:g}/{q.ask:g}/{q.mid:g}")
            lines.append(_quote_attribution(q, run.language))
        net = tr("Credit", "净收") if c.net_premium > 0 else tr("Debit", "净付")
        best = _usd(c.max_profit) if c.max_profit is not None else tr("unbounded", "无上限")
        if c.term_iv_ratio:
            best = tr("model-dependent", "取决于估值情景")
            lines.append(f"{tr('Near/far IV', '近远月 IV 比')} {c.term_iv_ratio:.3f} · "
                         f"{tr('Exercise cash', '行权预留')} {_usd(c.assignment_cash)}")
            for curve in (d.term_curves.today, d.term_curves.front):
                roots = " / ".join(f"${root:.4f}" for root in curve.breakevens) or "—"
                lines.append(f"{curve.date} · {tr('Model breakevens in chart', '图内模型平衡价')} {roots}")
        if c.hedge:
            cap = _usd(c.hedge.cap_pnl) if c.hedge.cap_pnl is not None else tr("unbounded", "无上限")
            lines.append(f"{c.shares_required} {tr('shares', '股')} · {tr('cost/share', '每股成本')} "
                         f"{_usd(c.hedge.cost_basis)} · {tr('P/L vs cost', '相对成本盈亏')} "
                         f"{_usd(c.hedge.floor_pnl)} – {cap}")
        pop = f"{c.pop:.1%}" if c.pop is not None else "—"
        lines.extend([f"{net} {abs(c.net_premium):g} USD/{tr('share', '股')} · "
                      f"{tr('total', '整仓')} {_usd(abs(c.net_premium)*c.contracts*c.multiplier)}",
                      f"{tr('Max profit', '最大盈利')} {best} · {tr('max loss', '最大亏损')} {_usd(c.max_loss)} · "
                      f"{tr('capital', '资金')} {_usd(c.capital_required)}"])
        if not c.term_iv_ratio:
            lines.append(tr("Breakevens ", "盈亏平衡价 ") + " / ".join(f"{b:g}" for b in c.breakevens) + f" · POP {pop}")
        lines.extend(w for w in c.warnings if w not in d.why)
        cov = snaps[0].daily_close_coverage
        if cov:
            lines.append(tr("Last / expected close ", "实际 / 预期日线 ") + f"{cov.last_session or '—'} / {cov.expected_session}")
    if loss > Decimal(str(view.risk_budget)) or capital > Decimal(str(view.cash)):
        raise ValueError("Allocation mismatch")
    lines.extend(["", f"{tr('Portfolio risk', '组合风险')} {_usd(loss)} · {tr('capital', '资金')} {_usd(capital)}",
                  *run.warnings, tr("Midpoint estimates exclude fees, slippage and broker margin. "
                                   "Fills are not guaranteed. Not investment advice.",
                                   "按中点估算，不保证成交，未计费用、滑点与实际保证金。不构成投资建议。")])
    return "\n".join(lines)
