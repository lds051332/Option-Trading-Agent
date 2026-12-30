import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useI18n } from "./locale";
import { Icon, Modal } from "./Workspace";
import { expiration, totals, type Example } from "./simulation";

const price = (v: number) =>
  v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dollars = (v: number) =>
  (v < 0 ? "−" : v > 0 ? "+" : "") + "$" + Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 2 });

function Plot({ ex }: { ex: Example }) {
  const { lang } = useI18n();
  const zh = lang === "zh",
    id = useId();
  const container = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(510);
  const [hover, setHover] = useState<number | null>(null);
  const { be } = totals(ex);
  useEffect(() => {
    const el = container.current!;
    const observer = new ResizeObserver(() => setWidth(Math.max(210, Math.round(el.clientWidth))));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  const { strike: k, premium } = ex;
  const left = width < 380 ? 52 : 60,
    right = width - 20,
    top = 17,
    bottom = 196;
  const span = Math.max(premium * 2.5, Math.abs(k - be) * 2.5, k * 0.025);
  const lo = Math.max(0, Math.floor((k - span) * 100) / 100),
    hi = Math.ceil((k + span) * 100) / 100;
  const min = Math.min(0, expiration(ex, lo)),
    max = Math.max(0, expiration(ex, hi));
  const step = Math.max((max - min) * 0.2, 0.01);
  const yMin = min - step * 0.3,
    yMax = max + step * 0.85;
  const x = (v: number) => left + ((v - lo) / (hi - lo)) * (right - left);
  const y = (v: number) => bottom - ((v - yMin) / (yMax - yMin)) * (bottom - top);
  const zero = y(0),
    cursor = hover == null ? null : Math.max(lo, Math.min(hi, Math.round(hover * 100) / 100));
  const low = (v: number) => Math.max(lo, Math.min(v, hi));
  const line = (a: number, b: number) =>
    [a, Math.min(b, Math.max(a, k)), b]
      .map((v, i) => (i ? "L" : "M") + x(v) + " " + y(expiration(ex, v)))
      .join(" ");
  const pointer = (pos: number) =>
    setHover(lo + Math.min(1, Math.max(0, (pos - left) / (right - left))) * (hi - lo));
  const label = zh
    ? "到期股价与单张合约盈亏，左右方向键查看"
    : "Expiry P/L per contract. Use arrow keys to explore.";
  const boundary = be > k ? hi : low(be);
  const ticks = width < 335 || hi >= 1000 ? 2 : width >= 520 && Number.isInteger(span / 5) ? 10 : 4;
  const read = (v: number) => "$" + price(v) + " · " + dollars(expiration(ex, v));
  const tickText = (v: number) =>
    Math.abs(v) >= 10000
      ? (v < 0 ? "−" : "") + "$" + Number((Math.abs(v) / 1000).toFixed(1)) + "k"
      : dollars(v);
  const tagWidth = Math.min(width - 6, Math.max(148, read(cursor ?? k).length * 7.4 + 12));
  const tagEdge = tagWidth / 2 + 3;
  const tagX = cursor === null ? 0 : Math.max(tagEdge, Math.min(width - tagEdge, x(cursor)));
  return (
    <div ref={container} className="sim-chart">
      <svg
        width="100%"
        height="234"
        viewBox={`0 0 ${width} 234`}
        aria-label={label}
        tabIndex={0}
        role="slider"
        aria-valuemin={lo}
        aria-valuemax={hi}
        aria-valuenow={cursor ?? k}
        aria-valuetext={read(cursor ?? k)}
        onPointerMove={(e) => pointer(e.clientX - e.currentTarget.getBoundingClientRect().left)}
        onPointerDown={(e) => pointer(e.clientX - e.currentTarget.getBoundingClientRect().left)}
        onPointerLeave={() => setHover(null)}
        onBlur={() => setHover(null)}
        onKeyDown={(e) => {
          if (["ArrowRight", "ArrowLeft", "Home", "End", "Escape"].includes(e.key)) {
            e.preventDefault();
            setHover(
              e.key === "Escape"
                ? null
                : e.key === "Home"
                  ? lo
                  : e.key === "End"
                    ? hi
                    : low(
                        (cursor ?? k) + (e.key === "ArrowRight" ? 1 : -1) * Math.max(0.01, (hi - lo) / 100),
                      ),
            );
          }
        }}
      >
        <defs>
          {["gain", "loss"].map((name, i) => (
            <linearGradient key={name} id={id + name} x1="0" x2="0" y1={i ? "1" : "0"} y2={i ? "0" : "1"}>
              <stop stopColor={i ? "#fa526c" : "#00be94"} stopOpacity=".24" />
              <stop offset="100%" stopColor={i ? "#fb5d72" : "#00be94"} stopOpacity=".025" />
            </linearGradient>
          ))}
        </defs>
        {Array.from({ length: 5 }, (_, i) => {
          const level = i === 0 ? 0 : i <= 2 ? (max * i) / 2 : (min * (i - 2)) / 2;
          if (i && Math.abs(y(level) - zero) < 15) return null;
          return (
            <g key={i}>
              <line
                x1={left}
                x2={right}
                y1={y(level)}
                y2={y(level)}
                className={i ? "chart-grid" : "chart-zero"}
              />
              <text x={left - 9} y={y(level) + 4} textAnchor="end">
                {tickText(level)}
              </text>
            </g>
          );
        })}
        {Array.from({ length: ticks + 1 }, (_, i) => {
          const v = lo + ((hi - lo) * i) / ticks;
          return (
            <g key={i}>
              <line x1={x(v)} x2={x(v)} y1={top} y2={bottom} className="chart-grid" />
              <text x={x(v)} y={bottom + 22} textAnchor={i === ticks ? "end" : i ? "middle" : "start"}>
                {+v.toFixed(2)}
              </text>
            </g>
          );
        })}
        {(["loss", "gain"] as const).map((name, i) => {
          const a = i ? boundary : lo,
            b = i ? hi : boundary;
          return (
            b > a && (
              <g key={name}>
                <path d={line(a, b) + ` L${x(b)} ${zero} H${x(a)} Z`} fill={`url(#${id + name})`} />
                <path
                  d={line(a, b)}
                  fill="none"
                  stroke={i ? "var(--line-up)" : "var(--line-down)"}
                  strokeWidth="3"
                  strokeLinejoin="round"
                  strokeLinecap="round"
                />
              </g>
            )
          );
        })}
        <line className="chart-guide" x1={x(k)} x2={x(k)} y1={y(expiration(ex, k))} y2={bottom} />
        <circle
          cx={x(k)}
          cy={y(expiration(ex, k))}
          r="4.5"
          stroke="var(--blotter)"
          strokeWidth="2"
          fill={expiration(ex, k) > 0 ? "var(--line-up)" : "var(--line-down)"}
        />
        {be >= lo && be <= k && (
          <>
            <circle
              cx={x(be)}
              cy={zero}
              r="5"
              fill="var(--blotter)"
              stroke="var(--brass)"
              strokeWidth="2.5"
            />
            {cursor === null && right - x(be) > 105 && zero < bottom - 19 && (
              <text x={x(be) + 10} y={Math.min(bottom - 7, zero + 23)} className="chart-root">
                {zh ? "保本价" : "B/E"} ${price(be)}
              </text>
            )}
          </>
        )}
        {cursor !== null && (
          <g pointerEvents="none">
            <line x1={x(cursor)} x2={x(cursor)} y1={top} y2={bottom} className="chart-cursor" />
            <circle
              cx={x(cursor)}
              cy={y(expiration(ex, cursor))}
              r="5"
              fill="var(--brass)"
              stroke="white"
              strokeWidth="2"
            />
            <rect x={tagX - tagWidth / 2} y={2} width={tagWidth} height="28" rx="6" fill="#152340" />
            <text x={tagX} y={20} textAnchor="middle" style={{ fill: "white", fontSize: 12 }}>
              {read(cursor)}
            </text>
          </g>
        )}
      </svg>
    </div>
  );
}

export function Simulator({ call }: { call: boolean }) {
  const { lang } = useI18n();
  const zh = lang === "zh";
  const [example, setExample] = useState<Example>({ call, strike: 170, premium: 4, basis: 167 });
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState(false);
  const { strike, premium, basis } = example;
  const { best, worst, be } = totals(example);
  const title = zh ? "调整试算参数" : "Edit example";
  const fields = [
    ["strike", zh ? "行权价" : "Strike", strike],
    ["premium", zh ? "每股权利金" : "Premium per share", premium],
    ...(call ? [["basis", zh ? "每股持股成本" : "Stock cost per share", basis] as const] : []),
  ] as const;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const strike = Number(data.get("strike")),
      premium = Number(data.get("premium")),
      basis = Number(data.get("basis") ?? example.basis);
    if (premium >= Math.min(strike, call ? basis : strike)) {
      setError(true);
      return;
    }
    setExample({ strike, premium, basis, call });
    setEditing(false);
  }
  return (
    <section className="panel simulation">
      <div className="panel-head">
        <h2>
          <Icon name="chart" />
          {zh ? "到期盈亏试算" : "Expiry payoff"}
        </h2>
        <button
          className="text-action"
          type="button"
          onClick={() => {
            setError(false);
            setEditing(true);
          }}
        >
          <Icon name="edit" size={15} />
          {zh ? "调整参数" : "Edit inputs"}
        </button>
      </div>
      <div className="sim-meta">
        <b>{zh ? "示例" : "Example"}</b>
        <span>
          {zh ? "行权价" : "Strike"} ${price(strike)}
        </span>
        <i />
        <span>
          {zh ? "权利金" : "Premium"} ${price(premium)}
        </span>
        {call && (
          <>
            <i />
            <span>
              {zh ? "持股成本" : "Basis"} ${price(basis)}
            </span>
          </>
        )}
      </div>
      <Plot key={`${strike}-${premium}-${basis}`} ex={example} />
      <div className="chart-foot">
        <span className="dot up">{zh ? "盈利" : "Profit"}</span>
        <span className="dot down">{zh ? "亏损" : "Loss"}</span>
        <span>{zh ? "到期股价 (USD)" : "Stock at expiry (USD)"}</span>
      </div>
      <dl className="sim-stats">
        <div>
          <dt>{zh ? "最大盈利" : "Max profit"}</dt>
          <dd className={best > 0 ? "positive" : ""}>{best < 0 ? "—" : dollars(best)}</dd>
        </div>
        <div>
          <dt>{zh ? "盈亏平衡点" : "Breakeven"}</dt>
          <dd>{be <= strike ? "$" + price(be) : "—"}</dd>
        </div>
        <div>
          <dt>{zh ? "最大亏损" : "Max loss"}</dt>
          <dd className="negative">{dollars(worst)}</dd>
        </div>
      </dl>
      <p className="small-note">
        {zh
          ? "按 1 张合约（100 股）计算，未计费用。示例价格与实时行情无关。"
          : "One contract (100 shares), excluding fees. Illustrative prices only."}
      </p>
      {editing && (
        <Modal title={title} close={() => setEditing(false)}>
          <form className="sim-editor" onSubmit={submit}>
            <h2>{title}</h2>
            <p>{zh ? "示例只用于试算，不会修改分析请求。" : "These inputs only affect the example."}</p>
            {fields.map(([name, label, value]) => (
              <label key={name}>
                {label} (USD)
                <input
                  className="ui-input"
                  required
                  type="number"
                  name={name}
                  min=".01"
                  max="1000000"
                  step=".01"
                  defaultValue={value}
                />
              </label>
            ))}
            {error && (
              <p className="negative" role="alert">
                {zh
                  ? "请将权利金设在行权价和适用的持股成本以下。"
                  : "Use a premium below the strike and, if applicable, the stock cost."}
              </p>
            )}
            <button type="submit" className="primary">
              {zh ? "更新试算" : "Update example"}
            </button>
          </form>
        </Modal>
      )}
    </section>
  );
}
