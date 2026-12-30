import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "./router";
import { previewDate } from "./preview";
import { createPortal } from "react-dom";
import { generalKind, usd } from "./generalDisplay";
import { useI18n } from "./locale";
import type { GeneralKind, StrategyCandidate, TickerDecision, TickerSnapshot } from "./types";
import { closeGroup, saveGroup, StorageError, type Fill, type GroupDraft, type GroupPosition, type PositionEvaluation } from "./positions";
import { isHedge, isTerm, shapes, validateGroup } from "./positions/groups";

function today() {
  const sample = previewDate();
  if (sample) return sample;
  const d = new Date();
  return new Date(d.getTime() - 60000*d.getTimezoneOffset()).toISOString().slice(0,10);
}

export function candidateDraft(c: StrategyCandidate): GroupDraft {
  return {ticker:c.ticker, strategy:c.kind as GeneralKind, contracts:c.contracts, openedAt:today(),
    ...(c.hedge ? {shares:c.shares_required,costBasis:c.hedge.cost_basis} : {}),
    legs:c.legs.map(({side,right,quote:q}) => ({side,right,expiry:q.expiry,strike:q.strike,entryPremium:q.mid}))};
}

// A Wheel spread is the same two-leg position as a General bull put spread.
// Take the individual mids from the verified bucket, not the combination credit.
export function wheelSpreadDraft(d: TickerDecision, snapshot?: TickerSnapshot): GroupDraft | null {
  if (d.action !== "OPEN" || d.structure !== "BULL_PUT_SPREAD" || !d.delta_bucket ||
      !snapshot || snapshot.ticker !== d.ticker || snapshot.mode !== "put") return null;
  const spread = snapshot.buckets[d.delta_bucket]?.spread;
  if (!spread || spread.short.contract_id !== d.contract_id || spread.contracts !== d.payoff?.contracts) return null;
  const draft: GroupDraft = {
    ticker: d.ticker, strategy: "BULL_PUT_SPREAD", contracts: spread.contracts, openedAt: today(),
    legs: [spread.short, spread.long].map((q,i) => ({
      side: i ? "long" : "short", right: "P", expiry: q.expiry, strike: q.strike, entryPremium: q.mid,
    })),
  };
  try { validateGroup(draft); } catch { return null; }
  return draft;
}

export function GroupRecordButton({ initial }: { initial: GroupDraft }) {
  const { t } = useI18n();
  const [record, setRecord] = useState(false);
  const [saved, setSaved] = useState(false);
  if (saved)
    return (
      <p role="status" className="mt-4 text-sm">
        {t("positions.saved")} ·{" "}
        <Link to="/positions" className="text-[var(--brass)]">
          {t("positions.viewPositions")} →
        </Link>
      </p>
    );
  return (
    <div className="group-actions">
      <button type="button" onClick={() => setRecord(true)}>
        {t("desk.addToPositions")}
      </button>
      {record && (
        <GroupForm
          initial={initial}
          suggested
          cancel={() => setRecord(false)}
          saved={() => {
            setRecord(false);
            setSaved(true);
          }}
        />
      )}
    </div>
  );
}

function Sheet({title, submit, cancel, children, action, error, confirm}: {
  title:string; action:string; submit:(data: FormData)=>void; cancel:()=>void;
  children:ReactNode; error:string; confirm?:boolean;
}) {
  const {t} = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  },[]);
  function send(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    submit(new FormData(e.currentTarget));
  }
  return createPortal(<dialog ref={dialog} className="group-dialog" aria-label={title} onCancel={cancel}>
    <form className="ticket fill-sheet" onSubmit={send}>
      <header className="fill-sheet-head"><h2 className="font-semibold">{title}</h2></header>
      <div className="fill-sheet-body">{children}</div>
      <div className="fill-sheet-foot">
        {error && <p className="mb-2 text-sm text-[var(--skip)]" role="alert">{error}</p>}
        {confirm && <label className="fill-confirm"><input type="checkbox" required />{t("group.opened")}</label>}
        <div className="fill-actions">
          <button className="ghost" type="button" onClick={cancel}>{t("common.cancel")}</button>
          <button className="stamp-save" type="submit">{action}</button>
        </div>
      </div>
    </form>
  </dialog>,document.body);
}

type Callbacks = { cancel:()=>void; saved:()=>void };
const numeric = {type:"number", step:"any", min:0, max:1e9, required:true} as const;

export function GroupForm({initial, cancel, saved, suggested}: Callbacks & {
  initial?:GroupDraft | GroupPosition; suggested?:boolean;
}) {
  const {t} = useI18n();
  const [kind,setKind] = useState<GeneralKind>(initial?.strategy ?? "BULL_CALL_SPREAD");
  const [right,setRight] = useState(initial?.legs[0]?.right ?? "C");
  const [count,setCount] = useState(String(initial?.contracts ?? 1));
  const [error,setError] = useState("");
  const editing = initial && "id" in initial;
  const term = isTerm(kind);
  const shape = term && right==="P" ? "-P+P" : shapes[kind];
  const labels = shape.match(/../g)!;
  const original = kind === initial?.strategy && (!term || right === initial.legs[0].right) ? initial : undefined;
  function submit(data:FormData) {
    const num = (key:string) => data.get(key) ? Number(data.get(key)) : NaN;
    const legs:Fill[] = labels.map((code,i) => ({
      side:code[0] === "+" ? "long" : "short", right:code[1] === "P" ? "P" : "C",
      expiry:String(data.get(term && i ? "far" : "expiry")),
      strike:num("strike"+i), entryPremium:num("price"+i),
    }));
    const draft: GroupDraft = {ticker:String(data.get("ticker")).trim().toUpperCase(),strategy:kind,contracts:num("count"),
      openedAt:String(data.get("opened")), note:String(data.get("note")).trim() || undefined, legs,
      ...(isHedge(kind) ? {shares:num("shares"),costBasis:num("cost")} : {})};
    try { validateGroup(draft); }
    catch { setError(t("group.invalid")); return; }
    try { saveGroup(draft,editing ? initial.id : undefined); saved(); }
    catch { setError(t("group.failure")); }
  }
  return <Sheet title={t(editing ? "positions.editTitle" : "group.add")} action={t("positions.save")}
    submit={submit} cancel={cancel} confirm={suggested} error={error}>
    <p className="fill-field-span fill-sheet-hint">{suggested ? t("positions.draftHint") : t("group.hint")}</p>
    <label className="fill-field fill-field-span"><span>{t("positions.strategy")}</span>
      <select value={kind} disabled={!!initial} onChange={e=>{setKind(e.target.value as GeneralKind);setError("");}}>
        {(Object.keys(shapes) as GeneralKind[]).map(s=><option key={s} value={s}>{generalKind(s,t)}</option>)}
      </select></label>
    <label className="fill-field"><span>{t("positions.ticker")}</span>
      <input name="ticker" required maxLength={10} pattern="[a-zA-Z][a-zA-Z.]{0,9}" readOnly={!!initial} defaultValue={initial?.ticker} /></label>
    <label className="fill-field"><span>{t("group.groups")}</span>
      <input name="count" type="number" required min={1} max={50} step={1} value={count} onChange={e=>setCount(e.target.value)}/></label>
    <label className="fill-field"><span>{t("positions.openedAt")}</span>
      <input name="opened" type="date" required defaultValue={initial?.openedAt.slice(0,10) ?? today()} max={today()}/></label>
    <label className="fill-field"><span>{t(term ? "group.front" : "positions.expiry")}</span>
      <input name="expiry" type="date" required defaultValue={initial?.legs[0].expiry}/></label>
    {term && <>
      <label className="fill-field"><span>{t("group.right")}</span>
        <select disabled={!!initial} value={right} onChange={e=>setRight(e.target.value === "P" ? "P" : "C")}>
          <option value="C">Call</option><option value="P">Put</option></select></label>
      <label className="fill-field"><span>{t("group.back")}</span><input name="far" type="date" required defaultValue={original?.legs[1].expiry}/></label>
    </>}
    {isHedge(kind) && <>
      <label className="fill-field"><span>{t("positions.shares")}</span>
        <input name="shares" type="number" min={100} step={100} required defaultValue={initial?.shares}/></label>
      <label className="fill-field"><span>{t("positions.costBasis")}</span><input name="cost" {...numeric} defaultValue={initial?.costBasis}/></label>
      <p className="fill-field-span fill-sheet-hint">{t("group.hedge",{n:Number(count)*100})}</p></>}
    {labels.map((code,i)=><fieldset key={kind+code+i} className="group-leg fill-field-span">
      <legend className={code[0] === "+" ? "text-[var(--open)]" : "text-[var(--brass)]"}>
        {t("group.leg",{n:i+1})} · {t(code[0] === "+" ? "general.long" : "general.short")} {code[1]==="C" ? "Call" : "Put"}
        {term && " · "+t(i ? "group.back" : "group.front")}</legend>
      <label className="fill-field"><span>{t("positions.strike")}</span>
        <input {...numeric} name={"strike"+i} defaultValue={original?.legs[i]?.strike}/></label>
      <label className="fill-field"><span>{t("group.fill")}</span>
        <input {...numeric} name={"price"+i} defaultValue={original?.legs[i]?.entryPremium}/></label>
    </fieldset>)}
    <label className="fill-field fill-field-span"><span>{t("positions.note")}</span>
      <input name="note" maxLength={1000} defaultValue={initial?.note}/></label>
  </Sheet>;
}

export function CloseGroupForm({item, evaluation, saved, cancel}:Callbacks & {
  item:GroupPosition; evaluation?:PositionEvaluation;
}) {
  const {t}=useI18n();
  const [error,setError] = useState("");
  function submit(data: FormData) {
    const prices=item.legs.map((_,i)=>Number(data.get("close"+i)));
    try { closeGroup(item.id,prices,Number(data.get("fees")),today()); saved(); }
    catch (e) { setError(t(e instanceof StorageError ? "group.failure" : "group.invalid")); }
  }
  return <Sheet title={item.ticker+" · "+t("group.close")} action={t("positions.confirmClose")}
    submit={submit} cancel={cancel} error={error}>
    <p className="fill-field-span fill-sheet-hint">{t("group.closeHint")} {item.shares && t("group.hedge",{n:item.shares})}</p>
    {item.legs.map((l,i)=><label className="fill-field fill-field-span" key={i}>
      <span>{t(l.side==="long"?"general.short":"general.long")} {item.contracts} × {l.right}{l.strike} · {l.expiry}</span>
      <input {...numeric} name={"close"+i} placeholder={evaluation?.legMarks?.[i] ?
        t("positions.estimatedClose")+" "+usd(evaluation.legMarks[i].exitPrice,4) : t("positions.actualClose")}/>
    </label>)}
    <label className="fill-field fill-field-span"><span>{t("positions.fees")}</span>
      <input {...numeric} step={.01} name="fees" defaultValue="0"/></label>
  </Sheet>;
}
