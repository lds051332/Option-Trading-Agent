import assert from "node:assert/strict";
import test from "node:test";
import { expiration, totals } from "../src/simulation.ts";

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
