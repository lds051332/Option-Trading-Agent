import { parseBook, payload, replacePositions } from "./repository";
import type { BookItem } from "./types";

export const buildExportPayload = payload;
export const parseImportPayload = parseBook;

export function mergePositions(existing: BookItem[], incoming: BookItem[]): BookItem[] {
  const byId = new Map(existing.map(item => [item.id,item]));
  for (const item of parseBook(payload(incoming))) byId.set(item.id,item);
  return [...byId.values()];
}

export function applyImport(existing: BookItem[], incoming: BookItem[], mode: "replace" | "merge") {
  return replacePositions(mode === "replace" ? incoming : mergePositions(existing,incoming));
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
