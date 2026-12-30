import { useState, type FormEvent } from "react";
import {
  isGeneralDirection,
  validGeneralBudget,
  validGeneralTickers,
  validTargetPrice,
  validHoldings,
  strategyChoices,
} from "./generalInput";
import { useI18n } from "./locale";
import { Icon } from "./Workspace";
import { previewDate } from "./preview";
import { usd } from "./generalDisplay";
import { TickerCombobox } from "./TickerCombobox";
import type { GeneralDirection, Holdings, GeneralKind } from "./types";

export type GeneralParams = {
  requestedKind?: GeneralKind;
  holdings?: Holdings;
  tickers: string[];
  direction: GeneralDirection;
  riskBudget: number;
  cash: number;
  requireEarnings?: boolean;
  targetPrice?: number;
};
type Props = {
  initial: Partial<GeneralParams>;
  submit: (params: GeneralParams) => void;
  clearStaleTarget: () => void;
};

// All strategies supported for a view. The server filters by IV, eligibility and budget.
const views = [
  { direction: "bullish", icon: "upTrend" },
  { direction: "bearish", icon: "downTrend" },
  { direction: "neutral", icon: "range" },
  { direction: "volatile", icon: "swing" },
  { direction: "hedge", icon: "shield" },
] as const;

export function GeneralForm({ initial, submit, clearStaleTarget }: Props) {
  const { t, lang } = useI18n();
  const zh = lang === "zh";
  const [rows, setRows] = useState(() =>
    (initial.tickers ?? [""]).map((value, id) => ({
      id,
      value,
      shares: String(initial.holdings?.[value]?.shares ?? ""),
      basis: String(initial.holdings?.[value]?.cost_basis ?? ""),
    })),
  );
  const [direction, setDirection] = useState(initial.direction);
  const [requestedKind, setKind] = useState(initial.requestedKind);
  const [earnings, setEarnings] = useState(initial.requireEarnings === true);
  const canTarget = rows.length === 1 && (direction === "bullish" || direction === "bearish");
  const [budget, setBudget] = useState(String(initial.riskBudget ?? ""));
  const [cash, setCash] = useState(String(initial.cash ?? ""));
  const [target, setTarget] = useState(String(canTarget ? (initial.targetPrice ?? "") : ""));
  const symbols = rows.map((r) => r.value.trim().toUpperCase());
  const choices = strategyChoices(direction);
  const holdings = Object.fromEntries(
    rows.map((r, i) => [symbols[i], { shares: Number(r.shares), cost_basis: Number(r.basis) }]),
  );
  const valid =
    (direction !== "hedge" || validHoldings(symbols, holdings)) &&
    (!requestedKind || choices.includes(requestedKind)) &&
    isGeneralDirection(direction) &&
    validGeneralBudget(Number(cash), Number(budget)) &&
    validGeneralTickers(symbols) &&
    (target === "" || (canTarget && validTargetPrice(Number(target))));
  function clearTarget() {
    setTarget("");
    clearStaleTarget();
  }
  function change(id: number, value: string) {
    if (rows.length === 1 && value.trim().toUpperCase() !== symbols[0]) clearTarget();
    setRows((prev) =>
      prev.map((r) =>
        r.id === id
          ? {
              ...r,
              value,
              ...(r.value.trim().toUpperCase() === value.trim().toUpperCase()
                ? {}
                : { shares: "", basis: "" }),
            }
          : r,
      ),
    );
  }
  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const tickers = new FormData(e.currentTarget).getAll("ticker").map((s) => String(s).trim().toUpperCase());
    if (!valid || !direction || !validGeneralTickers(tickers)) return;
    if (direction === "hedge" && tickers.some((v, i) => v !== symbols[i])) return;
    submit({
      tickers,
      direction,
      ...(requestedKind ? { requestedKind } : {}),
      ...(direction === "hedge" ? { holdings } : {}),
      riskBudget: Number(budget),
      cash: Number(cash),
      ...(direction === "volatile" && earnings ? { requireEarnings: true } : {}),
      ...(canTarget && tickers.length === 1 && target !== "" ? { targetPrice: Number(target) } : {}),
    });
  }
  const budgetOk = validGeneralBudget(Number(cash), Number(budget));
  const share = budgetOk ? Math.floor((Number(budget) * 100) / rows.length + 1e-8) / 100 : 0;
  const cashRatio = budgetOk ? (Number(budget) / Number(cash)) * 100 : 0;
  const pickDirection = (d: GeneralDirection) => {
    if (d !== direction) setKind(undefined);
    if (d !== "volatile") setEarnings(false);
    if (d !== "bullish" && d !== "bearish") clearTarget();
    setDirection(d);
  };
  return (
    <form onSubmit={onSubmit} className="general-form">
      <section className="panel general-inputs">
        <div className="panel-head">
          <h2>
            <Icon name="settings" />
            {zh ? "标的与资金" : "Tickers & capital"}
          </h2>
        </div>
        <fieldset>
          <legend>{t("general.tickers")}</legend>
          {rows.map((r, i) => (
            <div key={r.id} className="symbol-row">
              <div className="flex items-center gap-2">
                <label className="sr-only" htmlFor={`general-ticker-${r.id}`}>
                  {t("desk.ticker")} {i + 1}
                </label>
                <div className="symbol-input">
                  <Icon name="search" size={18} />
                  <TickerCombobox
                    id={`general-ticker-${r.id}`}
                    value={r.value}
                    onChange={(s) => change(r.id, s)}
                    onQueryChange={(s) => change(r.id, s)}
                  />
                </div>
                {rows.length > 1 && (
                  <button
                    type="button"
                    className="tool"
                    aria-label={t("general.removeTicker", { ticker: r.value || i + 1 })}
                    onClick={() => setRows((prev) => prev.filter((row) => row.id !== r.id))}
                  >
                    <Icon name="close" size={16} />
                  </button>
                )}
              </div>
              {direction === "hedge" && (
                <div className="paired-inputs">
                  <label>
                    {t("general.lots")} · {symbols[i] || i + 1}
                    <input
                      className="ui-input"
                      type="number"
                      min={100}
                      max={5000}
                      step={100}
                      required
                      placeholder="100"
                      value={r.shares}
                      onChange={(e) =>
                        setRows(rows.map((v) => (v.id === r.id ? { ...v, shares: e.target.value } : v)))
                      }
                    />
                  </label>
                  <label>
                    {t("general.stockCost")} · {symbols[i] || i + 1}
                    <input
                      className="ui-input"
                      type="number"
                      min={0}
                      step="any"
                      required
                      placeholder="0.00"
                      value={r.basis}
                      onChange={(e) =>
                        setRows(rows.map((v) => (v.id === r.id ? { ...v, basis: e.target.value } : v)))
                      }
                    />
                  </label>
                </div>
              )}
            </div>
          ))}
          {rows.length < 3 && (
            <button
              type="button"
              className="text-action add-symbol"
              onClick={() => {
                clearTarget();
                setRows([
                  ...rows,
                  { id: Math.max(...rows.map((r) => r.id)) + 1, value: "", shares: "", basis: "" },
                ]);
              }}
            >
              <Icon name="plus" size={15} />
              {t("general.addTicker")}
            </button>
          )}
          {symbols.some(Boolean) && !validGeneralTickers(symbols) && (
            <small className="negative">{t("general.badTickers")}</small>
          )}
          {direction === "hedge" && <small>{t("general.hedgeHint")}</small>}
        </fieldset>
        <div>
          <div className="paired-inputs">
            <label>
              {t("general.riskBudget")}
              <input
                className="ui-input"
                type="number"
                required
                min={100}
                max={Number(cash)}
                step="any"
                value={budget}
                placeholder={zh ? "至少 100" : "Min. 100"}
                onChange={(e) => setBudget(e.target.value)}
              />
            </label>
            <label>
              {t("general.cash")}
              <input
                className="ui-input"
                type="number"
                required
                min={1000}
                max={10000000}
                step="any"
                value={cash}
                onChange={(e) => setCash(e.target.value)}
              />
            </label>
          </div>
          <small className={budget && !budgetOk ? "negative" : ""}>{t("general.riskHint")}</small>
        </div>
        <label>
          {t("general.targetPrice")}
          <input
            className="ui-input"
            type="number"
            min="0"
            step="any"
            disabled={!canTarget}
            value={target}
            placeholder="—"
            onChange={(e) => setTarget(e.target.value)}
          />
          <small>{t("general.targetHint")}</small>
        </label>
        <div className="allocation" aria-live="polite">
          <div>
            <span>{zh ? "单标的风险上限" : "Risk per ticker"}</span>
            <strong>{budgetOk ? usd(share) : "—"}</strong>
          </div>
          <div className="allocation-bar" aria-hidden>
            {rows.map((r) => (
              <i key={r.id} style={{ width: cashRatio / rows.length + "%" }} />
            ))}
          </div>
          <div>
            <span>{zh ? "总预算占现金" : "Total risk / cash"}</span>
            <b>{budgetOk ? cashRatio.toLocaleString("en-US", { maximumFractionDigits: 2 }) + "%" : "—"}</b>
          </div>
          {rows.length > 1 && <small>{t("general.split")}</small>}
        </div>
      </section>
      <section className="panel direction-panel">
        <div className="panel-head">
          <h2>
            <Icon name="layers" />
            {zh ? "方向与策略" : "Outlook & strategy"}
          </h2>
        </div>
        <fieldset>
          <legend className="sr-only">{t("general.direction")}</legend>
          {views.map(({ direction: d, icon }) => (
            <label key={d} className={"direction-choice " + d}>
              <span className="direction-icon">
                <Icon name={icon} size={21} />
              </span>
              <span>
                <b>{t(`general.${d}`)}</b>
                <small>
                  {strategyChoices(d)
                    .map((k) => t(`kind.${k}`))
                    .join(" · ")}
                </small>
              </span>
              <input
                type="radio"
                aria-label={t(`general.${d}`)}
                required
                name="direction"
                value={d}
                checked={direction === d}
                onChange={() => pickDirection(d)}
              />
            </label>
          ))}
        </fieldset>
        {choices.length > 0 && (
          <label className="kind-filter">
            {t("general.only")}
            <select
              className="ui-input"
              value={requestedKind ?? ""}
              onChange={(e) => setKind(choices.find((k) => k === e.target.value))}
            >
              <option value="">{t("general.auto")}</option>
              {choices.map((k) => (
                <option key={k} value={k}>
                  {t(`kind.${k}`)}
                </option>
              ))}
            </select>
            {requestedKind === "CALENDAR" || requestedKind === "DIAGONAL" ? (
              <small>{t("general.termHint")}</small>
            ) : !requestedKind && choices.some((k) => k === "CALENDAR" || k === "DIAGONAL") ? (
              <small>
                {zh ? "跨月策略需从上方单独选择。" : "Select a time spread explicitly to include it."}
              </small>
            ) : null}
          </label>
        )}
        {direction === "volatile" && (
          <label className="general-choice">
            <input type="checkbox" checked={earnings} onChange={(e) => setEarnings(e.target.checked)} />
            {t("general.earnings")}
          </label>
        )}
        {requestedKind && previewDate() && (
          <small>
            {zh
              ? "本地样例按所选策略匹配模拟波动率环境，仍执行资金和风控检查。"
              : "Local examples use a volatility scenario for the selected strategy. Cash and risk checks still apply."}
          </small>
        )}
        <div className="run-action">
          <small>
            {zh
              ? "实际候选取决于波动率、事件、报价和预算。"
              : "Eligibility depends on volatility, events, quotes and budget."}
          </small>
          <button type="submit" disabled={!valid} className="primary">
            <Icon name="analyze" size={18} />
            {t("general.start")}
            <Icon name="arrow" size={17} />
          </button>
        </div>
      </section>
    </form>
  );
}
