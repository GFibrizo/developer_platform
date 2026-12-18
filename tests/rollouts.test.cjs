const test = require("node:test")
const assert = require("node:assert/strict")
const { keys, plan, view } = require("../docs/rollouts.js")

test("coverage includes all documented terms plus the AWS linear option", () => {
  assert.deepEqual(new Set(keys), new Set([
    "canary", "canarySafe", "blueGreen", "rolling", "allIn", "initial",
    "migration", "safe", "linear"
  ]))
  for (const key of ["allIn", "initial", "migration"]) {
    assert.notEqual(plan(key).scope, "Production")
  }
})

test("candidate traffic has one jump, a canary, or equal increments", () => {
  assert.deepEqual(plan("blueGreen").values, [0, 100])
  assert.deepEqual(plan("canary").values, [0, 5, 100])
  assert.deepEqual(plan("linear").values, [0, 25, 50, 75, 100])
  assert.deepEqual(plan("canarySafe").values, plan("canary").values)
  assert.equal(plan("canarySafe").guarded, true)
  assert.equal(plan("safe").guarded, true)
  assert.equal(plan("safe").values[1], 10)
  const partial = view("canary", 1)
  assert.match(partial.left, /95%/)
  assert.match(partial.right, /5%/)
  assert.match(view("canary", 0, "fail").detail, /before exposure/)
  assert.match(view("canary", 1, "fail").detail, /Return traffic/)
})

test("missing or failed evidence never advances or completes any step", () => {
  for (const key of keys) {
    const last = plan(key).values.length - 1
    for (let i = 0; i <= last; i++) {
      const pass = view(key, i)
      assert.equal(pass.advance, i < last)
      assert.equal(pass.complete, i === last)
      for (const signal of ["missing", "fail"]) {
        const result = view(key, i, signal)
        assert.equal(result.advance, false)
        assert.equal(result.complete, false)
      }
    }
  }
})

test("task replacement, first deploy, offline replacement and a move stay distinct", () => {
  assert.equal(view("rolling", 1).right, "Candidate · 1 task")
  assert.equal(view("allIn", 1).available, false)
  assert.match(view("allIn", 1, "fail").detail, /Redeploy/)
  assert.match(view("initial", 0, "fail").detail, /No rollback target/)
  assert.match(view("migration", 1).right, /Destination/)
})

test("reject invalid plans, checkpoints and signals", () => {
  assert.throws(() => plan("unknown"), RangeError)
  assert.throws(() => view("canary", 3), RangeError)
  assert.throws(() => view("canary", -1), RangeError)
  assert.throws(() => view("canary", 1, "unknown"), RangeError)
})
