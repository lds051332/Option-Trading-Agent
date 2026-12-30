// Run from web: node --test tests/runCache.test.cjs (uses the installed TypeScript, no browser or network).
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const { mkdtempSync, realpathSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { basename, dirname, join, resolve } = require('node:path');
const { test, before, beforeEach, after } = require('node:test');

const root = resolve(__dirname, '..');
const temp = realpathSync(tmpdir());
let out, cache, storage;

before(() => {
  out = mkdtempSync(join(temp, 'option-desk-cache-'));
  execFileSync(process.execPath, [require.resolve('typescript/bin/tsc'),
    '--module', 'commonjs', '--target', 'es2022', '--skipLibCheck', '--strict',
    '--outDir', out, 'src/runCache.ts'], { cwd: root, stdio: 'inherit' });
  cache = require(join(out, 'runCache.js'));
});

beforeEach(() => {
  storage = new Map();
  globalThis.window = {
    localStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
  };
});

after(() => {
  delete globalThis.window;
  if (out && dirname(out) === temp && basename(out).startsWith('option-desk-cache-') && realpathSync(out) === out) {
    rmSync(out, { recursive: true, force: true });
  }
});

const running = { id: 'news', type: 'news', status: 'running', message: 'Waiting' };
const savedAt = '2026-12-01T20:00:00.000Z';
const completed = (ticker, mode) => [
  { id: `screen:${ticker}`, ticker, type: 'screen', status: 'done', message: 'Screened',
    snapshot: { ticker, mode, spot: 100, iv_context: {regime:"low"}, as_of: '2026-12-01', fetched_at: savedAt, buckets: {},
      candidates: [], notes: [], calendar: { ticker, earnings_status:"not_reported", earnings_sources:["calendar","earnings_dates"], hard_skip: false, hard_reasons: [],
        earnings_dates: [], fomc_dates: [], soft_macros: [], holding_start: '2026-12-01', holding_end: '2027-01-05' } } },
  { id: 'desk', type: 'desk', status: 'done', message: 'Decision ready', warnings: [],
    desk: { decisions: [{ ticker, action: 'SKIP', structure: null, delta_bucket: null, contract_id: null,
      candidate_id: null, assignment_ok: true, why: 'No eligible option quotes.', premium_tradeoff: null, payoff: null }],
      portfolio_note: '', used_llm: false } },
];
const oldSteps = (ticker, mode) => [running, ...completed(ticker, mode)];
const generalKey = 'option-desk:last-run:v2:general:book:en';
const putKey = 'option-desk:last-run:v2:put:en';
const callKey = 'option-desk:last-run:v2:call:zh';
const oldGeneral = {
  v: 2, mode: 'general', language: 'en', tickers: ['NVDA'], direction: 'bullish',
  cash: 50_000, riskBudget: 2000, targetPrice: 150, userPrompt: null, error: null,
  steps: oldSteps('NVDA', 'general'), savedAt,
};
const oldPut = {
  v: 2, mode: 'put', language: 'en', ticker: 'AMD', delta: .2, cash: 20_000,
  shares: 0, costBasis: 0, userPrompt: null, error: null, steps: oldSteps('AMD', 'put'), savedAt,
};
const oldCall = { ...oldPut, mode: 'call', language: 'zh', ticker: 'AAPL', shares: 100, costBasis: 175,
  steps: oldSteps('AAPL', 'call') };
const seed = (key, record) => storage.set(key, JSON.stringify(record));

test('pre-P2 General v2 input and completed timeline survive restore', () => {
  seed(generalKey, oldGeneral);
  const restored = cache.loadGeneralCachedRun('en');
  assert.ok(restored);
  // Future optional fields may be defaulted on a valid legacy record; compare the old fields only.
  for (const [key, value] of Object.entries(oldGeneral)) {
    assert.deepEqual(restored[key], key === 'steps' ? completed('NVDA', 'general') : value);
  }
  assert.equal(cache.loadGeneralCachedRun('zh'), null);
  assert.equal(cache.loadCachedRun('put', 'en'), null);
});

test('legacy Wheel v2 Put and Call restore separately and keep their inputs', () => {
  seed(putKey, oldPut);
  seed(callKey, oldCall);
  assert.deepEqual(cache.loadCachedRun('put', 'en'), { ...oldPut, steps: completed('AMD', 'put') });
  assert.deepEqual(cache.loadCachedRun('call', 'zh'), { ...oldCall, steps: completed('AAPL', 'call') });
  assert.equal(cache.loadCachedRun('call', 'en'), null);
  assert.equal(cache.loadCachedRun('put', 'zh'), null);
  assert.equal(cache.loadGeneralCachedRun('en'), null);
});

test('a payload in the wrong v2 mode or language slot is not restored', () => {
  seed(putKey, oldCall);
  seed(generalKey, { ...oldGeneral, language: 'zh' });
  assert.equal(cache.loadCachedRun('put', 'en'), null);
  assert.equal(cache.loadGeneralCachedRun('en'), null);
  seed(generalKey, oldPut);
  assert.equal(cache.loadGeneralCachedRun('en'), null);
});

test('an inconsistent General target discards only that General record', () => {
  seed(generalKey, { ...oldGeneral, tickers: ['NVDA', 'AMD'] });
  seed(putKey, oldPut);
  seed(callKey, oldCall);
  assert.equal(cache.loadGeneralCachedRun('en'), null);
  assert.equal(storage.has(generalKey), false);
  assert.deepEqual(cache.loadCachedRun('put', 'en'), { ...oldPut, steps: completed('AMD', 'put') });
  assert.deepEqual(cache.loadCachedRun('call', 'zh'), { ...oldCall, steps: completed('AAPL', 'call') });
});

test('corrupt or entirely unfinished old cache is not displayed', () => {
  storage.set(generalKey, '{unparseable');
  seed(putKey, { ...oldPut, steps: [running] });
  assert.equal(cache.loadGeneralCachedRun('en'), null);
  assert.equal(cache.loadCachedRun('put', 'en'), null);
});

test('earnings, direction and target must agree and a final decision must exist', () => {
  const base = { ...oldGeneral, direction: 'volatile', targetPrice: undefined, requireEarnings: true };
  seed(generalKey, base);
  assert.equal(cache.loadGeneralCachedRun('en').requireEarnings, true);
  for (const bad of [{ direction: 'neutral' }, { targetPrice: 10 }, { requireEarnings: 1 },
                     { direction: 'hedge' }, { steps: [oldGeneral.steps[1]] }]) {
    seed(generalKey, { ...base, ...bad });
    assert.equal(cache.loadGeneralCachedRun('en'), null);
  }
});

test('invalid directions, damaged JSON and unverified OPEN details evict only General', () => {
  seed(putKey, oldPut);
  seed(callKey, oldCall);
  const steps = completed('NVDA', 'general');
  const id = 'incomplete';
  steps[0].snapshot.candidates.push({ ticker: 'NVDA', candidate_id: id, legs: [{}] });
  Object.assign(steps[1].desk.decisions[0], { action: 'OPEN', candidate_id: id });
  for (const raw of [JSON.stringify({ ...oldGeneral, steps }),
                     JSON.stringify({ ...oldGeneral, direction: 'other' }), '{broken']) {
    storage.set(generalKey, raw);
    assert.equal(cache.loadGeneralCachedRun('en'), null);
    assert.equal(storage.has(generalKey), false);
    assert.equal(storage.get(putKey), JSON.stringify(oldPut));
    assert.equal(storage.get(callKey), JSON.stringify(oldCall));
  }
});

test('General OPEN requires chart and position to agree on all financial fields', () => {
  const steps = completed('NVDA', 'general');
  const candidate = { ticker: 'NVDA', candidate_id: 'NVDA-LONG_CALL-standard-20270105',
    kind: 'LONG_CALL', variant: 'standard', contracts: 1, multiplier: 100,
    net_premium: -2.005, max_profit: null, max_loss: 200.50, capital_required: 201, risk_required: 201, breakevens: [102.005],
    legs: [{ side: 'long', ratio: 1, right: 'C', quote: { ticker: 'NVDA', right: 'C',
      strike: 100, quote_source: 'nbbo', contract_id: 'NVDA-C100', dte: 35, expiry: '2027-01-05', bid: 2, ask: 2.01, mid: 2.005 } }] };
  const payoff = { kind: candidate.kind, short_strike: 100, long_strike: 100, breakeven: 102.005,
    pnl_at_spot: -200.5, contracts: 1, expiry: '2027-01-05', dte: 35, spot: 100,
    credit_per_share: -2.005, max_loss: 200.50, loss_limited: true, max_profit: null,
    max_profit_unbounded: true, breakevens: [102.005], x_min: 95, x_max: 105,
    points: [{spot: 95, pnl: -200.50}, {spot: 100, pnl: -200.50}, {spot: 102.005, pnl: 0}, {spot: 105, pnl: 299.50}] };
  const load = (change, chart, contract_id = 'NVDA-C100') => {
    steps[0].snapshot.candidates = [{...candidate, ...change}];
    Object.assign(steps[1].desk.decisions[0], { action: 'OPEN', contract_id, candidate_id: candidate.candidate_id,
      payoff: {...payoff, ...chart} });
    seed(generalKey, { ...oldGeneral, steps });
    return cache.loadGeneralCachedRun('en');
  };
  assert.ok(load({}, {}));
  seed(generalKey, { ...oldGeneral, steps, direction: "bearish" });
  assert.equal(cache.loadGeneralCachedRun("en"), null);
  const run = {mode:"general", language:"en", cash:50000, as_of:"2026-12-01",
    view:{cash:50000, risk_budget:2000, direction:"bullish", target_price:150},
    snapshots:[steps[0].snapshot], events:[], desk:steps[1].desk};
  assert.ok(cache.matchesGeneralResult(oldGeneral, run));
  for (const [riskBudget, valid] of [[200.50, false], [200.99, false], [201, true]]) {
    assert.equal(cache.matchesGeneralResult({...oldGeneral, riskBudget},
      {...run, view: {...run.view, risk_budget: riskBudget}}), valid);
  }
  const blocked = {action:"skip",tickers:["NVDA"],expected_time:null};
  assert.equal(cache.matchesGeneralResult(oldGeneral,{...run,events:[blocked]}),false);
  const scout = {id:"scout",type:"scout",message:"news",status:"done", events:[blocked]};
  seed(generalKey,{...oldGeneral,steps:[...steps,scout]});
  assert.equal(cache.loadGeneralCachedRun("en"),null);
  const high = structuredClone(run);
  high.snapshots[0].iv_context.regime = "high";
  assert.equal(cache.matchesGeneralResult(oldGeneral,high),false);
  for (const patch of [{cash:5000}, {language:"zh"}, {as_of:"2026-12-02"}, {snapshots:[]},
                       {view:{...run.view,risk_budget:100}}, {view:{...run.view,direction:"bearish"}},
                       {view:{...run.view,target_price:100}}, {snapshots:[...run.snapshots,...run.snapshots]}]) {
    assert.equal(cache.matchesGeneralResult(oldGeneral,{...run,...patch}),false);
  }
  assert.equal(cache.matchesGeneralResult({...oldGeneral,riskBudget:100},
    {...run,view:{...run.view,risk_budget:100}}), false);
  assert.equal(load({}, {}, 'another-contract'), null);
  assert.equal(load({}, {}, null), null);
  assert.equal(load({}, {points: payoff.points.map((pt,i) => i ? pt : {...pt, pnl: 800})}), null);
  assert.equal(load({}, {pnl_at_spot: 0}), null);
  assert.equal(load({legs: [{...candidate.legs[0], quote: {...candidate.legs[0].quote, strike: 99}}]}, {}), null);
  // Matching summary fields are insufficient when both understate risk.
  // Midpoint payoff and the risk charged at the ask are independently checked.
  assert.equal(load({capital_required: 200.50, risk_required: 200.50}, {}), null);
  assert.equal(load({risk_required: undefined}, {}), null);
  assert.equal(load({risk_required: 200.99}, {}), null);
  assert.equal(load({capital_required: 50, max_loss: 50}, {max_loss: 50}), null);
  for (const chart of [{credit_per_share: 2}, {max_profit: 100}, {max_profit_unbounded: false},
                       {loss_limited: false}, {spot: 105}, {points: [null]}]) {
    assert.equal(load({}, chart), null);
  }
  for (const change of [{capital_required: 10}, {multiplier: 10}, {contracts: 51}]) {
    assert.equal(load(change, {contracts: change.contracts ?? 1}), null);
  }
});

test('Time spread cache checks both expiries, common grid, risk and exercise reserve', () => {
  const steps = completed('NVDA', 'general');
  const id = 'NVDA-CALENDAR-standard-near-far';
  const leg = (side, contract_id, expiry, dte, mid) => ({ side, ratio: 1, right: 'C', quote: {
    ticker: 'NVDA', right: 'C', contract_id, strike: 100, expiry, dte, mid, bid: mid-.05, ask: mid+.05,
    iv:.4, iv_source:'chain', quote_source:'nbbo', delta:.5, spread_pct:.1/mid } });
  const c = { candidate_id: id, ticker:'NVDA', kind:'CALENDAR', variant:'standard', contracts:1, multiplier:100,
    net_premium:-2, capital_required:10210, assignment_cash:10000, risk_required:210, max_loss:200, max_profit:null,
    term_iv_ratio:1.1, breakevens:[], legs:[leg('short','near','2027-01-05',35,3),leg('long','far','2027-03-01',90,5)] };
  // Independently calculated Black-Scholes values, both series on their shared root grid.
  const xs = [60,86.64992480430551,88.8385891070983,100,116.01050665307949,121.41073762442576,140];
  const curve = (date, values, start, end) => ({ date, points:xs.map((spot,i)=>({spot,pnl:values[i]})),
    breakevens:[xs[start],xs[end]] });
  const term = {kind:c.kind,candidate_id:id,contracts:1,spot:100,far_expiry:'2027-03-01',
    risk_free_rate:.04,dividend_yield:0,
    today:curve('2026-12-01',[-197.15,0,30.01,124.99,46.08,0,-103.18],1,5),
    front:curve('2027-01-05',[-199.82,-51.27,0,447.48,0,-60.46,-131.12],2,4)};
  steps[0].snapshot.candidates.push(c);
  Object.assign(steps[1].desk.decisions[0], {action:'OPEN',candidate_id:id,contract_id:'near',term_curves:term});
  const data = {...oldGeneral, steps, direction:'neutral', requestedKind:'CALENDAR', targetPrice:undefined};
  seed(generalKey, data);
  assert.ok(cache.loadGeneralCachedRun('en'));
  for (const mutate of [
    (r,c,t) => t.front.points[0].pnl = -12345, (r,c,t) => t.today.points[3].pnl += .01,
    (r,c,t) => t.dividend_yield = .015, (r,c,t) => delete t.risk_free_rate,
    (r,c,t) => t.today.points[2].pnl = 0, (r,c,t) => t.front.breakevens.pop(),
    (r,c,t) => t.front.breakevens = [],
    (r, c, t) => t.front.date = t.far_expiry, (r,c,t) => t.today.points[0].spot = 50,
    (r,c,t) => t.front.breakevens = [101], (r,c,t) => t.contracts = 2,
    (r,c) => c.legs[0].quote.ask = .01, (r,c) => c.legs[1].quote.iv = 0,
    (r,c) => c.legs[1].quote.quote_source = 'last', r => r.steps[1].desk.decisions[0].contract_id = 'far',
    (r,c,t) => t.front.breakevens.push(95), (r,c,t) => t.front.points[1].pnl = 10000,
    r => r.riskBudget = 209.99, (r,c) => c.risk_required = 200, (r,c) => delete c.risk_required,
    (r,c) => c.assignment_cash = 1, (r,c) => c.max_loss = 1, r => r.cash = 10000,
    r => r.direction = 'bullish', r => delete r.requestedKind,
  ]) {
    const row = structuredClone(data);
    mutate(row, row.steps[0].snapshot.candidates[0], row.steps[1].desk.decisions[0].term_curves);
    seed(generalKey, row);
    assert.equal(cache.loadGeneralCachedRun('en'), null);
  }
});

test('Hedge cache cannot silently change a position or mismatch shares and cost', () => {
  const data = { ...oldGeneral, targetPrice:undefined, direction:'hedge',
    holdings: { NVDA: {shares:100,cost_basis:90} }, steps:completed('NVDA','general') };
  seed(generalKey, data);
  assert.ok(cache.loadGeneralCachedRun('en'));
  for (const holdings of [undefined, {AMD:{shares:100,cost_basis:90}}, {NVDA:{shares:150,cost_basis:90}},
                          {NVDA:{shares:100,cost_basis:-1}}]) {
    seed(generalKey, {...data,holdings});
    assert.equal(cache.loadGeneralCachedRun('en'), null);
  }
});


test('Stock protection cache checks every payoff point, including the cost and spot anchors', () => {
  const steps = completed('NVDA', 'general');
  const id = 'NVDA-PROTECTIVE_PUT-standard-20270105';
  const q = {ticker:'NVDA', right:'P', contract_id:'NVDA-P95', expiry:'2027-01-05', dte:35, strike:95,
    bid:1.95, ask:2.05, mid:2, iv:.4, iv_source:'chain', quote_source:'nbbo', delta:.35, spread_pct:.05};
  const c = {candidate_id:id, ticker:'NVDA', kind:'PROTECTIVE_PUT', variant:'standard', contracts:1,
    multiplier:100, shares_required:100, stock:{cost_basis:100}, hedge:{cost_basis:90,floor_pnl:300,cap_pnl:null},
    net_premium:-2, risk_required:705, capital_required:205, max_loss:700, max_profit:null, breakevens:[102],
    legs:[{side:'long',right:'P',ratio:1,quote:q}]};
  const p = {kind:c.kind, contracts:1, expiry:q.expiry, dte:35, spot:100, cost_basis:100, credit_per_share:-2,
    max_loss:700, loss_limited:true, max_profit:null, max_profit_unbounded:true, breakevens:[102], breakeven:102,
    x_min:90, x_max:105, pnl_at_spot:-200, points:[{spot:90,pnl:-700},{spot:95,pnl:-700},
      {spot:100,pnl:-200},{spot:102,pnl:0},{spot:105,pnl:300}]};
  Object.assign(steps[0].snapshot, {shares:100,cost_basis:90,candidates:[c]});
  Object.assign(steps[1].desk.decisions[0], {action:'OPEN',candidate_id:id,contract_id:q.contract_id,payoff:p});
  const data = {...oldGeneral, steps, direction:'hedge', targetPrice:undefined,
    requestedKind:'PROTECTIVE_PUT', holdings:{NVDA:{shares:100,cost_basis:90}}};
  seed(generalKey, data);
  assert.ok(cache.loadGeneralCachedRun('en'));
  for (const mutate of [
    (p,c) => p.points[0].pnl = 9000, (p,c) => p.pnl_at_spot = 200, (p,c) => p.points.splice(1,1),
    (p,c) => c.risk_required = 700, (p,c) => c.legs[0].quote.iv_source = 'floored',
    (p,c) => c.hedge.floor_pnl = -700, (p,c) => c.legs[0].quote.bid = 4,
    (p,c) => p.breakevens = c.breakevens = [75],
  ]) {
    const row = structuredClone(data);
    mutate(row.steps[1].desk.decisions[0].payoff, row.steps[0].snapshot.candidates[0]);
    seed(generalKey, row);
    assert.equal(cache.loadGeneralCachedRun('en'), null);
  }
});

// Wheel UI final-result validation shares the compiled cache module.
const inputs = { ticker: "NVDA", language: "zh", mode: "put", cash: 17000, shares: 100, costBasis: 167 };
function result(mode = "put", contracts = 1, spread = false) {
  const call = mode === "call", expiry = "2026-12-08";
  const structure = call ? "COVERED_CALL" : spread ? "BULL_PUT_SPREAD" : "CSP";
  const short = { ticker: "NVDA", contract_id: "short", strike: 170, right: call ? "C" : "P",
    expiry, dte: 7, mid: 1.5, bid: 1.4, ask: 1.6 };
  const long = { ...short, contract_id: "long", strike: 160, mid: .5, bid: .4, ask: .6 };
  const bucket = { bucket: "standard", csp: short, csp_contracts: contracts, premium_per_contract: 150,
    assignment_cash: 17000 * contracts,
    spread: spread ? { short, long, contracts, max_loss_per_contract: 900, width: 10 } : null };
  const snapshot = { ...completed("NVDA", mode)[0].snapshot, spot: 165,
    shares: call ? 100 : null, cost_basis: call ? 167 : null, buckets: { standard: bucket } };
  const breakeven = call ? 165.5 : spread ? 169 : 168.5;
  const payoff = { structure, kind: structure, contracts, short_strike: 170, cost_basis: snapshot.cost_basis,
    long_strike: spread ? 160 : null, assignment_cash: spread ? null : bucket.assignment_cash,
    credit_per_share: spread ? 1 : 1.5, spot: 165, expiry, dte: 7, breakeven, breakevens: [breakeven],
    max_profit: (call ? 450 : spread ? 100 : 150) * contracts, loss_limited: spread,
    max_loss: (call ? 16550 : spread ? 900 : 16850) * contracts,
    pnl_at_spot: (call ? -50 : spread ? -400 : -350) * contracts, x_min: 150, x_max: 190,
    points: [150, 160, breakeven, 167, 170, 190].sort((a,b) => a-b).map(spot => ({
      spot, pnl: (Math.min(spot,170) - breakeven + (spread ? Math.max(160-spot, 0) : 0)) * 100 * contracts
    })) };
  return {
    mode, cash: 17000, shares: 100, cost_basis: 167, language: "zh", as_of: snapshot.as_of,
    events: [], snapshots: [snapshot],
    desk: { decisions: [{ ticker: "NVDA", action: "OPEN", structure, payoff, assignment_ok: true,
      delta_bucket: "standard", contract_id: "short", candidate_id: `NVDA-${structure}-standard-20261208` }] },
  };
}
function wheelEntry(run) {
  return { ...inputs, cash: run.cash, delta: 0.2, userPrompt: null, error: null, steps: [
    { id: "screen:NVDA", type: "screen", status: "done", message: "ok", snapshot: run.snapshots[0] },
    { id: "scout", type: "scout", status: "done", message: "ok", events: run.events },
    { id: "desk", type: "desk", status: "done", message: "ok", desk: run.desk },
  ] };
}
test("Wheel rejects mismatched quotes, events and payoff fields both live and on restore", () => {
  for (const mutate of [
    r => r.desk.decisions[0].contract_id = "other",
    r => r.snapshots[0].buckets.standard.csp.mid += .05,
    r => r.snapshots[0].calendar.hard_skip = true,
    r => r.events.push({action: "skip", tickers: []}),
    r => r.events.push({action: "spread_only", tickers: ["NVDA"]}),
    r => r.desk.decisions[0].payoff.max_loss -= .01,
    r => r.desk.decisions[0].payoff.breakevens = [],
    r => r.desk.decisions[0].payoff.points[2].pnl = -300,
  ]) {
    const run = result();
    mutate(run);
    assert.equal(cache.matchesRun(run, inputs), false, String(mutate));
    const entry = wheelEntry(run);
    assert.equal(cache.saveCachedRun(entry), null, String(mutate));
    seed("option-desk:last-run:v2:put:zh", {...entry, savedAt, v:2});
    assert.equal(cache.loadCachedRun("put", "zh"), null, String(mutate));
  }
});
test("Wheel spread uses net premium and both strikes and reserves the full loss", () => {
  const run = result("put", 2, true);
  run.events = [{action:"spread_only",tickers:[]}];
  const accepts = cash => cache.matchesRun({ ...run, cash }, { ...inputs, cash });
  assert.ok(accepts(1800));
  assert.equal(accepts(1799.99), false);
  run.snapshots[0].buckets.standard.spread.long.expiry = "2027-01-01";
  assert.equal(accepts(1800), false);
});
test("a final run is bound to the selected ticker, mode, language and cash", () => {
  assert.ok(cache.matchesRun(result(), inputs));
  assert.equal(cache.matchesRun(undefined, inputs), false);
  for (const diff of [{ ticker: "SPY" }, { mode: "call" }, { language: "en" }, { cash: 16999 }]) {
    assert.equal(cache.matchesRun(result(), { ...inputs, ...diff }), false);
  }
  assert.equal(cache.matchesRun(result("put", 2), inputs), false);
  assert.equal(cache.matchesRun({ ...result(), desk: { decisions: [] } }, inputs), false);
});
test("cannot record uncovered calls or reuse a different stock basis", () => {
  const config = { ...inputs, mode: "call" };
  assert.ok(cache.matchesRun(result("call"), config));
  assert.equal(cache.matchesRun(result("call", 2), config), false);
  assert.equal(cache.matchesRun(result("call"), { ...config, costBasis: 168 }), false);
  const mismatch = result("call");
  mismatch.desk.decisions[0].payoff.cost_basis = 150;
  assert.equal(cache.matchesRun(mismatch, config), false);
});
test("a skip needs no payoff chart", () => {
  const run = result();
  run.desk.decisions = [{ ticker: "NVDA", action: "SKIP", payoff: null }];
  assert.ok(cache.matchesRun(run, inputs));
});
test("reset removes only the matching mode and language, incomplete runs are ignored", () => {
    const step = { type: "desk", id: "desk", status: "done", message: "ok", desk: result().desk };
    const entry = wheelEntry(result());
    assert.equal(cache.saveCachedRun({ ...entry, steps: [{ ...step, status: "running" }] }), null);
    assert.equal(cache.saveCachedRun({ ...entry, error: "interrupted" }), null);
    assert.ok(cache.saveCachedRun(entry));
    assert.ok(cache.saveCachedRun({ ...entry, language: "en" }));
    assert.equal(cache.loadCachedRun("put", "zh").ticker, "NVDA");
    cache.clearCachedRun("put", "zh");
    assert.equal(cache.loadCachedRun("put", "zh"), null);
    assert.ok(cache.loadCachedRun("put", "en"));
    const key = [...storage.keys()][0];
    const raw = JSON.parse(storage.get(key));
    storage.set(key, JSON.stringify({ ...raw, ticker: "QQQ" }));
    assert.equal(cache.loadCachedRun("put", "en"), null);
});


test("the terminal Wheel snapshot replaces stale timeline data before being cached", () => {
  const run = result();
  const entry = wheelEntry(result("put", 2));
  entry.steps[1].events.push({action:"skip",tickers:[]});
  entry.steps = cache.finalWheelSteps(entry.steps, run);
  assert.deepEqual(entry.steps[0].snapshot, run.snapshots[0]);
  assert.deepEqual(entry.steps[1].events, []);
  assert.ok(cache.saveCachedRun(entry));
  const replay = cache.loadCachedRun("put","zh");
  assert.deepEqual(replay.steps[2].desk, run.desk);
});


test("a covered call with premium above basis has no negative-price point or negative loss", () => {
  const run = result("call");
  run.cost_basis = run.snapshots[0].cost_basis = 0.5;
  const p = run.desk.decisions[0].payoff;
  Object.assign(p, {cost_basis: .5, max_profit: 17100, max_loss: 0, breakeven: -1, breakevens: [],
    pnl_at_spot: 16600, x_min: 0, points: [0,.5,170,190].map(spot => ({spot, pnl:(Math.min(spot,170)+1)*100}))});
  const input = {...inputs, mode:"call", costBasis:.5};
  assert.ok(cache.matchesRun(run,input));
  p.max_loss = -100;
  assert.equal(cache.matchesRun(run,input),false);
});
