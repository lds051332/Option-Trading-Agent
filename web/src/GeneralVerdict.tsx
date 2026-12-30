import { useState } from "react";
import { Icon } from "./Workspace";
import { GroupForm, candidateDraft } from "./GroupForm";
import { Link } from "./router";
import { LegTable } from "./CandidateTable";
import { generalKind, netPerShare, probability, selectedCandidate, usd } from "./generalDisplay";
import { useI18n } from "./locale";
import { TermChart } from "./TermChart";
import { PayoffChart } from "./PayoffChart";
import type { DeskOutput, StrategyCandidate, TickerSnapshot } from "./types";

// The rules engine can append the same warnings rendered in the notice list.
function decisionText(why: string, warnings: string[] = []) {
  const tail = warnings.join(" ");
  if (!tail || !why.endsWith(tail)) return why;
  return why.slice(0, -tail.length).trimEnd() || why;
}

function pnlTone(value: number | null) {
  return !value ? "" : value < 0 ? "negative" : "positive";
}

function Metrics({ c }: { c: StrategyCandidate }) {
  const { t } = useI18n();
  const fromSpot = c.hedge ? " · " + t("general.fromSpot") : "";
  const rows = [
    [t("general.totalNet"), usd(c.net_premium * c.contracts * c.multiplier)],
    [t("general.capital"), usd(c.capital_required)],
    [
      t(c.risk_required != null ? "general.midLoss" : "general.loss") + fromSpot,
      c.max_loss == null ? t("general.unbounded") : usd(c.max_loss),
      "negative",
    ],
    [
      t("general.profit") + fromSpot,
      c.term_iv_ratio
        ? t("general.modeled")
        : c.max_profit == null
          ? t("general.unbounded")
          : usd(c.max_profit),
    ],
    [t("general.size"), t("general.sizeValue", { n: c.contracts, m: c.multiplier })],
    [t("general.net"), netPerShare(c.net_premium, t)],
    [t("general.breakevens"), c.breakevens.map((n) => usd(n, 4)).join(" / ") || "—"],
    [t("general.pop"), probability(c.pop)],
  ];
  if (c.risk_required != null) rows.push([t("general.riskUsed"), usd(c.risk_required)]);
  if (c.term_iv_ratio)
    rows.push(
      [t("general.reserve"), usd(c.assignment_cash!)],
      [t("general.ivRatio"), c.term_iv_ratio.toFixed(3)],
    );
  if (c.hedge)
    rows.push(
      [t("general.covered"), String(c.shares_required)],
      [t("general.stockCost"), usd(c.hedge.cost_basis, 4)],
      [t("general.basisFloor"), usd(c.hedge.floor_pnl), pnlTone(c.hedge.floor_pnl)],
      [
        t("general.basisCap"),
        c.hedge.cap_pnl == null ? t("general.unbounded") : usd(c.hedge.cap_pnl),
        pnlTone(c.hedge.cap_pnl),
      ],
    );
  return (
    <>
      <dl className="general-metrics">
        {rows.map(([k, v, tone]) => (
          <div key={k} className="quality-stat">
            <dt>{k}</dt>
            <dd className={tone}>{v}</dd>
          </div>
        ))}
      </dl>
      {c.strategy_score?.reward_risk_ratio != null && ["LONG_STRADDLE", "LONG_STRANGLE"].includes(c.kind) && (
        <p className="mt-2 text-sm">
          {t("general.worse")} · {c.strategy_score.reward_risk_ratio.toFixed(2)}
        </p>
      )}
      {!!c.warnings?.length && (
        <ul className="verdict-notices">
          {c.warnings.map((s, i) => (
            <li key={i}>
              <Icon name="info" size={16} />
              {s}
            </li>
          ))}
        </ul>
      )}
      {c.greeks && (
        <>
          <h4 className="mt-4 text-sm font-semibold">{t("general.greeks")}</h4>
          <dl className="general-metrics">
            {(
              [
                ["delta", "Δ", "deltaUnit"],
                ["gamma", "Γ", "gammaUnit"],
                ["theta", "Θ", "thetaUnit"],
                ["vega", "Vega", "vegaUnit"],
              ] as const
            ).map(([key, label, unit]) => (
              <div key={key} className="quality-stat">
                <dt>{label}</dt>
                <dd>
                  {c.greeks![key].toLocaleString("en-US", { maximumFractionDigits: 3 })}{" "}
                  {t(`general.${unit}`)}
                </dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </>
  );
}

function RecordButton({ candidate }: { candidate: StrategyCandidate }) {
  const { t } = useI18n();
  const [record, setRecord] = useState(false);
  const [saved, setSaved] = useState(false);
  if (saved)
    return (
      <p role="status" className="mt-4 text-sm">
        {t("positions.saved")} ·{" "}
        <Link to="/positions" className="text-[var(--brass)]">
          {t("positions.viewPositions")} →
        </Link>
      </p>
    );
  return (
    <div className="group-actions">
      <button type="button" onClick={() => setRecord(true)}>
        {t("desk.addToPositions")}
      </button>
      {record && (
        <GroupForm
          initial={candidateDraft(candidate)}
          suggested
          cancel={() => setRecord(false)}
          saved={() => {
            setRecord(false);
            setSaved(true);
          }}
        />
      )}
    </div>
  );
}

export function GeneralVerdict({
  desk,
  snapshots,
  warnings,
}: {
  desk: DeskOutput;
  snapshots: TickerSnapshot[];
  warnings: string[];
}) {
  const { t, lang } = useI18n();
  return (
    <section className="ticket verdict general-verdict">
      <div className="verdict-head">
        <h2>
          <Icon name="shield" />
          {t("desk.verdict")}
        </h2>
        <span>
          {lang === "zh" ? "标的数" : "Tickers"} · {desk.decisions.length}
        </span>
      </div>
      {warnings.length > 0 && (
        <ul className="verdict-notices">
          {warnings.map((w, i) => (
            <li key={i}>
              <Icon name="info" size={16} />
              {w}
            </li>
          ))}
        </ul>
      )}
      {desk.decisions.map((d) => {
        const snapshot = snapshots.find((s) => s.ticker === d.ticker);
        const c = selectedCandidate(d, snapshot);
        return (
          <article key={d.ticker} className="mt-4 min-w-0 border-t border-[var(--hairline)] pt-4">
            <div className="flex items-start justify-between gap-3">
              <h3 className="text-lg">
                {d.ticker}
                {c && ` · ${generalKind(c.kind, t)}`}
              </h3>
              <span className={`stamp shrink-0 ${c ? "stamp-open" : "stamp-skip"}`}>
                {c ? "OPEN" : "SKIP"}
              </span>
            </div>
            {snapshot && (
              <p className="snapshot-meta">
                {t("payoff.spot", { spot: usd(snapshot.spot) })} · {snapshot.as_of}
              </p>
            )}
            {(c || d.action === "SKIP") && <p className="mt-2 text-sm">{decisionText(d.why, c?.warnings)}</p>}
            {c ? (
              <>
                <Metrics c={c} />
                <LegTable candidate={c} />
                <p className="mb-3 break-all text-xs text-[var(--mute)]">
                  {t("general.ruleId")} · {c.candidate_id} · {t(`general.${c.variant}`)}
                </p>
                {d.term_curves && <TermChart curves={d.term_curves} key={c.candidate_id} />}
                {d.payoff?.kind === c.kind && (
                  <PayoffChart
                    ticker={d.ticker}
                    payoff={d.payoff}
                    strikes={c.legs.map((l) => l.quote.strike)}
                  />
                )}
                <RecordButton key={c.candidate_id} candidate={c} />
              </>
            ) : (
              d.action === "OPEN" && (
                <p className="mt-2 text-sm text-[var(--skip)]">{t("general.unmatched")}</p>
              )
            )}
          </article>
        );
      })}
      {desk.portfolio_note && <p className="mt-4 text-sm">{desk.portfolio_note}</p>}
      <p className="mt-3 text-xs text-[var(--mute)]">{t("general.disclaimer")}</p>
    </section>
  );
}
