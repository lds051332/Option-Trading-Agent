import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { evaluatePositions, fetchRollCandidates } from "./api";
import { Icon, Modal } from "./Workspace";
import { GroupCard } from "./GroupCard";
import { GroupForm, CloseGroupForm } from "./GroupForm";
import { isGroup, wheelIssue } from "./positions/groups";
import { PositionForm } from "./PositionForm";
import { dateLocale, type MsgKey } from "./i18n";
import { useI18n } from "./locale";
import {
  DEFAULT_POSITION_SETTINGS,
  POSITION_SETTINGS_KEY,
  addPosition,
  applyImport,
  closePosition,
  deletePosition,
  downloadPositionsJson,
  historyPositions,
  loadPositionSettings,
  loadPositions,
  openPositions,
  parseImportPayload,
  rollPosition,
  savePositionSettings,
  StorageError,
  updatePosition,
  type BookItem,
  type GroupPosition,
  type Position,
  type PositionDraft,
  type PositionEvaluation,
  type PositionSettings,
  type RollCandidate,
} from "./positions";
import { Link } from "./router";

function money(value: number): string {
  const abs = Math.abs(value).toLocaleString("en-US", { maximumFractionDigits: 2 });
  if (value > 0) return `+$${abs}`;
  if (value < 0) return `-$${abs}`;
  return `$${abs}`;
}

function premium(value: number): string {
  return `$${value.toFixed(2)}`;
}

function pct(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

function formatWhen(iso: string, locale: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(locale, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function formatExpiry(expiry: string, locale: string): string {
  const date = new Date(`${expiry}T00:00:00`);
  if (Number.isNaN(date.getTime())) return expiry;
  return date.toLocaleDateString(locale, { year: "numeric", month: "short", day: "numeric" });
}

export function PositionsPage({ general }: { general: boolean }) {
  const { lang, t } = useI18n();
  const locale = dateLocale(lang);
  const [positions, setPositions] = useState<BookItem[]>([]);
  const [groupForm, setGroupForm] = useState<GroupPosition | "new" | null>(null);
  const [groupClose, setGroupClose] = useState<GroupPosition | null>(null);
  const [storageError, setStorageError] = useState(false);
  const [settings, setSettings] = useState<PositionSettings>(() => {
    try {
      return loadPositionSettings();
    } catch {
      return { ...DEFAULT_POSITION_SETTINGS };
    }
  });
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [form, setForm] = useState<{
    mode: "add" | "edit";
    initial?: Position | PositionDraft;
    confirm?: boolean;
  } | null>(null);
  const [evaluations, setEvaluations] = useState(() => new Map<string, PositionEvaluation>());
  const [evalError, setEvalError] = useState<string | null>(null);
  const [evalLoading, setEvalLoading] = useState(false);
  const [fetchedAt, setFetchedAt] = useState<string | null>(null);
  const [marketOpen, setMarketOpen] = useState<boolean | null>(null);
  const [closing, setClosing] = useState<Position | null>(null);
  const [rolling, setRolling] = useState<Position | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [importMode, setImportMode] = useState<"replace" | "merge">("merge");
  const [importMessage, setImportMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const evalRef = useRef(0);

  const resetQuotes = useCallback(() => {
    evalRef.current += 1;
    setEvaluations(new Map());
    setFetchedAt(null);
    setMarketOpen(null);
    setEvalLoading(false);
    setEvalError(null);
  }, []);
  const reload = useCallback(() => {
    resetQuotes();
    try {
      setStorageError(false);
      setPositions(loadPositions());
    } catch {
      setPositions([]);
      setStorageError(true);
    }
  }, [resetQuotes]);

  useEffect(() => {
    reload();
  }, [reload]);

  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (!event.key || event.key === POSITION_SETTINGS_KEY) {
        try {
          setSettings(loadPositionSettings());
        } catch {
          setSettings({ ...DEFAULT_POSITION_SETTINGS });
        }
        setSettingsOpen(false);
        resetQuotes();
        setNotice(t("group.rulesChanged"));
      }
      if (!event.key || event.key.startsWith("option-desk:positions:")) {
        setGroupForm(null);
        setGroupClose(null);
        setForm(null);
        setClosing(null);
        setRolling(null);
        setNotice(t("group.change"));
        reload();
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [reload, resetQuotes, t]);

  const opens = useMemo(() => openPositions(positions), [positions]);
  const sortedOpens = useMemo(() => {
    const rank = { CLOSE: 0, REVIEW: 1, ROLL: 2, HOLD: 3 } as const;
    return opens.slice().sort((a, b) => {
      const left = evaluations.get(a.id)?.management.action;
      const right = evaluations.get(b.id)?.management.action;
      const leftRank = left == null ? 4 : rank[left];
      const rightRank = right == null ? 4 : rank[right];
      return leftRank - rightRank;
    });
  }, [opens, evaluations]);
  const history = useMemo(() => historyPositions(positions), [positions]);

  const refreshQuotes = useCallback(async () => {
    if (opens.length === 0) {
      setEvaluations(new Map());
      setFetchedAt(null);
      setEvalError(null);
      return;
    }
    resetQuotes();
    const token = ++evalRef.current;
    setEvalLoading(true);
    setEvalError(null);
    try {
      const result = await evaluatePositions(
        opens.filter((p) => (isGroup(p) ? general : !wheelIssue(p))),
        settings,
      );
      if (token !== evalRef.current) return;
      setEvaluations(new Map(result.evaluations.map((item) => [item.positionId, item])));
      setFetchedAt(result.fetchedAt);
      setMarketOpen(result.marketOpen);
      setEvalError(null);
    } catch (err) {
      if (token !== evalRef.current) return;
      setEvalError(err instanceof Error ? err.message : t("positions.evaluateFailed"));
    } finally {
      if (token === evalRef.current) setEvalLoading(false);
    }
  }, [opens, settings, t, general, resetQuotes]);

  const assessed = opens.some((item) => evaluations.get(item.id)?.management.action != null);
  const pricedCount = opens.filter((item) => evaluations.get(item.id)?.markPnl != null).length;
  const reviews = opens.filter((item) => evaluations.get(item.id)?.management.action === "REVIEW").length;
  const closeCount = opens.filter((item) => evaluations.get(item.id)?.management.action === "CLOSE").length;
  const rollCount = opens.filter((item) => evaluations.get(item.id)?.management.action === "ROLL").length;
  const estimatedPnl = opens.reduce((sum, item) => {
    const pnl = evaluations.get(item.id)?.markPnl;
    return pnl == null ? sum : sum + pnl;
  }, 0);

  function saveChange(change: () => void) {
    try {
      change();
    } catch {
      window.alert(t("group.failure"));
    }
  }

  function groupSaved() {
    setGroupForm(null);
    setGroupClose(null);
    setNotice(t("positions.saved"));
    reload();
  }

  const addGroup = general && (
    <button
      type="button"
      className="min-h-11 rounded-sm border border-[var(--brass)] px-3 text-sm text-[var(--brass)]"
      onClick={() => setGroupForm("new")}
    >
      + {t("group.add")}
    </button>
  );

  function saveDraft(draft: PositionDraft) {
    if (form?.mode === "edit" && form.initial && "id" in form.initial) {
      const id = form.initial.id;
      updatePosition(id, {
        ...draft,
        ticker: draft.ticker,
      });
    } else {
      addPosition(draft);
    }
    setForm(null);
    setNotice(t("positions.saved"));
    reload();
  }

  return (
    <div className="portfolio">
      <div className="page-heading">
        <div>
          <h1>{t("positions.title")}</h1>
          <p>
            {lang === "zh"
              ? "持仓保存在当前浏览器中，可导出备份。"
              : "Positions are stored in this browser. Export a backup to keep a copy."}
          </p>
        </div>
        {general && (
          <Link to="/replay/positions" className="muted-btn">
            <Icon name="replay" size={16} />
            {t("group.replay")}
          </Link>
        )}
      </div>
      {storageError ? (
        <section className="ticket empty-book">
          <h1 className="font-[family-name:var(--font-display)] text-2xl">{t("positions.storageError")}</h1>
          <p className="mt-3 text-sm text-[var(--mute)]">{t("positions.storageErrorHint")}</p>
          <button
            type="button"
            className="mt-5 min-h-11 rounded-sm bg-[var(--brass)] px-4 font-semibold text-[var(--night)]"
            onClick={() => {
              setImportMode("replace");
              setImportOpen(true);
            }}
          >
            {t("positions.import")}
          </button>
        </section>
      ) : positions.length === 0 ? (
        <section className="ticket empty-book">
          <span className="book-icon">
            <Icon name="case" size={34} />
          </span>
          <h2>{t("positions.empty")}</h2>
          <p className="mt-3 text-sm leading-relaxed text-[var(--mute)]">{t("positions.emptyHint")}</p>
          <div className="mt-5 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
            <button
              type="button"
              className="inline-flex min-h-11 items-center justify-center rounded-sm bg-[var(--brass)] px-4 font-semibold text-[var(--night)]"
              onClick={() => setForm({ mode: "add" })}
            >
              + {t("positions.add")}
            </button>
            {addGroup}
            <button
              type="button"
              className="inline-flex min-h-11 items-center justify-center rounded-sm border border-[var(--hairline)] px-4"
              onClick={() => setImportOpen(true)}
            >
              {t("positions.import")}
            </button>
            <Link
              to="/put"
              className="inline-flex min-h-11 items-center justify-center rounded-sm border border-[var(--hairline)] px-4"
            >
              {t("positions.analyzePut")}
            </Link>
            <Link
              to="/call"
              className="inline-flex min-h-11 items-center justify-center rounded-sm border border-[var(--hairline)] px-4"
            >
              {t("positions.analyzeCall")}
            </Link>
          </div>
        </section>
      ) : (
        <>
          <section className="ticket mb-4 account-summary">
            <dl className={"portfolio-stats" + (general ? " with-groups" : "")} aria-live="polite">
              <div>
                <dt>{lang === "zh" ? "未平仓" : "Open positions"}</dt>
                <dd>{opens.length}</dd>
              </div>
              <div>
                <dt>{t("positions.closeCandidate")}</dt>
                <dd>{assessed ? closeCount : "—"}</dd>
              </div>
              {general && (
                <div>
                  <dt>{t("group.review")}</dt>
                  <dd>{assessed ? reviews : "—"}</dd>
                </div>
              )}
              <div>
                <dt>{t("positions.rollCandidate")}</dt>
                <dd>{assessed ? rollCount : "—"}</dd>
              </div>
              <div>
                <dt>{t("positions.estimatedOptionPnl")}</dt>
                <dd className={!pricedCount ? "" : estimatedPnl >= 0 ? "positive" : "negative"}>
                  {pricedCount ? money(estimatedPnl) : "—"}
                </dd>
              </div>
            </dl>
            {fetchedAt && (
              <p className="small-note">
                {t("group.priced", { n: pricedCount, total: opens.length })} ·{" "}
                {lang === "zh"
                  ? "仅汇总有报价的期权，不含股票盈亏。"
                  : "Quoted options only. Stock P/L is excluded."}
              </p>
            )}
            {!general && opens.some(isGroup) && <p className="mt-2 text-sm">{t("group.disabled")}</p>}
            {marketOpen === false ? (
              <p className="mt-2 text-xs text-[var(--skip)]">{t("positions.marketClosed")}</p>
            ) : null}
            {fetchedAt ? (
              <p className="mt-1 font-[family-name:var(--font-mono)] text-[11px] text-[var(--mute)]">
                {t("positions.fetchedAt", { when: formatWhen(fetchedAt, locale) })}
              </p>
            ) : (
              <p className="mt-2 text-sm text-[var(--chalk)]">{t("positions.refreshHint")}</p>
            )}
            {evalError ? <p className="mt-2 text-sm text-[var(--skip)]">{evalError}</p> : null}
            <div className="portfolio-actions">
              <button
                type="button"
                className={`revalue-btn ${opens.length > 0 && !fetchedAt && !evalLoading ? "revalue-btn-pending" : ""}`}
                onClick={() => void refreshQuotes()}
                disabled={!opens.some((p) => (isGroup(p) ? general : !wheelIssue(p))) || evalLoading}
              >
                {evalLoading ? (
                  <>
                    <span className="pulse-dot" aria-hidden="true" />
                    {t("positions.loadingQuotes")}
                  </>
                ) : (
                  t("positions.refresh")
                )}
              </button>
              <button
                type="button"
                className="min-h-11 rounded-sm border border-[var(--hairline)] px-3 text-sm"
                onClick={() => setForm({ mode: "add" })}
              >
                + {t("positions.add")}
              </button>
              {addGroup}
              <button
                type="button"
                className="min-h-11 rounded-sm border border-[var(--hairline)] px-3 text-sm"
                onClick={() => setImportOpen(true)}
              >
                {t("positions.import")}
              </button>
              <button
                type="button"
                className="min-h-11 rounded-sm border border-[var(--hairline)] px-3 text-sm"
                onClick={() => saveChange(() => downloadPositionsJson(loadPositions()))}
              >
                {t("positions.export")}
              </button>
              <button
                type="button"
                className="min-h-11 rounded-sm border border-[var(--hairline)] px-3 text-sm"
                onClick={() => setSettingsOpen((open) => !open)}
              >
                {t("positions.settings")}
              </button>
            </div>
            {general && settingsOpen && (
              <p className="mt-3 text-xs text-[var(--mute)]">{t("group.ruleHint")}</p>
            )}
            {settingsOpen ? (
              <SettingsPanel
                settings={settings}
                onSave={(next) =>
                  saveChange(() => {
                    const saved = savePositionSettings(next);
                    setSettings(saved);
                    resetQuotes();
                    setNotice(t("positions.settingsSaved"));
                  })
                }
              />
            ) : null}
          </section>

          <div className="open-grid">
            {sortedOpens.map((position) =>
              isGroup(position) ? (
                <GroupCard key={position.id} item={position} evaluation={evaluations.get(position.id)}>
                  <div className="group-actions">
                    <button type="button" onClick={() => setGroupClose(position)}>
                      {t("group.close")}
                    </button>
                    {general && (
                      <button type="button" onClick={() => setGroupForm(position)}>
                        {t("positions.edit")}
                      </button>
                    )}
                    <button
                      type="button"
                      className="text-[var(--skip)]"
                      onClick={() => {
                        if (window.confirm(t("positions.confirmDelete")))
                          saveChange(() => {
                            deletePosition(position.id);
                            reload();
                          });
                      }}
                    >
                      {t("positions.delete")}
                    </button>
                  </div>
                </GroupCard>
              ) : (
                <PositionCard
                  key={position.id}
                  position={position}
                  evaluation={evaluations.get(position.id)}
                  locale={locale}
                  onEdit={() => setForm({ mode: "edit", initial: position })}
                  onDelete={() => {
                    if (window.confirm(t("positions.confirmDelete")))
                      saveChange(() => {
                        deletePosition(position.id);
                        reload();
                      });
                  }}
                  onClose={() => setClosing(position)}
                  onRoll={() => setRolling(position)}
                />
              ),
            )}
          </div>

          {history.length > 0 ? (
            <section className="mt-6">
              <p className="mb-3 font-[family-name:var(--font-mono)] text-[11px] tracking-[0.22em] text-[var(--mute)] uppercase">
                {t("positions.history")}
              </p>
              <div className="flex flex-col gap-3">
                {history.map((position) =>
                  isGroup(position) ? (
                    <GroupCard key={position.id} item={position} />
                  ) : (
                    <HistoryCard key={position.id} position={position} locale={locale} />
                  ),
                )}
              </div>
            </section>
          ) : null}
        </>
      )}

      {notice ? <p className="mt-4 text-sm text-[var(--open)]">{notice}</p> : null}
      {importMessage ? (
        <p role="status" className="mt-2 text-sm">
          {importMessage}
        </p>
      ) : null}

      {groupForm && (
        <GroupForm
          initial={groupForm === "new" ? undefined : groupForm}
          saved={groupSaved}
          cancel={() => setGroupForm(null)}
        />
      )}
      {groupClose && (
        <CloseGroupForm
          item={groupClose}
          evaluation={evaluations.get(groupClose.id)}
          saved={groupSaved}
          cancel={() => setGroupClose(null)}
        />
      )}
      {form ? (
        <PositionForm
          title={form.mode === "edit" ? t("positions.editTitle") : t("positions.addTitle")}
          initial={form.initial}
          confirmOpened={Boolean(form.confirm)}
          onCancel={() => setForm(null)}
          onSave={saveDraft}
        />
      ) : null}

      {closing ? (
        <CloseDialog
          position={closing}
          evaluation={evaluations.get(closing.id)}
          onCancel={() => setClosing(null)}
          onConfirm={(closePrice, fees) =>
            saveChange(() => {
              closePosition(closing.id, { closePrice, fees });
              setClosing(null);
              reload();
            })
          }
        />
      ) : null}

      {rolling ? (
        <RollDialog
          position={rolling}
          evaluation={evaluations.get(rolling.id)}
          onCancel={() => setRolling(null)}
          onConfirm={(payload) =>
            saveChange(() => {
              rollPosition(rolling.id, payload);
              setRolling(null);
              reload();
            })
          }
        />
      ) : null}

      {importOpen ? (
        <ImportDialog
          mode={importMode}
          onMode={setImportMode}
          onCancel={() => setImportOpen(false)}
          onFile={async (file) => {
            try {
              const text = await file.text();
              const incoming = parseImportPayload(JSON.parse(text) as unknown);
              if (storageError && importMode === "merge") throw new StorageError();
              if (importMode === "replace" && !window.confirm(t("positions.importReplace") + "?")) return;
              const existing = storageError ? [] : loadPositions();
              applyImport(existing, incoming, importMode);
              setStorageError(false);
              setImportOpen(false);
              setImportMessage(t("positions.importOk", { n: incoming.length }));
              reload();
            } catch {
              setImportOpen(false);
              setImportMessage(t("positions.importInvalid"));
            }
          }}
        />
      ) : null}
    </div>
  );
}

function translateReason(code: string, translate: (key: MsgKey) => string): string {
  if (code === "PROFIT_TARGET_REACHED") return translate("positions.reasonProfit");
  if (code === "NEAR_EXPIRY_PROFIT") return translate("positions.reasonNearExpiry");
  if (code === "ASSIGNMENT_RISK") return translate("positions.reasonAssignment");
  if (code === "HOLD") return translate("positions.reasonHold");
  return code;
}

function PositionCard({
  position,
  evaluation,
  locale,
  onEdit,
  onDelete,
  onClose,
  onRoll,
}: {
  position: Position;
  evaluation?: PositionEvaluation;
  locale: string;
  onEdit: () => void;
  onDelete: () => void;
  onClose: () => void;
  onRoll: () => void;
}) {
  const { t } = useI18n();
  const right = position.optionType === "CALL" ? "C" : "P";
  const valued = evaluation != null;
  const action = evaluation?.management.action ?? null;
  const stamp = !valued
    ? "stamp-idle"
    : action === "CLOSE"
      ? "stamp-open"
      : action === "ROLL"
        ? "stamp-roll"
        : action === "HOLD"
          ? "stamp-hold"
          : "stamp-skip";
  const stampText = !valued
    ? t("positions.notValued")
    : action === "CLOSE"
      ? t("positions.closeCandidate")
      : action === "ROLL"
        ? t("positions.rollCandidate")
        : action === "HOLD"
          ? t("positions.holdCandidate")
          : t("positions.noQuote");
  const issue = wheelIssue(position);
  const reasons = evaluation?.management.reasons ?? [];

  return (
    <article className="ticket px-5 py-5 pl-8">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-[family-name:var(--font-mono)] text-sm text-[var(--mute)]">
            <b className="book-symbol">{position.ticker}</b> ·{" "}
            {position.strategy === "COVERED_CALL" ? t("positions.coveredCall") : t("positions.csp")}
          </p>
          <p className="mt-1 font-[family-name:var(--font-mono)] text-lg">
            {position.strike}
            {right} · {formatExpiry(position.expiry, locale)}
          </p>
          <p className="text-xs text-[var(--mute)]">
            {t("positions.contractsUnit", { n: position.contracts })}
          </p>
        </div>
        <span className={`stamp shrink-0 ${stamp}`}>{stampText}</span>
      </div>

      <dl className="position-metrics mt-4 grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-3">
        <Metric label={t("positions.entryPremium")} value={premium(position.entryPremium)} />
        <Metric
          label={t("positions.current")}
          value={evaluation?.contract ? premium(evaluation.contract.mid) : t("positions.none")}
        />
        <Metric
          label={t("positions.dte")}
          value={evaluation?.contract ? String(evaluation.contract.dte) : "—"}
        />
        <Metric
          label={t("positions.delta")}
          value={evaluation?.contract ? evaluation.contract.delta.toFixed(2) : "—"}
        />
        <Metric
          label={t("positions.profitCapture")}
          value={evaluation?.profitCapture == null ? "—" : pct(evaluation.profitCapture)}
        />
        <Metric
          label={t("positions.estimatedPnl")}
          value={evaluation?.markPnl == null ? "—" : money(evaluation.markPnl)}
          tone={evaluation?.markPnl == null ? undefined : evaluation.markPnl >= 0 ? "up" : "down"}
        />
      </dl>

      {evaluation?.itm != null ? (
        <p className="mt-3 text-xs text-[var(--mute)]">
          {evaluation.itm ? t("positions.itm") : t("positions.otm")}
        </p>
      ) : null}
      {issue ? (
        <p className="mt-3 text-sm text-[var(--skip)]">{t(issue)}</p>
      ) : !valued ? (
        <p className="mt-3 text-sm text-[var(--mute)]">{t("positions.notValuedHint")}</p>
      ) : evaluation && !evaluation.contract ? (
        <p className="mt-3 text-sm text-[var(--skip)]">{t("positions.managementUnavailable")}</p>
      ) : null}
      {reasons.length > 0 ? (
        <p className="mt-2 text-sm text-[var(--chalk)]">
          {t("positions.reason")}: {reasons.map((code) => translateReason(code, t)).join(" · ")}
        </p>
      ) : null}

      <div className="mt-4 flex flex-wrap gap-2">
        <button
          type="button"
          className="min-h-11 rounded-sm bg-[var(--brass)] px-3 text-sm font-semibold text-[var(--night)]"
          onClick={onClose}
        >
          {t("positions.closePosition")}
        </button>
        <button
          type="button"
          className="min-h-11 rounded-sm border border-[var(--hairline)] px-3 text-sm"
          disabled={!!issue}
          onClick={onRoll}
        >
          {t("positions.roll")}
        </button>
        <button
          type="button"
          className="min-h-11 rounded-sm border border-[var(--hairline)] px-3 text-sm"
          onClick={onEdit}
        >
          {t("positions.edit")}
        </button>
        <button
          type="button"
          className="min-h-11 rounded-sm border border-[var(--hairline)] px-3 text-sm text-[var(--skip)]"
          onClick={onDelete}
        >
          {t("positions.delete")}
        </button>
      </div>
    </article>
  );
}

function Metric({ label, value, tone }: { label: string; value: string; tone?: "up" | "down" }) {
  return (
    <div>
      <dt className="font-[family-name:var(--font-mono)] text-[11px] tracking-wide text-[var(--mute)] uppercase">
        {label}
      </dt>
      <dd
        className={`mt-1 font-[family-name:var(--font-mono)] ${tone === "up" ? "text-[var(--open)]" : tone === "down" ? "text-[var(--skip)]" : ""}`}
      >
        {value}
      </dd>
    </div>
  );
}

function HistoryCard({ position, locale }: { position: Position; locale: string }) {
  const { t } = useI18n();
  const right = position.optionType === "CALL" ? "C" : "P";
  return (
    <article className="ticket px-5 py-4 pl-8 opacity-80">
      <p className="font-[family-name:var(--font-mono)] text-sm">
        {position.ticker} {position.strike}
        {right} · {formatExpiry(position.expiry, locale)} ·{" "}
        {position.status === "ROLLED" ? t("positions.statusRolled") : t("positions.statusClosed")}
      </p>
      {position.realizedPnl != null ? (
        <p
          className={`mt-1 text-sm ${position.realizedPnl >= 0 ? "text-[var(--open)]" : "text-[var(--skip)]"}`}
        >
          {t("positions.realizedPnl")} {money(position.realizedPnl)}
        </p>
      ) : null}
    </article>
  );
}

function SettingsPanel({
  settings,
  onSave,
}: {
  settings: PositionSettings;
  onSave: (next: PositionSettings) => void;
}) {
  const { t } = useI18n();
  const [profitTarget, setProfitTarget] = useState(String(Math.round(settings.profitTarget * 100)));
  const [nearExpiryDte, setNearExpiryDte] = useState(String(settings.nearExpiryDte));
  const [nearExpiryProfitTarget, setNearExpiryProfitTarget] = useState(
    String(Math.round(settings.nearExpiryProfitTarget * 100)),
  );
  const field =
    "mt-2 min-h-11 w-full rounded-sm border border-[var(--hairline)] bg-[var(--night)] px-3 font-[family-name:var(--font-mono)]";
  return (
    <form
      className="mt-4 border-t border-[var(--hairline)] pt-4"
      onSubmit={(event) => {
        event.preventDefault();
        onSave({
          profitTarget: Number(profitTarget) / 100,
          nearExpiryDte: Number(nearExpiryDte),
          nearExpiryProfitTarget: Number(nearExpiryProfitTarget) / 100,
        });
      }}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <label className="text-xs tracking-wide text-[var(--mute)] uppercase">
          {t("positions.profitTarget")} %
          <input
            className={field}
            type="number"
            required
            min={1}
            max={100}
            value={profitTarget}
            onChange={(e) => setProfitTarget(e.target.value)}
          />
        </label>
        <label className="text-xs tracking-wide text-[var(--mute)] uppercase">
          {t("positions.nearExpiryDte")}
          <input
            className={field}
            type="number"
            required
            min={0}
            max={14}
            value={nearExpiryDte}
            onChange={(e) => setNearExpiryDte(e.target.value)}
          />
        </label>
        <label className="text-xs tracking-wide text-[var(--mute)] uppercase">
          {t("positions.nearExpiryProfitTarget")} %
          <input
            className={field}
            type="number"
            required
            min={1}
            max={100}
            value={nearExpiryProfitTarget}
            onChange={(e) => setNearExpiryProfitTarget(e.target.value)}
          />
        </label>
      </div>
      <button
        type="submit"
        className="mt-3 min-h-11 rounded-sm bg-[var(--brass)] px-4 text-sm font-semibold text-[var(--night)]"
      >
        {t("common.save")}
      </button>
    </form>
  );
}

function CloseDialog({
  position,
  evaluation,
  onCancel,
  onConfirm,
}: {
  position: Position;
  evaluation?: PositionEvaluation;
  onCancel: () => void;
  onConfirm: (closePrice: number, fees: number) => void;
}) {
  const { t } = useI18n();
  const estimate =
    evaluation?.estimatedClosePrice ?? evaluation?.contract?.ask ?? evaluation?.contract?.mid ?? "";
  const [closePrice, setClosePrice] = useState(estimate === "" ? "" : String(estimate));
  const [fees, setFees] = useState("0");
  const field =
    "mt-2 min-h-11 w-full rounded-sm border border-[var(--hairline)] bg-[var(--night)] px-3 font-[family-name:var(--font-mono)]";
  return (
    <Modal variant="position-dialog" close={onCancel} title={t("positions.confirmClose")}>
      <form
        className="ticket w-full max-w-md px-5 py-5 pl-8"
        onSubmit={(event) => {
          event.preventDefault();
          const price = Number(closePrice);
          if (!closePrice || !(price >= 0)) return;
          onConfirm(price, Number(fees) || 0);
        }}
      >
        <p className="font-[family-name:var(--font-mono)] text-[11px] tracking-[0.22em] text-[var(--brass)] uppercase">
          {t("positions.confirmClose")}
        </p>
        <p className="mt-3 font-[family-name:var(--font-mono)]">
          {position.ticker} {position.strike}
          {position.optionType === "CALL" ? "C" : "P"}
        </p>
        <p className="mt-2 text-sm text-[var(--mute)]">
          {t("positions.currentMark")} {evaluation?.contract ? premium(evaluation.contract.mid) : "—"}
        </p>
        <p className="text-sm text-[var(--mute)]">
          {t("positions.estimatedClose")}{" "}
          {evaluation?.estimatedClosePrice != null ? premium(evaluation.estimatedClosePrice) : "—"}
        </p>
        <p className="text-sm text-[var(--mute)]">
          {t("positions.currentEstimatedPnl")}{" "}
          {evaluation?.estimatedClosePnl != null ? money(evaluation.estimatedClosePnl) : "—"}
          <span className="ml-1 text-xs">{t("positions.estimated")}</span>
        </p>
        <label className="mt-4 block text-xs tracking-wide text-[var(--mute)] uppercase">
          {t("positions.actualClosePrice")}
          <input
            className={field}
            type="number"
            required
            min={0}
            step="any"
            value={closePrice}
            onChange={(e) => setClosePrice(e.target.value)}
          />
        </label>
        <label className="mt-3 block text-xs tracking-wide text-[var(--mute)] uppercase">
          {t("positions.fees")}
          <input
            className={field}
            type="number"
            min={0}
            step={0.01}
            value={fees}
            onChange={(e) => setFees(e.target.value)}
          />
        </label>
        <div className="mt-5 flex gap-3">
          <button
            type="button"
            className="min-h-11 flex-1 rounded-sm border border-[var(--hairline)]"
            onClick={onCancel}
          >
            {t("common.cancel")}
          </button>
          <button
            type="submit"
            className="min-h-11 flex-1 rounded-sm bg-[var(--brass)] font-semibold text-[var(--night)]"
          >
            {t("positions.confirmClose")}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function RollDialog({
  position,
  evaluation,
  onCancel,
  onConfirm,
}: {
  position: Position;
  evaluation?: PositionEvaluation;
  onCancel: () => void;
  onConfirm: (payload: {
    closePrice: number;
    newPremium: number;
    newExpiry: string;
    newStrike: number;
    fees?: number;
  }) => void;
}) {
  const { t, lang } = useI18n();
  const locale = dateLocale(lang);
  const [candidates, setCandidates] = useState<RollCandidate[]>([]);
  const [current, setCurrent] = useState(evaluation?.contract ?? null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [picked, setPicked] = useState<RollCandidate | null>(null);
  const [closePrice, setClosePrice] = useState("");
  const [newPremium, setNewPremium] = useState("");
  const [fees, setFees] = useState("0");
  const field =
    "mt-2 min-h-11 w-full rounded-sm border border-[var(--hairline)] bg-[var(--night)] px-3 font-[family-name:var(--font-mono)]";

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const result = await fetchRollCandidates(position);
        if (cancelled) return;
        const quotes = result.current ? result.candidates : [];
        setCandidates(quotes);
        setCurrent(result.current);
        setClosePrice(result.current ? String(result.current.ask) : "");
        const rec = quotes.find((item) => item.recommended) ?? quotes[0] ?? null;
        setPicked(rec);
        if (rec) setNewPremium(String(rec.contract.mid));
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : t("positions.rollFailed"));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [position, t]);

  return (
    <Modal variant="position-dialog" close={onCancel} title={t("positions.rollCandidates")}>
      <form
        className="ticket w-full max-w-lg px-5 py-5 pl-8"
        onSubmit={(event) => {
          event.preventDefault();
          if (!picked) return;
          const close = Number(closePrice);
          const premiumIn = Number(newPremium);
          if (!closePrice || !newPremium || !(close >= 0) || !(premiumIn >= 0)) return;
          onConfirm({
            closePrice: close,
            newPremium: premiumIn,
            newExpiry: picked.contract.expiry,
            newStrike: picked.contract.strike,
            fees: Number(fees) || 0,
          });
        }}
      >
        <p className="font-[family-name:var(--font-mono)] text-[11px] tracking-[0.22em] text-[var(--brass)] uppercase">
          {t("positions.rollCandidates")}
        </p>
        <p className="mt-3 text-sm text-[var(--mute)]">{t("positions.currentContract")}</p>
        <p className="font-[family-name:var(--font-mono)]">
          {position.ticker} {position.strike}
          {position.optionType === "CALL" ? "C" : "P"} {formatExpiry(position.expiry, locale)}
          {current ? ` · DTE ${current.dte} · Δ ${current.delta.toFixed(2)} · ${premium(current.mid)}` : ""}
        </p>
        {loading ? <p className="mt-3 text-sm text-[var(--mute)]">{t("positions.loadingQuotes")}</p> : null}
        {error ? <p className="mt-3 text-sm text-[var(--skip)]">{error}</p> : null}
        {!loading && candidates.length === 0 ? (
          <p className="mt-3 text-sm text-[var(--mute)]">{t("positions.noCandidates")}</p>
        ) : null}
        {current && candidates.length > 0 && (
          <p className="mt-2 text-sm text-[var(--mute)]">
            {lang === "zh" ? "净额按新合约中点减原合约最新卖价估算，未扣费用。" :
              "Estimated net uses the new midpoint less the refreshed ask to close, before fees."}
          </p>
        )}
        <ul className="mt-3 space-y-2">
          {candidates.map((item) => {
            const selected = picked?.contract.contract_id === item.contract.contract_id;
            const net = item.estimatedNet;
            return (
              <li key={item.contract.contract_id}>
                <button
                  type="button"
                  className={`w-full rounded-sm border px-3 py-3 text-left ${selected ? "border-[var(--brass)]" : "border-[var(--hairline)]"}`}
                  onClick={() => {
                    setPicked(item);
                    setNewPremium(String(item.contract.mid));
                  }}
                >
                  <p className="font-[family-name:var(--font-mono)] text-sm">
                    {formatExpiry(item.contract.expiry, locale)} {item.contract.strike}
                    {position.optionType === "CALL" ? "C" : "P"} · Δ {item.contract.delta.toFixed(2)} ·{" "}
                    {premium(item.contract.mid)}
                  </p>
                  {net != null ? (
                    <p className={`mt-1 text-xs ${net >= 0 ? "text-[var(--open)]" : "text-[var(--skip)]"}`}>
                      {net >= 0 ? t("positions.netCredit") : t("positions.netDebit")} {money(net)}
                    </p>
                  ) : null}
                  {item.recommended ? (
                    <p className="mt-1 text-[11px] text-[var(--brass)]">{t("positions.recommended")}</p>
                  ) : null}
                </button>
              </li>
            );
          })}
        </ul>
        <label className="mt-4 block text-xs tracking-wide text-[var(--mute)] uppercase">
          {t("positions.actualClosePrice")}
          <input
            className={field}
            type="number"
            required
            min={0}
            step="any"
            value={closePrice}
            disabled={loading || !picked}
            onChange={(e) => setClosePrice(e.target.value)}
          />
        </label>
        <label className="mt-3 block text-xs tracking-wide text-[var(--mute)] uppercase">
          {t("positions.actualNewPremium")}
          <input
            className={field}
            type="number"
            required
            min={0}
            step="any"
            disabled={loading || !picked}
            value={newPremium}
            onChange={(e) => setNewPremium(e.target.value)}
          />
        </label>
        <label className="mt-3 block text-xs tracking-wide text-[var(--mute)] uppercase">
          {t("positions.fees")}
          <input
            className={field}
            type="number"
            min={0}
            step={0.01}
            value={fees}
            onChange={(e) => setFees(e.target.value)}
          />
        </label>
        <div className="mt-5 flex gap-3">
          <button
            type="button"
            className="min-h-11 flex-1 rounded-sm border border-[var(--hairline)]"
            onClick={onCancel}
          >
            {t("common.cancel")}
          </button>
          <button
            type="submit"
            disabled={!picked}
            className="min-h-11 flex-1 rounded-sm bg-[var(--brass)] font-semibold text-[var(--night)] disabled:opacity-50"
          >
            {t("positions.confirmRoll")}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ImportDialog({
  mode,
  onMode,
  onCancel,
  onFile,
}: {
  mode: "replace" | "merge";
  onMode: (mode: "replace" | "merge") => void;
  onCancel: () => void;
  onFile: (file: File) => void;
}) {
  const { t } = useI18n();
  return (
    <Modal variant="position-dialog" close={onCancel} title={t("positions.import")}>
      <div className="ticket w-full max-w-md px-5 py-5 pl-8">
        <p className="font-[family-name:var(--font-mono)] text-[11px] tracking-[0.22em] text-[var(--brass)] uppercase">
          {t("positions.import")}
        </p>
        <p className="mt-3 text-xs tracking-wide text-[var(--mute)] uppercase">{t("positions.importMode")}</p>
        <div className="mt-2 grid grid-cols-2 gap-2">
          <button
            type="button"
            className={`min-h-11 rounded-sm border px-3 text-sm ${mode === "merge" ? "border-[var(--brass)] bg-[var(--brass)] text-[var(--night)]" : "border-[var(--hairline)]"}`}
            onClick={() => onMode("merge")}
          >
            {t("positions.importMerge")}
          </button>
          <button
            type="button"
            className={`min-h-11 rounded-sm border px-3 text-sm ${mode === "replace" ? "border-[var(--brass)] bg-[var(--brass)] text-[var(--night)]" : "border-[var(--hairline)]"}`}
            onClick={() => onMode("replace")}
          >
            {t("positions.importReplace")}
          </button>
        </div>
        <label className="mt-4 inline-flex min-h-11 w-full cursor-pointer items-center justify-center rounded-sm bg-[var(--brass)] font-semibold text-[var(--night)]">
          {t("positions.chooseFile")}
          <input
            type="file"
            accept="application/json,.json"
            className="sr-only"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) onFile(file);
            }}
          />
        </label>
        <button
          type="button"
          className="mt-3 min-h-11 w-full rounded-sm border border-[var(--hairline)]"
          onClick={onCancel}
        >
          {t("common.cancel")}
        </button>
      </div>
    </Modal>
  );
}
