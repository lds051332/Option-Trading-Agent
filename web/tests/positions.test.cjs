const assert = require("node:assert/strict");
const {before, beforeEach, after, test} = require("node:test");
const {execFileSync} = require("node:child_process");
const {mkdtempSync,rmSync} = require("node:fs");
const {join,resolve} = require("node:path");
const {tmpdir} = require("node:os");
const cases = require("../../tests/position_vectors.json");
const oldKey = "option-desk:positions:v1";
const newKey = "option-desk:positions:v2";
let api, repo, groups, dir, store, writes;
before(() => {
  dir = mkdtempSync(join(tmpdir(),"desk-positions-test-"));
  execFileSync(process.execPath,[require.resolve("typescript/bin/tsc"),"--target","ES2022","--module","commonjs",
    "--skipLibCheck","--strict","--outDir",dir,"src/positions/index.ts"],{cwd:resolve(__dirname,".."),stdio:"inherit"});
  api = require(join(dir,"positions","index.js"));
  repo = require(join(dir,"positions","repository.js"));
  groups = require(join(dir,"positions","groups.js"));
});
beforeEach(() => {
  store = new Map();
  writes = 0;
  global.window = {localStorage:{
    getItem:key => store.get(key) ?? null,
    setItem:(key,value) => { writes++; store.set(key,value); },
  }};
});
after(() => {
  delete global.window;
  if (dir) rmSync(dir,{recursive:true,force:true});
});
const old = {id:"legacy", ticker:"XYZ", strategy:"CSP", optionType:"PUT", strike:95, expiry:"2027-01-05",
  contracts:2, entryPremium:2, openedAt:"2025-10-10", assignmentOk:false, status:"OPEN", note:"旧记录"};
const cc = {...old,id:"cc",strategy:"COVERED_CALL",optionType:"CALL",shares:200,costBasis:91.9};
function draft([strategy,shape,strikes,prices]) {
  const covered = strategy === "COLLAR" || strategy === "PROTECTIVE_PUT";
  return {strategy,ticker:"XYZ",contracts:2,openedAt:"2025-09-01",
    ...(covered ? {shares:200,costBasis:110} : {}),
    legs:strikes.map((strike,i) => ({strike,entryPremium:prices[i],right:shape[i*2+1],
      side:shape[i*2] === "+" ? "long" : "short",expiry:groups.isTerm(strategy) && i ? "2027-03-01":"2027-01-05"}))};
}
test("v1 migration retains open, closed and linked rolls and preserves original bytes",() => {
  const rolled = {...cc,status:"ROLLED",rolledToPositionId:"later",closedAt:"2026-01-01",closeFees:2,
    closePrice:1.1,realizedPnl:178};
  const later = {...cc,id:"later",rolledFromPositionId:"cc",status:"CLOSED",closedAt:"2026-02-01",realizedPnl:90};
  const raw = JSON.stringify([old,rolled,later]);
  store.set(oldKey,raw);
  assert.equal(JSON.stringify(api.loadPositions().map(x=>x.id)), '["legacy","cc","later"]');
  assert.equal(writes,0);
  const incoming = api.parseImportPayload({schemaVersion:1,positions:JSON.parse(raw)});
  api.applyImport([],incoming,"replace");
  assert.equal(store.get(oldKey),raw);
  assert.equal(JSON.parse(store.get(newKey)).positions[0].legs[0].side,"short");
  assert.deepEqual(api.loadPositions(),incoming);
  assert.equal(api.loadPositions()[1].realizedPnl,178);
});
for (const vector of cases) test("round trip and whole-group close "+vector[0],() => {
  const d = draft(vector);
  const start = api.saveGroup(d);
  const expected = d.legs.reduce((x,l) => x + (l.side==="short" ? l.entryPremium : -l.entryPremium),0);
  assert.equal(groups.netEntry(d.legs),expected);
  assert.deepEqual(api.parseImportPayload(JSON.parse(JSON.stringify(repo.payload([start])))),[start]);
  assert.throws(()=>api.rollPosition(start.id,{}));
  assert.throws(()=>api.closePosition(start.id,{closePrice:2}));
  assert.throws(()=>api.closeGroup(start.id,[],0));
  assert.throws(()=>api.saveGroup({...d,legs:[...d.legs,d.legs[0]]}));
  const exits = d.legs.map(l => l.entryPremium + (l.side==="long" ? .4 : -.1));
  api.closeGroup(start.id,exits,1.25,"2025-12-01");
  const [closed] = api.loadPositions();
  assert.equal(closed.realizedPnl,d.legs.reduce((sum,l)=>sum+(l.side==="long"?80:20),0)-1.25);
  assert.throws(()=>api.closeGroup(start.id,exits,1.25));
  const file = repo.payload([closed]);
  file.positions[0].realizedPnl = 1;
  assert.throws(()=>api.parseImportPayload(file));
});
test("invalid import and corrupted v2 never fall back, round quantities or replace good data",() => {
  store.set(oldKey,JSON.stringify([old]));
  const group = api.saveGroup(draft(cases.at(-1)));
  const raw = store.get(newKey);
  for (const bad of [{shares:100},{contracts:1.9},{status:"ROLLED"},{shares:201},{costBasis:NaN},
      {legs:[]},{id:old.id},{legs:group.legs.map(l=>({...l,ratio:2}))}]) {
    assert.throws(()=>api.applyImport([],[old,{...group,...bad}],"replace"));
    assert.equal(store.get(newKey),raw);
  }
  for (const file of [{schemaVersion:1,positions:[{...old,contracts:1.2}]},{schemaVersion:1,positions:[old,old]},
      {schemaVersion:42,positions:[]},{schemaVersion:1,positions:[group]}]) assert.throws(()=>api.parseImportPayload(file));
  store.set(newKey,"{");
  assert.throws(()=>api.addPosition(old));
  assert.equal(store.get(newKey),"{");
});
test("merge, edit and roll do not lose unrelated records and a roll commits once",() => {
  store.set(oldKey,JSON.stringify([old]));
  const g = api.saveGroup(draft(cases[0]));
  api.saveGroup({...draft(cases[0]),note:"edited"},g.id);
  api.applyImport(api.loadPositions(),[cc],"merge");
  assert.throws(()=>api.addPosition({...cc,shares:100}));
  const before = writes;
  const rolled = api.rollPosition(old.id,{closePrice:1,fees:1.25,newPremium:3,newExpiry:"2027-02-02",newStrike:96});
  assert.equal(writes,before+1);
  assert.equal(rolled.old.realizedPnl,198.75);
  assert.equal(rolled.next.rolledFromPositionId,old.id);
  assert.equal(api.loadPositions()[1].note,"edited");
  assert.equal(api.loadPositions().length,4);
  const raw = store.get(newKey);
  global.window.localStorage.setItem=()=>{throw Error("quota");};
  assert.throws(()=>api.rollPosition(cc.id,{closePrice:1,newPremium:3,newExpiry:"2027-02-02",newStrike:98}));
  assert.equal(store.get(newKey),raw);
});


test("Wheel imports require real dates and full open cover, old local data stays repairable",() => {
  const invalid = {...cc,shares:100};
  const raw = JSON.stringify([old, invalid]);
  store.set(oldKey,raw);
  const positions = api.loadPositions();
  assert.equal(positions.length,2);
  for (const item of [invalid,{...cc,shares:200.5},{...old,expiry:"2027-02-30"},{...old,ticker:"!"}]) {
    assert.throws(()=>api.parseImportPayload({schemaVersion:1,positions:[item]}));
    assert.throws(()=>api.parseImportPayload(repo.payload([item])));
    for (const mode of ["merge","replace"]) assert.throws(()=>api.applyImport(positions,[item],mode));
  }
  assert.throws(()=>api.rollPosition(cc.id,{closePrice:1,newPremium:3,newExpiry:"2027-02-02",newStrike:98,contracts:1}));
  assert.equal(store.get(oldKey),raw);
  assert.equal(writes,0);
  api.updatePosition(cc.id,cc);
  assert.equal(api.loadPositions()[1].shares,200);
});


test("Wheel marks and closes round half cents once after multiplying and subtracting fees", () => {
  for (const calc of [api.markOptionPnl,api.realizedOptionPnl]) {
    assert.equal(calc(1,1.00015,1),-.02);
    assert.equal(calc(1,.99995,1),.01);
    assert.equal(calc(.99995,1,3),-.02);
    assert.equal(calc(1,1.00004999,1),0);
  }
  assert.equal(api.realizedOptionPnl(1,.99995,1,.01),-.01);
  assert.equal(api.realizedOptionPnl(1,2e-8,1,.005),99.99);
});


test("Wheel imports verify closed and rolled P/L without overwriting legacy history", () => {
  for (const status of ["CLOSED","ROLLED"]) {
    const closed = {...old,status,closedAt:"2026-01-01",closePrice:1.1,closeFees:2,realizedPnl:178};
    for (const file of [repo.payload([closed]),{schemaVersion:1,positions:[closed]}]) {
      assert.equal(api.parseImportPayload(file)[0].realizedPnl,178);
      for (const patch of [{realizedPnl:179},{closePrice:-1},{closeFees:-1},{closePrice:"1.1"},
                           {closedAt:"2024-01-01"},{status:"OPEN"}]) {
        const bad = {...file,positions:[{...file.positions[0],...patch}]};
        assert.throws(()=>api.parseImportPayload(bad), JSON.stringify(patch));
      }
    }
  }
  const history = {...old,status:"CLOSED",closedAt:"2026-01-01",realizedPnl:90};
  assert.equal(api.parseImportPayload(repo.payload([history]))[0].realizedPnl,90);
  const legacy = {...history,contracts:1,entryPremium:1,closePrice:.99995,closeFees:0,realizedPnl:0};
  assert.equal(api.parseImportPayload(repo.payload([legacy]))[0].realizedPnl,.01);
  assert.equal(writes,0);
});
