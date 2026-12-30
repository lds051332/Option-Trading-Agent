import { applyEvent } from "./Desk";
import type { DeskRun, StreamEvent, TimelineStep } from "./types";

/** Reconcile the server's final payload without using Wheel proposal/decision/leg renderers. */
export function finishGeneralRun(steps: TimelineStep[], run: DeskRun, message: string): TimelineStep[] {
  if (run.mode !== "general" || !Array.isArray(run.snapshots) || !Array.isArray(run.desk?.decisions))
    return steps;
  let next = steps.filter((s) => !s.snapshot || run.snapshots.some((r) => r.ticker === s.snapshot?.ticker));
  for (const snapshot of run.snapshots) {
    if (snapshot.mode !== "general") continue;
    const prev = next.find((s) => s.id === `screen:${snapshot.ticker}`);
    next = applyEvent(next, {
      type: "screen_done",
      ticker: snapshot.ticker,
      message: prev?.message ?? "",
      data: { snapshot },
    });
  }
  // Terminal evidence supersedes progress events, including for cached decisions.
  if (run.events.length || next.some((s) => s.id === "scout")) {
    const scout = next.find((s) => s.id === "scout");
    next = applyEvent(next, {
      type: "scout_done",
      ticker: null,
      message: scout?.message ?? "",
      data: { events: run.events, call: scout?.call, warnings: scout?.warnings ?? [] },
    });
  }
  const prev = next.find((s) => s.id === "desk");
  const event: StreamEvent = {
    type: "desk_done",
    ticker: null,
    message: prev?.message ?? message,
    data: { desk: run.desk, call: prev?.call, changes: prev?.changes },
  };
  return applyEvent(next, event).map((s) => (s.id === "desk" ? { ...s, warnings: run.warnings } : s));
}
