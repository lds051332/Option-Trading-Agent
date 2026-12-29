import { realizedOptionPnl } from "./calculations";
import { decodeBook, encode, isGroup, realizedGroupPnl, validateGroup, wheelIssue } from "./groups";
import { LEGACY_KEY, parseJsonOrThrow, POSITIONS_KEY, readStorageRaw, StorageError, writeStorageRaw } from "./storage";
import type { BookItem, GroupDraft, GroupPosition, Position, PositionDraft, PositionsExport } from "./types";
import { parsePositionList } from "./validate";

function newId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `pos_${Date.now().toString(36)}_${Math.random().toString(36).slice(2,10)}`;
}

export function payload(items: BookItem[]): PositionsExport {
  const rows = items.map(encode);
  decodeBook(rows);
  return {schemaVersion:2, exportedAt:new Date().toISOString(), positions:rows};
}

export function parseBook(value: unknown): BookItem[] {
  if (!value || typeof value !== "object") throw new StorageError();
  const {schemaVersion, positions} = value as Record<string,unknown>;
  if (schemaVersion === 2) return decodeBook(positions);
  if (schemaVersion === 1 && Array.isArray(positions) && !positions.some(v => v && "legs" in Object(v))) {
    const legacy = parsePositionList(positions);
    if (legacy) return decodeBook(legacy.map(encode));
  }
  throw new StorageError();
}

// Lazy migration. Keep v1 untouched for rollback. Never fall back from damaged
// v2 content to a potentially outdated v1 snapshot.
export function loadPositions(): BookItem[] {
  try {
    const raw = readStorageRaw(POSITIONS_KEY);
    if (raw !== null) return parseBook(parseJsonOrThrow(raw));
    const legacy = readStorageRaw(LEGACY_KEY);
    return legacy === null ? [] : parseBook({schemaVersion:1,positions:parseJsonOrThrow(legacy)});
  } catch { throw new StorageError(); }
}

export function replacePositions(items: BookItem[]) {
  const data = payload(items);
  writeStorageRaw(POSITIONS_KEY, JSON.stringify(data));
  return items;
}

function wheel(draft: PositionDraft): Position {
  const covered = draft.strategy === "COVERED_CALL";
  if (wheelIssue({...draft, ticker:draft.ticker.trim().toUpperCase()})) throw new Error("invalid_position");
  return {id:newId(), ticker:draft.ticker.trim().toUpperCase(), strategy:draft.strategy,
    optionType:draft.optionType, expiry:draft.expiry, strike:draft.strike, contracts:draft.contracts,
    entryPremium:draft.entryPremium, openedAt:draft.openedAt || new Date().toISOString(), status:"OPEN",
    assignmentOk:draft.assignmentOk, shares:covered ? draft.shares : undefined,
    costBasis:covered ? draft.costBasis : undefined, note:draft.note?.trim() || undefined};
}

export function addPosition(draft: PositionDraft): Position {
  const item = wheel(draft);
  replacePositions([...loadPositions(),item]);
  return item;
}

function findOpen(items: BookItem[], id: string) {
  const item = items.find(p => p.id === id);
  if (!item || item.status !== "OPEN") throw new Error("position_not_open");
  return item;
}

function findWheel(items: BookItem[], id: string) {
  const item = findOpen(items,id);
  if (isGroup(item)) throw new Error("wheel_only");
  return item;
}

export function updatePosition(id: string, draft: PositionDraft) {
  const items = loadPositions();
  const item = findWheel(items,id);
  const next = {...wheel(draft), id, rolledFromPositionId:item.rolledFromPositionId};
  replacePositions(items.map(p => p.id === id ? next : p));
  return next;
}

export function saveGroup(draft: GroupDraft, id?: string): GroupPosition {
  validateGroup(draft);
  const items = loadPositions();
  if (id && !isGroup(findOpen(items,id))) throw new Error("group_only");
  const next: GroupPosition = {...draft,id:id ?? newId(),status:"OPEN"};
  replacePositions(id ? items.map(p => p.id === id ? next : p) : [...items,next]);
  return next;
}

export function deletePosition(id: string) {
  replacePositions(loadPositions().filter(p => p.id !== id));
}

export function closeGroup(id: string, prices: number[], fees: number, closedAt = new Date().toISOString()) {
  const items = loadPositions();
  const item = findOpen(items,id);
  if (!isGroup(item)) throw new Error("group_only");
  item.realizedPnl = realizedGroupPnl(item,prices,fees);
  Object.assign(item,{status:"CLOSED",closePrices:prices,closedAt,closeFees:fees});
  replacePositions(items);
  return item;
}

type CloseInput = {closePrice:number; fees?:number; closedAt?:string};
function finish(item: Position, input: CloseInput) {
  const fees = input.fees ?? 0;
  if (![fees,input.closePrice].every(n => Number.isFinite(n) && n >= 0)) throw new Error("invalid_price");
  item.status = "CLOSED";
  item.closePrice = input.closePrice;
  item.closeFees = fees;
  item.closedAt = input.closedAt || new Date().toISOString();
  item.realizedPnl = realizedOptionPnl(item.entryPremium,input.closePrice,item.contracts,fees);
}

export function closePosition(id: string, input: CloseInput) {
  const items = loadPositions();
  const current = findWheel(items,id);
  finish(current,input);
  replacePositions(items);
  return current;
}

export function rollPosition(id: string, input: CloseInput & {
  newPremium: number; newExpiry: string; newStrike: number; contracts?: number;
}) {
  const items = loadPositions();
  const old = findWheel(items,id);
  if (wheelIssue(old)) throw new Error("invalid_position");
  const next = wheel({...old, openedAt:new Date().toISOString(), contracts:input.contracts ?? old.contracts,
    expiry:input.newExpiry, strike:input.newStrike, entryPremium:input.newPremium});
  finish(old,input);
  old.status = "ROLLED";
  old.rolledToPositionId = next.id;
  next.rolledFromPositionId = old.id;
  replacePositions([...items,next]);
  return {old,next};
}

export function openPositions<T extends BookItem>(positions: T[]): T[] {
  return positions.filter(item => item.status === "OPEN");
}

export function historyPositions<T extends BookItem>(positions: T[]): T[] {
  return positions.filter(item => item.status !== "OPEN")
    .sort((a,b) => (b.closedAt || b.openedAt).localeCompare(a.closedAt || a.openedAt));
}
