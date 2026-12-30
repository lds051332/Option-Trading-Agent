import { validWheelOpen, type WheelInputs } from "./wheelRisk";
import { eligibleOpen } from "./generalRisk";
import { selectedCandidate } from "./generalDisplay";
import {
  isGeneralDirection,
  validGeneralBudget,
  validGeneralTickers,
  validTargetPrice,
  strategyChoices,
  validHoldings,
} from "./generalInput";
import type {
  GeneralKind,
  ScoutedEvent,
  DeskMode,
  DeskRun,
  DeskOutput,
  GeneralDirection,
  Holdings,
  TickerDecision,
  TickerSnapshot,
  TimelineStep,
} from "./types";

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
  requestedKind?: GeneralKind;
  holdings?: Holdings;
  riskBudget: number;
  requireEarnings?: boolean;
  targetPrice?: number;
};

export type CachedRun = WheelCachedRun | GeneralCachedRun;
function matchesDecision(
  desk: DeskOutput | undefined,
  input: WheelInputs,
  snapshots: TickerSnapshot[],
  events: ScoutedEvent[],
) {
  if (!Array.isArray(desk?.decisions) || desk.decisions.length !== 1) return false;
  const d = desk.decisions[0];
  if (d?.ticker !== input.ticker) return false;
  if (d.action !== "OPEN") return d.action === "SKIP" && !d.payoff && !d.term_curves;
  return snapshots?.length === 1 && validWheelOpen(d, input, snapshots[0], events);
}

export function matchesRun(run: DeskRun | undefined, input: WheelInputs): run is DeskRun {
  if (run?.mode !== input.mode || run.language !== input.language) return false;
  if (
    input.mode === "put"
      ? run.cash !== input.cash
      : run.shares !== input.shares || run.cost_basis !== input.costBasis
  )
    return false;
  return (
    Array.isArray(run.snapshots) &&
    run.snapshots.every((s) => s?.as_of === run.as_of && s?.ticker === input.ticker) &&
    matchesDecision(run.desk, input, run.snapshots, run.events)
  );
}

// Progress messages may be partial. Publish the authoritative snapshot and events with the verdict.
export function finalWheelSteps(steps: TimelineStep[], run: DeskRun): TimelineStep[] {
  const snap = run.snapshots[0];
  const result: TimelineStep[] = [];
  for (const step of steps) {
    switch (step.type) {
      case "screen":
        if (snap && step.id === "screen:" + snap.ticker)
          result.push({ ...step, status: "done", snapshot: snap });
        break;
      case "calendar":
        if (snap && step.id === "calendar:" + snap.ticker)
          result.push({ ...step, status: "done", calendar: snap.calendar });
        break;
      case "scout":
        result.push({ ...step, status: "done", events: run.events });
        break;
      case "desk":
        result.push({ ...step, desk: run.desk, warnings: run.warnings });
        break;
      case "regime":
        result.push({ ...step, market: run.market ?? undefined });
        break;
      default:
        result.push(step);
    }
  }
  const at = result.findIndex((s) => s.id === "desk");
  if (at < 0) return [];
  if (run.events?.length && !result.some((s) => s.type === "scout"))
    result.splice(at, 0, { id: "scout", type: "scout", status: "done", message: "", events: run.events });
  if (snap && !result.some((s) => s.type === "screen"))
    result.splice(at, 0, {
      id: "screen:" + snap.ticker,
      type: "screen",
      ticker: snap.ticker,
      status: "done",
      message: "",
      snapshot: snap,
    });
  return result;
}

function validWheelCache(input: WheelCachedRun) {
  const desks = input.steps.filter((s) => s.id === "desk" && s.status === "done");
  const snaps = input.steps.flatMap((s) => (s.snapshot ? [s.snapshot] : []));
  const events = input.steps.flatMap((s) => s.events ?? []);
  return desks.length === 1 && matchesDecision(desks[0].desk, input, snaps, events);
}

const VERSION = 2 as const;

function storageKey(mode: DeskMode, language: string): string {
  // Older general results predate the news veto and bid/ask budget check.
  const scope = mode === "general" ? "general:book" : mode;
  return `option-desk:last-run:v${VERSION}:${scope}:${language}`;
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
    const cached = parseWheel(raw);
    if (!cached || cached.mode !== mode || cached.language !== language || cached.error) return null;
    return validWheelCache(cached) ? cached : null;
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
  if (payload.error || !validWheelCache(payload)) return null;
  try {
    window.localStorage.setItem(storageKey(run.mode, run.language), JSON.stringify(payload));
    return payload;
  } catch {
    return null;
  }
}

type GeneralRequest = Omit<GeneralCachedRun, "steps" | "error" | "userPrompt" | "savedAt" | "v" | "mode">;

function verifiedDecisions(
  run: GeneralRequest,
  decisions: TickerDecision[],
  snapshots: TickerSnapshot[],
  events: ScoutedEvent[],
): boolean {
  if (!Array.isArray(events)) return false;
  if (!Array.isArray(decisions) || decisions.length !== run.tickers.length) return false;
  if (new Set(snapshots.map((s) => s.ticker)).size !== snapshots.length) return false;
  for (const s of snapshots) {
    if (
      s.mode !== "general" ||
      !run.tickers.includes(s.ticker) ||
      !Number.isFinite(s.spot) ||
      !s.calendar ||
      !Array.isArray(s.notes) ||
      !Array.isArray(s.candidates)
    )
      return false;
    for (const c of s.candidates) {
      if (
        !Array.isArray(c.legs) ||
        !c.legs.length ||
        !Array.isArray(c.breakevens) ||
        ![c.net_premium, c.capital_required, ...c.breakevens].every(Number.isFinite) ||
        c.legs.some(
          (l) => !l.quote || ![l.quote.strike, l.quote.bid, l.quote.ask, l.quote.mid].every(Number.isFinite),
        )
      )
        return false;
    }
  }
  let cashCents = 0;
  for (const ticker of run.tickers) {
    const d = decisions.find((d) => d.ticker === ticker);
    if (!d || typeof d.why !== "string") return false;
    if (d.action === "SKIP") continue;
    const snapshot = snapshots.find((s) => s.ticker === ticker);
    const c = selectedCandidate(d, snapshot);
    // Multiply integer cents before scaling back to avoid rounding a three-way split down.
    if (
      !snapshot ||
      !c ||
      !eligibleOpen(snapshot, c, events, run.requireEarnings) ||
      !strategyChoices(run.direction).some((kind) => kind === c.kind) ||
      (Math.round((c.risk_required ?? c.max_loss!) * 100) * run.tickers.length) / 100 > run.riskBudget ||
      (run.requestedKind && c.kind !== run.requestedKind) ||
      (!!c.term_iv_ratio && !run.requestedKind) ||
      (c.kind === "DIAGONAL" && c.legs[0].right !== (run.direction === "bullish" ? "C" : "P")) ||
      (run.direction === "hedge") !== !!c.hedge ||
      (c.hedge &&
        (run.holdings?.[ticker]?.shares !== c.shares_required ||
          run.holdings?.[ticker]?.cost_basis !== c.hedge.cost_basis))
    )
      return false;
    cashCents += Math.round(c.capital_required * 100);
    if (cashCents / 100 > run.cash) return false;
  }
  return true;
}

// Check the terminal payload in isolation. Earlier progress events must never supply
// an omitted contract or a different request's budget for a recordable position.
export function matchesGeneralResult(input: GeneralRequest, run: DeskRun): boolean {
  try {
    const v = run.view;
    if (
      !v ||
      run.mode !== "general" ||
      run.language !== input.language ||
      run.cash !== input.cash ||
      v.cash !== input.cash ||
      v.risk_budget !== input.riskBudget ||
      v.direction !== input.direction ||
      (v.requested_kind ?? undefined) !== input.requestedKind ||
      (v.require_earnings ?? false) !== (input.requireEarnings ?? false) ||
      (v.target_price ?? undefined) !== input.targetPrice ||
      Object.keys(v.holdings ?? {}).length !== Object.keys(input.holdings ?? {}).length ||
      input.tickers.some(
        (t) =>
          v.holdings?.[t]?.shares !== input.holdings?.[t]?.shares ||
          v.holdings?.[t]?.cost_basis !== input.holdings?.[t]?.cost_basis,
      ) ||
      !Array.isArray(run.snapshots) ||
      run.snapshots.some((s) => s.as_of !== run.as_of)
    )
      return false;
    return verifiedDecisions(input, run.desk.decisions, run.snapshots, run.events);
  } catch {
    return false;
  }
}

// A general run has no Wheel delta, lots or basis. Never synthesize these to fit a shared cache.
function parseGeneral(raw: string, language: string): GeneralCachedRun | null {
  try {
    const run = JSON.parse(raw) as GeneralCachedRun;
    if (
      run.v !== VERSION ||
      run.mode !== "general" ||
      run.language !== language ||
      !validGeneralTickers(run.tickers) ||
      !isGeneralDirection(run.direction) ||
      (run.direction === "hedge" ? !validHoldings(run.tickers, run.holdings) : run.holdings !== undefined) ||
      (run.requestedKind !== undefined && !strategyChoices(run.direction).includes(run.requestedKind)) ||
      !validGeneralBudget(run.cash, run.riskBudget) ||
      typeof run.savedAt !== "string" ||
      (run.userPrompt != null && typeof run.userPrompt !== "string") ||
      run.error != null ||
      !Array.isArray(run.steps) ||
      !run.steps.every(isStep) ||
      (run.requireEarnings !== undefined && typeof run.requireEarnings !== "boolean") ||
      (run.requireEarnings && run.direction !== "volatile") ||
      (run.targetPrice !== undefined &&
        (run.tickers.length !== 1 ||
          !["bullish", "bearish"].includes(run.direction) ||
          !validTargetPrice(run.targetPrice)))
    )
      return null;
    run.steps = run.steps.filter((s) => s.status !== "running");
    const decisions = run.steps.find((s) => s.id === "desk" && s.status === "done")?.desk?.decisions;
    const snapshots = run.steps.flatMap((s) => (s.snapshot ? [s.snapshot] : []));
    const events = run.steps.flatMap((s) => s.events ?? []);
    if (!decisions || !verifiedDecisions(run, decisions, snapshots, events)) return null;
    return run;
  } catch {
    return null;
  }
}

export function loadGeneralCachedRun(language: string): GeneralCachedRun | null {
  try {
    const raw = window.localStorage.getItem(storageKey("general", language));
    if (raw === null) return null;
    const run = parseGeneral(raw, language);
    // A stale prompt and its verdict belong together. Evict only this language's General run.
    if (!run) clearGeneralCache(language);
    return run;
  } catch {
    return null;
  }
}

export function saveGeneralCachedRun(run: Omit<GeneralCachedRun, "v" | "savedAt">): GeneralCachedRun | null {
  const payload: GeneralCachedRun = {
    ...run,
    v: VERSION,
    savedAt: new Date().toISOString(),
    steps: run.steps.filter((s) => s.status !== "running"),
  };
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
  try {
    window.localStorage.removeItem(storageKey("general", language));
  } catch {
    /* Storage is optional. */
  }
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

export function clearCachedRun(mode: "put" | "call", language: string) {
  try {
    window.localStorage.removeItem(storageKey(mode, language));
  } catch {
    // Browser storage may be disabled.
  }
}
