// Pure, offline examples for the portal. These steps never issue provider commands.
const Rollouts = (() => {
  const definitions = {
    canary: {
      name: "Canary", scope: "Production", unit: "traffic", values: [0, 5, 100],
      description: "Try 5% of requests for 10 minutes. Move the rest together if the candidate passes."
    },
    blueGreen: {
      name: "Blue-Green", scope: "Production", unit: "traffic", values: [0, 100],
      description: "Check a second pool privately, then move all normal traffic at once. Keep the old pool warm during verification."
    },
    rolling: {
      name: "Rolling Update", scope: "Production", unit: "tasks", values: [0, 1, 2, 3, 4],
      description: "Replace four tasks in batches. Both versions must be compatible. Task counts do not predict request share."
    },
    linear: {
      name: "Linear", scope: "Production", unit: "traffic", values: [0, 25, 50, 75, 100],
      description: "Move another 25% of traffic every 5 minutes if checks pass. This is an additional AWS option."
    },
    safe: {
      name: "Safe Deployment", scope: "Production", unit: "traffic",
      values: [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100],
      description: "Our monitored preset compares errors and p95 latency at 10% steps, at least 5 minutes apart. Missing evidence holds the next step."
    },
    canarySafe: {
      name: "Canary-Safe", scope: "Production", unit: "traffic", values: [0, 5, 100],
      description: "Our monitored canary compares the 5% candidate with the live version for at least 10 minutes before advancing."
    },
    allIn: {
      name: "All-In", scope: "Disposable test environment", unit: "capacity", values: [0, null, 100],
      description: "Our test-only variant stops the current pool before replacing it. Expect downtime. Recovery requires a new deployment."
    },
    initial: {
      name: "Initial", scope: "New environment", unit: "initial", values: [null, 100],
      description: "Selected automatically on first deployment. Check the private endpoint before granting access. No previous release exists."
    },
    migration: {
      name: "Migration", scope: "Platform operator", unit: "migration", values: [0, 5, 100],
      description: "Move the same release to another runtime. Validate dependencies and data consistency first. This example assumes a reversible, stateless move."
    }
  }

  function plan(key) {
    if (!Object.hasOwn(definitions, key)) throw new RangeError("Unknown rollout")
    const spec = definitions[key]
    const steps = spec.values.map((value, index) => {
      if (value === null) return key === "initial" ? "Private checks" : "Offline"
      if (spec.unit === "tasks") return value + "/4 new"
      if (key === "allIn") return index === 0 ? "Old pool" : "New pool"
      return value + "%"
    })
    return { ...spec, key, steps, guarded: key === "safe" || key === "canarySafe" }
  }

  function view(key, index, signal = "pass") {
    const p = plan(key)
    if (!Number.isInteger(index) || index < 0 || index >= p.values.length) throw new RangeError("Invalid step")
    if (!["pass", "fail", "missing"].includes(signal)) throw new RangeError("Invalid signal")
    const tasks = p.unit === "tasks"
    const migration = p.unit === "migration"
    const total = tasks ? 4 : 100
    const value = p.values[index]
    const count = n => n + (tasks ? (n === 1 ? " task" : " tasks") : "%")
    const labels = migration ? ["Source", "Destination"] : ["Current", "Candidate"]
    const available = value !== null
    const last = index === p.values.length - 1
    const left = available ? (key === "initial" ? "First release" : labels[0] + " · " + count(total - value)) : "No normal traffic"
    const right = available ? labels[1] + " · " + count(value) : key === "initial" ? "Private" : "Unavailable"
    let detail = index === 0 ? "Run readiness checks before proceeding." : "Checks passed. Ready for the next step."
    if (p.guarded && !last && index > 0) detail = "Sample checks passed · 1,200 candidate requests · 0.2% errors vs 0.2% live · p95 182 ms vs 180 ms."
    if (!available && key === "allIn") detail = "The old pool is stopped. Start and verify the replacement."
    if (last) detail = "Final verification passed. The simulated rollout is complete."
    if (signal === "missing") detail = "Hold here. Evidence is incomplete. Recheck before the deadline or start recovery."
    if (signal === "fail") {
      if (key === "initial") detail = "Close access and mark the first deployment failed. No rollback target exists."
      else if (index === 0) detail = "Rejected before exposure. Keep the current version serving."
      else if (key === "allIn") detail = "Redeploy the prior snapshot. The service may remain unavailable until recovery is verified."
      else if (tasks) detail = "Stop replacing tasks. Restore the previous task definition and verify every task."
      else if (migration) detail = "Stop the move. Verify the source can still serve before reversing routing."
      else detail = "Stop promotion. Return traffic to the verified baseline and confirm the route. Some requests already reached the candidate."
    }
    return { left, right, detail, available, portion: available ? 100 * value / total : 0,
      advance: signal === "pass" && !last, complete: signal === "pass" && last }
  }
  return { keys: Object.keys(definitions), plan, view }
})()

if (typeof module !== "undefined") module.exports = Rollouts
