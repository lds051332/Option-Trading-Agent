import { useEffect, useRef, useState } from "react";
import { startRun } from "./api";
import { BrandLockup } from "./Brand";
import { applyEvent, StepCard } from "./Desk";
import { GeneralForm, type GeneralParams } from "./GeneralForm";
import { GeneralVerdict } from "./GeneralVerdict";
import { usd } from "./generalDisplay";
import { finishGeneralRun } from "./generalStream";
import { dateLocale } from "./i18n";
import { LangSwitch, useI18n } from "./locale";
import { Link } from "./router";
import { clearGeneralCache, formatCachedAt, loadGeneralCachedRun, saveGeneralCachedRun } from "./runCache";
import type { Defaults, DeskRun, TimelineStep } from "./types";

export function GeneralDesk({ defaults }: { defaults: Defaults }) {
  const { lang, t } = useI18n();
  const [seed] = useState(() => loadGeneralCachedRun(lang));
  const [params, setParams] = useState<GeneralParams | null>(seed);
  const [steps, setSteps] = useState<TimelineStep[]>(seed?.steps ?? []);
  const [cachedAt, setCachedAt] = useState(seed?.savedAt);
  const [edit, setEdit] = useState(!seed);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(seed?.error ?? null);
  const [prompt, setPrompt] = useState(seed?.userPrompt ?? '');
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => { controller.current?.abort(); controller.current = null; }, []);

  async function analyze(input: GeneralParams) {
    if (controller.current) return;
    const ac = new AbortController(); controller.current = ac;
    const summary = t('general.prompt', { direction: t(`general.${input.direction}`), tickers: input.tickers.join(', '),
      budget: usd(input.riskBudget), cash: usd(input.cash) }) + (input.requestedKind ? ' · ' + t(`kind.${input.requestedKind}`) : '') +
      (input.holdings ? ' · ' + Object.entries(input.holdings).map(([sym,h]) => `${sym} ${h.shares} × ${usd(h.cost_basis,4)}`).join(', ') : '') + (input.requireEarnings ? ' · ' + t('general.earnings') : '') + (input.targetPrice ? t('general.targetSuffix', { price: usd(input.targetPrice) }) : '');
    setParams(input); setPrompt(summary); setSteps([]); setError(null); setEdit(false); setRunning(true); setCachedAt(undefined);
    let latest: TimelineStep[] = [], finished = false;
    try {
      for await (const e of startRun({ mode: 'general', tickers: input.tickers, direction: input.direction,
        requested_kind: input.requestedKind, holdings: input.holdings,
        cash: input.cash, risk_budget: input.riskBudget, ...(input.direction === "volatile" && input.requireEarnings ? { require_earnings: true } : {}),
        ...((input.direction === "bullish" || input.direction === "bearish") && input.tickers.length === 1 && input.targetPrice != null ? { target_price: input.targetPrice } : {}),
        language: lang }, { signal: ac.signal })) {
        if (ac.signal.aborted) throw new DOMException('Stopped', 'AbortError');
        if (e.type === 'run_error') throw new Error(e.message);
        if (e.type === 'run_finished') {
          const run = e.data.run as DeskRun | undefined;
          if (!run || run.mode !== 'general' || !Array.isArray(run.snapshots) || !Array.isArray(run.desk?.decisions)
              || run.desk.decisions.length !== input.tickers.length
              || input.tickers.some(sym => !run.desk.decisions.some(d => d.ticker === sym))) throw new Error(t('general.incomplete'));
          latest = finishGeneralRun(latest, run, e.message); finished = true;
        } else { latest = applyEvent(latest, e); }
        setSteps(latest);
      }
      if (!finished) throw new Error(t('general.incomplete'));
      if (ac.signal.aborted) return;
      const saved = saveGeneralCachedRun({ ...input, mode: 'general', language: lang, userPrompt: summary, steps: latest, error: null });
      setCachedAt(saved?.savedAt);
    } catch (err) {
      if (controller.current !== ac) return;
      setError(ac.signal.aborted ? t('general.stopped') : err instanceof Error ? err.message : t('desk.failed'));
      setSteps(latest.filter(s => s.status !== 'running'));
    } finally {
      if (controller.current === ac) { controller.current = null; setRunning(false); }
    }
  }

  const verdict = steps.find(s => s.id === 'desk' && s.status === 'done')?.desk;
  return <main className="general-page mx-auto flex min-h-dvh max-w-5xl flex-col gap-4 px-4 pb-8 pt-4">
    <header className="flex flex-wrap items-center justify-between gap-3"><BrandLockup title={t('general.title')} /><div className="flex items-center gap-3"><LangSwitch /><Link to="/positions" className="py-3 text-sm">{t("desk.positionsNav")}</Link><Link to="/" className="py-3 text-sm">{t('common.back')}</Link></div></header>
    <div><p className="quality-kicker">{t('general.beta')}</p><p className="text-sm text-[var(--mute)]">{t('general.intro')}</p></div>
    {edit && !running && <GeneralForm initial={params ?? { tickers: [defaults.tickers[0] ?? ''], cash: defaults.cash }}
      submit={input => void analyze(input)} clearStaleTarget={() => { if (cachedAt && params?.targetPrice != null) { clearGeneralCache(lang); setCachedAt(undefined); } }} />}
    {params && <section className="ticket px-4 py-3 pl-7"><p className="break-words text-sm">{prompt}</p>
      {cachedAt && <p className="text-xs text-[var(--mute)]">{t('desk.cached', { when: formatCachedAt(cachedAt, dateLocale(lang)) })}</p>}
      {running ? <button className="min-h-11 text-sm text-[var(--brass)]" onClick={() => controller.current?.abort()}>{t('general.stop')}</button> : !edit &&
        <button className="min-h-11 text-sm text-[var(--brass)]" onClick={() => setEdit(true)}>{t('desk.editParams')}</button>}</section>}
    {params && steps.map(step => <StepCard key={step.id} step={step} mode="general" direction={params.direction} />)}
    {error && <p role="alert" className="text-sm text-[var(--skip)]">{error}</p>}
    {verdict && !running && !error && <GeneralVerdict desk={verdict} snapshots={steps.flatMap(s => s.snapshot ? [s.snapshot] : [])} />}
  </main>;
}
