import { useEffect, useId, useRef, useState } from "react";
import type { ExpirationPayoff } from "./types";
import { generalKind, usd } from "./generalDisplay";
import { useI18n } from "./locale";
import type { MsgKey } from "./i18n";

type Props = {
  ticker: string;
  strikes?: number[];
  payoff: ExpirationPayoff;
};

function money(value: number, digits = Number.isInteger(value) ? 0 : 2): string {
  const abs = Math.abs(value).toLocaleString("en-US", {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  });
  return `${value < 0 ? "−" : ""}$${abs}`;
}

function signedMoney(value: number): string {
  const abs = Math.abs(value).toLocaleString("en-US", { maximumFractionDigits: 2 });
  if (value > 0) return `+$${abs}`;
  if (value < 0) return `−$${abs}`;
  return "$0";
}

function strikeLabel(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(2);
}

type PlotPt = { x: number; y: number; spot: number; pnl: number };

type AxisMark = {
  key: string;
  spot: number;
  label: string;
  tone: "be" | "strike";
};

export function PayoffChart({ ticker, payoff, strikes }: Props) {
  const { t } = useI18n();
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(480);
  useEffect(() => {
    const el = box.current!;
    const observer = new ResizeObserver(() => setWidth(Math.max(210, Math.round(el.clientWidth))));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  const height = 224;
  const floorPnl = Math.min(...payoff.points.map((p) => p.pnl));
  const labelWidth = Math.max(signedMoney(floorPnl).length, signedMoney(payoff.max_profit ?? 0).length);
  const pad = { l: Math.max(44, labelWidth * 6.6 + 12), r: 12, t: 28, b: 32 };
  const innerW = width - pad.l - pad.r;
  const innerH = height - pad.t - pad.b;
  const xMin = payoff.x_min;
  const xMax = payoff.x_max;
  const pnls = payoff.points.map((p) => p.pnl);
  const yPad = Math.max((Math.max(0, ...pnls) - Math.min(0, ...pnls)) * 0.12, 40);
  const yMin = Math.min(0, ...pnls) - yPad;
  const yMax = Math.max(0, ...pnls) + yPad;
  const uid = useId();
  const hasBreakeven =
    payoff.breakeven >= 0 && payoff.breakeven <= payoff.short_strike && (payoff.max_profit ?? 0) >= 0;
  const breakeven = hasBreakeven ? money(payoff.breakeven, 2) : "—";

  const xPx = (spot: number) => pad.l + ((spot - xMin) / (xMax - xMin || 1)) * innerW;
  const yPx = (pnl: number) => pad.t + ((yMax - pnl) / (yMax - yMin || 1)) * innerH;
  const zeroY = yPx(0);

  const pts: PlotPt[] = payoff.points.map((p) => ({
    x: xPx(p.spot),
    y: yPx(p.pnl),
    spot: p.spot,
    pnl: p.pnl,
  }));
  const line = pts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
  const area =
    pts.length >= 2
      ? `M ${pts[0].x.toFixed(1)} ${zeroY.toFixed(1)} ${pts
          .map((p) => `L ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
          .join(" ")} L ${pts[pts.length - 1].x.toFixed(1)} ${zeroY.toFixed(1)} Z`
      : "";

  // Wheel payloads also carry a strategy kind. Only the multi-leg view supplies strikes.
  const general = strikes !== undefined;
  const breakevens = payoff.breakevens ?? [payoff.breakeven];
  const positionMoney = strikes ? usd : money;
  const beLabel = (n: number) => (strikes ? String(n) : strikeLabel(n));
  const beText = general ? breakevens.map(beLabel).join(" / ") || "—" : breakeven;
  const marks = general
    ? [
        ...Array.from(new Set(breakevens), (n) => ({
          key: `be-${n}`,
          x: xPx(n),
          label: `BE ${beLabel(n)}`,
          tone: "be",
        })),
        ...Array.from(new Set(strikes), (n) => ({
          key: `k-${n}`,
          x: xPx(n),
          label: `K ${strikeLabel(n)}`,
          tone: "strike",
        })),
      ]
    : placeMarks(payoff, xPx, t, hasBreakeven);
  const expiry = payoff.expiry.slice(0, 10);
  const structure = general
    ? generalKind(payoff.kind ?? "—", t)
    : payoff.structure === "BULL_PUT_SPREAD"
      ? t("desk.structSpread")
      : payoff.structure === "COVERED_CALL"
        ? t("desk.structCC")
        : t("desk.structCSP");
  const lossText =
    general && !payoff.loss_limited
      ? t("general.unbounded")
      : payoff.loss_limited
        ? positionMoney(payoff.max_loss)
        : t("payoff.toZero", { loss: money(payoff.max_loss) });
  const spotX = xPx(payoff.spot);
  const spotTagRight = spotX > pad.l + innerW * 0.62;

  const showMaxY =
    !payoff.max_profit_unbounded &&
    payoff.max_profit != null &&
    Math.abs(yPx(payoff.max_profit) - zeroY) > 16;
  const showFloorY = Math.abs(yPx(floorPnl) - zeroY) > 16;

  return (
    <div className="payoff-tape" ref={box}>
      <p className="payoff-kicker">
        {t(strikes ? "payoff.generalKicker" : "payoff.kicker", {
          expiry,
          dte: payoff.dte,
          n: payoff.contracts,
          structure,
        })}
        {general && (payoff.kind === "PROTECTIVE_PUT" || payoff.kind === "COLLAR")
          ? " · " + t("general.fromSpot")
          : ""}
      </p>
      <dl className="payoff-stats">
        <div>
          <dt>{t("payoff.maxProfit")}</dt>
          <dd className={(payoff.max_profit ?? 0) < 0 ? "negative" : "positive"}>
            {payoff.max_profit_unbounded || payoff.max_profit == null
              ? t("general.unbounded")
              : positionMoney(payoff.max_profit)}
          </dd>
        </div>
        <div>
          <dt>{t("payoff.breakeven")}</dt>
          <dd>{beText}</dd>
        </div>
        <div>
          <dt>{t("payoff.maxLoss")}</dt>
          <dd className="text-[var(--skip)]">{lossText}</dd>
        </div>
        <div>
          <dt>{general ? t("general.net") : t("payoff.credit")}</dt>
          <dd>
            {general
              ? `${t(payoff.credit_per_share < 0 ? "general.debit" : "general.credit")} ${usd(Math.abs(payoff.credit_per_share), 4)}`
              : money(payoff.credit_per_share * 100)}
          </dd>
        </div>
      </dl>
      <svg
        className="payoff-plot"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={t("payoff.aria", {
          ticker,
          structure,
          breakeven: beText,
        })}
      >
        <defs>
          <clipPath id={`${uid}-up`}>
            <rect x={pad.l} y={pad.t} width={innerW} height={Math.max(0, zeroY - pad.t)} />
          </clipPath>
          <clipPath id={`${uid}-dn`}>
            <rect x={pad.l} y={zeroY} width={innerW} height={Math.max(0, pad.t + innerH - zeroY)} />
          </clipPath>
        </defs>
        <rect x={pad.l} y={pad.t} width={innerW} height={innerH} className="payoff-well" />
        <line x1={pad.l} x2={pad.l + innerW} y1={zeroY} y2={zeroY} className="payoff-zero" />
        {area ? (
          <>
            <path d={area} clipPath={`url(#${uid}-up)`} className="payoff-fill-up" />
            <path d={area} clipPath={`url(#${uid}-dn)`} className="payoff-fill-dn" />
          </>
        ) : null}
        <path d={line} className="payoff-line" clipPath={`url(#${uid}-up)`} stroke="var(--line-up)" />
        <path d={line} className="payoff-line" clipPath={`url(#${uid}-dn)`} stroke="var(--line-down)" />
        <line
          x1={xPx(payoff.spot)}
          x2={xPx(payoff.spot)}
          y1={pad.t}
          y2={pad.t + innerH}
          className="payoff-spot"
        />
        {marks.map((mark, i) => (
          <g key={mark.key}>
            {general && <title>{mark.label}</title>}
            <line
              x1={mark.x}
              x2={mark.x}
              y1={pad.t + innerH}
              y2={pad.t + innerH + 5}
              className="payoff-tick"
            />
            <text
              x={Math.min(width - 4 - mark.label.length * 3.5, Math.max(4 + mark.label.length * 3.5, mark.x))}
              y={height - 8}
              textAnchor="middle"
              className={`payoff-xlabel payoff-xlabel-${mark.tone}`}
            >
              {!general ||
              !marks
                .slice(0, i)
                .some((m) => Math.abs(m.x - mark.x) < (m.label.length + mark.label.length) * 3.6 + 10)
                ? mark.label
                : ""}
            </text>
          </g>
        ))}
        {showMaxY && payoff.max_profit != null ? (
          <text x={pad.l - 8} y={yPx(payoff.max_profit) + 4} textAnchor="end" className="payoff-ylabel">
            {signedMoney(payoff.max_profit)}
          </text>
        ) : null}
        <text x={pad.l - 8} y={zeroY + 4} textAnchor="end" className="payoff-ylabel">
          $0
        </text>
        {showFloorY ? (
          <text x={pad.l - 8} y={yPx(floorPnl) + 4} textAnchor="end" className="payoff-ylabel">
            {signedMoney(floorPnl)}
          </text>
        ) : null}
        <text
          x={spotTagRight ? spotX - 6 : spotX + 6}
          y={pad.t - 8}
          textAnchor={spotTagRight ? "end" : "start"}
          className="payoff-spot-tag"
        >
          {t("payoff.spot", { spot: strikeLabel(payoff.spot) })}
        </text>
      </svg>
      <p className="payoff-foot">
        {t("payoff.footAtSpot", { pnl: signedMoney(payoff.pnl_at_spot) })}
        {!general &&
          (payoff.structure === "COVERED_CALL"
            ? payoff.assignment_cash != null
              ? t("payoff.footCallAssign", { cash: money(payoff.assignment_cash) })
              : ""
            : payoff.assignment_cash != null
              ? t("payoff.footPutAssign", { cash: money(payoff.assignment_cash) })
              : "")}
        {!general && payoff.cost_basis != null
          ? t("payoff.footCost", { cost: money(payoff.cost_basis, 2) })
          : ""}
        {t("payoff.footNote")}
      </p>
    </div>
  );
}

function placeMarks(
  payoff: ExpirationPayoff,
  xPx: (spot: number) => number,
  t: (key: MsgKey, vars?: Record<string, string | number>) => string,
  hasBreakeven: boolean,
): Array<AxisMark & { x: number }> {
  const raw: AxisMark[] = [
    { key: "be", spot: payoff.breakeven, label: `BE ${strikeLabel(payoff.breakeven)}`, tone: "be" },
    { key: "ks", spot: payoff.short_strike, label: `K ${strikeLabel(payoff.short_strike)}`, tone: "strike" },
  ];
  if (payoff.long_strike != null) {
    raw.push({
      key: "kl",
      spot: payoff.long_strike,
      label: t("payoff.protect", { strike: strikeLabel(payoff.long_strike) }),
      tone: "strike",
    });
  }
  const kept: Array<AxisMark & { x: number }> = [];
  for (const mark of raw) {
    if (mark.tone === "be" && !hasBreakeven) continue;
    if (mark.spot < payoff.x_min || mark.spot > payoff.x_max) continue;
    const x = xPx(mark.spot);
    if (kept.some((prev) => Math.abs(prev.x - x) < (prev.label.length + mark.label.length) * 3.6 + 10))
      continue;
    kept.push({ ...mark, x });
  }
  return kept;
}
