import { useEffect, useRef, useState } from "react";
import { previewDate } from "./preview";
import { startRun } from "./api";
import { Icon } from "./Workspace";
import { applyEvent, StepCard } from "./Desk";
import { GeneralForm, type GeneralParams } from "./GeneralForm";
import { GeneralVerdict } from "./GeneralVerdict";
import { usd } from "./generalDisplay";
import { finishGeneralRun } from "./generalStream";
import { dateLocale } from "./i18n";
import { useI18n } from "./locale";

import {
  clearGeneralCache,
  formatCachedAt,
  loadGeneralCachedRun,
  matchesGeneralResult,
  saveGeneralCachedRun,
} from "./runCache";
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
  const [prompt, setPrompt] = useState(seed?.userPrompt ?? "");
  const controller = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      controller.current?.abort();
      controller.current = null;
    },
    [],
  );

  async function analyze(input: GeneralParams) {
    if (controller.current) return;
    window.scrollTo(0, 0);
    const ac = new AbortController();
    controller.current = ac;
    const summary =
      t("general.prompt", {
        direction: t(`general.${input.direction}`),
        tickers: input.tickers.join(", "),
        budget: usd(input.riskBudget),
        cash: usd(input.cash),
      }) +
      (input.requestedKind ? " · " + t(`kind.${input.requestedKind}`) : "") +
      (input.holdings
        ? " · " +
          Object.entries(input.holdings)
            .map(([sym, h]) => `${sym} ${h.shares} × ${usd(h.cost_basis, 4)}`)
            .join(", ")
        : "") +
      (input.requireEarnings ? " · " + t("general.earnings") : "") +
      (input.targetPrice ? t("general.targetSuffix", { price: usd(input.targetPrice) }) : "");
    setParams(input);
    setPrompt(summary);
    setSteps([]);
    setError(null);
    setEdit(false);
    setRunning(true);
    setCachedAt(undefined);
    let latest: TimelineStep[] = [],
      finished = false;
    try {
      for await (const e of startRun(
        {
          mode: "general",
          tickers: input.tickers,
          direction: input.direction,
          requested_kind: input.requestedKind,
          holdings: input.holdings,
          cash: input.cash,
          risk_budget: input.riskBudget,
          ...(input.direction === "volatile" && input.requireEarnings ? { require_earnings: true } : {}),
          ...((input.direction === "bullish" || input.direction === "bearish") &&
          input.tickers.length === 1 &&
          input.targetPrice != null
            ? { target_price: input.targetPrice }
            : {}),
          language: lang,
        },
        { signal: ac.signal },
      )) {
        if (ac.signal.aborted) throw new DOMException("Stopped", "AbortError");
        if (finished) throw new Error(t("general.incomplete"));
        if (e.type === "run_error") throw new Error(e.message);
        if (e.type === "run_finished") {
          const run = e.data.run as DeskRun | undefined;
          if (!run || !matchesGeneralResult({ ...input, language: lang }, run))
            throw new Error(t("general.incomplete"));
          latest = finishGeneralRun(latest, run, e.message);
          finished = true;
        } else {
          latest = applyEvent(latest, e);
        }
        setSteps(latest);
      }
      if (!finished) throw new Error(t("general.incomplete"));
      if (ac.signal.aborted) return;
      const saved = saveGeneralCachedRun({
        ...input,
        mode: "general",
        language: lang,
        userPrompt: summary,
        steps: latest,
        error: null,
      });
      setCachedAt(saved?.savedAt);
    } catch (err) {
      if (controller.current !== ac) return;
      setError(
        ac.signal.aborted ? t("general.stopped") : err instanceof Error ? err.message : t("desk.failed"),
      );
      setSteps(latest.filter((s) => s.status !== "running"));
    } finally {
      if (controller.current === ac) {
        controller.current = null;
        setRunning(false);
      }
    }
  }

  const zh = lang === "zh";
  const finalStep = steps.find((s) => s.id === "desk" && s.status === "done");
  const verdict = finalStep?.desk;
  const snapshots = steps.flatMap((s) => (s.snapshot ? [s.snapshot] : []));
  const [revision, setRevision] = useState(0);
  const [preset, setPreset] = useState<GeneralParams | null>(null);
  const preview = previewDate();
  function reset(next: GeneralParams | null = null) {
    if (running) return;
    clearGeneralCache(lang);
    setParams(null);
    setSteps([]);
    setCachedAt(undefined);
    setError(null);
    setEdit(true);
    setPrompt("");
    setPreset(next);
    setRevision((n) => n + 1);
  }
  return (
    <div className="general-page">
      <div className="page-heading">
        <div>
          <h1>
            {t("general.title")} <span className="beta-label">{t("general.beta")}</span>
          </h1>
          <p>{t("general.intro")}</p>
        </div>
        {!running && (
          <button className="muted-btn" type="button" onClick={() => reset()}>
            <Icon name="reset" size={15} />
            {zh ? "重置" : "Reset"}
          </button>
        )}
      </div>
      {edit && preview && (
        <div className="preview-choices">
          <span>
            <Icon name="play" size={15} />
            {zh ? "填入样例" : "Fill example"}
          </span>
          {(
            [
              ["neutral", undefined, zh ? "四腿组合" : "Four legs"],
              ["volatile", undefined, zh ? "财报波动" : "Earnings"],
              ["neutral", "CALENDAR", t("kind.CALENDAR")],
              ["bullish", "DIAGONAL", t("kind.DIAGONAL")],
              ["hedge", "PROTECTIVE_PUT", t("kind.PROTECTIVE_PUT")],
              ["hedge", "COLLAR", t("kind.COLLAR")],
            ] as const
          ).map(([direction, requestedKind, label]) => (
            <button
              type="button"
              key={label}
              onClick={() =>
                reset({
                  tickers: ["NVDA"],
                  direction,
                  requestedKind,
                  riskBudget: 4000,
                  cash: 50000,
                  requireEarnings: direction === "volatile",
                  holdings: direction === "hedge" ? { NVDA: { shares: 200, cost_basis: 118 } } : undefined,
                })
              }
            >
              {label}
            </button>
          ))}
        </div>
      )}
      {edit && !running ? (
        <GeneralForm
          key={revision}
          initial={params ?? preset ?? { tickers: [defaults.tickers[0] ?? ""], cash: defaults.cash }}
          submit={(input) => void analyze(input)}
          clearStaleTarget={() => {
            if (cachedAt && params?.targetPrice != null) {
              clearGeneralCache(lang);
              setCachedAt(undefined);
            }
          }}
        />
      ) : (
        params && (
          <div className="general-results">
            <section className="panel request-strip">
              <div>
                <p>{prompt}</p>
                {cachedAt && (
                  <p className="small-note">
                    {t("desk.cached", { when: formatCachedAt(cachedAt, dateLocale(lang)) })}
                  </p>
                )}
              </div>
              {running ? (
                <button className="muted-btn" onClick={() => controller.current?.abort()}>
                  <Icon name="stop" size={16} />
                  {t("general.stop")}
                </button>
              ) : (
                <div className="recap-actions">
                  <button className="muted-btn" onClick={() => setEdit(true)}>
                    {t("desk.editParams")}
                  </button>
                  <button className="primary" onClick={() => void analyze(params)}>
                    {t("desk.rerun")}
                  </button>
                </div>
              )}
            </section>
            {running && (
              <div className="panel general-progress" role="status">
                <span className="loading-orbit" />
                {steps.find((step) => step.status === "running")?.message || t("desk.running")}
              </div>
            )}
            {error && (
              <p className="panel negative" role="alert">
                {error}
              </p>
            )}
            {verdict && !running && !error && (
              <GeneralVerdict desk={verdict} snapshots={snapshots} warnings={finalStep?.warnings ?? []} />
            )}
            {steps.length > 0 && (
              <details className="run-trail" open={running}>
                <summary>
                  {zh ? "候选对比与风控过程" : "Compare candidates & risk checks"}
                  <Icon name="right" size={17} />
                </summary>
                {steps.map((step) => (
                  <StepCard key={step.id} step={step} mode="general" direction={params.direction} />
                ))}
              </details>
            )}
          </div>
        )
      )}
      {edit && (
        <p className="ui-safety">
          <Icon name="shield" size={17} />
          {t("general.disclaimer")}
        </p>
      )}
    </div>
  );
}
