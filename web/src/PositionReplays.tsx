import { useEffect, useState } from "react";
import { fetchPositionReplays, type PositionReplay } from "./api";
import { BrandLockup } from "./Brand";
import { generalKind, usd } from "./generalDisplay";
import { GroupCard } from "./GroupCard";
import { LangSwitch, useI18n } from "./locale";
import { Link } from "./router";

export function PositionReplays() {
  const { t } = useI18n();
  const [cases, setCases] = useState<PositionReplay[]>([]);
  const [failed, setFailed] = useState(false);
  const [index, setIndex] = useState(0);
  const [day, setDay] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchPositionReplays(controller.signal).then(items => {
      if (controller.signal.aborted) return;
      if (items.length) setCases(items);
      else setFailed(true);
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    });
    return () => controller.abort();
  }, []);

  const current = cases[index];
  const frame = current?.steps[day];
  return <main className="mx-auto flex min-h-dvh max-w-2xl flex-col gap-4 px-4 py-5">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <BrandLockup title={t("group.replay")} />
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <LangSwitch />
        <Link to="/positions" className="py-3 text-[var(--brass)]">{t("positions.title")}</Link>
        <Link to="/replay" className="py-3">{t("replay.title")}</Link>
      </div>
    </header>
    <p className="text-sm leading-relaxed text-[var(--mute)]">{t("group.replayHint")}</p>
    {!frame ? <p role="status">{t(failed ? "replay.loadFailed" : "replay.loading")}</p> : <>
      <section className="ticket px-4 py-5 pl-7">
        <label className="fill-field">
          <span>{t("positions.strategy")}</span>
          <select className="min-h-11 w-full rounded-sm border border-[var(--hairline)] bg-[var(--night)] px-3" value={index} onChange={event => { setIndex(Number(event.target.value)); setDay(0); }}>
            {cases.map(({position}, i) => <option value={i} key={position.id}>
              {generalKind(position.strategy, t)}
            </option>)}
          </select>
        </label>
        <div className="mt-4 flex flex-wrap gap-2" role="group" aria-label={t("group.replayDates")}>
          {current.steps.map(({asOf}, i) => <button type="button" key={asOf} aria-pressed={day === i}
            className="min-h-11 rounded-sm border border-[var(--brass)] px-3 text-sm tabular-nums aria-pressed:bg-[var(--brass)] aria-pressed:text-[var(--night)]"
            onClick={() => setDay(i)}>{asOf}</button>)}
        </div>
        <p className="mt-3 text-sm text-[var(--mute)]">{t("group.replayRules")}</p>
      </section>
      <div aria-live="polite">
        <p className="quality-kicker mb-2">{frame.asOf} · XYZ · {t("payoff.spot", {
          spot: frame.evaluation.underlyingSpot == null ? "—" : usd(frame.evaluation.underlyingSpot),
        })}</p>
        <GroupCard item={current.position} evaluation={frame.evaluation} />
      </div>
      <p className="text-sm leading-relaxed text-[var(--mute)]">{t("group.ruleHint")}</p>
    </>}
  </main>;
}
