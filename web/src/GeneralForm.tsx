import { useState, type FormEvent } from "react";
import { isGeneralDirection, validGeneralBudget, validGeneralTickers, validTargetPrice, validHoldings, strategyChoices } from "./generalInput";
import { useI18n } from "./locale";
import { TickerCombobox } from "./TickerCombobox";
import type { AdvancedKind, GeneralDirection, Holdings } from "./types";

export type GeneralParams = { requestedKind?: AdvancedKind; holdings?: Holdings; tickers: string[]; direction: GeneralDirection; riskBudget: number; cash: number; requireEarnings?: boolean; targetPrice?: number };
type Props = { initial: Partial<GeneralParams>; submit: (params: GeneralParams) => void; clearStaleTarget: () => void };

export function GeneralForm({ initial, submit, clearStaleTarget }: Props) {
  const { t } = useI18n();
  const [rows, setRows] = useState(() => (initial.tickers ?? ['']).map((value, id) => ({
    id, value, shares: String(initial.holdings?.[value]?.shares ?? ""), basis: String(initial.holdings?.[value]?.cost_basis ?? "")
  })));
  const [direction, setDirection] = useState(initial.direction);
  const [requestedKind, setKind] = useState(initial.requestedKind);
  const [earnings, setEarnings] = useState(initial.requireEarnings === true);
  const canTarget = rows.length === 1 && (direction === "bullish" || direction === "bearish");
  const [budget, setBudget] = useState(String(initial.riskBudget ?? ''));
  const [cash, setCash] = useState(String(initial.cash ?? ''));
  const [target, setTarget] = useState(String(canTarget ? initial.targetPrice ?? '' : ''));
  const symbols = rows.map(r => r.value.trim().toUpperCase());
  const choices = strategyChoices(direction);
  const holdings = Object.fromEntries(rows.map((r, i) => [symbols[i], { shares: Number(r.shares), cost_basis: Number(r.basis) }]));
  const valid = (direction !== "hedge" || validHoldings(symbols, holdings)) && (!requestedKind || choices.includes(requestedKind)) && isGeneralDirection(direction) && validGeneralBudget(Number(cash), Number(budget)) &&
    validGeneralTickers(symbols) && (target === '' || (canTarget && validTargetPrice(Number(target))));
  function clearTarget() { setTarget(''); clearStaleTarget(); }
  function change(id: number, value: string) {
    if (rows.length === 1 && value.trim().toUpperCase() !== symbols[0]) clearTarget();
    setRows(prev => prev.map(r => r.id === id ? { ...r, value, ...(r.value.trim().toUpperCase() === value.trim().toUpperCase() ? {} : { shares: "", basis: "" }) } : r));
  }
  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const tickers = new FormData(e.currentTarget).getAll('ticker').map(s => String(s).trim().toUpperCase());
    if (!valid || !direction || !validGeneralTickers(tickers)) return;
    if (direction === "hedge" && tickers.some((v,i) => v !== symbols[i])) return;
    submit({ tickers, direction, ...(requestedKind ? { requestedKind } : {}), ...(direction === "hedge" ? { holdings } : {}), riskBudget: Number(budget), cash: Number(cash),
      ...(direction === "volatile" && earnings ? { requireEarnings: true } : {}),
      ...(canTarget && tickers.length === 1 && target !== '' ? { targetPrice: Number(target) } : {}) });
  }
  return <form onSubmit={onSubmit} className="general-form ticket px-4 py-4 pl-7">
    <fieldset><legend>{t('general.tickers')}</legend>{rows.map((r, i) => <div key={r.id} className="flex items-end gap-2">
      <div className="min-w-0 flex-1"><label className="sr-only" htmlFor={`general-ticker-${r.id}`}>{t('desk.ticker')} {i+1}</label>
        <TickerCombobox id={`general-ticker-${r.id}`} value={r.value} onChange={s => change(r.id, s)} onQueryChange={s => change(r.id, s)} />
        {direction === "hedge" && <div className="mt-2 grid grid-cols-2 gap-3">
          <label>{t("general.lots")} · {symbols[i] || i+1}<input type="number" min={100} max={5000} step={100} required
            value={r.shares} onChange={e => setRows(rows.map(v => v.id === r.id ? {...v, shares:e.target.value} : v))} /></label>
          <label>{t("general.stockCost")} · {symbols[i] || i+1}<input type="number" min={0} step="any" required
            value={r.basis} onChange={e => setRows(rows.map(v => v.id === r.id ? {...v, basis:e.target.value} : v))} /></label>
        </div>}</div>
      {rows.length > 1 && <button type="button" className="min-h-11 px-3" aria-label={t('general.removeTicker', { ticker: r.value || i+1 })} onClick={() => setRows(prev => prev.filter(row => row.id !== r.id))}>×</button>}
    </div>)}
    {rows.length < 3 && <button type="button" className="min-h-11 text-sm text-[var(--brass)]" onClick={() => { clearTarget(); setRows([...rows, { id: Math.max(...rows.map(r => r.id))+1, value: '', shares: '', basis: '' }]); }}>+ {t('general.addTicker')}</button>}
    {symbols.some(Boolean) && !validGeneralTickers(symbols) && <small>{t('general.badTickers')}</small>}</fieldset>
    <fieldset><legend>{t('general.direction')}</legend><div className="mt-2 flex flex-wrap gap-2">{(['bullish', 'bearish', 'neutral', 'volatile', 'hedge'] as const).map(d =>
      <label key={d} className="general-choice"><input name="direction" type="radio" required value={d} checked={direction === d} onChange={() => {
        if (d !== direction) setKind(undefined);
        if (d !== "volatile") setEarnings(false);
        if (d === "volatile" || d === "neutral" || d === "hedge") clearTarget();
        setDirection(d);
      }} /> {t(`general.${d}`)}</label>)}
    </div>
    {choices.length > 0 && <label className="mt-3 block">{t("general.only")}
      <select className="mt-1 w-full rounded border border-[var(--hairline)] bg-[var(--night)] p-3"
        value={requestedKind ?? ""} onChange={e => setKind(choices.find(k => k === e.target.value))}>
        <option value="">{t("general.auto")}</option>
        {choices.map(k => <option value={k} key={k}>{t(`kind.${k}`)}</option>)}
      </select></label>}
    {direction === "hedge" && <small>{t("general.hedgeHint")}</small>}
    {(requestedKind === "CALENDAR" || requestedKind === "DIAGONAL") && <small>{t("general.termHint")}</small>}
    {direction === "volatile" && <label className="general-choice mt-2">
      <input type="checkbox" checked={earnings} onChange={e => setEarnings(e.target.checked)} />
      {t("general.earnings")}
    </label>}
    {rows.length > 1 && <small>{t("general.split")}</small>}
    </fieldset>
    <div className="grid gap-3 sm:grid-cols-2"><label>{t('general.riskBudget')}<input type="number" required min={100} max={Number(cash)} step="any" value={budget} onChange={e => setBudget(e.target.value)} /><small>{t('general.riskHint')}</small></label>
      <label>{t('general.cash')}<input type="number" required min={1000} max={10000000} step="any" value={cash} onChange={e => setCash(e.target.value)} /></label></div>
    <label>{t('general.targetPrice')}<input type="number" min="0" step="any" disabled={!canTarget} value={target} onChange={e => setTarget(e.target.value)} /><small>{t('general.targetHint')}</small></label>
    <button type="submit" disabled={!valid} className="min-h-11 rounded-sm bg-[var(--brass)] font-semibold text-[var(--night)] disabled:opacity-50">{t('general.start')}</button>
  </form>;
}
