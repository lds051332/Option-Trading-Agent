"""Offline: desk -> Finch + actual web selection/form/storage -> Python group marks.

Run from the repo root with python -m scripts.cross_phase_smoke after installing web dependencies.
"""
import json
import subprocess
import tempfile
from pathlib import Path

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
import {matchesGeneralResult} from './src/runCache';
import {decode, encode, realizedGroupPnl} from './src/positions/groups';
const drafts = JSON.parse(readFileSync(0,'utf8')).map(run=>{
  const {as_of, desk, snapshots:[s], view:v}=run;
  const requestKind=['CALENDAR','DIAGONAL','COLLAR','PROTECTIVE_PUT'].includes(v.requested_kind);
  // The public Web form only sends an explicit kind for spreads across months and hedges.
  if(!requestKind) v.requested_kind=null;
  const input={tickers:['NVDA'],cash:v.cash,riskBudget:v.risk_budget,direction:v.direction,
    language:run.language,requestedKind:v.requested_kind??undefined,holdings:v.holdings};
  assert.ok(matchesGeneralResult(input,run),desk.decisions[0].candidate_id);
  const d=desk.decisions[0], c=selectedCandidate(d,s);
  assert.ok(c,d.candidate_id);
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
    for run, draft in zip(runs, drafts, strict=True):
        decision, snap = run.desk.decisions[0], run.snapshots[0]
        group = Group.model_validate(draft["request"])
        c = next(item for item in snap.candidates if item.candidate_id == decision.candidate_id)
        assert group.strategy == c.kind == run.view.requested_kind and group.contracts == c.contracts
        report = render_general_run(run)
        assert "OPEN" in report and all(leg.quote.contract_id in report for leg in c.legs)
        marks = mark_group(group, snap.spot, [leg.quote for leg in c.legs], AS_OF, RuleSettings())
        assert marks["markPnl"] == 0 and marks["estimatedClosePnl"] == draft["realized"] <= 0
        if c.hedge:
            assert marks["combinedPnl"] == marks["stockPnl"] == (snap.spot - 118) * 200
    print(f"Validated {len(cases)} cross-phase cases across {len({r.view.requested_kind for r in runs})} strategies")


if __name__ == "__main__":
    main()
