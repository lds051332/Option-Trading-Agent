import { Fragment } from "react";
import { useI18n } from "./locale";
import { QualityPanel } from "./QualityPanel";
import { generalKind, netPerShare, probability, usd } from "./generalDisplay";
import type { GeneralDirection, StrategyCandidate, TickerSnapshot } from "./types";

export function CandidateTable({ snapshot, direction }: { snapshot: TickerSnapshot; direction: GeneralDirection }) {
  const { t } = useI18n();
  const candidates = snapshot.candidates ?? [];
  return <div className="mt-3 min-w-0">
    <p className="text-sm text-[var(--brass)]">{snapshot.ticker} · {usd(snapshot.spot)} · {t("general.candidates")}</p>
    {/* QualityPanel's put/call switch is a trend warning: down opposes bullish, up opposes bearish. */}
    <QualityPanel snapshot={snapshot} mode={direction === "bullish" ? "put" : direction === "bearish" ? "call" : "neutral"} />
    {snapshot.calendar.next_earnings_start && <p className="mt-2 text-sm">{t("general.eventWindow")} · {snapshot.calendar.next_earnings_start} – {snapshot.calendar.next_earnings_end}</p>}
    {snapshot.notes?.length > 0 && <div className="mt-3 text-sm"><strong>{t("general.notes")}</strong>
      <ul className="list-disc pl-5 text-[var(--mute)]">{snapshot.notes.map((s, i) => <li key={i}>{s}</li>)}</ul></div>}
    {!candidates.length ? <p className="mt-2 text-sm">{t("general.noCandidates")}</p> :
      <div className="general-scroll" tabIndex={0} role="region" aria-label={t("general.candidates")}>
        <table className="bucket-table general-table"><thead><tr>
          {(["strategy", "expiry", "legs", "size", "net", "loss", "pop", "score"] as const).map(k => <th key={k}>{t(`general.${k}`)}</th>)}
        </tr></thead><tbody>{candidates.map(c => {
          const expiry = c.legs[0]?.quote;
          return <Fragment key={c.candidate_id}><tr className={c.blocked_reasons?.length ? "general-blocked" : ""}>
            <th scope="row">{generalKind(c.kind, t)}<small>{t(`general.${c.variant}`)}{c.warnings?.length ? " ⚑" : ""}</small></th>
            <td>{expiry?.expiry ?? "—"}{c.term_iv_ratio ? <small>{c.legs[1]?.quote.expiry}</small> :
                expiry && <small>{t("general.days", { n: expiry.dte })}</small>}</td>
            <td>{c.legs.map(l => `${t(`general.${l.side}`)} ${l.ratio}× ${l.right}${l.quote.strike}`).join(" / ")}</td>
            <td>{c.contracts}</td><td>{netPerShare(c.net_premium, t)}</td>
            <td>{c.max_loss == null ? t("general.unbounded") : usd(c.max_loss)}</td><td>{probability(c.pop)}</td><td>{c.strategy_score?.total ?? "—"}</td>
          </tr>{(c.blocked_reasons?.length || c.warnings?.length || c.strategy_score?.short_leg_breaches?.length) ? <tr><td colSpan={8} className="general-reasons">
            {c.strategy_score?.short_leg_breaches?.map(b => <p key={b.right}>
              {t("general.history")} · {b.right}{b.strike} · {probability(b.rate)} (n={b.samples}) · |Δ| {b.delta}{b.elevated ? " ⚑" : ""}
            </p>)}
            {c.blocked_reasons?.map((s, i) => <p key={`b${i}`}>{t("general.blocked")}: {s}</p>)}
            {c.warnings?.map((s, i) => <p key={`w${i}`}>⚑ {t("general.warnings")}: {s}</p>)}
          </td></tr> : null}</Fragment>;
        })}</tbody></table>
      </div>}
  </div>;
}

export function LegTable({ candidate }: { candidate: StrategyCandidate }) {
  const { t } = useI18n();
  return <div className="general-scroll" tabIndex={0} role="region" aria-label={t("general.legs")}>
    <table className="bucket-table general-table"><caption className="text-left font-semibold">{t("general.legs")}</caption><thead><tr>
      <th>{t("general.side")}</th><th>{t("general.legQty")}</th><th>{t("desk.colContract")}</th><th>{t("general.strike")}</th><th>{t("general.expiry")}</th><th>{t("general.quotes")}</th><th>{t("general.received")}</th>
    </tr></thead><tbody>{candidate.legs.map(l => <tr key={`${l.side}-${l.quote.contract_id}`}>
      <td>{t(`general.${l.side}`)} {l.right}</td><td>{candidate.contracts * l.ratio}</td><td>{l.quote.contract_id}</td>
      <td>{usd(l.quote.strike)}</td><td>{l.quote.expiry}</td>
      <td>{usd(l.quote.bid, 4)} / {usd(l.quote.ask, 4)} / {usd(l.quote.mid, 4)}</td>
      <td>{l.quote.provenance ? <>{l.quote.provenance.provider} · {l.quote.provenance.snapshot_received_at}
        <small>{t("general.marketTime")} · {l.quote.provenance.market_quote_at ?? t("general.unknownTime")}</small>
      </> : t("general.noRecord")}</td></tr>)}</tbody></table>
  </div>;
}
