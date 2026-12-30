import type { ReactNode } from "react";
import { generalKind, usd } from "./generalDisplay";
import { useI18n } from "./locale";
import type { MsgKey } from "./i18n";
import { credit, netEntry } from "./positions/groups";
import type { GroupPosition, PositionEvaluation } from "./positions";

const reasons: Record<string, MsgKey> = {
  FRONT_EXPIRY: "group.closeFront",
  SHORT_ITM: "group.shortItm",
  SETTLEMENT_REQUIRED: "group.settle",
  KEEP_COVER: "group.keepCover",
  HEDGE_EXPIRING: "group.expireCover",
  EXPIRY_RISK: "group.expiring",
  PROFIT_TARGET_REACHED: "positions.reasonProfit",
  NEAR_EXPIRY_PROFIT: "positions.reasonNearExpiry",
  HOLD: "positions.reasonHold",
};

export function GroupCard({
  item,
  evaluation: v,
  children,
}: {
  item: GroupPosition;
  evaluation?: Omit<PositionEvaluation, "fetchedAt" | "marketOpen">;
  children?: ReactNode;
}) {
  const { t } = useI18n();
  const action = v?.management.action;
  const closed = item.status === "CLOSED";
  const badge: MsgKey = closed
    ? "positions.statusClosed"
    : !v
      ? "positions.notValued"
      : action === "CLOSE"
        ? "positions.closeCandidate"
        : action === "REVIEW"
          ? "group.review"
          : action === "HOLD"
            ? "positions.holdCandidate"
            : "positions.noQuote";
  const net = netEntry(item.legs) * 100 * item.contracts;
  const result = (name: MsgKey, value: number): [MsgKey, string, string] => [
    name,
    usd(value),
    value < 0 ? "negative" : value > 0 ? "positive" : "",
  ];
  const fields: [MsgKey, string, string?][] = [["group.entry", usd(net)]];
  if (closed)
    fields.push(result("positions.realizedPnl", item.realizedPnl!), ["positions.fees", usd(item.closeFees!)]);
  if (v?.dte != null) fields.push(["positions.dte", String(v.dte)]);
  if (v?.markPnl != null && v.estimatedClosePnl != null) {
    fields.push(result("positions.optionPnl", v.markPnl), result("group.exit", v.estimatedClosePnl));
    if (v.profitCapture != null)
      fields.push([
        credit(item.strategy) || item.strategy.endsWith("_SPREAD") ? "group.capture" : "group.return",
        (100 * v.profitCapture).toFixed(1) + "%",
      ]);
    if (v.stockPnl != null && v.combinedPnl != null)
      fields.push(result("group.stock", v.stockPnl), result("group.combined", v.combinedPnl));
  }
  return (
    <article className="ticket position-group min-w-0 px-4 py-5 pl-7">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="quality-kicker">
            {item.ticker} · {t("group.groups")} {item.contracts} × 100
          </p>
          <h2 className="mt-1 text-lg font-semibold">{generalKind(item.strategy, t)}</h2>
        </div>
        <span
          className={
            "stamp " +
            (action === "CLOSE"
              ? "stamp-open"
              : action === "REVIEW"
                ? "stamp-roll"
                : action === "HOLD"
                  ? "stamp-hold"
                  : v
                    ? "stamp-skip"
                    : "stamp-idle")
          }
        >
          {t(badge)}
        </span>
      </header>
      <p className="mt-2 text-xs text-[var(--mute)]">
        {t("positions.openedAt")} {item.openedAt.slice(0, 10)}
        {closed && " → " + item.closedAt?.slice(0, 10)}
        {item.shares && " · " + item.shares + " × " + usd(item.costBasis!, 4)}
      </p>
      <ul className="my-4 divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]">
        {item.legs.map((l, i) => {
          const q = v?.legMarks?.[i];
          return (
            <li
              key={i}
              className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm tabular-nums"
            >
              <div>
                <strong className={l.side === "long" ? "text-[var(--open)]" : "text-[var(--brass)]"}>
                  {t(l.side === "long" ? "general.long" : "general.short")} {l.right}
                  {l.strike}
                </strong>
                <p className="text-xs text-[var(--mute)]">{l.expiry}</p>
              </div>
              <div className="text-right">
                <p>
                  {usd(l.entryPremium, 4)}
                  {closed && " → " + usd(item.closePrices![i], 4)}
                </p>
                <p className="text-xs text-[var(--mute)]">
                  {q
                    ? t("group.midExit") + " " + usd(q.mid, 4) + " / " + usd(q.exitPrice, 4)
                    : t("group.fill")}
                </p>
              </div>
            </li>
          );
        })}
      </ul>
      <dl className="position-metrics grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
        {fields.map(([key, value, tone]) => (
          <div key={key}>
            <dt className="text-xs text-[var(--mute)]">{t(key)}</dt>
            <dd className={"mt-1 break-words " + (tone ?? "")}>{value}</dd>
          </div>
        ))}
      </dl>
      {v?.management.reasons.map((code) => (
        <p key={code} className="mt-3 text-sm">
          {t(reasons[code] ?? "group.review")}
        </p>
      ))}
      {v && !action && (
        <p className="mt-3 text-sm text-[var(--skip)]">{t("positions.managementUnavailable")}</p>
      )}
      {item.note && <p className="mt-3 break-words text-sm text-[var(--mute)]">{item.note}</p>}
      {children}
    </article>
  );
}
