// Run inside a pilot build with only loopback available.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { setTimeout as delay } from "node:timers/promises";

assert.equal(process.env.PLATFORM_MODE, "pilot");
const server = spawn(process.execPath, [
  "node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1",
], { stdio: "inherit" });
const origin = "http://127.0.0.1:3000";
try {
  let response;
  for (let attempt = 0; attempt < 80; attempt++) {
    if (server.exitCode !== null) throw Error("Portal exited during startup");
    try {
      response = await fetch(origin, { signal: AbortSignal.timeout(3000) });
      break;
    } catch (error) {
      if (error.cause?.code !== "ECONNREFUSED") throw error;
      await delay(100);
    }
  }
  assert.equal(response?.status, 200);
  const page = await response.text();
  assert.match(page, /Pilot access is closed/);
  assert.doesNotMatch(page, /Local demo|Reset demo/);
  for (const path of ["/apps/orders-api", "/api/v1/demo", "/api/v1/apps"]) {
    const result = await fetch(origin + path, {
      headers: { "x-local-actor": "maintainer" },
      signal: AbortSignal.timeout(3000),
    });
    assert.equal(result.status, 404, path);
  }
  console.log("Pilot portal · no local apps, demo or API proxy");
} finally {
  server.kill();
}
