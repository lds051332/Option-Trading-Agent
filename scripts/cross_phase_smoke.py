"""Offline: desk -> Finch + actual web selection/form/storage -> Python group marks.

Run from the repo root with python -m scripts.cross_phase_smoke after installing web dependencies.
"""
import json
import subprocess
import tempfile
from math import exp, log, sqrt
from pathlib import Path
from statistics import NormalDist

from option_desk.config import Settings
from option_desk.finch.general_render import render_general_run
from option_desk.general.desk import trace_general_desk
from option_desk.general.earnings import calendar_evidence
from option_desk.general.profiles import PROFILES
from option_desk.general.screen import assemble_general_snapshot
from option_desk.general.validation import validate_general_request
from option_desk.positions.evaluate import RuleSettings
from option_desk.positions.groups import Group, mark_group
from option_desk.schemas import DeskRun
from tests.general_fixtures import synthetic_chain
from tests.phase2_general_vectors import AS_OF, CLOSES, RECEIVED_AT
from tests.test_finch_general_run import fixture_run

WEB = Path(__file__).resolve().parents[1] / "web"
BUNDLE = """
const {buildSync} = require('esbuild');
buildSync({stdin:{contents:process.argv[1],resolveDir:process.cwd()}, bundle:true,
  platform:'node', format:'cjs', outfile:process.argv[2], jsx:'automatic'});
"""
BRIDGE = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {selectedCandidate} from './src/generalDisplay';
import {candidateDraft} from './src/GroupForm';
import {strategyChoices} from './src/generalInput';
import {matchesGeneralResult} from './src/runCache';
import {decode, encode, realizedGroupPnl} from './src/positions/groups';
const drafts = JSON.parse(readFileSync(0,'utf8')).map(run=>{
  const {as_of, desk, snapshots:[s], view:v}=run;
  assert.ok(strategyChoices(v.direction).includes(v.requested_kind));
  const input={tickers:['NVDA'],cash:v.cash,riskBudget:v.risk_budget,direction:v.direction,
    language:run.language,requestedKind:v.requested_kind??undefined,holdings:v.holdings};
  assert.ok(matchesGeneralResult(input,run),desk.decisions[0].candidate_id);
  const d=desk.decisions[0], c=selectedCandidate(d,s);
  assert.ok(c,d.candidate_id);
  assert.equal(c.kind,input.requestedKind);
  const news=(action,tickers,expected_time=null)=>({...run,events:[{action,tickers,expected_time}]});
  assert.equal(matchesGeneralResult(input,news("skip",["NVDA"])),false,"ticker veto: "+c.kind);
  assert.equal(matchesGeneralResult(input,news("skip",[],run.as_of)),false,"market veto: "+c.kind);
  assert.ok(matchesGeneralResult(input,news("skip",["AMD"])));
  assert.ok(matchesGeneralResult(input,news("skip",["NVDA"],"2035-01-01")));
  const spread=c.kind.endsWith("_SPREAD")||c.kind.startsWith("IRON_");
  assert.equal(matchesGeneralResult(input,news("spread_only",["NVDA"])),spread,c.kind);
  const changed=structuredClone(run);
  changed.snapshots[0].calendar.earnings_dates=[c.legs[0].quote.expiry];
  if(["BULL_PUT_SPREAD","BEAR_CALL_SPREAD","CALENDAR","DIAGONAL","IRON_CONDOR","IRON_BUTTERFLY"].includes(c.kind))
    assert.equal(matchesGeneralResult(input,changed),false,"earnings: "+c.kind);
  if(["LONG_STRANGLE","LONG_STRADDLE"].includes(c.kind)){
    changed.view.require_earnings=true;
    assert.equal(matchesGeneralResult({...input,requireEarnings:true},changed),false,"unverified earnings");
  }
  assert.ok(matchesGeneralResult({...input,requestedKind:undefined},{...run,view:{...v,requested_kind:null}}) === !d.term_curves);
  const item={...candidateDraft(c),openedAt:as_of,id:c.candidate_id,status:'OPEN'};
  const restored=decode(JSON.parse(JSON.stringify(encode(item))));
  assert.deepEqual(restored,item);
  const {status,openedAt,...request}=restored;
  // Manual fills accept eight decimals. Synthetic Black-Scholes books have extra digits.
  const exit=c.legs.map(l=>Number((l.side==='long'?l.quote.bid:l.quote.ask).toFixed(8)));
  const realized=realizedGroupPnl(item,exit,0);
  if(d.payoff) {
    const bad=structuredClone(d);
    bad.payoff.points[0].pnl+=1;
    assert.equal(selectedCandidate(bad,s),undefined);
  }
  return {request,realized};
});
process.stdout.write(JSON.stringify(drafts));
"""


def sample(kind, direction):
    holdings = {"NVDA": dict(shares=200, cost_basis=118)} if direction == "hedge" else None
    _, view = validate_general_request(tickers=["NVDA"], direction=direction, requested_kind=kind,
                                       cash=50000, risk_budget=15000, holdings=holdings)
    if kind in PROFILES:
        regime = "high" if PROFILES[kind].family in ("credit", "iron") else "low"
        return fixture_run(view, "en", regime)
    settings = Settings(_env_file=None, output_language="en")
    snap = assemble_general_snapshot(
        ticker="NVDA", as_of=AS_OF, view=view, spot=100, settings=settings, n_tickers=1,
        quotes_by_expiry=synthetic_chain(ticker="NVDA", dtes=(35, 90)),
        calendar=calendar_evidence("NVDA", AS_OF, [], [], {}),
        closes=CLOSES["low" if kind == "PROTECTIVE_PUT" else "normal"])
    desk = trace_general_desk([snap], [], view, settings, None).output
    return DeskRun(as_of=AS_OF, fetched_at=RECEIVED_AT, cash=view.cash, view=view, snapshots=[snap],
                   desk=desk, events=[], mode="general", language="en")


def check_economics(run, c, marks):
    """Independent reference using normal CDF, intrinsic value and signed cash flows."""
    size = c.contracts * 100
    spot = run.snapshots[0].spot
    d = run.desk.decisions[0]
    legs = [(1 if l.side == "long" else -1, l.quote) for l in c.legs]
    entry = -sum(sign * q.mid for sign, q in legs)
    natural = sum(sign * (q.ask if sign > 0 else q.bid) for sign, q in legs)
    exit_cash = sum(sign * (q.bid if sign > 0 else q.ask) for sign, q in legs)
    assert abs(c.net_premium - entry) <= .000050001
    assert abs(marks["estimatedClosePnl"] - (entry + exit_cash) * size) <= .005001
    assert c.capital_required <= run.view.cash and (c.risk_required or c.max_loss) <= run.view.risk_budget

    def price(q, x, day):
        side = 1 if q.right == "C" else -1
        t = (q.expiry - day).days / 365
        if not t:
            return max(0, side * (x - q.strike))
        discount = exp(-.04 * t)
        if x == 0:
            return max(0, -side * q.strike * discount)
        sigma = q.iv * sqrt(t)
        z = (log(x / (q.strike * discount)) + sigma**2 / 2) / sigma
        cdf = NormalDist().cdf
        return side * (x * cdf(side * z) - q.strike * discount * cdf(side * (z - sigma)))

    def value(x, day):
        stock = x - spot if c.hedge else 0
        return (stock + entry + sum(sign * price(q, x, day) for sign, q in legs)) * size

    if d.term_curves:
        near, far = (q for _, q in legs)
        reserve = (far.strike if near.right == "C" else near.strike) * size
        assert abs(c.assignment_cash - reserve) < .010001
        assert abs(c.capital_required - (reserve + natural * size)) < .010001
        assert abs(c.risk_required - max(natural, -entry) * size) < .010001
        assert abs(c.max_loss + entry * size) < .010001
        series = [(curve.date, curve.points) for curve in (d.term_curves.today, d.term_curves.front)]
    else:
        expiry = legs[0][1].expiry
        series = [(expiry, d.payoff.points)]
        minimum = min(value(x, expiry) for x in [0, *(q.strike for _, q in legs)])
        assert abs(c.max_loss + minimum) <= .005001
        if c.hedge:
            assert abs(c.capital_required - max(0, natural) * size) < .010001
            assert abs(c.risk_required - max(-minimum, (spot - legs[0][1].strike + natural) * size)) < .010001
            for (_, q), bound in zip(legs, (c.hedge.floor_pnl, c.hedge.cap_pnl)):
                assert abs(bound - (q.strike - c.hedge.cost_basis + entry) * size) <= .005001
        else:
            worst = -minimum + (natural + entry) * size
            assert c.capital_required == c.risk_required and c.risk_required >= c.max_loss
            assert -.000001 <= c.risk_required - worst < .010001
    for day, points in series:
        for p in points:
            assert abs(p.pnl - value(p.spot, day)) <= .005001, (c.candidate_id, day, p)
    return sum(len(points) for _, points in series)


def main():
    cases = [(k, p.direction) for k, p in PROFILES.items()] + [
        ("CALENDAR", "neutral"), ("DIAGONAL", "bullish"), ("DIAGONAL", "bearish"),
        ("PROTECTIVE_PUT", "hedge"), ("COLLAR", "hedge")]
    runs = [sample(*case) for case in cases]
    payload = json.dumps([run.model_dump(mode="json") for run in runs]).encode()
    with tempfile.TemporaryDirectory() as folder:
        script = str(Path(folder) / "bridge.cjs")
        subprocess.run(["node", "-e", BUNDLE, BRIDGE, script], cwd=WEB, check=True)
        drafts = json.loads(subprocess.check_output(["node", script], input=payload, cwd=WEB))
    point_count = 0
    for run, draft in zip(runs, drafts, strict=True):
        decision, snap = run.desk.decisions[0], run.snapshots[0]
        group = Group.model_validate(draft["request"])
        c = next(item for item in snap.candidates if item.candidate_id == decision.candidate_id)
        assert group.strategy == c.kind == run.view.requested_kind and group.contracts == c.contracts
        report = render_general_run(run)
        assert "OPEN" in report and all(leg.quote.contract_id in report for leg in c.legs)
        marks = mark_group(group, snap.spot, [leg.quote for leg in c.legs], AS_OF, RuleSettings())
        assert marks["markPnl"] == 0 and marks["estimatedClosePnl"] == draft["realized"] <= 0
        point_count += check_economics(run, c, marks)
        if c.hedge:
            assert marks["combinedPnl"] == marks["stockPnl"] == (snap.spot - 118) * 200
    print(f"Repriced {point_count} P/L points independently")
    print(f"Validated {len(cases)} cross-phase cases across {len({r.view.requested_kind for r in runs})} strategies")


if __name__ == "__main__":
    main()
