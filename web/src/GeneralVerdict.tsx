import { useState } from "react";
import { GroupForm, candidateDraft } from "./GroupForm";
import { Link } from "./router";
import { LegTable } from "./CandidateTable";
import { generalKind, netPerShare, probability, selectedCandidate, usd } from "./generalDisplay";
import { useI18n } from "./locale";
import { TermChart } from "./TermChart";
import { PayoffChart } from "./PayoffChart";
import type { DeskOutput, StrategyCandidate, TickerSnapshot } from "./types";

function Metrics({ c }: { c: StrategyCandidate }) {
  const { t } = useI18n();
  const rows = [
    [t("general.size"), t("general.sizeValue", { n: c.contracts, m: c.multiplier })],
    [t("general.net"), netPerShare(c.net_premium, t)],
    [t("general.totalNet"), usd(c.net_premium * c.contracts * c.multiplier)],
    [t("general.profit"), c.term_iv_ratio ? t("general.modeled") : c.max_profit == null ? t("general.unbounded") : usd(c.max_profit)],
    [t(c.risk_required != null ? "general.midLoss" : "general.loss") + (c.hedge ? " · " + t("general.fromSpot") : ""), c.max_loss == null ? t("general.unbounded") : usd(c.max_loss)],
    [t("general.breakevens"), c.breakevens.map(n => usd(n, 4)).join(" / ") || "—"],
    [t("general.pop"), probability(c.pop)], [t("general.capital"), usd(c.capital_required)],
  ];
  if (c.risk_required != null) rows.push([t("general.riskUsed"), usd(c.risk_required)]);
  if (c.term_iv_ratio) rows.push([t("general.reserve"), usd(c.assignment_cash!)], [t("general.ivRatio"), c.term_iv_ratio.toFixed(3)]);
  if (c.hedge) rows.push([t("general.covered"), String(c.shares_required)], [t("general.stockCost"), usd(c.hedge.cost_basis,4)],
    [t("general.basisFloor"), usd(c.hedge.floor_pnl)], [t("general.basisCap"), c.hedge.cap_pnl == null ? t("general.unbounded") : usd(c.hedge.cap_pnl)]);
  return <><dl className="general-metrics">{rows.map(([k, v]) => <div key={k} className="quality-stat"><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    {c.strategy_score?.reward_risk_ratio != null && ["LONG_STRADDLE", "LONG_STRANGLE"].includes(c.kind) &&
      <p className="mt-2 text-sm">{t("general.worse")} · {c.strategy_score.reward_risk_ratio.toFixed(2)}</p>}
    {c.warnings?.map((s, i) => <p key={i} className="mt-2 text-sm text-[var(--brass)]">{s}</p>)}
    {c.greeks && <><h4 className="mt-4 text-sm font-semibold">{t("general.greeks")}</h4><dl className="general-metrics">
      {([['delta', 'Δ', 'deltaUnit'], ['gamma', 'Γ', 'gammaUnit'], ['theta', 'Θ', 'thetaUnit'], ['vega', 'Vega', 'vegaUnit']] as const).map(([key, label, unit]) =>
        <div key={key} className="quality-stat"><dt>{label}</dt><dd>{c.greeks![key].toLocaleString('en-US', { maximumFractionDigits: 3 })} {t(`general.${unit}`)}</dd></div>)}
    </dl></>}
  </>;
}

function RecordButton({candidate}: {candidate:StrategyCandidate}) {
  const {t} = useI18n();
  const [record,setRecord]=useState(false);
  const [saved,setSaved]=useState(false);
  if (saved) return <p role="status" className="mt-4 text-sm">{t("positions.saved")} · <Link to="/positions"
    className="text-[var(--brass)]">{t("positions.viewPositions")} →</Link></p>;
  return <div className="group-actions">
    <button type="button" onClick={()=>setRecord(true)}>{t("desk.addToPositions")}</button>
    {record && <GroupForm initial={candidateDraft(candidate)} suggested cancel={()=>setRecord(false)}
      saved={()=>{setRecord(false);setSaved(true);}}/>}
  </div>;
}

export function GeneralVerdict({ desk, snapshots }: { desk: DeskOutput; snapshots: TickerSnapshot[] }) {
  const { t } = useI18n();
  return <section className="ticket min-w-0 px-4 py-5 pl-7">
    <h2 className="quality-kicker">{t("desk.verdict")}</h2>
    {desk.decisions.map(d => {
      const c = selectedCandidate(d, snapshots.find(s => s.ticker === d.ticker));
      return <article key={d.ticker} className="mt-4 min-w-0 border-t border-[var(--hairline)] pt-4">
        <div className="flex items-start justify-between gap-3"><h3 className="text-lg">{d.ticker}{c && ` · ${generalKind(c.kind, t)}`}</h3>
          <span className={`stamp shrink-0 ${c ? 'stamp-open' : 'stamp-skip'}`}>{c ? "OPEN" : "SKIP"}</span></div>
        {(c || d.action === "SKIP") && <p className="mt-2 text-sm">{d.why}</p>}
        {c ? <><p className="mt-2 break-all text-xs text-[var(--mute)]">{t("general.ruleId")}: {c.candidate_id} · {t(`general.${c.variant}`)}</p>
          <LegTable candidate={c} /><Metrics c={c} />
          <RecordButton key={c.candidate_id} candidate={c}/>
          {d.term_curves && <TermChart curves={d.term_curves} key={c.candidate_id} />}
          {d.payoff?.kind === c.kind && <PayoffChart ticker={d.ticker} payoff={d.payoff} strikes={c.legs.map(l => l.quote.strike)} />}
        </> : d.action === 'OPEN' && <p className="mt-2 text-sm text-[var(--skip)]">{t("general.unmatched")}</p>}
      </article>;
    })}
    {desk.portfolio_note && <p className="mt-4 text-sm">{desk.portfolio_note}</p>}
    <p className="mt-3 text-xs text-[var(--mute)]">{t("general.disclaimer")}</p>
  </section>;
}
