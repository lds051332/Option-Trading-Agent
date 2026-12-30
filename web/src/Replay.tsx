import { Icon } from "./Workspace";
import { CaseLibrary } from "./Home";
import { useEffect, useState } from "react";
import { AdSlot } from "./Ads";
import { fetchDemos, startReplay, type DemoSummary } from "./api";
import { applyEvent, StepCard } from "./Desk";
import { PayoffChart } from "./PayoffChart";
import type { MsgKey } from "./i18n";
import { useI18n } from "./locale";
import { Link } from "./router";
import type { DeskOutput, StreamEvent, TickerDecision, TimelineStep } from "./types";

type RewriteChange = {
  field: "action" | "structure" | "delta_bucket" | "contract_id";
  before: string;
  after: string;
  changed: boolean;
};

type Rewrite = {
  scenario: string;
  rule: string;
  changes: RewriteChange[];
};

const FIELD_KEY: Record<RewriteChange["field"], MsgKey> = {
  action: "replay.fieldAction",
  structure: "replay.fieldStructure",
  delta_bucket: "replay.fieldBucket",
  contract_id: "replay.fieldContract",
};

function prefersReducedMotion(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function wait(ms: number, signal: AbortSignal): Promise<void> {
  if (ms <= 0) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(resolve, ms);
    const onAbort = () => {
      window.clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    };
    if (signal.aborted) {
      onAbort();
      return;
    }
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

export function ReplayIndex({ general }: { general: boolean }) {
  const { t } = useI18n();
  return (
    <div className="replay-index">
      <div className="page-heading">
        <div>
          <h1>{t("replay.title")}</h1>
          <p>{t("replay.lead")}</p>
        </div>
      </div>
      {general && (
        <Link to="/replay/positions" className="panel replay-entry">
          <span className="book-icon">
            <Icon name="replay" size={26} />
          </span>
          <div>
            <h2>{t("group.replay")}</h2>
            <p>{t("group.replayHint")}</p>
          </div>
          <Icon name="arrow" />
        </Link>
      )}
      <CaseLibrary full />
      <AdSlot className="mt-8" />
    </div>
  );
}

export function ReplayPlayer({ scenario }: { scenario: string }) {
  const { t, lang } = useI18n();
  const [catalog, setCatalog] = useState<DemoSummary[]>([]);
  const [steps, setSteps] = useState<TimelineStep[]>([]);
  const [proposal, setProposal] = useState<DeskOutput | null>(null);
  const [stamped, setStamped] = useState<DeskOutput | null>(null);
  const [rewrite, setRewrite] = useState<Rewrite | null>(null);
  const [heading, setHeading] = useState<string>("");
  const [summary, setSummary] = useState<string>("");
  const [running, setRunning] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [runId, setRunId] = useState(0);

  useEffect(() => {
    let cancelled = false;
    fetchDemos()
      .then((items) => {
        if (cancelled) return;
        setCatalog(items);
        const match = items.find((item) => item.id === scenario);
        if (match) {
          setHeading(match.title);
          setSummary(match.summary);
        }
      })
      .catch(() => {
        /* the stream reports a missing scenario */
      });
    return () => {
      cancelled = true;
    };
  }, [scenario]);

  useEffect(() => {
    const controller = new AbortController();
    const gap = prefersReducedMotion() ? 0 : 320;

    async function play() {
      setRunning(true);
      setError(null);
      setSteps([]);
      setProposal(null);
      setStamped(null);
      setRewrite(null);
      let latest: TimelineStep[] = [];
      let finished = false;
      try {
        for await (const item of startReplay(scenario, { signal: controller.signal })) {
          if (controller.signal.aborted) return;
          if (item.type === "run_finished") {
            finished = true;
            break;
          }
          if (item.type === "run_error") throw new Error(item.message);
          if (item.type === "run_started") {
            const title = item.data.title;
            const blurb = item.data.summary;
            if (typeof title === "string") setHeading(title);
            if (typeof blurb === "string") setSummary(blurb);
          }
          if (item.type === "desk_done") {
            setProposal(item.data.proposal as DeskOutput);
            setStamped(item.data.desk as DeskOutput);
            setRewrite(item.data.rewrite as Rewrite);
          }
          latest = applyEvent(latest, item as StreamEvent);
          setSteps(latest);
          if (item.type !== "run_started") {
            await wait(gap, controller.signal);
          }
        }
        if (!finished && !controller.signal.aborted) setError(t("replay.loadFailed"));
      } catch (err) {
        if (controller.signal.aborted || (err instanceof Error && err.name === "AbortError")) return;
        setError(err instanceof Error ? err.message : t("replay.loadFailed"));
      } finally {
        if (!controller.signal.aborted) setRunning(false);
      }
    }

    void play();
    return () => controller.abort();
  }, [scenario, runId, t]);

  const current = catalog.find((item) => item.id === scenario);
  const title = heading || current?.title || scenario;

  return (
    <div className="article-wrap replay-page">
      <div className="page-heading">
        <div>
          <Link to="/replay" className="backlink">
            ← {t("replay.title")}
          </Link>
          <h1>{title}</h1>
        </div>
      </div>

      <section className="ticket mb-5 px-4 py-4 pl-7">
        <p className="font-[family-name:var(--font-mono)] text-[11px] tracking-[0.22em] text-[var(--brass)] uppercase">
          {current?.kicker ?? t("replay.recorded")}
          {running ? ` · ${t("replay.working")}` : ""}
        </p>
        <p className="mt-3 text-sm leading-relaxed text-[var(--mute)]">{summary || t("replay.lead")}</p>
        {!running ? (
          <button
            type="button"
            className="mt-3 min-h-11 px-1 text-sm text-[var(--brass)]"
            onClick={() => setRunId((value) => value + 1)}
          >
            {t("replay.again")}
          </button>
        ) : null}
      </section>

      <div className="flex flex-1 flex-col gap-4">
        {error ? (
          <p role="alert" className="text-sm text-[var(--skip)]">
            {error}
          </p>
        ) : null}
        {!running && !error && proposal && stamped && rewrite ? (
          <RewriteCard proposal={proposal} stamped={stamped} rewrite={rewrite} />
        ) : null}
        {steps.length > 0 && (
          <details className="run-trail" open={running}>
            <summary>
              {lang === "zh" ? "查看回放过程" : "Replay steps"} <Icon name="right" size={16} />
            </summary>
            {steps.map((step) => (
              <StepCard key={step.id} step={step} mode="put" />
            ))}
          </details>
        )}
      </div>

      {catalog.length > 1 ? (
        <nav className="mt-6 flex flex-col gap-2 border-t border-[var(--hairline)] pt-4">
          {catalog
            .filter((item) => item.id !== scenario)
            .map((item) => (
              <Link
                key={item.id}
                to={`/replay/${item.id}`}
                className="inline-flex min-h-11 items-center text-sm text-[var(--brass)]"
              >
                {item.title} →
              </Link>
            ))}
        </nav>
      ) : null}
    </div>
  );
}

function RewriteCard({
  proposal,
  stamped,
  rewrite,
}: {
  proposal: DeskOutput;
  stamped: DeskOutput;
  rewrite: Rewrite;
}) {
  const { t } = useI18n();
  const before = proposal.decisions[0];
  const after = stamped.decisions[0];
  const changed = rewrite.changes.filter((row) => row.changed);
  if (!before || !after) return null;

  return (
    <section className="ticket px-4 py-5 pl-7">
      <p className="font-[family-name:var(--font-mono)] text-[11px] tracking-[0.22em] text-[var(--brass)] uppercase">
        {t("replay.rewrite")}
      </p>
      <p className="mt-3 text-sm leading-relaxed text-[var(--chalk)]">{rewrite.rule}</p>
      <div className="replay-split mt-4">
        <Slip
          label={t("replay.model")}
          decision={before}
          struck={!after.contract_id && Boolean(before.contract_id)}
        />
        <p className="replay-arrow">{t("replay.arrow")}</p>
        <Slip label={t("replay.ruled")} decision={after} ruled struck={false} />
      </div>
      {changed.length ? (
        <dl className="mt-4 border-t border-[var(--hairline)] pt-3">
          <dt className="font-[family-name:var(--font-mono)] text-[11px] tracking-[0.16em] text-[var(--mute)] uppercase">
            {t("replay.changed")}
          </dt>
          {changed.map((row) => (
            <div key={row.field} className="mt-2 grid grid-cols-[5.5rem_1fr] gap-2 text-sm">
              <dt className="text-[var(--mute)]">{t(FIELD_KEY[row.field])}</dt>
              <dd className="min-w-0 font-[family-name:var(--font-mono)]">
                <span className="text-[var(--skip)] line-through">{row.before || t("replay.empty")}</span>
                <span className="mx-2 text-[var(--mute)]">→</span>
                <span className="text-[var(--brass)] break-all">{row.after || t("replay.empty")}</span>
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
      {stamped.portfolio_note ? (
        <p className="mt-4 text-xs leading-relaxed text-[var(--mute)]">{stamped.portfolio_note}</p>
      ) : null}
      {after.action === "OPEN" && after.payoff ? (
        <div className="mt-4">
          <p className="mb-2 font-[family-name:var(--font-mono)] text-[11px] tracking-[0.16em] text-[var(--mute)] uppercase">
            {t("replay.payoff")}
          </p>
          <PayoffChart ticker={after.ticker} payoff={after.payoff} />
        </div>
      ) : null}
    </section>
  );
}

function Slip({
  label,
  decision,
  struck,
  ruled = false,
}: {
  label: string;
  decision: TickerDecision;
  struck: boolean;
  ruled?: boolean;
}) {
  const { t } = useI18n();
  const open = decision.action === "OPEN";
  return (
    <article className={`replay-slip ${ruled ? "is-ruled" : ""} ${open ? "" : "is-skip"}`}>
      <p className="font-[family-name:var(--font-mono)] text-[11px] tracking-[0.16em] text-[var(--mute)] uppercase">
        {label}
      </p>
      <div className="mt-3 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-[family-name:var(--font-mono)] text-xs text-[var(--mute)]">
            {decision.ticker}
            {decision.structure ? ` · ${decision.structure}` : ""}
            {decision.delta_bucket ? ` · ${decision.delta_bucket}` : ""}
          </p>
          <p
            className={`mt-1 break-all font-[family-name:var(--font-mono)] text-sm ${
              struck ? "text-[var(--skip)] line-through" : "text-[var(--chalk)]"
            }`}
          >
            {decision.contract_id || t("replay.empty")}
          </p>
        </div>
        <span className={`stamp shrink-0 ${open ? "stamp-open" : "stamp-skip"}`}>{decision.action}</span>
      </div>
      <p className="mt-3 text-sm leading-relaxed text-[var(--chalk)]">{decision.why}</p>
    </article>
  );
}
