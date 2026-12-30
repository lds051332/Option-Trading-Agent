import { useEffect, useState } from "react";
import { fetchPositionReplays, type PositionReplay } from "./api";
import { Icon } from "./Workspace";
import { generalKind, usd } from "./generalDisplay";
import { GroupCard } from "./GroupCard";
import { useI18n } from "./locale";
import { Link } from "./router";

export function PositionReplays() {
  const { t } = useI18n();
  const [cases, setCases] = useState<PositionReplay[]>([]);
  const [failed, setFailed] = useState(false);
  const [index, setIndex] = useState(0);
  const [day, setDay] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchPositionReplays(controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return;
        if (items.length) setCases(items);
        else setFailed(true);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, []);

  const current = cases[index];
  const frame = current?.steps[day];
  return (
    <div className="position-replay">
      <div className="page-heading">
        <div>
          <Link to="/replay" className="backlink">
            ← {t("replay.title")}
          </Link>
          <h1>{t("group.replay")}</h1>
          <p>{t("group.replayHint")}</p>
        </div>
      </div>
      {!frame ? (
        <p role="status">{t(failed ? "replay.loadFailed" : "replay.loading")}</p>
      ) : (
        <>
          <div className="replay-layout">
            <section className="panel">
              <div className="panel-head">
                <h2>
                  <Icon name="replay" />
                  {t("group.replayDates")}
                </h2>
              </div>
              <label className="fill-field">
                <span>{t("positions.strategy")}</span>
                <select
                  className="min-h-11 w-full rounded-sm border border-[var(--hairline)] bg-[var(--night)] px-3"
                  value={index}
                  onChange={(event) => {
                    setIndex(Number(event.target.value));
                    setDay(0);
                  }}
                >
                  {cases.map(({ position }, i) => (
                    <option value={i} key={position.id}>
                      {generalKind(position.strategy, t)}
                    </option>
                  ))}
                </select>
              </label>
              <div className="replay-dates" role="group" aria-label={t("group.replayDates")}>
                {current.steps.map(({ asOf }, i) => (
                  <button
                    type="button"
                    key={asOf}
                    aria-pressed={day === i}
                    className="min-h-11 rounded-sm border border-[var(--brass)] px-3 text-sm tabular-nums aria-pressed:bg-[var(--brass)] aria-pressed:text-[var(--night)]"
                    onClick={() => setDay(i)}
                  >
                    {asOf}
                  </button>
                ))}
              </div>
              <p className="mt-3 text-sm text-[var(--mute)]">{t("group.replayRules")}</p>
              <p className="mt-3 text-sm text-[var(--mute)]">{t("group.ruleHint")}</p>
              <Link to="/positions" className="text-action mt-4">
                {t("positions.title")} <Icon name="arrow" size={16} />
              </Link>
            </section>
            <div aria-live="polite">
              <p className="quality-kicker mb-2">
                {frame.asOf} · XYZ ·{" "}
                {t("payoff.spot", {
                  spot: frame.evaluation.underlyingSpot == null ? "—" : usd(frame.evaluation.underlyingSpot),
                })}
              </p>
              <GroupCard item={current.position} evaluation={frame.evaluation} />
            </div>
          </div>
        </>
      )}
    </div>
  );
}
