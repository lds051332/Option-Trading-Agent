import type { GeneralKind } from "../types";
import type { BookItem, Fill, Position, GroupDraft, GroupPosition, PositionsExport } from "./types";
import { roundedDollars } from "./calculations";
import { parsePosition } from "./validate";

// Ordered just as the desk quotes them, one of each leg per group.
export const shapes: Record<GeneralKind,string> = {
  LONG_CALL:"+C", LONG_PUT:"+P", LEAPS_CALL:"+C",
  BULL_PUT_SPREAD:"-P+P", BEAR_CALL_SPREAD:"-C+C", BULL_CALL_SPREAD:"+C-C", BEAR_PUT_SPREAD:"+P-P",
  IRON_CONDOR:"+P-P-C+C", IRON_BUTTERFLY:"+P-P-C+C", LONG_STRADDLE:"+P+C", LONG_STRANGLE:"+P+C",
  CALENDAR:"-C+C", DIAGONAL:"-C+C", PROTECTIVE_PUT:"+P", COLLAR:"+P-C",
};

export const isGroup = (item: BookItem): item is GroupPosition => "legs" in item;
export const isHedge = (kind: string) => kind === "COLLAR" || kind === "PROTECTIVE_PUT";
export const isTerm = (kind: string) => kind === "CALENDAR" || kind === "DIAGONAL";
export const credit = (kind: string) => ["IRON_CONDOR","IRON_BUTTERFLY","BEAR_CALL_SPREAD","BULL_PUT_SPREAD"].includes(kind);

function check(ok: unknown): asserts ok {
  if (!ok) throw new Error("invalid_position");
}

function obj(x: unknown): x is Record<string,unknown> {
  return !!x && typeof x === "object" && !Array.isArray(x);
}

export function validDate(x: unknown): x is string {
  return typeof x === "string" && /^\d{4}-\d{2}-\d{2}$/.test(x) && !x.startsWith("0000") &&
    Number.isFinite(Date.parse(x)) && new Date(x).toISOString().slice(0,10) === x;
}

// Keep damaged local rows editable, but exclude them from import, pricing and rolls.
export function wheelIssue(item: Pick<Position, "ticker"|"strategy"|"shares"|"contracts"|"expiry">) {
  if (!validDate(item.expiry) || !/^[A-Z][A-Z.]{0,9}$/.test(item.ticker)) return "group.invalid";
  if (item.strategy === "COVERED_CALL" &&
      (!Number.isSafeInteger(item.shares) || item.shares! < item.contracts * 100)) return "group.invalidCover";
  return null;
}

function price(x: unknown): x is number {
  return typeof x === "number" && Number.isFinite(x) && x >= 0 && x <= 1e9;
}

function leg(x: unknown): Fill {
  check(obj(x) && Object.keys(x).every(k => ["side","right","expiry","strike","entryPremium"].includes(k)) &&
    (x.side === "long" || x.side === "short") && (x.right === "P" || x.right === "C") &&
    validDate(x.expiry) && price(x.strike) && x.strike > 0 && price(x.entryPremium));
  return {side:x.side, right:x.right, expiry:x.expiry, strike:x.strike, entryPremium:x.entryPremium};
}

// Use decimal strings for fill arithmetic, including partial cents on large positions.
function units(n: number) {
  check(price(n));
  const [mantissa, power = "0"] = n.toString().split("e");
  const [whole, fraction = ""] = mantissa.split(".");
  const scale = 8 + Number(power) - fraction.length;
  check(scale >= 0);
  return BigInt(whole + fraction) * 10n ** BigInt(scale);
}

function entry(legs: Fill[]) {
  return legs.reduce((v,l) => v + (l.side === "short" ? 1n : -1n) * units(l.entryPremium), 0n);
}

export function netEntry(legs: Fill[]): number {
  return Number(entry(legs)) / 1e8;
}

export function realizedGroupPnl(g: GroupDraft, fills: number[], fees: number) {
  check(fills.length === g.legs.length && fills.every(price) && price(fees));
  const exit = g.legs.reduce((v,l,i) => v + (l.side === "long" ? 1n : -1n) * units(fills[i]), 0n);
  const amount = (entry(g.legs) + exit) * BigInt(g.contracts * 100) - units(fees);
  return roundedDollars(amount, 8);
}

export function validateGroup(g: GroupDraft) {
  const {strategy:s, legs, contracts:n} = g;
  check(Object.hasOwn(shapes,s) && typeof g.ticker === "string" && /^[A-Z][A-Z.]{0,9}$/.test(g.ticker) &&
    Number.isInteger(n) && n > 0 && n <= 50 && Array.isArray(legs) && legs.length >= 1 && legs.length <= 4 &&
    typeof g.openedAt === "string" && validDate(g.openedAt.slice(0,10)) && Number.isFinite(Date.parse(g.openedAt)) &&
    g.openedAt.slice(0,10) <= legs[0].expiry && (g.note === undefined || typeof g.note === "string"));
  const shape = legs.map(leg).map(l => (l.side === "long" ? "+" : "-") + l.right).join("");
  const [a,b,c,d] = legs.map(l => units(l.strike));
  const net = entry(legs);
  if (isTerm(s)) {
    check((shape === "-C+C" || shape === "-P+P") && legs[0].expiry < legs[1].expiry &&
      (a === b) === (s === "CALENDAR") && (shape === "-C+C" ? a >= b : a <= b));
  } else {
    check(shape === shapes[s] && legs.every(l => l.expiry === legs[0].expiry));
  }
  if (isHedge(s)) {
    check(g.shares === n*100 && price(g.costBasis) && g.costBasis > 0 && (s !== "COLLAR" || a < b));
    return;
  }
  check(g.shares === undefined && g.costBasis === undefined && (credit(s) ? net > 0n : net < 0n));
  if (s.endsWith("_SPREAD")) check((credit(s) ? net : -net) < (legs[0].right === "P" ? a-b : b-a));
  if (s.startsWith("IRON_")) check(a < b && b <= c && c < d && (b === c) === (s === "IRON_BUTTERFLY") &&
    net < b-a && net < d-c);
  if (s === "LONG_STRADDLE") check(a === b);
  if (s === "LONG_STRANGLE") check(a < b);
}

export function encode(item: BookItem): PositionsExport["positions"][number] {
  if (isGroup(item)) return item;
  const {optionType, expiry, strike, entryPremium, ...meta} = item;
  return {...meta, legs:[{side:"short", right:optionType === "PUT" ? "P" : "C", expiry, strike, entryPremium}]};
}

export function decode(x: unknown): BookItem {
  check(obj(x) && Array.isArray(x.legs) && typeof x.id === "string" && /^\S{1,128}$/.test(x.id));
  const {legs, ...rest} = x;
  if (x.strategy === "CSP" || x.strategy === "COVERED_CALL") {
    check(legs.length === 1 && !["optionType","strike","expiry","entryPremium"].some(k => k in rest));
    const l = leg(legs[0]);
    check(l.side === "short");
    const wheel = parsePosition({...rest, ...l, optionType:l.right === "P" ? "PUT" : "CALL"});
    check(wheel);
    return wheel;
  }
  check(Object.keys(rest).every(k => ["id","ticker","strategy","contracts","shares","costBasis","openedAt",
    "note","status","closedAt","closePrices","closeFees","realizedPnl"].includes(k)));
  const g = {...rest,legs:legs.map(leg)} as GroupPosition;
  validateGroup(g);
  if (g.status === "CLOSED") {
    check(typeof g.closedAt === "string" && Number.isFinite(Date.parse(g.closedAt)) &&
      g.closedAt.slice(0,10) >= g.openedAt.slice(0,10) && Array.isArray(g.closePrices) &&
      price(g.closeFees) && g.realizedPnl === realizedGroupPnl(g,g.closePrices,g.closeFees));
  } else check(g.status === "OPEN" && [g.closePrices,g.closedAt,g.closeFees,g.realizedPnl].every(v => v === undefined));
  return g;
}

export function decodeBook(rows: unknown): BookItem[] {
  check(Array.isArray(rows));
  const positions = rows.map(decode);
  check(new Set(positions.map(p => p.id)).size === positions.length);
  return positions;
}
