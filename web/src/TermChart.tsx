import { useEffect, useRef, useState } from "react";
import { usd } from "./generalDisplay";
import { useI18n } from "./locale";
import type { TermCurves } from "./types";

export function TermChart({ curves }: { curves: TermCurves }) {
  const { t } = useI18n();
  const { today, front, spot } = curves;
  const chart = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(310, entry.contentRect.width)));
    if (chart.current) observer.observe(chart.current);
    return () => observer.disconnect();
  }, []);
  const [index, setIndex] = useState(() => today.points.findIndex(p => p.spot === spot));
  const start = today.points[0].spot, end = today.points[today.points.length-1].spot;
  const series = [
    { label: t("general.today"), curve: today, color: "#8fc7ef", dash: "7 5" },
    { label: t("general.front"), curve: front, color: "#e4b960", dash: undefined },
  ];
  const values = series.flatMap(s => s.curve.points.map(p => p.pnl));
  const low = Math.min(0, ...values), high = Math.max(0, ...values);
  const left = width < 450 ? 79 : 92, span = width - left - 30;
  const x = (s: number) => left + span * (s - start) / (end - start);
  const y = (v: number) => 216 - 194 * (v - low) / (high - low || 1);
  const value = today.points[index].spot;
  return <section className="mt-5 min-w-0 border-t border-[var(--hairline)] pt-4">
    <h4 className="font-semibold">{t("general.termTitle")}</h4>
    <p className="mt-1 text-xs text-[var(--mute)]">{t("general.far")} · {curves.far_expiry}</p>
    <div className="mt-3 grid gap-3 sm:grid-cols-2">{series.map(({label,curve,color}) =>
      <div key={curve.date} className="min-w-0 rounded border border-[var(--hairline)] p-3">
        <div style={{color}} className="text-sm">{label} · {curve.date}</div>
        <div className="my-1 text-xl tabular-nums">{usd(curve.points[index].pnl)}</div>
        <div className="text-xs text-[var(--mute)]">{t("general.modelRoots")} · {curve.breakevens.map(v => usd(v,4)).join(" / ") || "—"}</div>
      </div>)}</div>
    <div ref={chart} className="mt-3 w-full">
      <svg className="w-full" role="img" aria-label={t("general.termTitle")} viewBox={`0 0 ${width} 254`}>
        <rect x={left} y="22" width={span} height="194" fill="var(--night)" />
        {[...new Set([low,0,high])].filter(v => v === 0 || Math.abs(y(v) - y(0)) > 15).map(v => <g key={v}>
          <line x1={left} x2={left + span} y1={y(v)} y2={y(v)} stroke="#8999b0" opacity={v === 0 ? .8 : .3}/>
          <text x={left-6} y={y(v)+4} fontSize={width < 450 ? "10" : "12"} fill="currentColor" textAnchor="end">{usd(v)}</text>
        </g>)}
        {[start,spot,end].map(s => <text key={s} x={x(s)} y="239" fontSize="12" fill="currentColor" textAnchor="middle">{usd(s)}</text>)}
        <line x1={x(value)} x2={x(value)} y1="22" y2="216" stroke="currentColor" opacity=".5" />
        {series.map(({curve,color,dash}) => <g key={curve.date}>
          <polyline points={curve.points.map(p => x(p.spot)+","+y(p.pnl)).join(" ")}
            fill="none" stroke={color} strokeWidth="2.5" strokeDasharray={dash}/>
          {curve.breakevens.map(v => <circle key={v} cx={x(v)} cy={y(0)} r="3" fill={color}/>)}
          <circle cx={x(value)} cy={y(curve.points[index].pnl)} r="4" fill={color} />
        </g>)}
      </svg>
    </div>
    <label className="flex flex-wrap items-center justify-between gap-2 text-sm">
      <span>{t("general.underlying")} · {usd(value,4)}</span>
      <span className="text-[var(--mute)]">{t("general.atSpot")} · {usd(spot)}</span>
      <input className="w-full accent-[var(--brass)]" type="range" min={0} max={today.points.length-1}
        value={index} aria-valuetext={usd(value,4)} onChange={e => setIndex(Number(e.target.value))}/>
    </label>
    <p className="mt-2 text-xs text-[var(--mute)]">{t("general.termNote")}</p>
  </section>;
}
