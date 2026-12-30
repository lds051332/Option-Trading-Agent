import assert from "node:assert/strict";
import test from "node:test";
import { expiration, totals } from "../src/simulation.ts";
import { matchesRun, saveCachedRun, loadCachedRun, clearCachedRun } from "../src/runCache.ts";

const put = { call: false, strike: 170, premium: 4, basis: 167 };
const call = { ...put, call: true };

test("example short put uses one 100-share contract and excludes fees", () => {
  assert.deepEqual(totals(put), { be: 166, best: 400, worst: -16600 });
  assert.equal(expiration(put, 166), 0);
  assert.equal(expiration(put, 165), -100);
  assert.equal(expiration(put, 174), 400);
});
test("covered call includes stock P/L and caps return at the strike", () => {
  assert.deepEqual(totals(call), { be: 163, best: 700, worst: -16300 });
  assert.equal(expiration(call, 163), 0);
  assert.equal(expiration(call, 169.75), 675);
  assert.equal(expiration(call, 217), 700);
});
test("a covered call can still lose money at the best expiry price", () => {
  const underwater = { ...call, basis: 180 };
  const { best, be } = totals(underwater);
  assert.equal(best, -600);
  assert.ok(be > underwater.strike);
  assert.equal(expiration(underwater, be), -600);
});
test("fractional premium and strikes retain cents", () => {
  const sample = { ...put, strike: 15.5, premium: 0.29 };
  assert.deepEqual(totals(sample), { be: 15.21, best: 29, worst: -1521 });
  assert.equal(expiration(sample, 15.2), -1);
  assert.equal(expiration(sample, 15.21), 0);
});
const inputs = { ticker: "NVDA", language: "zh", mode: "put", cash: 17000, shares: 100, costBasis: 167 };
function result(mode = "put", contracts = 1) {
  const structure = mode === "put" ? "CSP" : "COVERED_CALL";
  const payoff = { structure, contracts, short_strike: 170, cost_basis: 167 };
  return {
    mode,
    cash: 17000,
    shares: 100,
    cost_basis: 167,
    language: "zh",
    desk: { decisions: [{ ticker: "NVDA", action: "OPEN", structure, payoff }] },
  };
}
test("a final run is bound to the selected ticker, mode, language and cash", () => {
  assert.ok(matchesRun(result(), inputs));
  assert.equal(matchesRun(undefined, inputs), false);
  for (const diff of [{ ticker: "SPY" }, { mode: "call" }, { language: "en" }, { cash: 16999 }]) {
    assert.equal(matchesRun(result(), { ...inputs, ...diff }), false);
  }
  assert.equal(matchesRun(result("put", 2), inputs), false);
  assert.equal(matchesRun({ ...result(), desk: { decisions: [] } }, inputs), false);
});
test("cannot record uncovered calls or reuse a different stock basis", () => {
  const config = { ...inputs, mode: "call" };
  assert.ok(matchesRun(result("call"), config));
  assert.equal(matchesRun(result("call", 2), config), false);
  assert.equal(matchesRun(result("call"), { ...config, costBasis: 168 }), false);
  const mismatch = result("call");
  mismatch.desk.decisions[0].payoff.cost_basis = 150;
  assert.equal(matchesRun(mismatch, config), false);
});
test("a skip needs no payoff chart", () => {
  const run = result();
  run.desk.decisions = [{ ticker: "NVDA", action: "SKIP", payoff: null }];
  assert.ok(matchesRun(run, inputs));
});
test("reset removes only the matching mode and language, incomplete runs are ignored", () => {
  const storage = new Map();
  globalThis.window = {
    localStorage: {
      getItem: (key) => storage.get(key),
      setItem: (key, value) => storage.set(key, value),
      removeItem: (key) => storage.delete(key),
    },
  };
  try {
    const step = { type: "desk", id: "desk", status: "done", message: "ok", desk: result().desk };
    const entry = { ...inputs, delta: 0.2, userPrompt: null, error: null, steps: [step] };
    assert.equal(saveCachedRun({ ...entry, steps: [{ ...step, status: "running" }] }), null);
    assert.equal(saveCachedRun({ ...entry, error: "interrupted" }), null);
    assert.ok(saveCachedRun(entry));
    assert.ok(saveCachedRun({ ...entry, language: "en" }));
    assert.equal(loadCachedRun("put", "zh").ticker, "NVDA");
    clearCachedRun("put", "zh");
    assert.equal(loadCachedRun("put", "zh"), null);
    assert.ok(loadCachedRun("put", "en"));
    const key = [...storage.keys()][0];
    const raw = JSON.parse(storage.get(key));
    storage.set(key, JSON.stringify({ ...raw, ticker: "QQQ" }));
    assert.equal(loadCachedRun("put", "en"), null);
  } finally {
    delete globalThis.window;
  }
});
