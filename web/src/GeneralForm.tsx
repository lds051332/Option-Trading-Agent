import { useState, type FormEvent } from "react";
import { isGeneralDirection, validGeneralBudget, validGeneralTickers, validTargetPrice } from "./generalInput";
import { useI18n } from "./locale";
import { TickerCombobox } from "./TickerCombobox";
import type { GeneralDirection } from "./types";

export type GeneralParams = { tickers: string[]; direction: GeneralDirection; riskBudget: number; cash: number; requireEarnings?: boolean; targetPrice?: number };
type Props = { initial: Partial<GeneralParams>; submit: (params: GeneralParams) => void; clearStaleTarget: () => void };

export function GeneralForm({ initial, submit, clearStaleTarget }: Props) {
  const { t } = useI18n();
  const [rows, setRows] = useState(() => (initial.tickers ?? ['']).map((value, id) => ({ id, value })));
  const [direction, setDirection] = useState(initial.direction);
  const [earnings, setEarnings] = useState(initial.requireEarnings === true);
  const canTarget = rows.length === 1 && (direction === "bullish" || direction === "bearish");
  const [budget, setBudget] = useState(String(initial.riskBudget ?? ''));
  const [cash, setCash] = useState(String(initial.cash ?? ''));
  const [target, setTarget] = useState(String(canTarget ? initial.targetPrice ?? '' : ''));
  const symbols = rows.map(r => r.value.trim().toUpperCase());
  const valid = isGeneralDirection(direction) && validGeneralBudget(Number(cash), Number(budget)) &&
    validGeneralTickers(symbols) && (target === '' || (canTarget && validTargetPrice(Number(target))));
  function clearTarget() { setTarget(''); clearStaleTarget(); }
  function change(id: number, value: string) {
    if (rows.length === 1 && value.trim().toUpperCase() !== symbols[0]) clearTarget();
    setRows(prev => prev.map(r => r.id === id ? { id, value } : r));
  }
  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const tickers = new FormData(e.currentTarget).getAll('ticker').map(s => String(s).trim().toUpperCase());
    if (!valid || !direction || !validGeneralTickers(tickers)) return;
    submit({ tickers, direction, riskBudget: Number(budget), cash: Number(cash),
      ...(direction === "volatile" && earnings ? { requireEarnings: true } : {}),
      ...(canTarget && tickers.length === 1 && target !== '' ? { targetPrice: Number(target) } : {}) });
  }
  return <form onSubmit={onSubmit} className="general-form ticket px-4 py-4 pl-7">
    <fieldset><legend>{t('general.tickers')}</legend>{rows.map((r, i) => <div key={r.id} className="flex items-end gap-2">
      <div className="min-w-0 flex-1"><label className="sr-only" htmlFor={`general-ticker-${r.id}`}>{t('desk.ticker')} {i+1}</label>
        <TickerCombobox id={`general-ticker-${r.id}`} value={r.value} onChange={s => change(r.id, s)} onQueryChange={s => change(r.id, s)} /></div>
      {rows.length > 1 && <button type="button" className="min-h-11 px-3" aria-label={t('general.removeTicker', { ticker: r.value || i+1 })} onClick={() => setRows(prev => prev.filter(row => row.id !== r.id))}>×</button>}
    </div>)}
    {rows.length < 3 && <button type="button" className="min-h-11 text-sm text-[var(--brass)]" onClick={() => { clearTarget(); setRows([...rows, { id: Math.max(...rows.map(r => r.id))+1, value: '' }]); }}>+ {t('general.addTicker')}</button>}
    {symbols.some(Boolean) && !validGeneralTickers(symbols) && <small>{t('general.badTickers')}</small>}</fieldset>
    <fieldset><legend>{t('general.direction')}</legend><div className="mt-2 flex flex-wrap gap-2">{(['bullish', 'bearish', 'neutral', 'volatile'] as const).map(d =>
      <label key={d} className="general-choice"><input name="direction" type="radio" required value={d} checked={direction === d} onChange={() => {
        if (d !== "volatile") setEarnings(false);
        if (d === "volatile" || d === "neutral") clearTarget();
        setDirection(d);
      }} /> {t(`general.${d}`)}</label>)}
    </div>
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
