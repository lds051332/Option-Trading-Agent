import { isGeneralDirection, validGeneralBudget, validGeneralTickers, validTargetPrice } from "./generalInput";
import type { DeskMode, GeneralDirection, TimelineStep } from "./types";

type WheelCachedRun = {
  v: 2;
  language: string;
  mode: "put" | "call";
  ticker: string;
  delta: number;
  cash: number;
  shares: number;
  costBasis: number;
  userPrompt: string | null;
  steps: TimelineStep[];
  error: string | null;
  savedAt: string;
};

export type GeneralCachedRun = Omit<WheelCachedRun, "mode" | "ticker" | "delta" | "shares" | "costBasis"> & {
  mode: "general";
  tickers: string[];
  direction: GeneralDirection;
  riskBudget: number;
  requireEarnings?: boolean;
  targetPrice?: number;
};

export type CachedRun = WheelCachedRun | GeneralCachedRun;

const VERSION = 2 as const;

function storageKey(mode: DeskMode, language: string): string {
  return `option-desk:last-run:v${VERSION}:${mode}:${language}`;
}

function isStep(value: unknown): value is TimelineStep {
  if (!value || typeof value !== "object") return false;
  const step = value as TimelineStep;
  return (
    typeof step.id === "string" &&
    typeof step.type === "string" &&
    (step.status === "running" || step.status === "done" || step.status === "error") &&
    typeof step.message === "string"
  );
}

function parseWheel(raw: string): WheelCachedRun | null {
  try {
    const data = JSON.parse(raw) as Partial<WheelCachedRun>;
    if (data.v !== VERSION) return null;
    if (data.mode !== "put" && data.mode !== "call") return null;
    if (typeof data.language !== "string") return null;
    if (typeof data.ticker !== "string" || typeof data.delta !== "number") return null;
    if (typeof data.cash !== "number" || typeof data.shares !== "number") return null;
    if (typeof data.costBasis !== "number" || typeof data.savedAt !== "string") return null;
    if (!Array.isArray(data.steps) || !data.steps.every(isStep)) return null;
    const steps = data.steps.filter((step) => step.status !== "running");
    if (steps.length === 0) return null;
    return {
      v: VERSION,
      language: data.language,
      mode: data.mode,
      ticker: data.ticker,
      delta: data.delta,
      cash: data.cash,
      shares: data.shares,
      costBasis: data.costBasis,
      userPrompt: typeof data.userPrompt === "string" ? data.userPrompt : null,
      steps,
      error: typeof data.error === "string" ? data.error : null,
      savedAt: data.savedAt,
    };
  } catch {
    return null;
  }
}

export function loadCachedRun(mode: "put" | "call", language: string): WheelCachedRun | null {
  try {
    const raw = window.localStorage.getItem(storageKey(mode, language));
    if (!raw) return null;
    const run = parseWheel(raw);
    return run?.mode === mode && run.language === language ? run : null;
  } catch {
    return null;
  }
}

export function saveCachedRun(run: Omit<WheelCachedRun, "v" | "savedAt">): WheelCachedRun | null {
  const payload: WheelCachedRun = {
    ...run,
    v: VERSION,
    steps: run.steps.filter((step) => step.status !== "running"),
    savedAt: new Date().toISOString(),
  };
  if (payload.steps.length === 0) return null;
  try {
    window.localStorage.setItem(storageKey(run.mode, run.language), JSON.stringify(payload));
    return payload;
  } catch {
    return null;
  }
}

// A general run has no Wheel delta, lots or basis. Never synthesize these to fit a shared cache.
export function loadGeneralCachedRun(language: string): GeneralCachedRun | null {
  try {
    const key = storageKey("general", language);
    const raw = window.localStorage.getItem(key);
    if (!raw) return null;
    const run = JSON.parse(raw) as GeneralCachedRun;
    if (run.v !== VERSION || run.mode !== "general" || run.language !== language ||
        !validGeneralTickers(run.tickers) || !isGeneralDirection(run.direction) ||
        !validGeneralBudget(run.cash, run.riskBudget) || typeof run.savedAt !== "string" ||
        !Array.isArray(run.steps) || !run.steps.every(isStep)) return null;
    run.steps = run.steps.filter((s) => s.status !== "running");
    const decisions = run.steps.find(s => s.id === "desk" && s.status === "done")?.desk?.decisions;
    if (!Array.isArray(decisions) || decisions.length !== run.tickers.length ||
        run.tickers.some(sym => !decisions.some(d => d.ticker === sym && typeof d.why === "string" &&
          (d.action === "SKIP" || (d.action === "OPEN" && d.candidate_id &&
            run.steps.some(s => s.snapshot?.ticker === sym &&
              s.snapshot.candidates?.some(c => c.candidate_id === d.candidate_id && c.legs?.length)))))) ||
        (run.requireEarnings !== undefined && typeof run.requireEarnings !== "boolean") ||
        (run.requireEarnings && run.direction !== "volatile") ||
        (run.targetPrice !== undefined && (run.tickers.length !== 1 ||
          !["bullish", "bearish"].includes(run.direction) || !validTargetPrice(run.targetPrice)))) {
      // The cached prompt/results can also describe that target; don't restore a misleading partial run.
      window.localStorage.removeItem(key);
      return null;
    }
    return run;
  } catch {
    return null;
  }
}

export function saveGeneralCachedRun(run: Omit<GeneralCachedRun, "v" | "savedAt">): GeneralCachedRun | null {
  const payload: GeneralCachedRun = { ...run, v: VERSION, savedAt: new Date().toISOString(),
    steps: run.steps.filter((s) => s.status !== "running") };
  if (run.tickers.length !== 1) delete payload.targetPrice;
  if (!payload.steps.length) return null;
  try {
    window.localStorage.setItem(storageKey("general", run.language), JSON.stringify(payload));
    return payload;
  } catch {
    return null;
  }
}

export function clearGeneralCache(language: string): void {
  try { window.localStorage.removeItem(storageKey("general", language)); } catch { /* Storage is optional. */ }
}

export function formatCachedAt(iso: string, locale: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(locale, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
