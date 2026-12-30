import { useEffect, useRef, useState, type FormEvent } from "react";
import { CandidateTable } from "./CandidateTable";
import { startRun } from "./api";
import { Icon, Modal } from "./Workspace";
import { CaseLibrary } from "./Home";
import { Simulator } from "./Simulator";
import { AdSlot } from "./Ads";
import { Link } from "./router";
import { PositionForm } from "./PositionForm";
import { PayoffChart } from "./PayoffChart";
import { TickerCombobox, normalizeSymbol } from "./TickerCombobox";
import { dateLocale, type MsgKey } from "./i18n";
import { useI18n } from "./locale";
import {
  clearCachedRun,
  finalWheelSteps,
  matchesRun,
  formatCachedAt,
  loadCachedRun,
  saveCachedRun,
} from "./runCache";
import type {
  BucketCandidate,
  CalendarGate,
  Defaults,
  GeneralDirection,
  DeskOutput,
  DeskRun,
  DecisionChange,
  MarketRegime,
  ModelCall,
  ScoutedEvent,
  SearchHit,
  StreamEvent,
  TickerDecision,
  TimelineStep,
  TickerSnapshot,
} from "./types";
import { QualityPanel, RegimeBlock } from "./QualityPanel";
import { GroupRecordButton, wheelSpreadDraft } from "./GroupForm";
import { addPosition, draftFromOpenDecision, type GroupDraft, type PositionDraft } from "./positions";

type Props = {
  defaults: Defaults;
  mode: "put" | "call";
};

function money(value: number): string {
  return value.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

function upsert(steps: TimelineStep[], next: TimelineStep): TimelineStep[] {
  const index = steps.findIndex((step) => step.id === next.id);
  if (index < 0) return [...steps, next];
  const copy = steps.slice();
  copy[index] = { ...copy[index], ...next };
  return copy;
}

function nextQueries(steps: TimelineStep[], event: StreamEvent): string[] {
  const prev = steps.find((step) => step.id === "scout")?.queries ?? [];
  const query = event.data.query;
  if (typeof query !== "string" || !query || prev.includes(query)) return prev;
  return [...prev, query];
}

function asCall(value: unknown): ModelCall | undefined {
  if (!value || typeof value !== "object") return undefined;
  const call = value as ModelCall;
  return typeof call.method === "string" ? call : undefined;
}

function asChanges(value: unknown): DecisionChange[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value as DecisionChange[];
}

export function applyEvent(steps: TimelineStep[], event: StreamEvent): TimelineStep[] {
  const ticker = event.ticker ?? undefined;
  switch (event.type) {
    case "regime_started":
      return upsert(steps, {
        id: "regime",
        type: "regime",
        status: "running",
        message: event.message,
      });
    case "regime_done":
      return upsert(steps, {
        id: "regime",
        type: "regime",
        status: "done",
        message: event.message,
        market: event.data.market as MarketRegime | undefined,
      });
    case "screen_started":
      return upsert(steps, {
        id: `screen:${ticker}`,
        type: "screen",
        status: "running",
        message: event.message,
        ticker,
      });
    case "screen_done":
      return upsert(steps, {
        id: `screen:${ticker}`,
        type: "screen",
        status: "done",
        message: event.message,
        ticker,
        snapshot: event.data.snapshot as TickerSnapshot,
      });
    case "screen_error":
      return upsert(steps, {
        id: `screen:${ticker}`,
        type: "screen",
        status: "error",
        message: event.message,
        ticker,
      });
    case "calendar_started":
      return upsert(steps, {
        id: `calendar:${ticker}`,
        type: "calendar",
        status: "running",
        message: event.message,
        ticker,
      });
    case "calendar_done":
      return upsert(steps, {
        id: `calendar:${ticker}`,
        type: "calendar",
        status: "done",
        message: event.message,
        ticker,
        calendar: event.data.calendar as CalendarGate,
      });
    case "scout_search_started":
      return upsert(steps, {
        id: "scout",
        type: "scout",
        status: "running",
        message: event.message,
        hits: [],
        queries: [],
      });
    case "scout_hits":
      return upsert(steps, {
        id: "scout",
        type: "scout",
        status: "running",
        message: event.message,
        hits: event.data.hits as SearchHit[],
        queries: nextQueries(steps, event),
      });
    case "scout_llm_started":
      return upsert(steps, {
        id: "scout",
        type: "scout",
        status: "running",
        message: event.message,
        hits: steps.find((s) => s.id === "scout")?.hits,
        queries: nextQueries(steps, event),
      });
    case "scout_done":
      return upsert(steps, {
        id: "scout",
        type: "scout",
        status: "done",
        message: event.message,
        hits: steps.find((s) => s.id === "scout")?.hits,
        queries: nextQueries(steps, event),
        events: event.data.events as ScoutedEvent[],
        warnings: event.data.warnings as string[],
        call: asCall(event.data.call),
      });
    case "desk_started":
      return upsert(steps, {
        id: "desk",
        type: "desk",
        status: "running",
        message: event.message,
      });
    case "desk_done":
      return upsert(steps, {
        id: "desk",
        type: "desk",
        status: "done",
        message: event.message,
        desk: event.data.desk as DeskOutput,
        call: asCall(event.data.call),
        changes: asChanges(event.data.changes),
      });
    case "run_error":
      return upsert(steps, {
        id: "error",
        type: "error",
        status: "error",
        message: event.message,
      });
    default:
      return steps;
  }
}

export function Desk({ defaults, mode }: Props) {
  const { lang, t } = useI18n();
  const zh = lang === "zh",
    call = mode === "call";
  const [guide, setGuide] = useState(false);
  const [formKey, setFormKey] = useState(0);
  const [seed] = useState(() => loadCachedRun(mode, lang));
  const [ticker, setTicker] = useState(seed?.ticker || defaults.tickers[0] || "");
  const [delta, setDelta] = useState(seed?.delta ?? defaults.delta);
  const [cash, setCash] = useState(seed?.cash ?? defaults.cash);
  const [shares, setShares] = useState(seed?.shares || defaults.shares || 100);
  const [costBasis, setCostBasis] = useState(seed?.costBasis || defaults.cost_basis || 0);
  const [configOpen, setConfigOpen] = useState(!seed);
  const [running, setRunning] = useState(false);
  const [steps, setSteps] = useState<TimelineStep[]>(seed?.steps ?? []);
  const [userPrompt, setUserPrompt] = useState<string | null>(seed?.userPrompt ?? null);
  const [error, setError] = useState<string | null>(seed?.error ?? null);
  const [cachedAt, setCachedAt] = useState<string | null>(seed?.savedAt ?? null);
  const [draft, setDraft] = useState<PositionDraft | null>(null);
  const [savedNote, setSavedNote] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  function stopRun() {
    abortRef.current?.abort();
    abortRef.current = null;
  }

  const finalStep = steps.find((step) => step.id === "desk" && step.status === "done");
  const verdict = finalStep?.desk;
  const snapshot = steps.find((step) => step.snapshot?.ticker === ticker)?.snapshot;
  const hasResult = steps.length > 0 || Boolean(userPrompt);

  async function onAnalyze(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const raw = String(new FormData(event.currentTarget).get("ticker") ?? ticker);
    await runAnalysis(raw);
  }

  async function runAnalysis(rawTicker: string) {
    const symbol = normalizeSymbol(rawTicker);
    if (running || abortRef.current || !symbol) return;
    setSavedNote(null);
    if (mode === "call" && (shares < 100 || costBasis <= 0)) return;
    window.scrollTo(0, 0);
    setTicker(symbol);
    setRunning(true);
    setError(null);
    setSteps([]);
    setCachedAt(null);
    setConfigOpen(false);
    const prompt =
      mode === "call"
        ? t("desk.promptCall", {
            symbol,
            delta: delta.toFixed(2),
            shares,
            cost: costBasis.toFixed(2),
          })
        : t("desk.promptPut", { symbol, delta: delta.toFixed(2), cash: money(cash) });
    setUserPrompt(prompt);
    const controller = new AbortController();
    abortRef.current = controller;
    let latest: TimelineStep[] = [];
    let finished = false;
    try {
      const body =
        mode === "call"
          ? { tickers: [symbol], delta, mode: "call" as const, shares, cost_basis: costBasis }
          : { tickers: [symbol], delta, cash, mode: "put" as const };
      for await (const item of startRun(body, { signal: controller.signal })) {
        if (controller.signal.aborted) break;
        if (item.type === "run_error") throw new Error(item.message);
        if (item.type === "run_finished") {
          const run = item.data.run as DeskRun | undefined;
          if (matchesRun(run, { mode, language: lang, ticker: symbol, cash, shares, costBasis })) {
            latest = finalWheelSteps(latest, run);
            finished = latest.some((s) => s.id === "desk" && s.status === "done");
          } else {
            throw new Error(
              zh
                ? "分析结果与请求不符，请检查参数后重试。"
                : "Result did not match the request. Review the inputs and retry.",
            );
          }
          break;
        }
        latest = applyEvent(latest, item);
        setSteps(latest);
      }
      if (!finished || controller.signal.aborted)
        throw new Error(zh ? "分析中断，请重试。" : "Analysis interrupted. Please retry.");
      setSteps(latest);
    } catch (err) {
      if (controller.signal.aborted) {
        setError(zh ? "已停止分析。" : "Analysis stopped.");
        setSteps([]);
        return;
      }
      const message = err instanceof Error ? err.message : t("desk.failed");
      setError(message);
      latest = applyEvent(latest, { type: "run_error", message, ticker: null, data: {} });
      setSteps(latest);
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setRunning(false);
    }
    if (!finished) return;
    const stored = saveCachedRun({
      mode,
      language: lang,
      ticker: symbol,
      delta,
      cash,
      shares,
      costBasis,
      userPrompt: prompt,
      steps: latest,
      error: null,
    });
    if (stored) setCachedAt(stored.savedAt);
  }

  function reset() {
    clearCachedRun(mode, lang);
    setTicker(defaults.tickers[0] ?? "");
    setCash(defaults.cash);
    setShares(defaults.shares || 100);
    setCostBasis(defaults.cost_basis || 0);
    setDelta(defaults.delta);
    setSteps([]);
    setUserPrompt(null);
    setError(null);
    setSavedNote(null);
    setCachedAt(null);
    setConfigOpen(true);
    setFormKey((k) => k + 1);
  }

  const showResults = hasResult && !configOpen;
  const title = zh ? "轮式策略分析" : "Wheel strategy";
  const guideTitle = zh ? "分析指南" : "Analysis guide";
  const currentStep = steps.find((s) => s.status === "running");
  return (
    <div className="desk-wrap">
      <div className="page-heading">
        <div>
          <h1>{title}</h1>
          <p>
            {zh
              ? "筛选美股期权合约，评估到期收益与事件风险。"
              : "Screen US options and review potential returns and event risk."}
          </p>
        </div>
        <button type="button" className="muted-btn" onClick={() => setGuide(true)}>
          <Icon name="guide" size={17} />
          {guideTitle}
        </button>
      </div>
      <div className="desk-grid">
        <section className="panel setup">
          <div className="panel-head">
            <h2>
              <Icon name="settings" />
              {zh ? "策略参数" : "Strategy inputs"}
            </h2>
            {!running && (
              <button className="quiet-action" type="button" onClick={reset}>
                <Icon name="reset" size={15} />
                {zh ? "重置" : "Reset"}
              </button>
            )}
          </div>
          <div className="mode-tabs">
            <Link to="/put" className={!call ? "selected" : ""}>
              <Icon name="put" size={18} />
              {zh ? "卖出 Put" : "Cash-secured put"}
            </Link>
            <Link to="/call" className={call ? "selected" : ""}>
              <Icon name="call" size={18} />
              {zh ? "备兑 Call" : "Covered call"}
            </Link>
          </div>
          {showResults ? (
            <div className="order-recap">
              <div className="symbol-recap">{ticker}</div>
              <dl>
                <div>
                  <dt>{t("desk.delta")}</dt>
                  <dd>{delta.toFixed(2)}</dd>
                </div>
                {call ? (
                  <>
                    <div>
                      <dt>{t("desk.shares")}</dt>
                      <dd>{shares}</dd>
                    </div>
                    <div>
                      <dt>{t("desk.costBasis")}</dt>
                      <dd>${costBasis.toFixed(2)}</dd>
                    </div>
                  </>
                ) : (
                  <div>
                    <dt>{t("desk.cash")}</dt>
                    <dd>${money(cash)}</dd>
                  </div>
                )}
              </dl>
              {cachedAt && (
                <p className="small-note">
                  {t("desk.cached", { when: formatCachedAt(cachedAt, dateLocale(lang)) })}
                </p>
              )}
              {running ? (
                <button type="button" className="muted-btn" onClick={stopRun}>
                  <Icon name="stop" size={16} />
                  {zh ? "停止分析" : "Stop analysis"}
                </button>
              ) : (
                <div className="recap-actions">
                  <button className="muted-btn" type="button" onClick={() => setConfigOpen(true)}>
                    {t("desk.editParams")}
                  </button>
                  <button className="primary" type="button" onClick={() => void runAnalysis(ticker)}>
                    {t("desk.rerun")}
                  </button>
                </div>
              )}
            </div>
          ) : (
            <form key={formKey} className="setup-form" onSubmit={onAnalyze}>
              <div className="symbol-field">
                <label htmlFor="ticker">{zh ? "标的代码" : "Ticker"}</label>
                <div className="symbol-input">
                  <Icon name="search" size={18} />
                  <TickerCombobox id="ticker" value={ticker} onChange={setTicker} />
                </div>
                <div className="quick-list">
                  {["NVDA", "TSLA", "AAPL", "SPY", "QQQ"].map((s) => (
                    <button type="button" key={s} aria-pressed={s === ticker} onClick={() => setTicker(s)}>
                      {s}
                    </button>
                  ))}
                </div>
              </div>
              {call ? (
                <div className="call-fields">
                  <label>
                    {t("desk.shares")}
                    <input
                      required
                      type="number"
                      step="1"
                      min="100"
                      max="1000000"
                      className="ui-input"
                      value={shares || ""}
                      onChange={(e) => setShares(Number(e.target.value))}
                    />
                  </label>
                  <label>
                    {zh ? "每股成本 (USD)" : "Cost / share ($)"}
                    <input
                      required
                      type="number"
                      step=".01"
                      min=".01"
                      max="1000000"
                      className="ui-input"
                      placeholder="0.00"
                      value={costBasis || ""}
                      onChange={(e) => setCostBasis(Number(e.target.value))}
                    />
                  </label>
                </div>
              ) : (
                <label>
                  {zh ? "可用资金" : "Cash available"}
                  <span className="cash-input">
                    <span>$</span>
                    <input
                      type="number"
                      aria-label={t("desk.cash")}
                      required
                      step=".01"
                      min="1000"
                      max="10000000"
                      value={cash || ""}
                      onChange={(e) => setCash(Number(e.target.value))}
                    />
                    <small>USD</small>
                  </span>
                </label>
              )}
              <div className="delta-control">
                <label htmlFor="delta-value">{t("desk.delta")}</label>
                <input
                  className="delta-value"
                  id="delta-value"
                  type="number"
                  required
                  min=".05"
                  max=".25"
                  step=".01"
                  value={delta || ""}
                  onChange={(e) => setDelta(Number(e.target.value))}
                />
                <input
                  className="range"
                  type="range"
                  min=".05"
                  max=".25"
                  step=".01"
                  value={delta}
                  style={{ backgroundSize: Math.min(100, Math.max(0, (delta - 0.05) * 500)) + "% 100%" }}
                  aria-label={zh ? "调整目标 Delta" : "Adjust target delta"}
                  onChange={(e) => setDelta(Number(e.target.value))}
                />
                <div className="range-labels">
                  <span>0.05</span>
                  <span>0.15</span>
                  <span>0.25</span>
                </div>
              </div>
              <button type="submit" className="primary">
                <Icon name="analyze" size={18} />
                {t("desk.start")}
                <Icon name="arrow" size={18} />
              </button>
            </form>
          )}
        </section>
        {!showResults ? (
          <Simulator call={call} />
        ) : (
          <div className="results">
            {running && (
              <div className="panel processing" role="status">
                <div className="loading-orbit" />
                <h2>{t("desk.running")}</h2>
                <p>{currentStep?.message ?? userPrompt}</p>
              </div>
            )}
            {error && (
              <div className="panel error-state" role="alert">
                <Icon name="info" />
                <p>{error}</p>
                <button type="button" className="muted-btn" onClick={() => setConfigOpen(true)}>
                  {t("desk.editParams")}
                </button>
              </div>
            )}
            {!running && !error && verdict && (
              <VerdictCard
                allowGroups={defaults.general === true}
                desk={verdict}
                snapshot={snapshot}
                warnings={finalStep?.warnings ?? []}
                mode={mode}
                shares={shares}
                costBasis={costBasis}
                onAddPosition={(next) => {
                  setSavedNote(null);
                  setDraft(next);
                }}
              />
            )}
            {savedNote && (
              <div className="panel saved-state" role="status">
                {savedNote} <Link to="/positions">{t("positions.viewPositions")} →</Link>
              </div>
            )}
            {steps.some((s) => s.type !== "error") && (
              <details className="run-trail" open={running || undefined}>
                <summary>
                  {zh ? "分析过程与风控依据" : "Analysis & risk checks"}
                  <Icon name="right" size={16} />
                </summary>
                {steps
                  .filter((step) => step.type !== "error")
                  .map((step) => (
                    <StepCard key={step.id} step={step} mode={mode} />
                  ))}
              </details>
            )}
          </div>
        )}
      </div>
      {!showResults && <CaseLibrary />}
      <div className="ui-safety">
        <Icon name="shield" size={16} />
        {zh
          ? "分析结果仅供参考。行情可能延迟，平台不代下单。"
          : "For research only. Quotes may be delayed. No orders are placed."}
      </div>
      <AdSlot className="mt-4" />
      {guide && (
        <Modal title={guideTitle} close={() => setGuide(false)}>
          <article className="guide">
            <h2>{guideTitle}</h2>
            <h3>{zh ? "有现金，想接股" : "Cash-secured put"}</h3>
            <p>
              {zh
                ? "选择卖出 Put，填写可用于接股的现金。被指派时，每张标准合约需按行权价买入 100 股。"
                : "Use cash available for assignment. Each standard put can require buying 100 shares at the strike."}
            </p>
            <h3>{zh ? "已持股，愿意卖出" : "Covered call"}</h3>
            <p>
              {zh
                ? "填写持股数和每股成本。每张标准备兑 Call 需要 100 股覆盖，上涨收益受行权价限制。"
                : "Enter shares and cost per share. Each standard call needs 100 shares. The strike caps upside."}
            </p>
            <h3>{zh ? "从试算到分析" : "From example to analysis"}</h3>
            <p>
              {zh
                ? "目标 Delta 用于筛选合约。试算图使用独立的假设价格，点击开始分析后才会获取数据。请核对最终合约与风险说明，实际成交后再记入持仓。"
                : "Target delta guides screening. The chart uses independent assumptions. Analyze fetches data. Review the final contract and risks, then record only actual fills."}
            </p>
          </article>
        </Modal>
      )}
      {draft ? (
        <PositionForm
          title={t("positions.addTitle")}
          initial={draft}
          confirmOpened
          onCancel={() => setDraft(null)}
          onSave={(next) => {
            addPosition(next);
            setDraft(null);
            setSavedNote(t("positions.saved"));
          }}
        />
      ) : null}
    </div>
  );
}

function StatusMark({ status }: { status: TimelineStep["status"] }) {
  if (status === "running") return <span className="pulse-dot" aria-hidden />;
  if (status === "error") return <span className="text-[var(--skip)]">×</span>;
  return <span className="text-[var(--brass)]">✓</span>;
}

function WorkingReel({ label }: { label: string }) {
  return (
    <div className="work-reel mt-3" aria-live="polite">
      <p className="work-reel-label">
        {label}
        <span className="work-ellipsis" />
      </p>
      <div className="work-reel-track" />
      <div className="work-skel">
        <span />
        <span />
        <span />
      </div>
    </div>
  );
}

type StepCardProps = { step: TimelineStep } & (
  { mode: "put" | "call"; direction?: never } | { mode: "general"; direction: GeneralDirection }
);

export function StepCard({ step, mode, direction }: StepCardProps) {
  const { t } = useI18n();
  const live = step.status === "running";
  return (
    <article className={`ticket px-4 py-4 pl-7 ${live ? "ticket-live" : ""}`}>
      <header className="mb-2 flex items-center gap-2">
        <StatusMark status={step.status} />
        <h2 className="font-[family-name:var(--font-display)] text-lg">{stepTitle(step, t)}</h2>
        {live ? (
          <span className="ml-auto font-[family-name:var(--font-mono)] text-[11px] tracking-[0.18em] text-[var(--brass)] uppercase">
            {t("desk.working")}
          </span>
        ) : null}
      </header>
      {live ? (
        <WorkingReel label={step.message} />
      ) : (
        <p className="text-sm text-[var(--mute)]">{step.message}</p>
      )}
      {!live && step.call ? <CallLine call={step.call} /> : null}
      {step.type === "regime" && !live ? <RegimeBlock market={step.market} /> : null}
      {mode === "general" && step.snapshot?.mode === "general" ? (
        <CandidateTable snapshot={step.snapshot} direction={direction} />
      ) : null}
      {step.snapshot && mode !== "general" && step.snapshot.mode !== "general" ? (
        <Buckets snapshot={step.snapshot} mode={mode} />
      ) : null}
      {!live && step.calendar ? <CalendarBlock calendar={step.calendar} /> : null}
      {step.queries?.length ? <QueryList queries={step.queries} /> : null}
      {step.hits && step.hits.length > 0 ? <Hits hits={step.hits} /> : null}
      {!live && step.events ? <Events events={step.events} /> : null}
      {!live && step.changes ? (
        <RewriteNote
          changes={
            mode === "general"
              ? step.changes.filter((c) => c.field === "action" || c.field === "candidate_id")
              : step.changes
          }
        />
      ) : null}
      {step.warnings?.length ? (
        <ul className="mt-2 list-disc pl-4 text-xs text-[var(--skip)]">
          {step.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      ) : null}
    </article>
  );
}

function stepTitle(
  step: TimelineStep,
  t: (key: MsgKey, vars?: Record<string, string | number>) => string,
): string {
  if (step.type === "screen") return t("desk.stepScreen", { ticker: step.ticker ?? "" }).trim();
  if (step.type === "calendar") return t("desk.stepCalendar", { ticker: step.ticker ?? "" }).trim();
  if (step.type === "regime") return t("desk.stepRegime");
  if (step.type === "scout") return t("desk.stepScout");
  if (step.type === "desk") return t("desk.stepDesk");
  if (step.type === "error") return t("desk.stepError");
  return step.type;
}

/** Screener notes already shown by the tape-delay box; old markers still match cached runs. */
const QUOTE_NOTE_MARKERS = [
  "最新成交价，不是实时报价",
  "Last trade, not a live quote",
  "期权链上的 IV",
  "Chain IV",
  "过期成交价",
  "Last print",
  "链上 IV",
];

function Buckets({ snapshot, mode }: { snapshot: TickerSnapshot; mode: "put" | "call" }) {
  const { t } = useI18n();
  const buckets = Object.values(snapshot.buckets);
  const call = mode === "call";
  const lastPrint = buckets.some((bucket) => bucket.csp.quote_source === "last");
  const ivNote = buckets.some(
    (bucket) => bucket.csp.iv_source === "implied" || bucket.csp.iv_source === "floored",
  );
  const otherNotes = (snapshot.notes ?? []).filter(
    (note) => !QUOTE_NOTE_MARKERS.some((marker) => note.includes(marker)),
  );
  return (
    <div className="mt-3 overflow-x-auto">
      <p className="font-[family-name:var(--font-mono)] text-xs text-[var(--brass)]">
        {t("desk.spotBuckets", { ticker: snapshot.ticker, spot: snapshot.spot.toFixed(2) })}
      </p>
      {lastPrint ? (
        <div className="tape-delay">
          <p className="tape-delay-kicker">{t("desk.lastPrintKicker")}</p>
          <p>{t("desk.lastPrintBody")}</p>
          {ivNote ? <p>{t("desk.ivNote")}</p> : null}
        </div>
      ) : null}
      {otherNotes.length ? (
        <ul className="mt-1 text-[11px] text-[var(--mute)]">
          {otherNotes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      ) : null}
      <QualityPanel snapshot={snapshot} mode={mode} />
      {buckets.length === 0 ? (
        <p className="mt-2 text-sm text-[var(--mute)]">{call ? t("desk.noCalls") : t("desk.noPuts")}</p>
      ) : (
        <table className="bucket-table mt-2 w-full min-w-[26rem] text-left text-xs">
          <thead className="text-[var(--mute)]">
            <tr>
              <th className="py-1 font-medium">{t("desk.colBucket")}</th>
              <th className="py-1 font-medium">{t("desk.colContract")}</th>
              <th className="py-1 font-medium">Δ</th>
              <th className="py-1 font-medium">{t("desk.colPremium")}</th>
              <th className="py-1 font-medium">{t("desk.colScore")}</th>
              <th className="py-1 font-medium">{call ? "CC" : "CSP"}</th>
            </tr>
          </thead>
          <tbody className="font-[family-name:var(--font-mono)]">
            {buckets.map((bucket) => (
              <BucketRow key={bucket.bucket} bucket={bucket} call={call} />
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function BucketRow({ bucket, call }: { bucket: BucketCandidate; call: boolean }) {
  const { t } = useI18n();
  const spread =
    bucket.spread && bucket.spread.contracts > 0
      ? t("desk.spread", {
          strike: bucket.spread.long.strike,
          n: bucket.spread.contracts,
          loss: money(bucket.spread.max_loss_per_contract),
        })
      : t("desk.noSpread");
  const last = bucket.csp.quote_source === "last";
  const ivMark =
    bucket.csp.iv_source === "implied"
      ? t("desk.ivImplied")
      : bucket.csp.iv_source === "floored"
        ? t("desk.ivFloored")
        : null;
  const breach = bucket.score?.hist_breach_rate ?? null;
  const breachHigh = breach != null && bucket.csp.delta > 0 && breach >= bucket.csp.delta * 1.5;
  return (
    <tr className="border-t border-[var(--hairline)]">
      <td className="py-2">{bucket.bucket}</td>
      <td className="contract-id py-2">{bucket.csp.contract_id}</td>
      <td className="py-2">
        {bucket.csp.delta.toFixed(3)}
        {ivMark ? <span className="quote-mark">{ivMark}</span> : null}
      </td>
      <td className="py-2">
        ${money(bucket.premium_per_contract)}
        {last ? <span className="quote-mark">{t("desk.lastMark")}</span> : null}
      </td>
      <td className="py-2">
        {bucket.score ? t("desk.scoreHint", { total: bucket.score.total }) : "—"}
        {bucket.score?.inside_expected_move ? (
          <div className="text-[10px] text-[var(--skip)]">{t("desk.emInsideBand")}</div>
        ) : null}
        {breach != null ? (
          <div
            className={`text-[10px] ${breachHigh ? "text-[var(--skip)]" : "text-[var(--mute)]"}`}
            title={t("desk.histBreachTitle", {
              n: bucket.score?.hist_breach_samples ?? 0,
              h: bucket.score?.hist_horizon_days ?? "?",
            })}
          >
            {t("desk.histBreach", { rate: `${Math.round(breach * 100)}%` })}
          </div>
        ) : null}
        {bucket.score?.beyond_recent_range ? (
          <div className="text-[10px] text-[var(--mute)]">{t("desk.beyondRange")}</div>
        ) : null}
      </td>
      <td className="py-2">
        {call ? (
          <>
            {t("desk.contracts", { n: bucket.csp_contracts })}
            <div className="text-[10px] text-[var(--mute)]">
              {t("desk.assignAtStrike", { cash: money(bucket.assignment_cash) })}
            </div>
          </>
        ) : (
          <>
            {t("desk.contracts", { n: bucket.csp_contracts })} · ${money(bucket.assignment_cash)}
            <div className="text-[10px] text-[var(--mute)]">{spread}</div>
          </>
        )}
      </td>
    </tr>
  );
}

function CalendarBlock({ calendar }: { calendar: CalendarGate }) {
  const { t } = useI18n();
  return (
    <div className="mt-3 text-sm">
      <p>{t("desk.holding", { start: calendar.holding_start, end: calendar.holding_end })}</p>
      {calendar.hard_skip ? (
        <p className="mt-1 text-[var(--skip)]">{calendar.hard_reasons.join("; ") || t("desk.hardSkip")}</p>
      ) : calendar.soft_macros.length ? (
        <p className="mt-1 text-[var(--brass)]">
          {t("desk.softMacro")}{" "}
          {calendar.soft_macros.map((item) => `${item.kind} ${item.event_date}`).join(" · ")}
        </p>
      ) : (
        <p className="mt-1 text-[var(--mute)]">{t("desk.noCalendar")}</p>
      )}
    </div>
  );
}

function QueryList({ queries }: { queries: string[] }) {
  const { t } = useI18n();
  return (
    <div className="mt-3">
      <p className="font-[family-name:var(--font-mono)] text-[11px] tracking-[0.16em] text-[var(--mute)] uppercase">
        {t("desk.queries")}
      </p>
      <ul className="mt-1 space-y-1">
        {queries.map((query) => (
          <li key={query} className="font-[family-name:var(--font-mono)] text-xs text-[var(--brass)]">
            {query}
          </li>
        ))}
      </ul>
    </div>
  );
}

function tokenText(
  call: ModelCall,
  t: (key: MsgKey, vars?: Record<string, string | number>) => string,
): string {
  if (call.input_tokens == null && call.output_tokens == null) return "";
  const n =
    call.input_tokens != null && call.output_tokens != null
      ? `${call.input_tokens}+${call.output_tokens}`
      : String(call.input_tokens ?? call.output_tokens);
  return call.token_source === "estimate" ? t("desk.callEstimate", { n }) : t("desk.callUsage", { n });
}

function CallLine({ call }: { call: ModelCall }) {
  const { t } = useI18n();
  const tokens = call.method === "heuristic" || call.method === "cached" ? "" : tokenText(call, t);
  const line =
    call.method === "heuristic"
      ? t("desk.callHeuristic")
      : call.method === "cached"
        ? t("desk.callCached")
        : tokens
          ? t("desk.callMeta", { method: call.method, ms: call.elapsed_ms, tokens })
          : t("desk.callMetaBare", { method: call.method, ms: call.elapsed_ms });
  return (
    <div className="mt-2">
      <p className="font-[family-name:var(--font-mono)] text-xs text-[var(--brass)]">{line}</p>
      {call.error ? (
        <p
          className={`mt-1 line-clamp-2 text-xs ${
            call.method === "failed" ? "text-[var(--skip)]" : "text-[var(--mute)]"
          }`}
        >
          {call.method === "failed" ? call.error : t("desk.callEarlier", { detail: call.error })}
        </p>
      ) : null}
    </div>
  );
}

const CHANGE_FIELD: Record<DecisionChange["field"], MsgKey> = {
  candidate_id: "desk.changeCandidate",
  action: "replay.fieldAction",
  structure: "replay.fieldStructure",
  delta_bucket: "replay.fieldBucket",
  contract_id: "replay.fieldContract",
};

function RewriteNote({ changes }: { changes: DecisionChange[] }) {
  const { t } = useI18n();
  const changed = changes.filter((row) => row.changed);
  const several = new Set(changed.map((row) => row.ticker)).size > 1;
  if (changed.length === 0) {
    return (
      <p className="mt-3 font-[family-name:var(--font-mono)] text-xs text-[var(--mute)]">
        {t("desk.rewriteNone")}
      </p>
    );
  }
  return (
    <div className="mt-3">
      <p className="font-[family-name:var(--font-mono)] text-[11px] tracking-[0.16em] text-[var(--brass)] uppercase">
        {t("desk.rewriteKicker")}
      </p>
      <ul className="mt-2 space-y-2">
        {changed.map((row) => (
          <li key={`${row.ticker}-${row.field}`} className="font-[family-name:var(--font-mono)] text-sm">
            <span className="text-[var(--mute)]">
              {several ? `${row.ticker} ` : ""}
              {t(CHANGE_FIELD[row.field])}
            </span>
            <span className="mt-1 block break-all">
              <span className="text-[var(--skip)] line-through">{row.before || t("replay.empty")}</span>
              <span className="mx-2 text-[var(--mute)]">→</span>
              <span className="text-[var(--chalk)]">{row.after || t("replay.empty")}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Hits({ hits }: { hits: SearchHit[] }) {
  const latest = hits.slice(-6);
  return (
    <ul className="mt-3 space-y-2 text-sm">
      {latest.map((hit) => (
        <li key={`${hit.url}-${hit.title}`}>
          <a
            href={hit.url}
            target="_blank"
            rel="noreferrer"
            className="text-[var(--chalk)] underline-offset-2 hover:underline"
          >
            {hit.title || hit.url}
          </a>
          <p className="line-clamp-2 text-xs text-[var(--mute)]">{hit.snippet}</p>
        </li>
      ))}
    </ul>
  );
}

function Events({ events }: { events: ScoutedEvent[] }) {
  const { t } = useI18n();
  if (events.length === 0) {
    return <p className="mt-3 text-sm text-[var(--mute)]">{t("desk.noEvents")}</p>;
  }
  return (
    <ul className="mt-3 space-y-2">
      {events.map((event) => (
        <li key={`${event.title}-${event.expected_time}`} className="text-sm">
          <span className="font-[family-name:var(--font-mono)] text-xs text-[var(--brass)]">
            {event.action} / {event.mechanism}
          </span>
          <p>{event.title}</p>
          <p className="text-xs text-[var(--mute)]">{event.expected_time || t("desk.undated")}</p>
        </li>
      ))}
    </ul>
  );
}

function structureLabel(structure: string | null, t: (key: MsgKey) => string): string {
  if (structure === "BULL_PUT_SPREAD") return t("desk.structSpread");
  if (structure === "COVERED_CALL") return t("desk.structCC");
  if (structure === "CSP") return t("desk.structCSP");
  return structure ?? "";
}

function VerdictCard({
  allowGroups,
  desk,
  snapshot,
  warnings,
  mode,
  shares,
  costBasis,
  onAddPosition,
}: {
  allowGroups: boolean;
  desk: DeskOutput;
  snapshot?: TickerSnapshot;
  warnings: string[];
  mode: "put" | "call";
  shares: number;
  costBasis: number;
  onAddPosition: (draft: PositionDraft) => void;
}) {
  const { t, lang } = useI18n();
  const fetched = snapshot?.fetched_at ? new Date(snapshot.fetched_at) : null;
  const stamp =
    fetched && Number.isFinite(fetched.getTime())
      ? fetched.toLocaleString(dateLocale(lang), {
          timeZone: "America/New_York",
          year: "numeric",
          month: "short",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
          hour12: false,
        })
      : null;
  const lastPrint = Object.values(snapshot?.buckets ?? {}).some(
    (bucket) => bucket.csp.quote_source === "last",
  );
  const notices = [...new Set([...(lastPrint ? [t("desk.lastPrintBody")] : []), ...warnings])];
  const disclaimer = mode === "call" ? t("desk.callDisclaimer") : t("desk.putDisclaimer");
  return (
    <section className="ticket verdict">
      <div className="verdict-head">
        <h2>
          <Icon name="shield" />
          {t("desk.verdict")}
        </h2>
        {stamp && (
          <time dateTime={snapshot?.fetched_at}>
            {lang === "zh" ? "数据获取于" : "Fetched"} {stamp} ET
          </time>
        )}
      </div>
      {notices.length > 0 && (
        <ul className="verdict-notices">
          {notices.map((note) => (
            <li key={note}>
              <Icon name="info" size={16} />
              {note}
            </li>
          ))}
        </ul>
      )}
      <div className="mt-4 flex flex-col gap-5">
        {desk.decisions.map((decision) => (
          <DecisionBlock
            key={decision.ticker}
            decision={decision}
            spreadDraft={allowGroups ? wheelSpreadDraft(decision, snapshot) : null}
            shares={shares}
            costBasis={costBasis}
            onAddPosition={onAddPosition}
          />
        ))}
      </div>
      {desk.portfolio_note && !notices.includes(desk.portfolio_note) ? (
        <p className="mt-4 border-t border-[var(--hairline)] pt-3 text-sm text-[var(--mute)]">
          {desk.portfolio_note}
        </p>
      ) : null}
      <p className="mt-3 text-xs text-[var(--mute)]">{disclaimer}</p>
    </section>
  );
}

function DecisionBlock({
  spreadDraft,
  decision,
  shares,
  costBasis,
  onAddPosition,
}: {
  spreadDraft: GroupDraft | null;
  decision: TickerDecision;
  shares: number;
  costBasis: number;
  onAddPosition: (draft: PositionDraft) => void;
}) {
  const { t } = useI18n();
  const draft = decision.action === "OPEN" ? draftFromOpenDecision({ decision, shares, costBasis }) : null;
  return (
    <div>
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="font-[family-name:var(--font-mono)] text-sm text-[var(--mute)]">
            <strong className="book-symbol">{decision.ticker}</strong>
            {decision.structure ? ` · ${structureLabel(decision.structure, t)}` : ""}
            {decision.delta_bucket ? ` · ${decision.delta_bucket}` : ""}
          </p>
          {decision.contract_id ? (
            <p className="mt-1 break-all font-[family-name:var(--font-mono)] text-sm">
              {decision.contract_id}
            </p>
          ) : null}
          <p className="mt-2 text-sm leading-relaxed text-[var(--chalk)]">{decision.why}</p>
          {decision.premium_tradeoff && decision.premium_tradeoff.toLowerCase() !== "n/a" ? (
            <p className="mt-1 text-xs text-[var(--mute)]">{decision.premium_tradeoff}</p>
          ) : null}
        </div>
        <span className={`stamp shrink-0 ${decision.action === "OPEN" ? "stamp-open" : "stamp-skip"}`}>
          {decision.action}
        </span>
      </div>
      {decision.action === "OPEN" && decision.payoff ? (
        <PayoffChart ticker={decision.ticker} payoff={decision.payoff} />
      ) : null}
      {spreadDraft ? (
        <GroupRecordButton initial={spreadDraft} />
      ) : decision.action === "OPEN" && decision.structure === "BULL_PUT_SPREAD" ? (
        <p className="mt-3 text-xs text-[var(--mute)]">{t("desk.structureUnsupported")}</p>
      ) : null}
      {draft ? (
        <button type="button" className="muted-btn mt-3" onClick={() => onAddPosition(draft)}>
          {t("desk.addToPositions")}
        </button>
      ) : null}
    </div>
  );
}
