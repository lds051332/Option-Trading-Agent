import { realizedOptionPnl } from "./calculations";
import { isGroup, wheelIssue } from "./groups";
import { parseBook, payload, replacePositions } from "./repository";
import type { BookItem } from "./types";

export const buildExportPayload = payload;
export function parseImportPayload(value: unknown) {
  const items = parseBook(value);
  // Validate imported Wheel history separately from lazy local migration.
  // Both schemas decode one row at a time, preserving the source order.
  const rows = (value as { positions: Record<string, unknown>[] }).positions;
  items.forEach((item, index) => {
    if (isGroup(item)) return;
    const row = rows[index];
    const invalid = () => {
      throw new Error("invalid_position");
    };
    if (item.status === "OPEN") {
      if (
        wheelIssue(item) ||
        ["closePrice", "closeFees", "realizedPnl", "closedAt"].some((k) => row[k] != null)
      )
        invalid();
      return;
    }
    for (const key of ["closePrice", "closeFees", "realizedPnl"] as const) {
      if (row[key] != null && !Number.isFinite(row[key])) invalid();
    }
    if (
      row.closedAt != null &&
      (!item.closedAt ||
        !Number.isFinite(Date.parse(item.closedAt)) ||
        item.closedAt.slice(0, 10) < item.openedAt.slice(0, 10))
    )
      invalid();
    const fees = item.closeFees ?? 0;
    if (fees < 0) invalid();
    if (item.closePrice === undefined) return; // Older records may retain only the realized total.
    if (item.closePrice < 0) invalid();
    const expected = realizedOptionPnl(item.entryPremium, item.closePrice, item.contracts, fees);
    const legacy =
      Math.round(((item.entryPremium - item.closePrice) * item.contracts * 100 - fees) * 100) / 100;
    if (
      !Number.isFinite(expected) ||
      (item.realizedPnl !== undefined &&
        item.realizedPnl !== expected &&
        !(item.realizedPnl === legacy && Math.abs(expected - legacy) <= 0.01000001))
    )
      invalid();
    item.realizedPnl = expected;
  });
  return items;
}

export function mergePositions(existing: BookItem[], incoming: BookItem[]): BookItem[] {
  const byId = new Map(existing.map((item) => [item.id, item]));
  for (const item of parseImportPayload(payload(incoming))) byId.set(item.id, item);
  return [...byId.values()];
}

export function applyImport(existing: BookItem[], incoming: BookItem[], mode: "replace" | "merge") {
  return replacePositions(
    mode === "replace" ? parseImportPayload(payload(incoming)) : mergePositions(existing, incoming),
  );
}

export function exportFileName(when = new Date()): string {
  const stamp = when.toISOString().slice(0, 10);
  return `option-desk-positions-${stamp}.json`;
}

export function downloadPositionsJson(positions: BookItem[]): void {
  const payload = buildExportPayload(positions);
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = exportFileName();
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
