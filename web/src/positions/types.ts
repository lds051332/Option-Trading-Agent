import type { ContractQuote, GeneralKind } from "../types";

export type PositionStrategy = "CSP" | "COVERED_CALL";

export type PositionStatus = "OPEN" | "CLOSED" | "ROLLED";

export type PositionOptionType = "PUT" | "CALL";

export type Position = {
  id: string;
  ticker: string;
  strategy: PositionStrategy;
  optionType: PositionOptionType;
  expiry: string;
  strike: number;
  contracts: number;
  entryPremium: number;
  openedAt: string;
  status: PositionStatus;
  assignmentOk: boolean;
  shares?: number;
  costBasis?: number;
  closedAt?: string;
  closePrice?: number;
  closeFees?: number;
  realizedPnl?: number;
  rolledFromPositionId?: string;
  rolledToPositionId?: string;
  note?: string;
};

export type PositionDraft = {
  ticker: string;
  strategy: PositionStrategy;
  optionType: PositionOptionType;
  expiry: string;
  strike: number;
  contracts: number;
  entryPremium: number;
  assignmentOk: boolean;
  openedAt?: string;
  shares?: number;
  costBasis?: number;
  note?: string;
  fromRecommendation?: boolean;
};

export type PositionManagementAction = "HOLD" | "CLOSE" | "ROLL" | "REVIEW";

export type PositionEvaluation = {
  positionId: string;
  legMarks?: { contractId:string; mid:number; exitPrice:number }[];
  stockPnl?: number | null;
  combinedPnl?: number | null;
  entryCash?: number;
  optionExitCash?: number | null;
  dte?: number;
  fetchedAt: string;
  marketOpen: boolean;
  underlyingSpot: number | null;
  contract?: ContractQuote | null;
  estimatedClosePrice?: number | null;
  markPnl: number | null;
  estimatedClosePnl: number | null;
  profitCapture: number | null;
  itm?: boolean | null;
  management: {
    action: PositionManagementAction | null;
    reasons: string[];
  };
  warnings: string[];
};

export type PositionSettings = {
  profitTarget: number;
  nearExpiryDte: number;
  nearExpiryProfitTarget: number;
};

export type Fill = {
  side: "long" | "short";
  right: "P" | "C";
  expiry: string;
  strike: number;
  entryPremium: number;
};

export type GroupDraft = {
  ticker: string;
  strategy: GeneralKind;
  contracts: number;
  legs: Fill[];
  shares?: number;
  costBasis?: number;
  openedAt: string;
  note?: string;
};

export type GroupPosition = GroupDraft & {
  id: string;
  status: "OPEN" | "CLOSED";
  closedAt?: string;
  closePrices?: number[];
  closeFees?: number;
  realizedPnl?: number;
};

export type BookItem = Position | GroupPosition;
export type PositionsExport = {
  schemaVersion: 2;
  exportedAt: string;
  positions: (GroupPosition | (Omit<Position,"optionType"|"expiry"|"strike"|"entryPremium"> & {legs: Fill[]}))[];
};

export type RollCandidate = {
  contract: ContractQuote;
  estimatedNetPerShare: number | null;
  estimatedNet: number | null;
  recommended: boolean;
};

export type EvaluateResponse = {
  evaluations: PositionEvaluation[];
  fetchedAt: string;
  marketOpen: boolean;
};

export type RollCandidatesResponse = {
  candidates: RollCandidate[];
  fetchedAt: string;
  marketOpen: boolean;
  current: ContractQuote | null;
};
